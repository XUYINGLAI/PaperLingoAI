"""python-docx DOCX 解析器。

按 document.element.body 的 XML 顺序遍历段落/表格；导出内嵌图片；
无页码与坐标（page_number=None、bbox=None）；公式按文本启发式标记。
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path
from statistics import median
from typing import Any
from uuid import UUID

import docx
from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from app.parsers.base import (
    DocumentParser, ParsedBlock, ParsedDocument, ParsedFigure, ParsedSection,
    ParserError, normalize_text,
)
from app.parsers.pdf_parser import (
    CAPTION_RE, KNOWN_HEADINGS, REFERENCE_ENTRY_RE, REFERENCE_HEADINGS,
    SECTION_NUM_RE, ROMAN_SECTION_RE, _clean_title_candidate, _looks_like_formula,
)

# 参考段结束关键词（CR-002）：DOCX 无字号，用标题样式/关键词近似
REFERENCE_TERMINATOR_HEADINGS = {
    "appendix", "appendices", "supplementary", "supplementary material",
    "acknowledgments", "acknowledgements", "author contributions",
}


def _heading_level_from_style(style_name: str) -> int | None:
    m = re.match(r"heading\s*(\d)", style_name or "", re.I)
    if m:
        return max(1, min(6, int(m.group(1))))
    return None


class DocxParser:
    name = "python-docx"
    version = getattr(docx, "__version__", "1.x")

    def supports(self, *, filename: str, mime_type: str) -> bool:
        return (
            filename.lower().endswith(".docx")
            or mime_type
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

    def parse(self, file_path: Path, *, paper_id: UUID) -> ParsedDocument:
        # DOCX 是 ZIP；先做结构校验，损坏文件给出明确错误
        try:
            with zipfile.ZipFile(file_path) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ParserError("INVALID_FILE", "不是有效的 DOCX")
        except zipfile.BadZipFile:
            raise ParserError("INVALID_FILE", "DOCX 文件损坏")
        try:
            document = Document(str(file_path))
        except Exception as exc:
            raise ParserError("INVALID_FILE", f"无法打开 DOCX: {exc}")

        # 图片关系映射：rId → (bytes, content_type)
        image_parts: dict[str, tuple[bytes, str]] = {}
        for rel_id, rel in document.part.rels.items():
            if "image" in rel.reltype:
                try:
                    part = rel.target_part
                    image_parts[rel_id] = (part.blob, part.content_type)
                except Exception:
                    continue

        # 先收集段落字号（用于标题判断）；python-docx 不直接给字号，统一按样式判断
        body = document.element.body
        items: list[dict[str, Any]] = []

        def paragraph_text(p_el) -> str:
            parts = []
            for node in p_el.iter():
                if node.tag == qn("w:t") and node.text:
                    parts.append(node.text)
                elif node.tag == qn("w:tab"):
                    parts.append(" ")
                elif node.tag == qn("w:br"):
                    parts.append(" ")
            return normalize_text("".join(parts)) or ""

        def paragraph_style(p_el) -> str:
            style = p_el.find(qn("w:pPr"))
            if style is None:
                return ""
            pstyle = style.find(qn("w:pStyle"))
            if pstyle is None:
                return ""
            return pstyle.get(qn("w:val"), "")

        def paragraph_is_list(p_el) -> bool:
            ppr = p_el.find(qn("w:pPr"))
            if ppr is not None and ppr.find(qn("w:numPr")) is not None:
                return True
            return False

        tables = list(document.tables)
        table_iter = iter(tables)

        for child in body.iterchildren():
            if child.tag == qn("w:p"):
                style_name = paragraph_style(child)
                text = paragraph_text(child)
                # 段落中的图片（可能多张）
                embed_ids = []
                for blip in child.iter(qn("a:blip")):
                    rid = blip.get(qn("r:embed"))
                    if rid:
                        embed_ids.append(rid)
                for rid in embed_ids:
                    if rid not in image_parts:
                        continue
                    blob, content_type = image_parts[rid]
                    try:
                        with Image.open(io.BytesIO(blob)) as im:
                            width, height = im.size
                    except Exception:
                        width, height = 0, 0
                    items.append({
                        "kind": "image", "bytes": blob, "mime": content_type,
                        "width": width, "height": height,
                        "sha256": hashlib.sha256(blob).hexdigest(),
                        "status": "extracted", "style": style_name,
                    })
                if not text:
                    continue
                has_math = child.find(".//" + qn("m:oMath")) is not None
                items.append({
                    "kind": "text", "text": text, "style": style_name,
                    "is_list": paragraph_is_list(child), "has_math": has_math,
                })
            elif child.tag == qn("w:tbl"):
                try:
                    table = next(table_iter)
                except StopIteration:
                    continue
                rows = []
                for row in table.rows:
                    rows.append([normalize_text(cell.text) or "" for cell in row.cells])
                if not rows:
                    continue
                table_data = {
                    "rows": [[{"text": c, "rowspan": 1, "colspan": 1} for c in row]
                             for row in rows],
                    "caption": "",
                }
                items.append({
                    "kind": "table", "rows": rows, "table_data": table_data,
                    "text": " | ".join(" | ".join(r) for r in rows),
                })

        # ---------- 标题、章节与块分类 ----------
        text_items = [it for it in items if it["kind"] == "text"]
        style_sizes = [10.0] * max(len(text_items), 1)
        body_size = float(median(style_sizes)) if style_sizes else 10.0

        # 文档标题（CR-001）：core_properties.title → Title 样式段落 → 首段；
        # 每个候选都要通过噪声过滤，来源写入 doc_metadata.title_source。
        title_style_item = None
        for it in text_items:
            if (it["style"] or "").lower() == "title":
                title_style_item = it
                break
        title_item = title_style_item or (text_items[0] if text_items else None)
        core_title = ""
        try:
            core_title = (document.core_properties.title or "").strip()
        except Exception:
            core_title = ""
        title = None
        title_source = "none"
        for candidate, source in (
            (core_title, "docx_core_title"),
            (title_style_item["text"] if title_style_item else None,
             "docx_title_style"),
            (text_items[0]["text"] if text_items else None,
             "docx_first_paragraph"),
        ):
            cleaned = _clean_title_candidate(candidate)
            if cleaned is not None:
                title = cleaned
                title_source = source
                break

        sections: list[ParsedSection] = [
            ParsedSection(section_key="", title=None, level=1, order_index=0)
        ]
        section_map: dict[str, int] = {"": 0}
        current_key = ""
        references_mode = False
        reference_lines: list[str] = []
        reference_section_key: str | None = None
        blocks: list[ParsedBlock] = []
        figures: list[ParsedFigure] = []
        block_index = 0
        abstract_key: str | None = None

        def add_section(key: str, title_text: str | None, level: int) -> None:
            nonlocal current_key
            unique = key
            if unique in section_map:
                unique = f"{key}#{len(sections)}"
            section_map[unique] = len(sections)
            sections.append(ParsedSection(
                section_key=unique, title=title_text, level=level,
                order_index=len(sections),
            ))
            current_key = unique

        def flush_reference() -> None:
            """把参考模式内累积的段落合并为一个 reference 块（CR-002）。"""
            nonlocal block_index, reference_lines, reference_section_key
            text = "\n".join(reference_lines).strip()
            if text:
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="reference", text=text,
                    page_number=None, bbox=None,
                    section_key=reference_section_key or current_key,
                ))
                block_index += 1
            reference_lines = []
            reference_section_key = None

        for it in items:
            if it["kind"] == "image":
                anchor = block_index
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="figure", text="",
                    page_number=None, bbox=None, section_key=current_key,
                    extra={"width_px": it["width"], "height_px": it["height"]},
                ))
                block_index += 1
                figures.append(ParsedFigure(
                    anchor_order_index=anchor, caption_order_index=None,
                    page_number=None, bbox=None, label=None,
                    image_bytes=it["bytes"], mime_type=it["mime"],
                    width=it["width"], height=it["height"],
                    sha256=it["sha256"], extraction_source="embedded_image",
                    extraction_status=it["status"],
                ))
                continue
            if it["kind"] == "table":
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="table", text=it["text"],
                    page_number=None, bbox=None, section_key=current_key,
                    table_data=it["table_data"],
                ))
                block_index += 1
                continue

            text = it["text"]
            style = it["style"] or ""
            style_level = _heading_level_from_style(style)
            is_title_style = style.lower() == "title"
            caption_match = CAPTION_RE.match(text)
            numbered = SECTION_NUM_RE.match(text) or ROMAN_SECTION_RE.match(text)
            lowered = text.lower().rstrip(":：")

            if it is title_item:
                block_type = "heading"
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="heading", text=text,
                    page_number=None, bbox=None, section_key=current_key,
                    extra={"document_title": True},
                ))
                block_index += 1
                continue

            # CR-002：参考模式内的一切文本并入同一 reference 段；
            # 只有标题样式/已知章节标题且不是引用条目样式时才结束。
            if references_mode:
                terminator = (
                    not REFERENCE_ENTRY_RE.match(text)
                    and lowered not in REFERENCE_HEADINGS
                    and (
                        style_level is not None
                        or is_title_style
                        or lowered in REFERENCE_TERMINATOR_HEADINGS
                        or (numbered is not None and len(text) <= 160)
                    )
                )
                if terminator:
                    flush_reference()
                    references_mode = False
                else:
                    if reference_section_key is None:
                        reference_section_key = current_key
                    reference_lines.append(text)
                    continue

            if caption_match and len(text) <= 400:
                block_type = "caption"
            elif style_level is not None or is_title_style or lowered in KNOWN_HEADINGS or (
                numbered is not None and len(text) <= 160
            ):
                block_type = "heading"
                key = None
                if numbered is not None:
                    key = numbered.group(1)
                else:
                    key = lowered.replace(" ", "-")
                if lowered == "abstract":
                    abstract_key = key
                if lowered in REFERENCE_HEADINGS:
                    # 进入参考模式；References 标题保留英文、不翻译
                    references_mode = True
                    reference_lines = []
                    reference_section_key = None
                add_section(key, text, style_level or 1)
            elif it.get("has_math") or _looks_like_formula(text):
                block_type = "formula"
            elif it.get("is_list") or (style or "").lower().startswith("list"):
                block_type = "list"
            else:
                block_type = "paragraph"
            extra: dict[str, Any] = {}
            if block_type == "heading" and lowered in REFERENCE_HEADINGS:
                extra["skip_translation"] = True
            blocks.append(ParsedBlock(
                order_index=block_index, block_type=block_type, text=text,
                page_number=None, bbox=None, section_key=current_key,
                extra=extra,
            ))
            block_index += 1

        # 文末仍在参考模式：合并剩余参考文本
        if references_mode:
            flush_reference()

        # ---------- 图注关联 ----------
        caption_blocks = [b for b in blocks if b.block_type == "caption"]
        used_captions: set[int] = set()
        new_figures = []
        for fig in figures:
            anchor = next((b for b in blocks if b.order_index == fig.anchor_order_index), None)
            best = None
            if anchor is not None:
                # 图注可能在图片之后（常见），也可能在图片之前（如图注段落后插图）
                after = [
                    b for b in caption_blocks
                    if b.order_index not in used_captions
                    and b.order_index > anchor.order_index
                    and b.order_index <= anchor.order_index + 3
                ]
                before = [
                    b for b in caption_blocks
                    if b.order_index not in used_captions
                    and b.order_index < anchor.order_index
                    and b.order_index >= anchor.order_index - 3
                ]
                if after:
                    best = min(after, key=lambda b: b.order_index)
                elif before:
                    best = max(before, key=lambda b: b.order_index)
                if best is not None:
                    used_captions.add(best.order_index)
            label = None
            if best is not None:
                m = CAPTION_RE.match(best.text)
                if m:
                    label = f"{m.group(1).rstrip('.')} {m.group(2)}"
            new_figures.append(ParsedFigure(
                anchor_order_index=fig.anchor_order_index,
                caption_order_index=best.order_index if best else None,
                page_number=None, bbox=None, label=label,
                image_bytes=fig.image_bytes, mime_type=fig.mime_type,
                width=fig.width, height=fig.height, sha256=fig.sha256,
                extraction_source=fig.extraction_source,
                extraction_status=fig.extraction_status,
            ))
        figures = new_figures

        # ---------- 摘要 / 关键词 ----------
        abstract_parts: list[str] = []
        if abstract_key is not None and abstract_key in section_map:
            key = [k for k, v in section_map.items() if v == section_map[abstract_key]][0]
            abstract_parts = [
                b.text for b in blocks
                if b.section_key == key and b.block_type in ("paragraph", "list")
            ]
        abstract = normalize_text(" ".join(abstract_parts)) if abstract_parts else None
        keywords: list[str] = []
        for b in blocks:
            m = re.match(r"^(keywords?|index terms)\s*[:：]\s*(.+)$", b.text, re.I)
            if m:
                keywords = [k.strip() for k in re.split(r"[;；,，]", m.group(2)) if k.strip()]
                break

        authors: list[dict[str, str]] = []
        return ParsedDocument(
            title=title, authors=authors, abstract=abstract, keywords=keywords,
            page_count=None, sections=sections, blocks=blocks, figures=figures,
            parser_name=self.name, parser_version=self.version,
            metadata={"item_count": len(items), "title_source": title_source},
        )
