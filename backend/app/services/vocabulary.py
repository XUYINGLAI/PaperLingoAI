"""词汇提取服务：分批、调用提取器、合并、落库。

CR-006（契约 v1.3）：MVP 停用自动词汇提取。本模块与 app/vocabulary/*
保留供 V1 恢复，当前不再被任务链路调用；新词条只走 CR-004 手动收藏
（source='manual'，见 services/learning.py）。
"""
from __future__ import annotations

import logging
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import DocumentBlock, Job, Paper, UserVocabulary, VocabularyItem
from app.services.glossary import effective_terms
from app.services.jobs import finish_job, set_job_progress
from app.services.learning import definition_status
from app.translators.deepseek import LlmError
from app.vocabulary.extractor import (
    VocabularyEntry, VocabularyExtractor, merge_entries,
)

logger = logging.getLogger("paperlingo.vocabulary_service")

TEXT_BLOCK_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}
REFERENCE_SECTION_TITLES = {"references", "bibliography"}


def _is_reference_heading(block: DocumentBlock) -> bool:
    """CR-002：References/Bibliography 标题不进入词汇提取。"""
    if block.block_type != "heading":
        return False
    text = (block.normalized_text or block.raw_text or "").strip().lower()
    return text.rstrip(":：") in REFERENCE_SECTION_TITLES


