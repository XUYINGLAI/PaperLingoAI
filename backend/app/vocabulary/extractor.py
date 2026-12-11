"""词汇提取编排（V1 保留；CR-006 起 MVP 不再调用）。

分批调用 LLM、Schema/V-S 校验、合并去重。

模型输出永远不可信：例句必须逐字出现在原文，专名必须被过滤，
CEFR 来源必须为 model_estimate。
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from app.translators.base import LlmClient
from app.translators.deepseek import LlmError, parse_json_lenient
from app.translators.prompts import (
    VOCABULARY_PROMPT_VERSION, VOCABULARY_SYSTEM_PROMPT,
    VOCABULARY_USER_TEMPLATE,
)
from app.parsers.base import normalize_text
from app.vocabulary.filters import (
    is_excluded_term, is_low_value, map_category, normalize_word,
)

logger = logging.getLogger("paperlingo.vocabulary")

CEFR_SET = {"A1", "A2", "B1", "B2", "C1", "C2"}
POS_SET = {"n.", "v.", "adj.", "adv.", "prep.", "conj.", "phrase"}
ITEM_FIELDS = {
    "word", "lemma", "phonetic", "pos", "meaning_zh", "context_meaning_zh",
    "example_sentence", "example_translation_zh", "difficulty", "category",
    "learning_value", "source_block_ids",
}


@dataclass
class VocabularyEntry:
    word: str
    lemma: str
    phonetic: str | None
    pos: str
    meaning_zh: str
    context_meaning: str
    example_sentence: str
    example_translation: str
    cefr: str
    category: str
    learning_value: int
    source_block_ids: list[str]
    is_technical: bool = False


@dataclass
class BatchResult:
    entries: list[VocabularyEntry] = field(default_factory=list)
    dropped: int = 0
    error: str | None = None


def _schema_valid(item: dict) -> tuple[bool, str | None]:
    """严格 Schema：字段齐全且无多余字段。"""
    if not isinstance(item, dict) or set(item.keys()) != ITEM_FIELDS:
        return False, "字段集合不符合"
    if not isinstance(item.get("word"), str) or not item["word"].strip():
        return False, "word 非法"
    if not isinstance(item.get("lemma"), str) or not item["lemma"].strip():
        return False, "lemma 非法"
    phonetic = item.get("phonetic")
    if phonetic is not None and not (
        isinstance(phonetic, str) and phonetic.startswith("/") and phonetic.endswith("/")
    ):
        return False, "phonetic 非法"
    if item.get("pos") not in POS_SET:
        return False, "pos 非法"
    if item.get("category") not in ("general_academic", "technical"):
        return False, "category 非法"
    difficulty = item.get("difficulty")
    if not isinstance(difficulty, dict) or set(difficulty.keys()) != {"cefr", "cefr_source"}:
        return False, "difficulty 非法"
    if difficulty.get("cefr") not in CEFR_SET:
        return False, "cefr 非法"
    if difficulty.get("cefr_source") != "model_estimate":
        return False, "cefr_source 非法"
    lv = item.get("learning_value")
    if not isinstance(lv, int) or not (1 <= lv <= 5):
        return False, "learning_value 非法"
    ids = item.get("source_block_ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(x, str) for x in ids):
        return False, "source_block_ids 非法"
    for key in ("meaning_zh", "context_meaning_zh", "example_sentence",
                "example_translation_zh"):
        if not isinstance(item.get(key), str) or not item[key].strip():
            return False, f"{key} 非法"
    return True, None


def _normalize_for_compare(text: str) -> str:
    """例句逐字校验的归一化：与解析层同口径（NFC/引号/空白）。"""
    return normalize_text(text) or ""


def _validate_batch(
    raw_entries: list[dict],
    batch_text: str,
    batch_block_ids: set[str],
    excluded_terms: list[str],
    max_count: int,
) -> BatchResult:
    """执行 V-S1～V-S10 后置校验。"""
    result = BatchResult()
    dropped = 0
    normalized_batch = _normalize_for_compare(batch_text)
    by_lemma: dict[str, VocabularyEntry] = {}
    order: list[str] = []

    for item in raw_entries:
        ok, _reason = _schema_valid(item)
        if not ok:
            dropped += 1
            continue
        # 提示词要求 word 小写；这里再做一次兜底，避免专名/大写形式入库
        word = item["word"].strip().lower()
        lemma = item["lemma"].strip().lower()
        # V-S2：来源块必须是本批输入
        ids = [i for i in item["source_block_ids"] if i in batch_block_ids]
        if not ids:
            dropped += 1
            continue
        # V-S3：例句必须是原文连续子串
        example = _normalize_for_compare(item["example_sentence"])
        if not example or example not in normalized_batch:
            dropped += 1
            continue
        # V-S4：专名硬排除
        if is_excluded_term(word, lemma, excluded_terms):
            dropped += 1
            continue
        # V-S8：停用词/基础词
        if is_low_value(word, lemma):
            dropped += 1
            continue
        category, is_technical = map_category(item["category"], item["pos"])
        entry = VocabularyEntry(
            word=word, lemma=lemma, phonetic=item.get("phonetic"), pos=item["pos"],
            meaning_zh=item["meaning_zh"].strip(),
            context_meaning=item["context_meaning_zh"].strip(),
            example_sentence=item["example_sentence"].strip(),
            example_translation=item["example_translation_zh"].strip(),
            cefr=item["difficulty"]["cefr"], category=category,
            learning_value=int(item["learning_value"]),
            source_block_ids=ids, is_technical=is_technical,
        )
        # V-S7：同 lemma 去重，保留学习价值更高者，来源取并集
        key = normalize_word(lemma)
        if key in by_lemma:
            existing = by_lemma[key]
            existing.source_block_ids = list(dict.fromkeys(
                existing.source_block_ids + ids
            ))
            if entry.learning_value > existing.learning_value:
                entry.source_block_ids = existing.source_block_ids
                by_lemma[key] = entry
        else:
            by_lemma[key] = entry
            order.append(key)

    entries = [by_lemma[k] for k in order]
    # V-S6：按学习价值降序裁剪
    entries.sort(key=lambda e: -e.learning_value)
    if len(entries) > max_count:
        entries = entries[:max_count]
    result.entries = entries
    result.dropped = dropped
    return result


class VocabularyExtractor:
    """词汇提取器；使用 LlmClient 端口，不感知 DeepSeek 细节。"""

    prompt_version = VOCABULARY_PROMPT_VERSION

    def __init__(self, client: LlmClient) -> None:
        self.client = client

    def extract_batch(
        self,
        *,
        paper_title: str,
        section_titles: str,
        blocks: list[tuple[str, str]],
        excluded_terms: list[str],
        known_words: list[str],
        min_count: int = 10,
        max_count: int = 30,
        target_count: int = 15,
    ) -> BatchResult:
        """对一批块执行一次提取；失败抛 LlmError。"""
        blocks_text = "\n".join(f"[{bid}] {text}" for bid, text in blocks)
        user_prompt = (
            VOCABULARY_USER_TEMPLATE
            .replace("{{paper_title}}", paper_title or "无")
            .replace("{{section_titles}}", section_titles or "无")
            .replace("{{known_words}}", ", ".join(known_words) if known_words else "无")
            .replace("{{excluded_terms}}", ", ".join(excluded_terms) if excluded_terms else "无")
            .replace("{{blocks_text}}", blocks_text)
            .replace("{{min_count}}", str(min_count))
            .replace("{{max_count}}", str(max_count))
            .replace("{{target_count}}", str(target_count))
        )
        content = self.client.complete_json(
            system_prompt=VOCABULARY_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.2,
            max_tokens=4096,
        )
        data = parse_json_lenient(content)
        if not isinstance(data, dict) or set(data.keys()) != {"vocabulary", "meta"}:
            raise LlmError("E_JSON", "词汇响应字段不符合 Schema")
        if not isinstance(data["vocabulary"], list) or not isinstance(data["meta"], dict):
            raise LlmError("E_JSON", "词汇响应结构非法")
        raw_entries = data["vocabulary"]
        block_ids = {bid for bid, _ in blocks}

        # 丢弃过多（≥3）或原文足够长但 0 条时重试一次
        attempts = 0
        while True:
            result = _validate_batch(
                raw_entries, blocks_text, block_ids, excluded_terms, max_count
            )
            word_count = len(blocks_text.split())
            need_retry = (
                attempts == 0
                and (
                    result.dropped >= 3
                    or (word_count >= 300 and not result.entries)
                )
            )
            if not need_retry:
                return result
            attempts += 1
            logger.info("词汇批次校验丢弃 %d 条，重试一次", result.dropped)
            content = self.client.complete_json(
                system_prompt=VOCABULARY_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.2,
                max_tokens=4096,
            )
            data = parse_json_lenient(content)
            if not isinstance(data, dict) or set(data.keys()) != {"vocabulary", "meta"}:
                raise LlmError("E_JSON", "词汇重试响应字段不符合 Schema")
            raw_entries = data.get("vocabulary") or []


def merge_entries(entries: list[VocabularyEntry], max_count: int = 30) -> list[VocabularyEntry]:
    """跨批次合并：按 lemma 去重、来源并集、按学习价值排序后截断。"""
    merged: dict[str, VocabularyEntry] = {}
    order: list[str] = []
    for entry in entries:
        key = normalize_word(entry.lemma)
        if key in merged:
            existing = merged[key]
            existing.source_block_ids = list(dict.fromkeys(
                existing.source_block_ids + entry.source_block_ids
            ))
            if entry.learning_value > existing.learning_value:
                entry.source_block_ids = existing.source_block_ids
                merged[key] = entry
        else:
            merged[key] = entry
            order.append(key)
    result = [merged[k] for k in order]
    result.sort(key=lambda e: -e.learning_value)
    return result[:max_count]


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)
