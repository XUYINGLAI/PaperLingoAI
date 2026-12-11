"""学习服务：收藏、个人词库、复习队列、简单间隔算法。

CR-004：任意单个英文单词可手动加入个人词库（source='manual'）：
- 收藏与释义解耦：先提交 user_vocabulary，再尽力生成释义；
- 释义失败不回滚收藏，DTO definition_status 派生为 pending；
- 提取词与手动词通过 source/rank 隔离，提取列表不受手动词影响。
CR-006/v1.3：个人词库与复习由 user_vocabulary 收藏记录决定（收藏即手动行为），
不再按 vocabulary_items.source 过滤；旧 extracted 词仅在用户收藏后进入列表/
复习，source 如实返回。definition_status 按“已收藏或 manual”派生：释义为空时
已收藏/manual → pending（可重试），未收藏的旧 extracted → none。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError, BLOCK_NOT_FOUND, INVALID_WORD, PAPER_NOT_FOUND, PAPER_NOT_PARSED,
    SAVED_WORD_NOT_FOUND, VOCABULARY_ITEM_NOT_FOUND,
)
from app.models import (
    DocumentBlock, Paper, UserVocabulary, VocabularyItem, VocabularyReview,
)
from app.parsers.base import normalize_text
from app.schemas.common import decode_cursor, encode_cursor
from app.services.reading import effective_title
from app.translators.base import LlmClient
from app.translators.prompts import (
    WORD_DEFINE_SYSTEM_PROMPT, WORD_DEFINE_USER_TEMPLATE,
)

# 单个英文单词：允许字母、连字符、所有格（直/弯引号归一后为 '）；
# 首尾必须是字母，长度 1–50；空格/数字/中文/其它标点一律拒绝。
WORD_RE = re.compile(r"^[A-Za-z](?:[A-Za-z'\-]*[A-Za-z])?$")
CEFR_SET = {"A1", "A2", "B1", "B2", "C1", "C2"}
POS_SET = {"n.", "v.", "adj.", "adv.", "prep.", "conj.", "phrase"}
TEXT_BLOCK_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _has_meaning(item: VocabularyItem) -> bool:
    """条目是否已有可用释义（中文释义非空即视为 ready）。"""
    return bool((item.meaning_zh or "").strip())


def definition_status(item: VocabularyItem, collected: bool) -> str:
    """DTO 派生状态（不落库）：ready / pending / none。

    v1.3（契约 §4.3）：已收藏或 source='manual' 且释义为空 → pending
    （前端显示“释义待补充”可重试）；未收藏的旧 extracted 词且释义为空
    → none。旧 extracted 词被 collect 后按已收藏处理。
    """
    if _has_meaning(item):
        return "ready"
    if collected or item.source == "manual":
        return "pending"
    return "none"


def serialize_entry(
    item: VocabularyItem, uv: UserVocabulary, paper_title: str | None
) -> dict:
    return {
        "id": str(uv.id),
        "vocabulary_item_id": str(item.id),
        "paper_id": str(item.paper_id),
        "paper_title": paper_title,
        "word": item.word,
        "phonetic": item.phonetic,
        "part_of_speech": item.part_of_speech,
        "meaning_zh": item.meaning_zh,
        "context_meaning": item.context_meaning,
        "example_sentence": item.example_sentence,
        "example_translation": item.example_translation,
        "difficulty": item.difficulty,
        "difficulty_source": item.difficulty_source,
        "category": item.category,
        "is_technical_term": item.is_technical_term,
        "source": item.source,
        # serialize_entry 必然对应一条收藏记录，collected 恒为 True
        "definition_status": definition_status(item, True),
        "learning_status": uv.learning_status,
        "interval_days": uv.interval_days,
        "review_count": uv.review_count,
        "next_review_at": _iso(uv.next_review_at),
        "collected_at": _iso(uv.created_at),
    }


def serialize_item(item: VocabularyItem, saved_entry_id: UUID | None = None) -> dict:
    """VocabularyItem DTO（lookup 使用；collected 由收藏记录派生）。"""
    return {
        "id": str(item.id),
        "paper_id": str(item.paper_id),
        "word": item.word,
        "phonetic": item.phonetic,
        "part_of_speech": item.part_of_speech,
        "meaning_zh": item.meaning_zh,
        "context_meaning": item.context_meaning,
        "example_sentence": item.example_sentence,
        "example_translation": item.example_translation,
        "difficulty": item.difficulty,
        "difficulty_source": item.difficulty_source,
        "category": item.category,
        "is_technical_term": item.is_technical_term,
        "rank": item.rank,
        "source_block_id": str(item.source_block_id) if item.source_block_id else None,
        "source": item.source,
        # lookup 未收藏时 collected=False：空释义派生为 none 而不是 pending
        "definition_status": definition_status(item, saved_entry_id is not None),
        "collected": saved_entry_id is not None,
        "saved_entry_id": str(saved_entry_id) if saved_entry_id else None,
    }


def _entry_of(session: Session, uv: UserVocabulary) -> dict:
    item = session.get(VocabularyItem, uv.vocabulary_item_id)
    paper = session.get(Paper, item.paper_id) if item else None
    return serialize_entry(item, uv, effective_title(paper) if paper else None)


def save_word(session: Session, user_id: UUID, item_id_text: str) -> tuple[dict, bool]:
    """收藏词汇；已收藏返回 (原条目, False)。"""
    try:
        item_id = UUID(item_id_text)
    except (ValueError, TypeError):
        raise AppError(422, "VALIDATION_ERROR", "vocabulary_item_id 非法")
    item = session.get(VocabularyItem, item_id)
    if item is None:
        raise AppError(404, VOCABULARY_ITEM_NOT_FOUND, "词汇不存在或无权访问")
    paper = session.get(Paper, item.paper_id)
    if paper is None or paper.user_id != user_id:
        raise AppError(404, VOCABULARY_ITEM_NOT_FOUND, "词汇不存在或无权访问")

    existing = session.execute(
        select(UserVocabulary).where(
            UserVocabulary.user_id == user_id,
            UserVocabulary.vocabulary_item_id == item.id,
        )
    ).scalars().first()
    if existing is not None:
        return _entry_of(session, existing), False

    uv = UserVocabulary(
        user_id=user_id, vocabulary_item_id=item.id,
        learning_status="new", interval_days=0, review_count=0,
        next_review_at=None,
    )
    session.add(uv)
    session.commit()
    session.refresh(uv)
    return _entry_of(session, uv), True


# ---------------- CR-004：任意单词收藏 / 查询 / 按需释义 ----------------
def normalize_word_input(word: str | None) -> tuple[str, str]:
    """校验并规范化单词；返回 (收录形式, normalized_word)。

    去首尾空白；弯引号归一为直引号；只允许单个英文单词，
    否则抛 422 INVALID_WORD（短语、数字、中文、其它标点均拒绝）。
    """
    if not isinstance(word, str):
        raise AppError(422, INVALID_WORD, "word 必须是字符串")
    value = word.strip()
    value = (
        value.replace("’", "'").replace("‘", "'")
        .replace("ʼ", "'").replace("＇", "'")
    )
    if not value or len(value) > 50 or not WORD_RE.match(value):
        raise AppError(
            422, INVALID_WORD,
            "只支持单个英文单词（允许连字符与所有格，长度 1–50）",
        )
    return value.lower(), value.lower()


def _get_paper_for_user(session: Session, user_id: UUID, paper_id: str) -> Paper:
    try:
        pid = UUID(paper_id)
    except (ValueError, TypeError):
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    paper = session.get(Paper, pid)
    if paper is None or paper.deleted_at is not None or paper.user_id != user_id:
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    return paper


def _get_text_block(session: Session, paper: Paper, block_id: str):
    """校验 block 归属该论文且为文本块；否则 404 BLOCK_NOT_FOUND。"""
    try:
        bid = UUID(block_id)
    except (ValueError, TypeError):
        raise AppError(404, BLOCK_NOT_FOUND, "内容块不存在或无权访问")
    block = session.get(DocumentBlock, bid)
    if (
        block is None
        or block.paper_id != paper.id
        or block.block_type not in TEXT_BLOCK_TYPES
        or not (block.raw_text or "").strip()
    ):
        raise AppError(404, BLOCK_NOT_FOUND, "内容块不存在或无权访问")
    return block


def _sentence_for(block, normalized_word: str, provided: str | None) -> str | None:
    """例句：优先上报的上下文；否则从块原文截取包含该词的一句（≤500 字符）。"""
    if provided:
        value = normalize_text(provided) or ""
        return value[:500] or None
    text = normalize_text(getattr(block, "raw_text", None)) or ""
    if not text:
        return None
    pattern = re.compile(
        r"(?<![A-Za-z])" + re.escape(normalized_word) + r"(?![A-Za-z])", re.I
    )
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if pattern.search(sentence):
            return sentence.strip()[:500]
    return text[:500]


def _parse_json_object(content: str | None) -> dict | None:
    """宽松解析释义 JSON：剥离代码围栏后取首个对象。"""
    if not isinstance(content, str) or not content:
        return None
    raw = content.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        if raw.rstrip().endswith("```"):
            raw = raw.rstrip()[:-3]
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _request_definition(
    llm: LlmClient, item: VocabularyItem, context_sentence: str | None
) -> dict | None:
    """调用 LlmClient 生成释义；任何异常/结构错误返回 None（不算收藏失败）。"""
    sentence = context_sentence or item.example_sentence or ""
    user_prompt = (
        WORD_DEFINE_USER_TEMPLATE
        .replace("{{word}}", item.word)
        .replace("{{context_sentence}}", sentence[:500] or "无")
    )
    try:
        content = llm.complete_json(
            system_prompt=WORD_DEFINE_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.2,
            max_tokens=800,
        )
    except Exception:
        # 超时/限流/网络/解析错误都按“释义待补充”降级
        return None
    return _parse_json_object(content)


def _apply_definition(session: Session, item: VocabularyItem, data: dict) -> bool:
    """校验并写入释义字段；返回是否成功（成功即 definition_status=ready）。"""
    meaning = data.get("meaning_zh")
    if not isinstance(meaning, str) or not meaning.strip():
        return False
    phonetic = data.get("phonetic")
    if phonetic is not None and not isinstance(phonetic, str):
        return False
    pos = data.get("part_of_speech")
    # 先判类型再判集合：模型可能返回 dict/list，直接 in set 会抛 TypeError
    if not isinstance(pos, str) or pos not in POS_SET:
        pos = None
    context_meaning = data.get("context_meaning")
    if context_meaning is not None and not isinstance(context_meaning, str):
        context_meaning = None
    example_translation = data.get("example_translation")
    if example_translation is not None and not isinstance(example_translation, str):
        example_translation = None
    difficulty = data.get("difficulty")
    if not isinstance(difficulty, str) or difficulty not in CEFR_SET:
        difficulty = None

    item.meaning_zh = meaning.strip()[:500]
    if phonetic and phonetic.strip():
        item.phonetic = phonetic.strip()[:100]
    if pos:
        item.part_of_speech = pos
    if context_meaning and context_meaning.strip():
        item.context_meaning = context_meaning.strip()[:500]
    if example_translation and example_translation.strip():
        item.example_translation = example_translation.strip()[:1000]
    if difficulty:
        item.difficulty = difficulty
        item.difficulty_source = "model_estimate"
    session.commit()
    return True


def _try_define(
    session: Session,
    item: VocabularyItem,
    llm: LlmClient,
    *,
    context_sentence: str | None = None,
) -> bool:
    """尽力生成释义；失败不改动条目（保持 pending）。"""
    if _has_meaning(item):
        return True
    data = _request_definition(llm, item, context_sentence)
    if data is None:
        return False
    return _apply_definition(session, item, data)


def collect_word(
    session: Session,
    user_id: UUID,
    *,
    paper_id: str,
    word: str,
    block_id: str,
    context_sentence: str | None,
    llm: LlmClient,
) -> tuple[dict, bool]:
    """任意单词加入个人词库（CR-004）。

    返回 (VocabularyEntry DTO, created)；created=False 表示已收藏（200）。
    """
    paper = _get_paper_for_user(session, user_id, paper_id)
    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功")
    block = _get_text_block(session, paper, block_id)
    _original, normalized = normalize_word_input(word)

    item = session.execute(
        select(VocabularyItem).where(
            VocabularyItem.paper_id == paper.id,
            VocabularyItem.normalized_word == normalized,
        )
    ).scalars().first()
    if item is None:
        item = VocabularyItem(
            paper_id=paper.id,
            source_block_id=block.id,
            source_block_ids=[str(block.id)],
            word=normalized,
            lemma=normalized,
            normalized_word=normalized,
            category="user_focus",
            source="manual",
            rank=None,
            learning_value=None,
            example_sentence=_sentence_for(block, normalized, context_sentence),
        )
        session.add(item)
        try:
            session.flush()
        except IntegrityError:
            # 并发重复收藏：回滚到保存点并按已有条目继续
            session.rollback()
            item = session.execute(
                select(VocabularyItem).where(
                    VocabularyItem.paper_id == paper.id,
                    VocabularyItem.normalized_word == normalized,
                )
            ).scalars().first()
            if item is None:
                raise
            block = _get_text_block(session, paper, block_id)
    elif item.example_sentence is None:
        item.example_sentence = _sentence_for(block, normalized, context_sentence)

    uv = session.execute(
        select(UserVocabulary).where(
            UserVocabulary.user_id == user_id,
            UserVocabulary.vocabulary_item_id == item.id,
        )
    ).scalars().first()
    created = uv is None
    if created:
        uv = UserVocabulary(
            user_id=user_id, vocabulary_item_id=item.id,
            learning_status="new", interval_days=0, review_count=0,
            next_review_at=None,
        )
        session.add(uv)
    # 先提交收藏：后续释义失败绝不回滚这一事务
    session.commit()
    session.refresh(item)
    session.refresh(uv)

    _try_define(
        session, item, llm,
        context_sentence=context_sentence or item.example_sentence,
    )
    session.refresh(item)
    return serialize_entry(item, uv, effective_title(paper)), created


def lookup_word(
    session: Session, user_id: UUID, *, paper_id: str, word: str
) -> dict:
    """按论文 + 单词精确查询（大小写不敏感）：{item, entry}。"""
    paper = _get_paper_for_user(session, user_id, paper_id)
    _original, normalized = normalize_word_input(word)
    item = session.execute(
        select(VocabularyItem).where(
            VocabularyItem.paper_id == paper.id,
            VocabularyItem.normalized_word == normalized,
        )
    ).scalars().first()
    if item is None:
        return {"item": None, "entry": None}
    uv = session.execute(
        select(UserVocabulary).where(
            UserVocabulary.user_id == user_id,
            UserVocabulary.vocabulary_item_id == item.id,
        )
    ).scalars().first()
    return {
        "item": serialize_item(item, uv.id if uv else None),
        "entry": serialize_entry(item, uv, effective_title(paper)) if uv else None,
    }


def define_entry(
    session: Session, user_id: UUID, entry_id_text: str, llm: LlmClient
) -> dict:
    """手动重试释义（CR-004）；失败仍返回 200 + pending。"""
    try:
        entry_id = UUID(entry_id_text)
    except (ValueError, TypeError):
        raise AppError(404, SAVED_WORD_NOT_FOUND, "收藏记录不存在")
    uv = session.get(UserVocabulary, entry_id)
    if uv is None or uv.user_id != user_id:
        raise AppError(404, SAVED_WORD_NOT_FOUND, "收藏记录不存在")
    item = session.get(VocabularyItem, uv.vocabulary_item_id)
    if item is None:
        raise AppError(404, SAVED_WORD_NOT_FOUND, "收藏记录不存在")
    _try_define(session, item, llm)
    session.refresh(item)
    paper = session.get(Paper, item.paper_id)
    return serialize_entry(
        item, uv, effective_title(paper) if paper else None
    )


# ---------------- 原有个人词库 / 复习 ----------------
def delete_saved(session: Session, user_id: UUID, entry_id_text: str) -> None:
    try:
        entry_id = UUID(entry_id_text)
    except (ValueError, TypeError):
        raise AppError(404, SAVED_WORD_NOT_FOUND, "收藏记录不存在")
    row = session.get(UserVocabulary, entry_id)
    if row is None:
        return  # 幂等：本人范围不存在 → 204
    if row.user_id != user_id:
        raise AppError(404, SAVED_WORD_NOT_FOUND, "收藏记录不存在")
    session.delete(row)
    session.commit()


def list_saved(
    session: Session,
    user_id: UUID,
    *,
    q: str | None = None,
    paper_id: str | None = None,
    difficulty: str | None = None,
    part_of_speech: str | None = None,
    learning_status: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> dict:
    stmt = (
        select(UserVocabulary, VocabularyItem)
        .join(VocabularyItem, VocabularyItem.id == UserVocabulary.vocabulary_item_id)
        .where(
            UserVocabulary.user_id == user_id,
            # v1.3：个人词库只看收藏记录 user_vocabulary（收藏即手动行为），
            # 不按 source 过滤；未被收藏的旧 extracted 词自然不会出现在这里。
        )
        .order_by(UserVocabulary.created_at.desc(), UserVocabulary.id.desc())
    )
    if paper_id:
        try:
            stmt = stmt.where(VocabularyItem.paper_id == UUID(paper_id))
        except ValueError:
            raise AppError(400, "VALIDATION_ERROR", "paper_id 非法")
    if difficulty:
        stmt = stmt.where(VocabularyItem.difficulty == difficulty)
    if part_of_speech:
        stmt = stmt.where(VocabularyItem.part_of_speech == part_of_speech)
    if learning_status:
        stmt = stmt.where(UserVocabulary.learning_status == learning_status)
    if q:
        stmt = stmt.where(VocabularyItem.normalized_word.contains(q.lower()))
    rows = session.execute(stmt).all()

    start = 0
    if cursor:
        raw = decode_cursor(cursor)
        for index, (uv, _item) in enumerate(rows):
            key = f"{uv.created_at.isoformat()}|{uv.id}"
            if key == raw:
                start = index + 1
                break
    page = rows[start:start + limit]
    has_more = len(rows) > start + limit
    next_cursor = None
    if has_more and page:
        last_uv = page[-1][0]
        next_cursor = encode_cursor(f"{last_uv.created_at.isoformat()}|{last_uv.id}")

    items = []
    for uv, item in page:
        paper = session.get(Paper, item.paper_id)
        items.append(
            serialize_entry(item, uv, effective_title(paper) if paper else None)
        )
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


def review_queue(session: Session, user_id: UUID, limit: int = 20) -> dict:
    """到期复习：next_review_at <= now，或新建且未安排时间。"""
    now = datetime.now(timezone.utc)
    rows = session.execute(
        select(UserVocabulary)
        .join(
            VocabularyItem,
            VocabularyItem.id == UserVocabulary.vocabulary_item_id,
        )
        .where(
            UserVocabulary.user_id == user_id,
            # v1.3：复习同样只按收藏记录统计，不按 source 过滤；
            # 旧 extracted 词未收藏则没有 user_vocabulary 行，不会进入队列。
            (UserVocabulary.next_review_at.is_(None))
            | (UserVocabulary.next_review_at <= now),
        )
        .order_by(UserVocabulary.created_at.asc())
        .limit(limit)
    ).scalars().all()
    items = []
    for uv in rows:
        entry = _entry_of(session, uv)
        items.append({
            "vocabulary_entry": entry,
            "due_since": _iso(uv.next_review_at or uv.created_at),
        })
    return {"items": items}


def submit_review(
    session: Session, user_id: UUID, item_id_text: str, result: str
) -> dict:
    try:
        item_id = UUID(item_id_text)
    except (ValueError, TypeError):
        raise AppError(422, "VALIDATION_ERROR", "vocabulary_item_id 非法")
    uv = session.execute(
        select(UserVocabulary).where(
            UserVocabulary.user_id == user_id,
            UserVocabulary.vocabulary_item_id == item_id,
        )
    ).scalars().first()
    if uv is None:
        raise AppError(404, VOCABULARY_ITEM_NOT_FOUND, "未收藏该词汇")

    now = datetime.now(timezone.utc)
    before = uv.interval_days or 0
    if result == "unknown":
        after = 0
        status = "learning"
        next_at = now + timedelta(days=1)  # 次日再复习
    elif result == "fuzzy":
        after = max(1, before)
        status = "learning"
        next_at = now + timedelta(days=after)
    else:  # known
        after = max(2, before * 2) if before > 0 else 2
        status = "mastered" if after >= 21 else "reviewing"
        next_at = now + timedelta(days=after)

    review = VocabularyReview(
        user_id=user_id, vocabulary_item_id=item_id, result=result,
        interval_before_days=before, interval_after_days=after,
        next_review_at=next_at, reviewed_at=now,
    )
    session.add(review)
    uv.interval_days = after
    uv.review_count = (uv.review_count or 0) + 1
    uv.last_reviewed_at = now
    uv.next_review_at = next_at
    uv.learning_status = status
    session.commit()
    session.refresh(review)
    return {
        "review_id": str(review.id),
        "vocabulary_item_id": str(item_id),
        "result": result,
        "interval_days": after,
        "next_review_at": next_at.isoformat(),
        "learning_status": status,
    }