def _build_batches(
    session: Session, blocks: list[DocumentBlock]
) -> list[tuple[str, list[tuple[str, str]]]]:
    """按章节分组，单批 ≤5000 tokens；total <300 词时合并为一批。"""
    item_list: list[tuple[str, str, str, object]] = []
    total_words = 0
    for block in blocks:
        text = block.normalized_text or block.raw_text or ""
        if not text.strip():
            continue
        total_words += len(text.split())
        section_title = ""
        if block.section_id:
            from app.models import PaperSection
            section = session.get(PaperSection, block.section_id)
            if section and section.title:
                section_title = section.title
        item_list.append((str(block.id), text, section_title, block.section_id))

    if total_words < 300:
        return [("", [(bid, text) for bid, text, _, _ in item_list])]

    batches: list[tuple[str, list[tuple[str, str]]]] = []
    current: list[tuple[str, str]] = []
    current_title = ""
    current_section = object()
    tokens = 0
    for bid, text, title, section_id in item_list:
        estimate = max(1, len(text) // 4)
        if current and (
            section_id != current_section
            or tokens + estimate > settings.vocab_batch_token_budget
        ):
            batches.append((current_title, current))
            current, tokens = [], 0
        if not current:
            current_title = title
            current_section = section_id
        current.append((bid, text))
        tokens += estimate
    if current:
        batches.append((current_title, current))
    return batches


def run_vocabulary(
    session: Session, job: Job, extractor: VocabularyExtractor
) -> None:
    paper = session.get(Paper, job.paper_id)
    if paper is None:
        finish_job(session, job, status="failed", error_code="INTERNAL_ERROR",
                   error_message="论文不存在")
        return

    blocks = session.execute(
        select(DocumentBlock).where(
            DocumentBlock.paper_id == paper.id,
            DocumentBlock.block_type.in_(TEXT_BLOCK_TYPES),
            DocumentBlock.raw_text.isnot(None),
        ).order_by(DocumentBlock.order_index)
    ).scalars().all()
    # CR-002：reference 块本身不在 TEXT_BLOCK_TYPES；这里再排除 References 标题块
    blocks = [block for block in blocks if not _is_reference_heading(block)]
    if not blocks:
        paper.vocabulary_status = "succeeded"
        finish_job(session, job, status="succeeded")
        return

    set_job_progress(session, job, stage="extract", progress=5)
    batches = _build_batches(session, blocks)
    set_job_progress(session, job, total_units=len(batches))

    terms = effective_terms(session, paper.user_id)
    excluded_terms = [t.term for t in terms]
    for author in (paper.authors or []):
        name = author.get("name") if isinstance(author, dict) else None
        if name:
            excluded_terms.append(name)
    known_words = [
        word for (word,) in session.execute(
            select(VocabularyItem.normalized_word)
            .join(UserVocabulary, UserVocabulary.vocabulary_item_id == VocabularyItem.id)
            .where(UserVocabulary.user_id == paper.user_id)
        )
    ]

    entries: list[VocabularyEntry] = []
    completed = 0
    failed_batches = 0
    first_error: str | None = None
    for section_title, batch in batches:
        set_job_progress(session, job, stage="extract",
                         progress=5 + int(85 * completed / max(len(batches), 1)))
        try:
            result = extractor.extract_batch(
                # 提示词使用解析标题；为空回退显示名（不改提取逻辑）
                paper_title=paper.title or paper.display_title or "",
                section_titles=section_title,
                blocks=batch,
                excluded_terms=excluded_terms,
                known_words=known_words,
            )
            entries.extend(result.entries)
        except LlmError as exc:
            failed_batches += 1
            first_error = first_error or exc.code
            logger.warning("词汇批次失败 code=%s", exc.code)
        except Exception:
            failed_batches += 1
            first_error = first_error or "INTERNAL_ERROR"
            logger.exception("词汇批次异常")
        completed += 1
        set_job_progress(
            session, job, completed_units=completed,
            failed_units=failed_batches,
            progress=5 + int(85 * completed / max(len(batches), 1)),
        )

    merged = merge_entries(entries)
    word_count = sum(len((b.normalized_text or b.raw_text or "").split()) for b in blocks)

    if merged:
        _persist_items(session, paper.id, merged)
        paper.vocabulary_status = "partial" if failed_batches else "succeeded"
        if failed_batches:
            finish_job(session, job, status="failed",
                       error_code=first_error or "DEEPSEEK_ERROR",
                       error_message="部分词汇批次失败")
        else:
            finish_job(session, job, status="succeeded")
    elif failed_batches:
        paper.vocabulary_status = "failed"
        finish_job(session, job, status="failed",
                   error_code=first_error or "DEEPSEEK_ERROR",
                   error_message="词汇提取失败")
    else:
        # 没有合格词条：原文很短时允许空结果；否则视为失败
        if word_count >= 300:
            paper.vocabulary_status = "failed"
            finish_job(session, job, status="failed",
                       error_code="VOCAB_EMPTY", error_message="未提取到合格词汇")
        else:
            paper.vocabulary_status = "succeeded"
            finish_job(session, job, status="succeeded")


def list_paper_vocabulary(
    session: Session,
    user_id: UUID,
    paper: Paper,
    *,
    q: str | None = None,
    category: str | None = None,
    difficulty: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> dict:
    """论文词汇列表（含是否已收藏）。"""
    from sqlalchemy import func
    from app.models import UserVocabulary
    from app.schemas.common import decode_cursor, encode_cursor

    # CR-004：提取列表只返回 source='extracted' 且 rank IS NOT NULL 的词；
    # 用户手动加入的词只出现在个人词库与 lookup 中。
    stmt = select(VocabularyItem).where(
        VocabularyItem.paper_id == paper.id,
        VocabularyItem.source == "extracted",
        VocabularyItem.rank.isnot(None),
    )
    if q:
        stmt = stmt.where(VocabularyItem.normalized_word.contains(q.lower()))
    if category:
        stmt = stmt.where(VocabularyItem.category == category)
    if difficulty:
        stmt = stmt.where(VocabularyItem.difficulty == difficulty)
    stmt = stmt.order_by(VocabularyItem.rank.asc().nullslast(), VocabularyItem.id.asc())
    rows = session.execute(stmt).scalars().all()

    start = 0
    if cursor:
        raw = decode_cursor(cursor)
        for index, item in enumerate(rows):
            key = f"{item.rank if item.rank is not None else ''}|{item.id}"
            if key == raw:
                start = index + 1
                break
    page = rows[start:start + limit]
    has_more = len(rows) > start + limit
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = encode_cursor(
            f"{last.rank if last.rank is not None else ''}|{last.id}"
        )

    saved_rows = session.execute(
        select(UserVocabulary.vocabulary_item_id, UserVocabulary.id).where(
            UserVocabulary.user_id == user_id,
            UserVocabulary.vocabulary_item_id.in_([item.id for item in page]),
        )
    ).all() if page else []
    saved = {item_id: entry_id for item_id, entry_id in saved_rows}

    return {
        "items": [
            {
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
                # v1.3：已收藏且释义为空 → pending；未收藏 → none
                "definition_status": definition_status(item, item.id in saved),
                "collected": item.id in saved,
                "saved_entry_id": str(saved[item.id]) if item.id in saved else None,
            }
            for item in page
        ],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def _persist_items(session: Session, paper_id: UUID, entries: list[VocabularyEntry]) -> None:
    """按 (paper_id, normalized_word) upsert；rank 为推荐顺序。"""
    values = []
    for index, entry in enumerate(entries, start=1):
        source_block_id = None
        for bid in entry.source_block_ids:
            try:
                source_block_id = UUID(bid)
                break
            except (ValueError, TypeError):
                continue
        values.append({
            "id": uuid4(),
            "paper_id": paper_id,
            "source_block_id": source_block_id,
            "source_block_ids": entry.source_block_ids,
            "word": entry.word,
            "lemma": entry.lemma,
            "normalized_word": entry.lemma.strip().lower(),
            "phonetic": entry.phonetic,
            "part_of_speech": entry.pos,
            "meaning_zh": entry.meaning_zh,
            "context_meaning": entry.context_meaning,
            "example_sentence": entry.example_sentence,
            "example_translation": entry.example_translation,
            "difficulty": entry.cefr,
            "difficulty_source": "model_estimate",
            "category": entry.category,
            "is_technical_term": entry.is_technical,
            "learning_value": entry.learning_value,
            "source": "extracted",
            "rank": index,
        })
    if not values:
        return
    stmt = pg_insert(VocabularyItem).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["paper_id", "normalized_word"],
        # CR-004：用户手动加入（source='manual'）的行绝不被提取结果覆盖
        where=(VocabularyItem.source != "manual"),
        set_={
            "source_block_id": stmt.excluded.source_block_id,
            "source_block_ids": stmt.excluded.source_block_ids,
            "word": stmt.excluded.word,
            "phonetic": stmt.excluded.phonetic,
            "part_of_speech": stmt.excluded.part_of_speech,
            "meaning_zh": stmt.excluded.meaning_zh,
            "context_meaning": stmt.excluded.context_meaning,
            "example_sentence": stmt.excluded.example_sentence,
            "example_translation": stmt.excluded.example_translation,
            "difficulty": stmt.excluded.difficulty,
            "difficulty_source": stmt.excluded.difficulty_source,
            "category": stmt.excluded.category,
            "is_technical_term": stmt.excluded.is_technical_term,
            "learning_value": stmt.excluded.learning_value,
            "rank": stmt.excluded.rank,
        },
    )
    session.execute(stmt)
    session.commit()
