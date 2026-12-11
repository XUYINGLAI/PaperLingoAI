"""翻译服务：术语占位符保护、分块、DeepSeek 调用、校验修复、落库。

关键规则：
- 一块一译，block_id 一一对应；
- 占位符 [TERM_001] 严格校验；原文含 [TERM_ 字面量时整批改用 ⟦TERM_001⟧；
- 某块失败只影响该块，绝不覆盖原文与已完成译文；
- 同块同原文同配置指纹的当前译文可复用（缓存）。
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.services.translation_filter import is_label_fragment
from app.config import settings
from app.models import DocumentBlock, Job, Paper, PaperSection, TranslationSegment
from app.services.glossary import effective_terms, glossary_version
from app.services.jobs import finish_job, set_job_progress
from app.translators.base import (
    TermRef, TranslationBatchResult, TranslationBlock, TranslationProvider,
    TranslationRequest,
)
from app.translators.deepseek import LlmError

logger = logging.getLogger("paperlingo.translation")

TRANSLATABLE_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}

# 屏蔽区：URL / DOI / 邮箱 / 行内公式，不参与术语匹配
SKIP_PATTERNS = [
    re.compile(r"https?://\S+", re.I),
    re.compile(r"10\.\d{4,9}/\S+"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"\$[^$\n]{1,300}\$"),
    re.compile(r"\\\([^)\n]{1,300}\\\)"),
]
LOOSE_TERM_RE = re.compile(r"TERM_?\s?-?\s*\d+", re.I)


# ---------------- 占位符保护 ----------------
def _skip_ranges(text: str) -> list[tuple[int, int]]:
    ranges = []
    for pattern in SKIP_PATTERNS:
        ranges.extend((m.start(), m.end()) for m in pattern.finditer(text))
    return ranges


def _overlaps(span: tuple[int, int], ranges: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < r_end and end > r_start for r_start, r_end in ranges)


def _placeholder(term_id: str, use_alt: bool) -> str:
    return f"⟦{term_id}⟧" if use_alt else f"[{term_id}]"


def protect_text(
    text: str,
    terms: list,
    counter: int = 1,
    use_alt: bool = False,
) -> tuple[str, list[dict], int]:
    """生成本块 protected_text 与 term_map（跨块共用 counter 保证编号唯一）。

    返回 (protected_text, term_map, next_counter)。
    """
    skip = _skip_ranges(text)
    occupied = list(skip)
    protect_terms = [t for t in terms if t.protection_mode == "protect"]
    # 最长优先；同长度用户术语优先
    protect_terms.sort(key=lambda t: (-len(t.term), t.owner_user_id is None))
    matches: list[tuple[int, int, object]] = []
    for term in protect_terms:
        flags = 0 if term.case_sensitive else re.I
        pattern = re.compile(
            r"(?<![A-Za-z0-9_])" + re.escape(term.term) + r"(?![A-Za-z0-9_])", flags
        )
        for m in pattern.finditer(text):
            span = (m.start(), m.end())
            if _overlaps(span, occupied):
                continue
            matches.append((m.start(), m.end(), term))
            occupied.append(span)
    matches.sort(key=lambda x: (x[0], x[1]))

    # 按首次出现顺序分配编号；同一术语复用同一编号
    id_by_key: dict[tuple[str, str], str] = {}
    for _start, _end, term in matches:
        key = (term.normalized_term, term.term)
        if key not in id_by_key:
            id_by_key[key] = f"TERM_{counter:03d}"
            counter += 1

    protected = text
    # 从后往前替换，避免偏移错乱
    for start, end, term in sorted(matches, key=lambda x: -x[0]):
        pid = id_by_key[(term.normalized_term, term.term)]
        protected = protected[:start] + _placeholder(pid, use_alt) + protected[end:]

    term_map: list[dict] = []
    for (norm, term_text), term_id in sorted(
        id_by_key.items(), key=lambda kv: int(kv[1].split("_")[1])
    ):
        term_obj = next(
            t for t in protect_terms
            if t.normalized_term == norm and t.term == term_text
        )
        spans = [
            {"start": s, "end": e}
            for s, e, t in matches
            if t.normalized_term == norm and t.term == term_text
        ]
        term_map.append({
            "original": term_text,
            "placeholder": _placeholder(term_id, use_alt),
            "preserved": True,
            "category": term_obj.category,
            "spans": spans,
        })
    return protected, term_map, counter


def validate_placeholders(
    translated: str, expected: set[str], use_alt: bool
) -> tuple[bool, set[str], set[str], list[str], dict[str, int]]:
    """严格/宽松校验：返回 (ok, missing, extra, malformed, counts)。"""
    strict_re = re.compile(
        r"⟦(TERM_\d{3,})⟧" if use_alt else r"\[(TERM_\d{3,})\]"
    )
    matches = list(strict_re.finditer(translated))
    found_ids = [m.group(1) for m in matches]
    found = {
        (f"⟦{i}⟧" if use_alt else f"[{i}]") for i in found_ids
    }
    counts: dict[str, int] = {}
    for i in found_ids:
        counts[i] = counts.get(i, 0) + 1

    malformed: list[str] = []
    for m in LOOSE_TERM_RE.finditer(translated):
        inside = any(
            m.start() >= strict.start() and m.end() <= strict.end()
            for strict in matches
        )
        if not inside:
            malformed.append(m.group(0))

    missing = expected - found
    extra = found - expected
    ok = not missing and not extra and not malformed
    return ok, missing, extra, malformed, counts


def repair_leaks(translated: str, term_map: list[dict]) -> tuple[str, int]:
    """把模型误还原的英文术语替换回占位符（无损修复）。"""
    repaired = translated
    count = 0
    for entry in term_map:
        original = entry["original"]
        placeholder = entry["placeholder"]
        pattern = re.compile(
            r"(?<![A-Za-z0-9_])" + re.escape(original) + r"(?![A-Za-z0-9_])"
        )
        repaired, n = pattern.subn(placeholder, repaired)
        count += n
    return repaired, count


def restore_text(translated: str, term_map: list[dict]) -> str | None:
    """占位符还原为英文术语；仍有残留则返回 None（硬失败）。"""
    restored = translated
    for entry in term_map:
        restored = restored.replace(entry["placeholder"], entry["original"])
    if re.search(r"\[TERM_\d{3,}\]|⟦TERM_\d{3,}⟧", restored):
        return None
    return restored


# ---------------- 缓存与落库 ----------------
def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_fingerprint(provider: TranslationProvider, glossary_ver: str) -> str:
    raw = (
        f"{provider.name}|{provider.model}|{provider.prompt_version}|"
        f"{glossary_ver}|zh-CN"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _find_cached(
    session: Session, block: DocumentBlock, source_hash: str, fingerprint: str
) -> TranslationSegment | None:
    return session.execute(
        select(TranslationSegment).where(
            TranslationSegment.block_id == block.id,
            TranslationSegment.source_hash == source_hash,
            TranslationSegment.config_fingerprint == fingerprint,
            TranslationSegment.status == "succeeded",
        ).order_by(TranslationSegment.created_at.desc()).limit(1)
    ).scalars().first()


def _activate_cached(session: Session, block: DocumentBlock, seg: TranslationSegment) -> None:
    session.execute(
        update(TranslationSegment)
        .where(TranslationSegment.block_id == block.id,
               TranslationSegment.is_current.is_(True))
        .values(is_current=False)
        .execution_options(synchronize_session=False)
    )
    seg.is_current = True
    block.translation_status = "succeeded"
    block.protected_terms = seg.protected_terms or []


def _store_success(
    session: Session,
    block: DocumentBlock,
    final_text: str,
    term_map: list[dict],
    *,
    provider: TranslationProvider,
    glossary_ver: str,
    fingerprint: str,
    source_hash: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    latency_ms: int | None = None,
) -> None:
    session.execute(
        update(TranslationSegment)
        .where(TranslationSegment.block_id == block.id,
               TranslationSegment.is_current.is_(True))
        .values(is_current=False)
        .execution_options(synchronize_session=False)
    )
    seg = TranslationSegment(
        paper_id=block.paper_id, block_id=block.id,
        original_text=block.normalized_text or block.raw_text or "",
        source_hash=source_hash, translated_text=final_text,
        provider=provider.name, model=provider.model,
        prompt_version=provider.prompt_version, glossary_version=glossary_ver,
        target_language="zh-CN", config_fingerprint=fingerprint,
        protected_terms=term_map, status="succeeded", is_current=True,
        input_tokens=input_tokens, output_tokens=output_tokens,
        latency_ms=latency_ms,
    )
    session.add(seg)
    block.translation_status = "succeeded"
    block.protected_terms = term_map


def _store_failure(
    session: Session,
    block: DocumentBlock,
    text: str,
    source_hash: str,
    *,
    code: str,
    status: str,
    provider: TranslationProvider,
    glossary_ver: str,
    fingerprint: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    latency_ms: int | None = None,
) -> None:
    seg = TranslationSegment(
        paper_id=block.paper_id, block_id=block.id, original_text=text,
        source_hash=source_hash, translated_text=None, provider=provider.name,
        model=provider.model, prompt_version=provider.prompt_version,
        glossary_version=glossary_ver, target_language="zh-CN",
        config_fingerprint=fingerprint, protected_terms=[], status=status,
        error_code=code, is_current=False,
        input_tokens=input_tokens, output_tokens=output_tokens,
        latency_ms=latency_ms,
    )
    session.add(seg)
    block.translation_status = "failed"


def _map_llm_error(code: str) -> str:
    return {
        "E_TIMEOUT": "DEEPSEEK_TIMEOUT",
        "E_RATE_LIMIT": "DEEPSEEK_RATE_LIMITED",
        "E_JSON": "JSON_INVALID",
        "E_EMPTY": "JSON_INVALID",
        "E_BLOCK_MISMATCH": "JSON_INVALID",
    }.get(code, "DEEPSEEK_ERROR")


# ---------------- 批次组装 ----------------
def _make_batches(session: Session, blocks: list[DocumentBlock]) -> list[list[DocumentBlock]]:
    """按 section 分组；heading 独立成批；每批 ≤12 块且 ≤4000 tokens。"""
    batches: list[list[DocumentBlock]] = []
    current: list[DocumentBlock] = []
    current_section = object()
    tokens = 0

    def flush() -> None:
        nonlocal current, tokens
        if current:
            batches.append(current)
        current = []
        tokens = 0

    for block in blocks:
        text = block.normalized_text or block.raw_text or ""
        if not text.strip():
            continue
        estimate = max(1, len(text) // 4)
        if block.block_type == "heading":
            flush()
            batches.append([block])
            continue
        if block.section_id != current_section:
            flush()
            current_section = block.section_id
        if current and (
            len(current) >= settings.translate_batch_max_blocks
            or tokens + estimate > settings.translate_token_budget
        ):
            flush()
        current.append(block)
        tokens += estimate
    flush()
    return batches


def _section_title(session: Session, block: DocumentBlock) -> str | None:
    if block.section_id is None:
        return None
    section = session.get(PaperSection, block.section_id)
    return section.title if section else None


def _prev_tail(session: Session, block: DocumentBlock) -> str | None:
    prev = session.execute(
        select(DocumentBlock).where(
            DocumentBlock.paper_id == block.paper_id,
            DocumentBlock.order_index < block.order_index,
        ).order_by(DocumentBlock.order_index.desc()).limit(1)
    ).scalars().first()
    if prev is None:
        return None
    text = prev.normalized_text or prev.raw_text or ""
    return text[-200:] if text else None


# ---------------- 单次尝试 ----------------
def _attempt_translate(
    session: Session,
    provider: TranslationProvider,
    paper: Paper,
    items: list[tuple[DocumentBlock, str, str]],
    terms: list,
    *,
    glossary_ver: str,
    fingerprint: str,
) -> tuple[
    list[UUID],
    dict[UUID, str],
    list[tuple[DocumentBlock, str, str]],
    dict[UUID, str],
    str | None,
]:
    """对一批块执行一次模型调用与校验。

    返回 (成功块ID, 批次级失败块→错误码, 可重试块, 可重试块的错误码, 首个错误码)。
    可重试块不写库，由调用方决定是否重试；批次级失败（API/JSON 最终失败）已落库。
    """
    if not items:
        return [], {}, [], {}, None
    use_alt = any(re.search(r"\[TERM_\d+\]", text) for _, text, _ in items)
    counter = 1
    protected: dict[UUID, tuple[str, list[dict]]] = {}
    for block, text, _source_hash in items:
        ptext, tmap, counter = protect_text(text, terms, counter, use_alt)
        protected[block.id] = (ptext, tmap)

    term_refs: list[TermRef] = []
    seen: set[str] = set()
    for _ptext, tmap in protected.values():
        for entry in tmap:
            if entry["placeholder"] not in seen:
                seen.add(entry["placeholder"])
                term_refs.append(TermRef(
                    placeholder=entry["placeholder"],
                    term_en=entry["original"],
                    category=entry.get("category", "other"),
                ))

    blocks = [item[0] for item in items]
    request = TranslationRequest(
        # 提示词上下文使用解析标题；解析标题为空时回退显示名（不改指纹）
        paper_title=paper.title or paper.display_title or "",
        section_title=_section_title(session, blocks[0]),
        prev_tail=_prev_tail(session, blocks[0]),
        blocks=[
            TranslationBlock(
                block_id=str(block.id), block_type=block.block_type,
                protected_text=protected[block.id][0],
            )
            for block in blocks
        ],
        term_table=term_refs, target_language="zh-CN", style="academic",
    )

    # 模型调用在事务外；JSON/块集合异常按契约重试（≤2 / ≤1）
    session.commit()
    started = time.monotonic()
    json_attempts = 0
    mismatch_attempts = 0
    while True:
        try:
            result: TranslationBatchResult = provider.translate_batch(request)
            break
        except LlmError as exc:
            if exc.code == "E_JSON" and json_attempts < 2:
                json_attempts += 1
                time.sleep(1.0)
                continue
            if exc.code == "E_BLOCK_MISMATCH" and mismatch_attempts < 1:
                mismatch_attempts += 1
                time.sleep(1.0)
                continue
            code = _map_llm_error(exc.code)
            for block, text, source_hash in items:
                _store_failure(
                    session, block, text, source_hash, code=code, status="failed",
                    provider=provider, glossary_ver=glossary_ver,
                    fingerprint=fingerprint,
                )
            session.commit()
            return [], {b.id: code for b, _, _ in items}, [], {}, code
    latency_ms = int((time.monotonic() - started) * 1000)
    usage = dict(getattr(provider, "last_usage", {}) or {})
    usage_pending = True

    def take_usage() -> dict:
        """批次级用量只记在本次尝试写入的第一条片段上，避免重复计数。"""
        nonlocal usage_pending
        if not usage_pending:
            return {}
        usage_pending = False
        return {
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "latency_ms": latency_ms,
        }

    logger.info(
        "翻译批次完成 blocks=%d latency_ms=%d usage=%s",
        len(items), latency_ms, usage,
    )

    results = {r.block_id: r for r in result.results}
    success_ids: list[UUID] = []
    retry_items: list[tuple[DocumentBlock, str, str]] = []
    retry_errors: dict[UUID, str] = {}
    first_error: str | None = None

    for block, text, source_hash in items:
        res = results.get(str(block.id))
        if res is None or res.status == "failed":
            code = res.error_code if res and res.error_code else "JSON_INVALID"
            if code.startswith("E_"):
                code = "JSON_INVALID"
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = code
            first_error = first_error or code
            continue
        translated = res.translated_text
        expected = {e["placeholder"] for e in protected[block.id][1]}
        ok, _missing, _extra, _malformed, _counts = validate_placeholders(
            translated, expected, use_alt
        )
        if not ok:
            repaired, _repaired_count = repair_leaks(
                translated, protected[block.id][1]
            )
            ok, _m, _e, _mal, _c = validate_placeholders(
                repaired, expected, use_alt
            )
            if ok:
                translated = repaired
        if not ok:
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = "PLACEHOLDER_MISSING"
            continue
        final_text = restore_text(translated, protected[block.id][1])
        if final_text is None:
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = "PLACEHOLDER_MISSING"
            continue
        _store_success(
            session, block, final_text, protected[block.id][1],
            provider=provider, glossary_ver=glossary_ver,
            fingerprint=fingerprint, source_hash=source_hash,
            **take_usage(),
        )
        success_ids.append(block.id)

    session.commit()
    return success_ids, {}, retry_items, retry_errors, first_error


# ---------------- 批间并发（服务层） ----------------
def _backoff_delay(attempt: int) -> float:
    """429/5xx 退避：2s/4s/8s，±20% 抖动（退避时并发槽已释放）。"""
    base = min(30.0, 2.0 ** attempt)
    return base * random.uniform(0.8, 1.2)


def _build_batch_request(
    session: Session,
    paper: Paper,
    items: list[tuple[DocumentBlock, str, str]],
    terms: list,
) -> tuple[TranslationRequest, dict[UUID, tuple[str, list[dict]]], bool]:
    """构建一批请求（占位符保护与 term_map），不调用模型。"""
    use_alt = any(re.search(r"\[TERM_\d+\]", text) for _, text, _ in items)
    counter = 1
    protected: dict[UUID, tuple[str, list[dict]]] = {}
    for block, text, _source_hash in items:
        ptext, tmap, counter = protect_text(text, terms, counter, use_alt)
        protected[block.id] = (ptext, tmap)

    term_refs: list[TermRef] = []
    seen: set[str] = set()
    for _ptext, tmap in protected.values():
        for entry in tmap:
            if entry["placeholder"] not in seen:
                seen.add(entry["placeholder"])
                term_refs.append(TermRef(
                    placeholder=entry["placeholder"],
                    term_en=entry["original"],
                    category=entry.get("category", "other"),
                ))

    blocks = [item[0] for item in items]
    request = TranslationRequest(
        paper_title=paper.title or paper.display_title or "",
        section_title=_section_title(session, blocks[0]),
        prev_tail=_prev_tail(session, blocks[0]),
        blocks=[
            TranslationBlock(
                block_id=str(block.id), block_type=block.block_type,
                protected_text=protected[block.id][0],
            )
            for block in blocks
        ],
        term_table=term_refs, target_language="zh-CN", style="academic",
    )
    return request, protected, use_alt


def _apply_batch_result(
    session: Session,
    provider: TranslationProvider,
    items: list[tuple[DocumentBlock, str, str]],
    protected: dict[UUID, tuple[str, list[dict]]],
    use_alt: bool,
    result: TranslationBatchResult,
    usage: dict[str, int],
    latency_ms: int,
    *,
    glossary_ver: str,
    fingerprint: str,
) -> tuple[
    list[UUID],
    list[tuple[DocumentBlock, str, str]],
    dict[UUID, str],
    str | None,
]:
    """把一批模型结果做占位符校验并落库（返回成功块与需重试块）。"""
    results = {r.block_id: r for r in result.results}
    success_ids: list[UUID] = []
    retry_items: list[tuple[DocumentBlock, str, str]] = []
    retry_errors: dict[UUID, str] = {}
    first_error: str | None = None
    usage_pending = True

    def take_usage() -> dict:
        nonlocal usage_pending
        if not usage_pending:
            return {}
        usage_pending = False
        return {
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "latency_ms": latency_ms,
        }

    for block, text, source_hash in items:
        res = results.get(str(block.id))
        if res is None or res.status == "failed":
            code = res.error_code if res and res.error_code else "JSON_INVALID"
            if code.startswith("E_"):
                code = "JSON_INVALID"
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = code
            first_error = first_error or code
            continue
        translated = res.translated_text
        expected = {e["placeholder"] for e in protected[block.id][1]}
        ok, _missing, _extra, _malformed, _counts = validate_placeholders(
            translated, expected, use_alt
        )
        if not ok:
            repaired, _repaired_count = repair_leaks(
                translated, protected[block.id][1]
            )
            ok, _m, _e, _mal, _c = validate_placeholders(
                repaired, expected, use_alt
            )
            if ok:
                translated = repaired
        if not ok:
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = "PLACEHOLDER_MISSING"
            continue
        final_text = restore_text(translated, protected[block.id][1])
        if final_text is None:
            retry_items.append((block, text, source_hash))
            retry_errors[block.id] = "PLACEHOLDER_MISSING"
            continue
        _store_success(
            session, block, final_text, protected[block.id][1],
            provider=provider, glossary_ver=glossary_ver,
            fingerprint=fingerprint, source_hash=source_hash,
            **take_usage(),
        )
        success_ids.append(block.id)
    return success_ids, retry_items, retry_errors, first_error


def _run_batch_task(provider, request, gate: threading.BoundedSemaphore):
    """线程池任务：只做模型调用，不碰 DB；退避时释放并发槽。"""
    api_attempts = 0
    json_attempts = 0
    mismatch_attempts = 0
    while True:
        try:
            gate.acquire()
            try:
                started = time.monotonic()
                result, usage = provider.translate_batch_once(request)
                latency_ms = int((time.monotonic() - started) * 1000)
                return result, usage, latency_ms
            finally:
                gate.release()
        except LlmError as exc:
            retryable = False
            delay = 1.0
            if exc.code in ("E_TIMEOUT", "E_RATE_LIMIT", "E_SERVER") and api_attempts < 3:
                api_attempts += 1
                retryable = True
                delay = _backoff_delay(api_attempts)
            elif exc.code == "E_JSON" and json_attempts < 2:
                json_attempts += 1
                retryable = True
            elif exc.code == "E_BLOCK_MISMATCH" and mismatch_attempts < 1:
                mismatch_attempts += 1
                retryable = True
            if not retryable:
                raise
            # 并发槽已释放；退避期间不占用
            time.sleep(delay)


def _run_translate_serial(
    session: Session,
    job: Job,
    paper: Paper,
    provider: TranslationProvider,
    batches: list[list[DocumentBlock]],
    terms: list,
    *,
    glossary_ver: str,
    fingerprint: str,
    total: int,
) -> tuple[int, int, str | None, bool]:
    """串行回退路径（非 DeepSeek Provider 或并发配置=1）。"""
    completed = 0
    failed = 0
    first_error: str | None = None
    for batch in batches:
        session.refresh(job)
        if job.cancel_requested_at is not None:
            paper.translation_status = "partial" if completed > 0 else "not_started"
            finish_job(session, job, status="canceled")
            return completed, failed, first_error, True

        set_job_progress(
            session, job, stage="translate",
            progress=5 + int(90 * (completed + failed) / max(total, 1)),
        )

        to_translate: list[tuple[DocumentBlock, str, str]] = []
        for block in batch:
            text = block.normalized_text or block.raw_text or ""
            source_hash = _sha256(text)
            cached = (
                None if block.translation_status == "stale"
                else _find_cached(session, block, source_hash, fingerprint)
            )
            if cached is not None and cached.translated_text:
                _activate_cached(session, block, cached)
                completed += 1
            else:
                to_translate.append((block, text, source_hash))
        session.commit()

        if not to_translate:
            continue

        for block, _text, _hash in to_translate:
            block.translation_status = "translating"
        session.commit()

        success_ids, failures, retry_items, retry_errors, error = _attempt_translate(
            session, provider, paper, to_translate, terms,
            glossary_ver=glossary_ver, fingerprint=fingerprint,
        )
        completed += len(success_ids)
        failed += len(failures)
        first_error = first_error or error

        if retry_items:
            retry_success, retry_failures, remaining, remaining_errors, error2 = _attempt_translate(
                session, provider, paper, retry_items, terms,
                glossary_ver=glossary_ver, fingerprint=fingerprint,
            )
            completed += len(retry_success)
            failed += len(retry_failures)
            first_error = first_error or error2
            for block, text, source_hash in remaining:
                code = remaining_errors.get(block.id) or error2 or "PLACEHOLDER_MISSING"
                status = "invalid" if code == "PLACEHOLDER_MISSING" else "failed"
                _store_failure(
                    session, block, text, source_hash,
                    code=code, status=status,
                    provider=provider, glossary_ver=glossary_ver,
                    fingerprint=fingerprint,
                )
                failed += 1
                first_error = first_error or code
            session.commit()

        set_job_progress(
            session, job,
            completed_units=completed, failed_units=failed,
            progress=5 + int(90 * (completed + failed) / max(total, 1)),
        )
    return completed, failed, first_error, False


def _run_translate_concurrent(
    session: Session,
    job: Job,
    paper: Paper,
    provider: TranslationProvider,
    batches: list[list[DocumentBlock]],
    terms: list,
    *,
    glossary_ver: str,
    fingerprint: str,
    total: int,
) -> tuple[int, int, str | None, bool]:
    """批间并发：模型调用在线程池执行，DB 写入只在主线程。"""
    concurrency = max(1, settings.translate_concurrency)
    gate = threading.BoundedSemaphore(concurrency)
    pool = ThreadPoolExecutor(
        max_workers=max(concurrency * 3, concurrency + 2),
        thread_name_prefix="paperlingo-translate",
    )
    # 并发路径也必须在进入批处理时把 stage 从 prepare 切到 translate；
    # 恢复执行时同样从 prepare 切到 translate（前端按 stage 显示“翻译中”）。
    set_job_progress(session, job, stage="translate", progress=5)
    completed = 0
    failed = 0
    first_error: str | None = None
    completed_batches = 0
    total_batches = max(len(batches), 1)
    futures = {}
    canceled = False

    try:
        # 1) 缓存复用 + 提交未缓存批次
        for batch in batches:
            session.refresh(job)
            if job.cancel_requested_at is not None:
                canceled = True
                break
            to_translate: list[tuple[DocumentBlock, str, str]] = []
            for block in batch:
                text = block.normalized_text or block.raw_text or ""
                source_hash = _sha256(text)
                cached = (
                    None if block.translation_status == "stale"
                    else _find_cached(session, block, source_hash, fingerprint)
                )
                if cached is not None and cached.translated_text:
                    _activate_cached(session, block, cached)
                    completed += 1
                else:
                    to_translate.append((block, text, source_hash))
            session.commit()

            if not to_translate:
                completed_batches += 1
                set_job_progress(
                    session, job,
                    completed_units=completed, failed_units=failed,
                    progress=5 + int(90 * completed_batches / total_batches),
                )
                continue

            for block, _text, _hash in to_translate:
                block.translation_status = "translating"
            session.commit()

            request, protected, use_alt = _build_batch_request(
                session, paper, to_translate, terms
            )
            future = pool.submit(_run_batch_task, provider, request, gate)
            futures[future] = (to_translate, protected, use_alt)

        # 2) 按完成顺序处理结果（按已完成批数推进度）
        if not canceled:
            for future in as_completed(futures):
                session.refresh(job)
                if job.cancel_requested_at is not None:
                    canceled = True
                    break
                items, protected, use_alt = futures[future]
                try:
                    result, usage, latency_ms = future.result()
                except LlmError as exc:
                    code = _map_llm_error(exc.code)
                    first_error = first_error or code
                    for block, text, source_hash in items:
                        _store_failure(
                            session, block, text, source_hash,
                            code=code, status="failed",
                            provider=provider, glossary_ver=glossary_ver,
                            fingerprint=fingerprint,
                        )
                    failed += len(items)
                    session.commit()
                except Exception:
                    logger.exception("翻译批次异常")
                    for block, text, source_hash in items:
                        _store_failure(
                            session, block, text, source_hash,
                            code="INTERNAL_ERROR", status="failed",
                            provider=provider, glossary_ver=glossary_ver,
                            fingerprint=fingerprint,
                        )
                    failed += len(items)
                    first_error = first_error or "INTERNAL_ERROR"
                    session.commit()
                else:
                    success_ids, retry_items, retry_errors, err = _apply_batch_result(
                        session, provider, items, protected, use_alt,
                        result, usage, latency_ms,
                        glossary_ver=glossary_ver, fingerprint=fingerprint,
                    )
                    completed += len(success_ids)
                    first_error = first_error or err
                    session.commit()

                    # 单批重试一次（保持既有占位符校验/重试语义）
                    if retry_items:
                        retry_success, retry_failures, remaining, remaining_errors, err2 = _attempt_translate(
                            session, provider, paper, retry_items, terms,
                            glossary_ver=glossary_ver, fingerprint=fingerprint,
                        )
                        completed += len(retry_success)
                        failed += len(retry_failures)
                        first_error = first_error or err2
                        for block, text, source_hash in remaining:
                            code = remaining_errors.get(block.id) or err2 or "PLACEHOLDER_MISSING"
                            status = "invalid" if code == "PLACEHOLDER_MISSING" else "failed"
                            _store_failure(
                                session, block, text, source_hash,
                                code=code, status=status,
                                provider=provider, glossary_ver=glossary_ver,
                                fingerprint=fingerprint,
                            )
                            failed += 1
                            first_error = first_error or code
                        session.commit()

                completed_batches += 1
                set_job_progress(
                    session, job,
                    completed_units=completed, failed_units=failed,
                    progress=5 + int(90 * completed_batches / total_batches),
                )
    finally:
        pool.shutdown(wait=True)

    if canceled:
        paper.translation_status = "partial" if completed > 0 else "not_started"
        finish_job(session, job, status="canceled")
        return completed, failed, first_error, True
    return completed, failed, first_error, False


# ---------------- 任务入口 ----------------
def run_translate(session: Session, job: Job, provider: TranslationProvider) -> Job | None:
    paper = session.get(Paper, job.paper_id)
    if paper is None:
        finish_job(session, job, status="failed", error_code="INTERNAL_ERROR",
                   error_message="论文不存在")
        return None

    # Worker 崩溃恢复：上一次遗留的 translating 块回到 pending
    session.execute(
        update(DocumentBlock)
        .where(DocumentBlock.paper_id == paper.id,
               DocumentBlock.translation_status == "translating")
        .values(translation_status="pending")
    )
    session.commit()

    set_job_progress(session, job, stage="prepare", progress=3)
    terms = effective_terms(session, paper.user_id)
    glossary_ver = glossary_version(session, paper.user_id)
    fingerprint = make_fingerprint(provider, glossary_ver)
    job.input_fingerprint = fingerprint
    session.commit()

    blocks = session.execute(
        select(DocumentBlock).where(
            DocumentBlock.paper_id == paper.id,
            DocumentBlock.block_type.in_(TRANSLATABLE_TYPES),
            DocumentBlock.translation_status.in_(("pending", "failed", "stale")),
        ).order_by(DocumentBlock.order_index)
    ).scalars().all()
    candidates = []
    for block in blocks:
        if is_label_fragment(block.normalized_text or block.raw_text or ""):
            block.translation_status = "skipped"
        else:
            candidates.append(block)
    blocks = candidates
    session.flush()
    total = len(blocks)
    set_job_progress(session, job, total_units=total, completed_units=0,
                     failed_units=0, progress=5)
    if total == 0:
        paper.translation_status = "succeeded"
        finish_job(session, job, status="succeeded")
        # CR-006：不再自动创建 vocabulary 任务，翻译结束即完成
        return None

    batches = _make_batches(session, blocks)
    if hasattr(provider, "translate_batch_once") and settings.translate_concurrency > 1:
        completed, failed, first_error, canceled = _run_translate_concurrent(
            session, job, paper, provider, batches, terms,
            glossary_ver=glossary_ver, fingerprint=fingerprint, total=total,
        )
    else:
        completed, failed, first_error, canceled = _run_translate_serial(
            session, job, paper, provider, batches, terms,
            glossary_ver=glossary_ver, fingerprint=fingerprint, total=total,
        )
    if canceled:
        return None

    job.completed_units = completed
    job.failed_units = failed
    job.total_units = total
    if failed == 0:
        paper.translation_status = "succeeded"
        finish_job(session, job, status="succeeded")
    elif completed > 0:
        paper.translation_status = "partial"
        finish_job(session, job, status="failed",
                   error_code=first_error or "PLACEHOLDER_MISSING",
                   error_message="部分块翻译失败，可单独重译")
    else:
        paper.translation_status = "failed"
        finish_job(session, job, status="failed",
                   error_code=first_error or "DEEPSEEK_ERROR",
                   error_message="翻译失败")
    # CR-006：翻译任务结束即结束，不再创建 vocabulary 任务
    return None


def run_translate_block(session: Session, job: Job, provider: TranslationProvider) -> Job | None:
    block = session.get(DocumentBlock, job.block_id) if job.block_id else None
    if block is None:
        finish_job(session, job, status="failed", error_code="BLOCK_NOT_FOUND",
                   error_message="块不存在")
        return None
    paper = session.get(Paper, block.paper_id)
    if paper is None:
        finish_job(session, job, status="failed", error_code="INTERNAL_ERROR",
                   error_message="论文不存在")
        return None
    if block.block_type not in TRANSLATABLE_TYPES:
        finish_job(session, job, status="failed", error_code="BLOCK_NOT_TRANSLATABLE",
                   error_message="该块不可翻译")
        return None
    text = block.normalized_text or block.raw_text or ""
    if not text.strip():
        finish_job(session, job, status="failed", error_code="BLOCK_NOT_TRANSLATABLE",
                   error_message="空块不翻译")
        return None
    if block.translation_status == "skipped" or is_label_fragment(text):
        block.translation_status = "skipped"
        session.flush()
        _refresh_translation_status(session, paper)
        finish_job(session, job, status="succeeded")
        return None

    set_job_progress(session, job, stage="prepare", progress=5, total_units=1)
    terms = effective_terms(session, paper.user_id)
    glossary_ver = glossary_version(session, paper.user_id)
    fingerprint = make_fingerprint(provider, glossary_ver)
    job.input_fingerprint = fingerprint
    block.translation_status = "translating"
    session.commit()

    source_hash = _sha256(text)
    success_ids, failures, retry_items, retry_errors, error = _attempt_translate(
        session, provider, paper, [(block, text, source_hash)], terms,
        glossary_ver=glossary_ver, fingerprint=fingerprint,
    )
    if retry_items:
        retry_success, retry_failures, remaining, remaining_errors, error2 = _attempt_translate(
            session, provider, paper, retry_items, terms,
            glossary_ver=glossary_ver, fingerprint=fingerprint,
        )
        success_ids += retry_success
        failures.update(retry_failures)
        for b, t, sh in remaining:
            code = remaining_errors.get(b.id) or error2 or "PLACEHOLDER_MISSING"
            status = "invalid" if code == "PLACEHOLDER_MISSING" else "failed"
            _store_failure(
                session, b, t, sh, code=code, status=status,
                provider=provider, glossary_ver=glossary_ver,
                fingerprint=fingerprint,
            )
            failures[b.id] = code
        error = error or error2 or "PLACEHOLDER_MISSING"
        session.commit()

    # 重新计算论文翻译阶段状态
    _refresh_translation_status(session, paper)

    job.completed_units = 1 if success_ids else 0
    job.failed_units = 0 if success_ids else 1
    if success_ids:
        finish_job(session, job, status="succeeded")
    else:
        code = next(iter(failures.values()), None) or error or "DEEPSEEK_ERROR"
        finish_job(session, job, status="failed", error_code=code,
                   error_message="单块翻译失败")
    return None


def mark_paper_stale(session: Session, paper_id: UUID) -> int:
    """整篇强制重译：所有可译且已成功的块标记 stale（当前译文仍可读）。"""
    result = session.execute(
        update(DocumentBlock)
        .where(DocumentBlock.paper_id == paper_id,
               DocumentBlock.block_type.in_(TRANSLATABLE_TYPES),
               DocumentBlock.translation_status == "succeeded")
        .values(translation_status="stale")
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


def _refresh_translation_status(session: Session, paper: Paper) -> None:
    counts = dict(session.execute(
        select(DocumentBlock.translation_status, func.count())
        .where(DocumentBlock.paper_id == paper.id,
               DocumentBlock.block_type.in_(TRANSLATABLE_TYPES))
        .group_by(DocumentBlock.translation_status)
    ).all())
    if counts.get("failed", 0):
        paper.translation_status = "partial"
    elif counts.get("pending", 0) or counts.get("translating", 0) or counts.get("stale", 0):
        paper.translation_status = "running" if counts.get("translating", 0) else "partial"
    else:
        paper.translation_status = "succeeded"
