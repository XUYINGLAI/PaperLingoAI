"""PyMuPDF PDF 解析器。

职责：页面文本块、阅读顺序（双栏启发式）、图片提取与位置、表格检测、
标题/章节/摘要/参考文献/公式/图注的基础启发式识别。

CR-001：标题优先级 XMP dc:title → PDF Info Title → 首页标题块，并过滤
arXiv 戳/DOI/版权/邮箱/日期/文件名/页眉页脚等噪声；来源写入 title_source。
CR-002：识别 References/Bibliography 后进入参考模式，整段合并为一个
reference 块，直到大字号章节标题（且不是引用条目样式）或文末。
CR-003：图片/表格/矢量图区域内的文字不生成任何文本块，排除区域写入
doc_metadata.excluded_text_regions；图片提取与 sha256 保持不变。
CR-003 补充：满足阈值的矢量图区域整图渲染为 PNG figure（vector_region /
fallback_page_crop）；与嵌入图片/表格重叠的区域不重复建图，渲染失败建
unavailable 占位。
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from statistics import median
from typing import Any
from uuid import UUID

import pymupdf
from PIL import Image

from app.parsers.base import (
    BBox, DocumentParser, ParsedBlock, ParsedDocument, ParsedFigure,
    ParsedSection, ParserError, normalize_text,
)

# 图注/表注：Figure 1. / Fig. 2 / Table 3:
CAPTION_RE = re.compile(r"^(Figure|Fig\.?|Scheme|Table)\s*([A-Za-z]?\d+[A-Za-z]?)\s*[.:]?\s*", re.I)
CAPTION_PARSE_RE = re.compile(
    r"^(Figure|Fig\.?|Scheme|Table)\s*([A-Za-z]?\d+[A-Za-z]?)\s*([:.]?)\s*(.*)$",
    re.I,
)


def _caption_match(text: str):
    """图注/表注判定：排除 “Table 2 summarizes ...” 这类正文句子。"""
    stripped = text.strip()
    m = CAPTION_PARSE_RE.match(stripped)
    if not m:
        return None
    delimiter = m.group(3)
    rest = m.group(4).strip()
    if not delimiter:
        if re.match(
            r"^(summarizes|shows|presents|reports|lists|gives|compares|"
            r"provides|describes|illustrates)\b",
            rest, re.I,
        ):
            return None
        if rest.endswith(".") and len(rest.split()) > 8:
            return None
    return m


def _clean_table_text(value: str | None) -> str:
    """清理表格单元格中的 <br> 与 ColN 提取占位。"""
    if not value:
        return ""
    text = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
    text = re.sub(r"\bCol\d+\b", " ", text)
    return normalize_text(text) or ""


def _clean_table_markdown(value: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
    text = re.sub(r"\bCol\d+\b", " ", text)
    return text
# 章节编号：1 / 2.1 / IV.
SECTION_NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)\s+\S")
ROMAN_SECTION_RE = re.compile(r"^([IVX]+)\.\s+\S")
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "background", "method",
    "methods", "methodology", "experiments", "experimental setup", "results",
    "discussion", "conclusions", "conclusion", "references", "bibliography",
    "acknowledgments", "acknowledgements", "appendix", "limitations",
}
MATH_CHARS = set(
    "=+−-*/^_\\√∫∑∏∂∇±×÷≈≠≤≥<>|αβγδθλμσφωπΩΔ()[]{}"
)
REFERENCE_HEADINGS = {"references", "bibliography"}
# 引用条目样式：以 [1]、数字编号、或“姓, 名首字母.” / 首字母缩写开头
REFERENCE_ENTRY_RE = re.compile(
    r"^\s*(\[\d+\]|\(?\d+[.)]\s|[A-Z][A-Za-z'’‐-―-]+,\s+[A-Z]\.|"
    r"[A-Z]\.\s*(?:[A-Z]\.|[A-Z][a-z]))"
)
IMAGE_MIME = {
    "jpeg": "image/jpeg", "jpg": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "bmp": "image/bmp", "tiff": "image/tiff",
    "webp": "image/webp",
}
# 标题噪声：arXiv 戳/编号、DOI、版权许可、下载声明、页眉页脚、日期、邮箱、文件名
TITLE_NOISE_PATTERNS = (
    re.compile(r"arxiv\s*:\s*\d{4}\.\d{4,5}", re.I),
    re.compile(r"\b\d{4}\.\d{4,5}(v\d+)?\b"),
    re.compile(r"\[(?:cs|stat|math|eess|q-bio|q-fin|cond-mat|hep-th|astro-ph|"
               r"physics|nlin|econ|q-fin)\.[A-Za-z-]+\]", re.I),
    re.compile(r"https?://(?:dx\.)?doi\.org/", re.I),
    re.compile(r"\bdoi\s*:?\s*10\.\d{4,9}/", re.I),
    re.compile(r"\b10\.\d{4,9}/[^\s]+", re.I),
    re.compile(r"copyright|©|licen[cs]e|creative\s+commons|all rights reserved",
               re.I),
    re.compile(r"downloaded\s+from|this article is protected by|"
               r"provided proper attribution", re.I),
    re.compile(r"proceedings\s+of|conference\s+on|workshop\s+on|journal\s+of",
               re.I),
    re.compile(
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
        r"\s+\d{1,2},?\s+\d{4}\b", re.I,
    ),
    re.compile(
        r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)"
        r"[a-z]*\.?\s+\d{4}\b", re.I,
    ),
    re.compile(r"\.(?:pdf|docx?|tex)\b", re.I),
    re.compile(r"^\s*untitled\b", re.I),
    re.compile(r"microsoft\s+word\s*-\s*", re.I),
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ARXIV_ID_RE = re.compile(r"arXiv\s*:\s*(\d{4}\.\d{4,5})(v\d+)?", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s,;，；]+)", re.I)

# 矢量图区域阈值（CR-003）
VECTOR_MIN_PATH_COUNT = 6
VECTOR_MIN_PAGE_AREA_RATIO = 0.04
VECTOR_CLUSTER_GAP_PT = 20.0
VECTOR_BACKGROUND_AREA_RATIO = 0.90
# 矢量图整图渲染分辨率（CR-003 补充：page.get_pixmap(clip=..., dpi=150)）
VECTOR_FIGURE_DPI = 150


def _empty_sha() -> str:
    return hashlib.sha256(b"").hexdigest()


def _looks_like_formula(text: str) -> bool:
    """公式启发式：短数学行 + 符号密度；完整正文句不得判为公式。"""
    stripped = text.strip()
    if len(stripped) < 3 or len(stripped) > 300:
        return False
    # BUG-03：整段正文（如 “We used the Adam optimizer ...”）
    # 即使含等号/数学符号也不能判为公式。
    word_count = len(re.findall(r"[A-Za-z]{2,}", stripped))
    if word_count > 12:
        return False
    if stripped.endswith(".") and word_count > 6:
        return False
    if word_count > 5 and re.match(
        r"^(we|the|this|these|in|our|it|as|however|although|while)\b",
        stripped.lower(),
    ):
        return False
    math = sum(1 for ch in stripped if ch in MATH_CHARS)
    ratio = math / max(len(stripped), 1)
    if "=" in stripped and not stripped.endswith(".") and (math >= 3 or ratio > 0.08):
        return True
    return math >= 5 and ratio > 0.15


def _looks_like_math_fragment(text: str) -> bool:
    """短公式碎片（如 “√ d k”“) V (1)”“i , KW K”），用于公式重组。"""
    stripped = text.strip()
    if not stripped or len(stripped) > 120:
        return False
    if len(re.findall(r"[A-Za-z]{2,}", stripped)) > 12:
        return False
    if stripped.endswith(".") and len(stripped.split()) > 3:
        return False
    math = sum(1 for ch in stripped if ch in MATH_CHARS)
    if math >= 1 and (math / len(stripped) >= 0.1 or any(ch in stripped for ch in "=^_√")):
        return True
    # 符号/逗号/括号混合的短行（不要求含数学符号集合）
    if (
        re.fullmatch(r"[A-Za-z0-9\s,\.\(\)\[\]\^_\/=+\-√·]+", stripped)
        and len(stripped) <= 40
    ):
        tokens = stripped.split()
        return len(tokens) >= 2 and any(not token.isalpha() for token in tokens)
    return False


def _is_front_matter_noise(text: str) -> bool:
    """首页作者/机构/邮箱/arXiv 戳/版权/会议等噪声行。"""
    value = text.strip()
    if not value:
        return True
    if EMAIL_RE.search(value):
        return True
    if ARXIV_ID_RE.search(value) or re.search(r"arxiv\s*:", value, re.I):
        return True
    if REFERENCE_ENTRY_RE.match(value):
        return True
    for pattern in TITLE_NOISE_PATTERNS:
        if pattern.search(value):
            return True
    lowered = value.lower()
    if any(key in lowered for key in (
        "equal contribution", "work performed", "listing order",
        "scholarly works", "provided proper attribution",
        "all rights reserved", "conference on", "proceedings of",
        "google brain", "google research", "university of",
        "institute of", "department of", "laboratory",
    )):
        return True
    # 纯作者行：2–4 个首字母大写词 + 可选 ∗/†/‡
    if re.fullmatch(
        r"[A-ZŁ][A-Za-z.'’\-]+(?:\s+[A-ZŁ][A-Za-z.'’\-]+){1,3}\s*[∗†‡*]?",
        value,
    ):
        return True
    return False


def _headingish(text: str, font_size: float, body_size: float, bold: bool) -> tuple[bool, int, str | None]:
    """判断标题并返回 (是否标题, 层级, 编号)。"""
    stripped = text.strip()
    if not stripped or len(stripped) > 160:
        return False, 1, None
    m = SECTION_NUM_RE.match(stripped)
    if m:
        number = m.group(1)
        rest = stripped[m.end(1):].strip()
        # 脚注行（如 “5 We used values ...” ）不是章节：必须字号接近正文以上或加粗，
        # 且编号后的文字不能是普通句子开头。
        title_like = bool(rest) and len(rest) <= 80 and not re.match(
            r"^(we|the|this|these|in|our|it|as|however|although|while)\b",
            rest.lower(),
        )
        if title_like and (font_size >= body_size * 1.05 or bold):
            level = min(6, number.count(".") + 1)
            return True, level, number
    m = ROMAN_SECTION_RE.match(stripped)
    if m:
        if font_size >= body_size * 1.05 or bold:
            return True, 1, m.group(1)
    lowered = stripped.lower().rstrip(":：")
    if lowered in KNOWN_HEADINGS:
        return True, 1, None
    if font_size >= body_size * 1.12 and len(stripped) <= 100:
        return True, 1, None
    if bold and len(stripped) <= 80 and not stripped.endswith((".", "。", ";", ",")):
        return True, 1, None
    return False, 1, None


def _clean_title_candidate(text: str | None) -> str | None:
    """标题候选过滤（CR-001）：任一噪声命中即拒绝，返回 None。"""
    if not text:
        return None
    value = normalize_text(text) or ""
    if len(value) < 5 or len(value) > 300:
        return None
    if not re.search(r"[A-Za-z]", value):
        return None
    if "@" in value or EMAIL_RE.search(value):
        return None
    for pattern in TITLE_NOISE_PATTERNS:
        if pattern.search(value):
            return None
    if CAPTION_RE.match(value):
        return None
    # 纯章节名（如 References）不是论文标题
    lowered = value.lower().strip(":：")
    if lowered in KNOWN_HEADINGS and len(value.split()) <= 2:
        return None
    return value


def _extract_xmp_dc_title(xml: str | None) -> str | None:
    """从 XMP 元数据提取 dc:title（取第一个非空 rdf:li）。"""
    if not xml or not xml.strip():
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    dc_title = "{http://purl.org/dc/elements/1.1/}title"
    rdf_li = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}li"
    for element in root.iter(dc_title):
        for li in element.iter(rdf_li):
            if (li.text or "").strip():
                return li.text.strip()
        if (element.text or "").strip():
            return element.text.strip()
    return None


def _extract_arxiv_doi(text: str) -> tuple[str | None, str | None]:
    """从首页文本识别 arXiv ID / DOI（仅用于元数据回填，不作为标题）。"""
    arxiv_id = None
    m = ARXIV_ID_RE.search(text)
    if m:
        arxiv_id = f"{m.group(1)}{m.group(2) or ''}"
    doi = None
    m = DOI_RE.search(text)
    if m:
        doi = m.group(1).rstrip(".)]}")
    return arxiv_id, doi


def _area(rect: tuple[float, float, float, float]) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _intersection_area(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _center_inside(
    rect: tuple[float, float, float, float],
    container: tuple[float, float, float, float],
) -> bool:
    cx = (rect[0] + rect[2]) / 2
    cy = (rect[1] + rect[3]) / 2
    return container[0] <= cx <= container[2] and container[1] <= cy <= container[3]


def _rect_gap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """两矩形的最短距离；相交为 0。"""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return max(dx, dy)


def _union_rect(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _is_reference_terminator(text: str, font_size: float, body_size: float) -> bool:
    """参考段结束条件（CR-002）：大字号章节标题且不是引用条目样式。"""
    stripped = text.strip()
    if not stripped or len(stripped) > 160:
        return False
    if not re.search(r"[A-Za-z]", stripped):
        return False
    # 字号必须 ≥ 正文 1.15 倍（留 0.25 的浮点容差）
    if font_size < body_size * 1.15 - 0.25:
        return False
    if REFERENCE_ENTRY_RE.match(stripped):
        return False
    if stripped.lower().strip(":：") in REFERENCE_HEADINGS:
        return False
    return True


def _formula_adjacent(
    a: dict[str, Any], b: dict[str, Any]
) -> bool:
    """公式与数学碎片是否属于同一表达式区域（允许跨栏/上下重叠）。"""
    ax0, ay0, ax1, ay1 = a["rect"]
    bx0, by0, bx1, by1 = b["rect"]
    line = max(a["font_size"], b["font_size"], 8.0)
    v_gap = max(0.0, max(ay0, by0) - min(ay1, by1))
    if v_gap > max(6.0, line * 0.5):
        return False
    h_gap = max(0.0, max(ax0, bx0) - min(ax1, bx1))
    if h_gap > max(80.0, line * 8.0):
        return False
    return abs(a["font_size"] - b["font_size"]) <= max(2.0, line * 0.2)


def _merge_formula_clusters(
    items: list[dict[str, Any]], page_width: float
) -> list[dict[str, Any]]:
    """按几何把公式块与跨栏数学碎片聚成完整公式（BUG-03）。

    只吸收 formula/短数学碎片，不吸收普通正文；碎片从原位置移除。
    """
    used: set[int] = set()
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        if idx in used:
            continue
        if item["kind"] != "text" or not _looks_like_formula(item.get("text", "")):
            out.append(item)
            continue
        cluster = [item]
        used.add(idx)
        changed = True
        while changed:
            changed = False
            for j, other in enumerate(items):
                if j in used or other["kind"] != "text":
                    continue
                text = other.get("text", "")
                if not (
                    _looks_like_formula(text)
                    or _looks_like_math_fragment(text)
                ):
                    continue
                if any(_formula_adjacent(member, other) for member in cluster):
                    cluster.append(other)
                    used.add(j)
                    changed = True
        # 同一行内按 x 排序；跨行按 y 分桶，避免上标/下标打乱顺序
        cluster.sort(key=lambda it: (
            round(it["rect"][1] / 15.0), it["rect"][0]
        ))
        base = dict(cluster[0])
        base_lines = list(base.get("lines") or [base["text"]])
        for other in cluster[1:]:
            left = base["text"].rstrip()
            right = other["text"].lstrip()
            base["text"] = f"{left} {right}".strip()
            ax0, ay0, ax1, ay1 = base["rect"]
            bx0, by0, bx1, by1 = other["rect"]
            base["rect"] = (
                min(ax0, bx0), min(ay0, by0),
                max(ax1, bx1), max(ay1, by1),
            )
            base["font_size"] = max(base["font_size"], other["font_size"])
            base["bold"] = bool(base.get("bold") or other.get("bold"))
            base_lines.extend(other.get("lines") or [other["text"]])
        base["lines"] = base_lines
        out.append(base)
    return out


def _make_exclusion_regions(
    image_rects: list[tuple[float, float, float, float]],
    table_rects: list[tuple[float, float, float, float]],
    vector_regions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """收集本页排除区域：图片 rect、表格 bbox、矢量图聚类区域（CR-003）。"""
    regions: list[dict[str, Any]] = []
    for rect in image_rects:
        regions.append({"rect": rect, "reason": "image"})
    for rect in table_rects:
        regions.append({"rect": rect, "reason": "table"})
    regions.extend(vector_regions)
    return regions


def _vector_regions(page: "pymupdf.Page") -> list[dict[str, Any]]:
    """矢量图区域：get_drawings 聚类，面积 ≥ 页面 4% 且路径数 ≥ 6。

    过滤整页背景矩形与纯线条/边框，避免误删带边框的正文。
    """
    try:
        drawings = page.get_drawings()
    except Exception:
        return []
    page_area = float(page.rect.width * page.rect.height) or 1.0
    rects: list[tuple[float, float, float, float]] = []
    for drawing in drawings:
        rect = drawing.get("rect")
        if rect is None:
            continue
        try:
            x0, y0, x1, y1 = [float(v) for v in rect]
        except (TypeError, ValueError):
            continue
        width, height = x1 - x0, y1 - y0
        # 纯线条/边框不视为图形区域
        if width <= 1.0 or height <= 1.0:
            continue
        # 整页背景矩形不参与聚类，避免把整页文字都排除
        if (width * height) >= page_area * VECTOR_BACKGROUND_AREA_RATIO:
            continue
        rects.append((x0, y0, x1, y1))
    if not rects:
        return []

    # 贪心聚类：距离 ≤ 20pt 的路径合并；合并后继续吸收，直到稳定
    clusters: list[dict[str, Any]] = []
    for rect in rects:
        merged = False
        for cluster in clusters:
            if _rect_gap(rect, cluster["rect"]) <= VECTOR_CLUSTER_GAP_PT:
                cluster["rect"] = _union_rect(cluster["rect"], rect)
                cluster["count"] += 1
                merged = True
                break
        if not merged:
            clusters.append({"rect": rect, "count": 1})
    changed = True
    while changed:
        changed = False
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                if _rect_gap(clusters[i]["rect"], clusters[j]["rect"]) <= VECTOR_CLUSTER_GAP_PT:
                    clusters[i]["rect"] = _union_rect(
                        clusters[i]["rect"], clusters[j]["rect"]
                    )
                    clusters[i]["count"] += clusters[j]["count"]
                    del clusters[j]
                    changed = True
                    break
            if changed:
                break

    regions: list[dict[str, Any]] = []
    for cluster in clusters:
        rect = cluster["rect"]
        if cluster["count"] < VECTOR_MIN_PATH_COUNT:
            continue
        if _area(rect) < page_area * VECTOR_MIN_PAGE_AREA_RATIO:
            continue
        regions.append({"rect": rect, "reason": "vector"})
    return regions


def _overlaps_figure_region(
    rect: tuple[float, float, float, float],
    others: list[tuple[float, float, float, float]],
) -> bool:
    """矢量区域是否与图片/表格区域显著重叠（CR-003 补充）。

    以较小区域面积为分母：小矩形完全落在另一个区域内、或两个区域大半
    互相覆盖时都算重复，避免同一张图既有嵌入图片又有 page crop。
    """
    area = _area(rect)
    for other in others:
        smaller = min(area, _area(other))
        if smaller <= 0:
            continue
        if _intersection_area(rect, other) / smaller >= 0.5:
            return True
    return False


def _scheme_crops(page, blocks, images):
    """Locate captioned schemes from their visible artwork and labels."""
    crops = []
    drawings = None
    for caption in blocks:
        match = _caption_match(caption["text"])
        if not match or match.group(1).lower() != "scheme":
            continue
        left, top, right, _ = caption["rect"]
        mid = page.rect.width / 2
        # Keep neighbouring columns out of a single-column figure.
        if left > mid:
            xmin, xmax = mid, page.rect.width
        elif right < mid and right - left > page.rect.width * 0.28:
            xmin, xmax = 0, mid
        else:
            xmin, xmax = 0, page.rect.width
        nearby = [b for b in blocks if b["rect"][3] <= top
                  and xmin <= (b["rect"][0] + b["rect"][2]) / 2 <= xmax]
        barriers = [b["rect"][3] for b in nearby if
                    _caption_match(b["text"]) or (len(b["text"].split()) >= 12 and len(b["text"]) > 100 and b["text"].rstrip().endswith("."))
                    or re.search(r"\b\d+ of \d+\b", b["text"], re.I)]
        floor = max(barriers, default=page.rect.y0)
        if drawings is None:
            drawings = [tuple(d["rect"]) for d in page.get_drawings() if d.get("rect") is not None]
        shapes = [r for r in drawings + [im["rect"] for im in images]
                  if xmin <= r[0] <= r[2] <= xmax and floor <= r[1] <= r[3] < top]
        if not shapes:
            continue
        # Walk upwards only across occupied bands. A large blank separates
        # unrelated artwork farther up the column.
        labels = [b["rect"] for b in nearby if b["rect"][1] >= floor]
        edge = top
        members = []
        for rect in sorted(shapes + labels, key=lambda r: -r[3]):
            if edge - rect[3] > 52:
                break
            members.append(rect)
            edge = min(edge, rect[1])
        if not any(r in members for r in shapes):
            continue
        box = (max(xmin, min(r[0] for r in members) - 2),
               max(floor, edge - 2),
               min(xmax, max(r[2] for r in members) + 2),
               min(top, max(r[3] for r in members) + 2))
        if box[2] - box[0] > 35 and box[3] - box[1] > 15:
            crops.append(box)
    return crops


def _render_vector_figure(
    page: "pymupdf.Page", rect: tuple[float, float, float, float]
) -> dict[str, Any]:
    """把矢量图区域整图渲染为 PNG（CR-003 补充，dpi=150）。

    返回字段与图片条目对齐：bytes/mime/width/height/sha256/status。
    渲染失败时返回 unavailable 占位（bytes=None），由调用方创建
    storage_key 为空的 figure 块，前端回退原页。
    """
    try:
        clip = pymupdf.Rect(*rect)
        pix = page.get_pixmap(clip=clip, dpi=VECTOR_FIGURE_DPI)
        raw = pix.tobytes("png")
        if pix.width <= 0 or pix.height <= 0 or not raw:
            raise ValueError("empty pixmap")
    except Exception:
        return {
            "bytes": None, "mime": None, "width": 0, "height": 0,
            "sha256": _empty_sha(), "status": "unavailable",
        }
    return {
        "bytes": raw, "mime": "image/png",
        "width": int(pix.width), "height": int(pix.height),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "status": "fallback_page_crop",
    }


class PdfParser:
    name = "pymupdf"
    version = getattr(pymupdf, "__version__", "2.x")

    def supports(self, *, filename: str, mime_type: str) -> bool:
        return filename.lower().endswith(".pdf") or mime_type == "application/pdf"

    # ---------------- 主入口 ----------------
    def parse(self, file_path: Path, *, paper_id: UUID) -> ParsedDocument:
        try:
            doc = pymupdf.open(str(file_path))
        except Exception as exc:  # 损坏/无法打开
            raise ParserError("INVALID_FILE", f"无法打开 PDF: {exc}")
        if doc.needs_pass:
            doc.close()
            raise ParserError("INVALID_FILE", "PDF 已加密")
        page_count = doc.page_count
        if page_count <= 0:
            doc.close()
            raise ParserError("INVALID_FILE", "PDF 没有页面")

        # CR-001：元数据标题快照（关闭文档前读取）
        try:
            xml_metadata = doc.get_xml_metadata()
        except Exception:
            xml_metadata = None
        info_title = None
        try:
            info_title = (doc.metadata or {}).get("title")
        except Exception:
            info_title = None

        # 预先统计每页边缘文本，用于识别重复页眉页脚
        edge_counter: dict[str, int] = {}
        page_data: list[dict[str, Any]] = []
        excluded_regions: list[dict[str, Any]] = []
        for idx in range(page_count):
            page = doc[idx]
            height = page.rect.height
            width = page.rect.width
            text_blocks = []
            for raw in page.get_text("dict")["blocks"]:
                if raw.get("type") != 0:
                    continue
                lines = raw.get("lines", [])
                if not lines:
                    continue
                span_texts: list[str] = []
                max_size = 0.0
                bold = False
                for line in lines:
                    for span in line.get("spans", []):
                        piece = span.get("text", "")
                        if piece:
                            span_texts.append(piece)
                        max_size = max(max_size, float(span.get("size", 0)))
                        flags = int(span.get("flags", 0))
                        if flags & 16:  # PyMuPDF bold 标志位
                            bold = True
                text = normalize_text(" ".join(span_texts))
                if not text:
                    continue
                x0, y0, x1, y1 = [float(v) for v in raw["bbox"]]
                if x1 - x0 <= 1 or y1 - y0 <= 1:
                    continue
                if y0 < height * 0.05 or y1 > height * 0.95:
                    edge_counter[text] = edge_counter.get(text, 0) + 1
                text_blocks.append({
                    "kind": "text", "text": text, "rect": (x0, y0, x1, y1),
                    "font_size": max_size, "bold": bold, "lines": [text],
                })

            # 表格（失败不影响文本）
            tables = []
            try:
                found = page.find_tables()
                for table in found.tables:
                    try:
                        raw_rows = table.extract()
                    except Exception:
                        continue
                    rows = []
                    has_col_placeholder = False
                    for row in raw_rows:
                        cleaned_row = []
                        for cell in row:
                            if cell and re.search(r"\bCol\d+\b", cell):
                                has_col_placeholder = True
                            cleaned_row.append(_clean_table_text(cell))
                        rows.append(cleaned_row)
                    if not rows:
                        continue
                    x0, y0, x1, y1 = [float(v) for v in table.bbox]
                    markdown = ""
                    if hasattr(table, "to_markdown"):
                        raw_markdown = table.to_markdown()
                        if re.search(r"\bCol\d+\b", raw_markdown):
                            has_col_placeholder = True
                        markdown = _clean_table_markdown(raw_markdown)
                    tables.append({
                        "kind": "table", "rect": (x0, y0, x1, y1),
                        "rows": rows,
                        "markdown": markdown,
                        "reliable": not has_col_placeholder,
                    })
            except Exception:
                tables = []

            # 图片
            images = []
            for img in page.get_images(full=True):
                xref = int(img[0])
                try:
                    rects = page.get_image_rects(xref)
                except Exception:
                    rects = []
                if not rects:
                    continue
                try:
                    info = doc.extract_image(xref)
                    ext = (info.get("ext") or "png").lower()
                    raw_bytes = info.get("image") or b""
                    width_px = int(info.get("width") or 0)
                    height_px = int(info.get("height") or 0)
                    if not raw_bytes:
                        raise ValueError("empty image")
                    if ext not in IMAGE_MIME:
                        # 非常见格式（jpx/jbig2）转 PNG，保持像素不变
                        pix = pymupdf.Pixmap(doc, xref)
                        if pix.alpha or pix.colorspace and pix.colorspace.n > 3:
                            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                        raw_bytes = pix.tobytes("png")
                        ext = "png"
                except Exception:
                    # 提取失败：保留占位（不可静默删除）
                    rect = rects[0]
                    x0, y0, x1, y1 = [float(v) for v in rect]
                    images.append({
                        "kind": "image", "rect": (x0, y0, x1, y1),
                        "bytes": None, "mime": None, "width": 0, "height": 0,
                        "sha256": _empty_sha(), "status": "unavailable",
                    })
                    continue
                # 同一 xref 可能有多个引用位置，每个位置一张图
                for rect in rects:
                    x0, y0, x1, y1 = [float(v) for v in rect]
                    if x1 - x0 <= 4 or y1 - y0 <= 4:
                        continue
                    images.append({
                        "kind": "image", "rect": (x0, y0, x1, y1),
                        "bytes": raw_bytes, "mime": IMAGE_MIME.get(ext, "image/png"),
                        "width": width_px, "height": height_px,
                        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                        "status": "extracted",
                    })

            # CR-003：先收集排除区域，再过滤文本块（不生成任何块）
            scheme_rects = _scheme_crops(page, text_blocks, images)
            def inside_scheme(rect):
                return any(_center_inside(rect, scheme) for scheme in scheme_rects)
            images = [im for im in images if not inside_scheme(im["rect"])]
            tables = [t for t in tables if not inside_scheme(t["rect"])]
            image_rects = [im["rect"] for im in images]
            table_rects = [t["rect"] for t in tables]
            vector_regions = [v for v in _vector_regions(page) if not inside_scheme(v["rect"])]
            vector_regions.extend({"rect": rect, "reason": "vector"} for rect in scheme_rects)
            regions = _make_exclusion_regions(
                image_rects, table_rects, vector_regions
            )
            for region in regions:
                x0, y0, x1, y1 = region["rect"]
                excluded_regions.append({
                    "page": idx + 1,
                    "bbox": [round(x0, 3), round(y0, 3),
                             round(x1, 3), round(y1, 3)],
                    "reason": region["reason"],
                })
            if regions:
                kept: list[dict[str, Any]] = []
                for block in text_blocks:
                    rect = block["rect"]
                    block_area = _area(rect)
                    inside = False
                    for region in regions:
                        target = region["rect"]
                        if _center_inside(rect, target):
                            inside = True
                            break
                        if block_area > 0 and (
                            _intersection_area(rect, target) / block_area >= 0.5
                        ):
                            inside = True
                            break
                    if not inside:
                        kept.append(block)
                        continue
                    # 图注必须保留（CR-003 I4）：矢量区域是启发式包围盒，
                    # 容易盖住紧贴图形的图注，因此只按图片/表格区域判断；
                    # 图注中心落在图片/表格内时才视为图表内部文字而丢弃。
                    if _caption_match(block["text"]):
                        if not any(
                            _center_inside(rect, r["rect"])
                            for r in regions
                            if r["reason"] in ("image", "table")
                        ):
                            kept.append(block)
                text_blocks = kept

            # CR-003 补充：矢量图整图提取。
            # 与嵌入图片/表格显著重叠的区域已有资产，不再重复建图；
            # 其余区域按裁剪框渲染 PNG，渲染失败则保留 unavailable 占位。
            vector_figures: list[dict[str, Any]] = []
            occupied_rects = image_rects + table_rects
            for region in vector_regions:
                rect = region["rect"]
                if _overlaps_figure_region(rect, occupied_rects):
                    continue
                vector_figures.append({
                    "kind": "vector_figure",
                    "rect": rect,
                    **_render_vector_figure(page, rect),
                })

            page_data.append({
                "page_number": idx + 1,
                "width": float(width), "height": float(height),
                "text_blocks": text_blocks, "tables": tables, "images": images,
                "vector_figures": vector_figures,
            })
        doc.close()

        # ---------------- 按页整理阅读顺序 ----------------
        items: list[dict[str, Any]] = []
        for page in page_data:
            width = page["width"]
            height = page["height"]
            text_blocks = [
                b for b in page["text_blocks"]
                if not self._is_noise(b["text"], b["rect"], height, edge_counter)
            ]

            # 栏目判定
            n_left = sum(1 for b in text_blocks if (b["rect"][0] + b["rect"][2]) / 2 < width / 2
                         and (b["rect"][2] - b["rect"][0]) <= width * 0.62)
            n_right = sum(1 for b in text_blocks if (b["rect"][0] + b["rect"][2]) / 2 >= width / 2
                          and (b["rect"][2] - b["rect"][0]) <= width * 0.62)
            sizes = sorted(b["font_size"] for b in text_blocks if b["font_size"] > 0)
            page_med = float(median(sizes)) if sizes else 10.0
            # BUG-01：首页有显著大标题时按单栏（y）排序，避免作者块把标题/摘要
            # 推后，也避免全宽页脚被错误排到最前。
            title_page = idx == 0 and sizes and max(sizes) >= page_med * 1.3
            two_col = width > 380 and n_left >= 2 and n_right >= 2 and not title_page

            page_items: list[dict[str, Any]] = []
            for b in text_blocks:
                page_items.append(dict(b))
            for t in page["tables"]:
                page_items.append(dict(t))
            for im in page["images"]:
                page_items.append(dict(im))
            for vf in page["vector_figures"]:
                page_items.append(dict(vf))

            if two_col:
                # BUG-01：通栏块只在所属垂直带内排最前，不再统一压到全页顶部。
                fulls = [
                    it for it in page_items
                    if (it["rect"][2] - it["rect"][0]) > width * 0.62
                ]
                fulls.sort(key=lambda it: (it["rect"][1], it["rect"][0]))
                full_index = {id(it): pos for pos, it in enumerate(fulls)}
                for it in page_items:
                    x0, y0, x1, y1 = it["rect"]
                    if id(it) in full_index:
                        band = full_index[id(it)] + 1
                        it["sort_key"] = (band, 0, y0, x0)
                    else:
                        band = sum(
                            1 for f in fulls if f["rect"][1] < y0 - 0.1
                        )
                        col = 0 if (x0 + x1) / 2 < width / 2 else 1
                        it["sort_key"] = (band, 1 + col, y0, x0)
            else:
                for it in page_items:
                    x0, y0, x1, y1 = it["rect"]
                    it["sort_key"] = (0, y0, x0)
            page_items.sort(key=lambda it: it["sort_key"])
            # 真实论文的文本层常把同一段拆成多行/多片；先按几何相邻合并成段落
            page_items = self._merge_fragments(page_items, width)
            for it in page_items:
                it["page_number"] = page["page_number"]
                it["page_width"] = width
                it["page_height"] = height
                items.append(it)

        # ---------------- 标题来源与首页噪声识别（CR-001） ----------------
        xmp_title = _extract_xmp_dc_title(xml_metadata)
        page1_text = "\n".join(
            it["text"] for it in items
            if it["kind"] == "text" and it["page_number"] == 1
        )
        arxiv_id, doi = _extract_arxiv_doi(page1_text)

        body_size = self._body_font_size(items)
        title_index = None
        best = -1.0
        for i, it in enumerate(items):
            if it["kind"] != "text" or it["page_number"] != 1:
                continue
            candidate = _clean_title_candidate(it["text"])
            if candidate is None:
                continue
            if it["font_size"] > best:
                best = it["font_size"]
                title_index = i

        title = None
        title_source = "none"
        page1_title = items[title_index]["text"] if title_index is not None else None
        for candidate, source in (
            (xmp_title, "xmp_dc_title"),
            (info_title, "pdf_info_title"),
            (page1_title, "page1_block"),
        ):
            cleaned = _clean_title_candidate(candidate)
            if cleaned is not None:
                title = cleaned
                title_source = source
                break

        # BUG-04/BUG-05：首页作者区识别；作者/机构/邮箱/arXiv/版权/会议行
        # 从阅读流与目录中移除，并尽量填充 authors。
        authors: list[dict[str, str]] = []
        front_matter_exclude: set[int] = set()
        for i, it in enumerate(items):
            if it["kind"] != "text" or it["page_number"] != 1:
                continue
            if i == title_index:
                continue
            text = it["text"]
            if text.lower().strip(":：") == "abstract":
                continue
            if not _is_front_matter_noise(text):
                continue
            front_matter_exclude.add(i)
            head = EMAIL_RE.sub(" ", text)
            head = re.split(
                r"(?:Google|University|Institute|Department|Research|Brain|Laboratory)",
                head, maxsplit=1,
            )[0]
            head = head.replace("∗", " ").replace("†", " ").replace("‡", " ").strip(" ,.;")
            m = re.match(
                r"^([A-ZŁ][A-Za-z.'’\-]+(?:\s+[A-ZŁ][A-Za-z.'’\-]+){1,3})", head
            )
            if not m:
                continue
            name = m.group(1).strip()
            if name.lower() in {
                "provided proper", "scholarly works", "work performed",
                "equal contribution", "listing order",
            }:
                continue
            affiliation = ""
            aff_match = re.search(
                r"(Google Brain|Google Research|University of Toronto|"
                r"Microsoft Research|DeepMind|Google)",
                text,
            )
            if aff_match:
                affiliation = aff_match.group(1)
            if not any(a["name"] == name for a in authors):
                authors.append({"name": name, "affiliation": affiliation})

        abstract: str | None = None
        keywords: list[str] = []

        # ---------------- 分类与章节 ----------------
        sections: list[ParsedSection] = []
        section_map: dict[str, int] = {}
        blocks: list[ParsedBlock] = []
        figures: list[ParsedFigure] = []
        current_section_key: str | None = None
        front_section_key = ""
        sections.append(ParsedSection(
            section_key=front_section_key, title=None, level=1,
            order_index=0, page_start=1, page_end=page_data[-1]["page_number"],
        ))
        section_map[front_section_key] = 0
        current_section_key = front_section_key
        references_mode = False
        reference_entries: list[dict[str, Any]] = []
        reference_page: int | None = None
        reference_bbox: BBox | None = None
        reference_section_key: str | None = None
        block_index = 0
        abstract_section_key: str | None = None
        abstract_parts: list[str] = []

        def add_section(key: str, title_text: str | None, level: int, page: int) -> None:
            nonlocal current_section_key
            if key in section_map:
                key = f"{key}#{len(sections)}"
            section_map[key] = len(sections)
            sections.append(ParsedSection(
                section_key=key, title=title_text, level=level,
                order_index=len(sections), page_start=page, page_end=page,
            ))
            current_section_key = key

        def flush_reference() -> None:
            """把参考模式内累积的文本按“页→栏→y→x”重排后合并（CR-002/E2）。"""
            nonlocal block_index, reference_entries, reference_page
            nonlocal reference_bbox, reference_section_key
            if not reference_entries:
                return
            def ref_key(e: dict[str, Any]) -> tuple:
                width = e["width"] or 1
                is_full = (e["x1"] - e["x0"]) > width * 0.62
                fulls = [
                    f for f in reference_entries
                    if f["page"] == e["page"]
                    and (f["x1"] - f["x0"]) > (f["width"] or 1) * 0.62
                ]
                if is_full:
                    idx = sum(
                        1 for f in fulls
                        if (f["y0"], f["x0"]) < (e["y0"], e["x0"])
                    )
                    return (e["page"], idx + 1, 0, e["y0"], e["x0"])
                band = sum(1 for f in fulls if f["y0"] < e["y0"] - 0.1)
                col = 0 if (e["x0"] + e["x1"]) / 2 < width / 2 else 1
                return (e["page"], band, 1 + col, e["y0"], e["x0"])

            entries = sorted(reference_entries, key=ref_key)
            lines: list[str] = []
            for entry in entries:
                lines.extend(entry["lines"])
            text = "\n".join(lines).strip()
            if text:
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="reference", text=text,
                    page_number=reference_page, bbox=reference_bbox,
                    section_key=reference_section_key or current_section_key,
                    extra={"font_size": body_size},
                ))
                block_index += 1
            reference_entries = []
            reference_page = None
            reference_bbox = None
            reference_section_key = None

        for i, it in enumerate(items):
            page_no = it["page_number"]
            if i in front_matter_exclude:
                continue
            if it["kind"] == "vector_figure":
                # 矢量图整图：figure 块 raw_text 为空；渲染成功为
                # fallback_page_crop，失败为 unavailable（前端回退原页）。
                bbox = self._bbox(it["rect"], it["page_height"])
                anchor_block_index = block_index
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="figure", text="",
                    page_number=page_no, bbox=bbox, section_key=current_section_key,
                    extra={"width_px": it["width"], "height_px": it["height"],
                           "extraction_source": "vector_region"},
                ))
                block_index += 1
                figures.append(ParsedFigure(
                    anchor_order_index=anchor_block_index,
                    caption_order_index=None,
                    page_number=page_no,
                    bbox=bbox,
                    label=None,
                    image_bytes=it["bytes"],
                    mime_type=it["mime"],
                    width=it["width"],
                    height=it["height"],
                    sha256=it["sha256"],
                    extraction_source="vector_region",
                    extraction_status=it["status"],
                ))
                continue
            if it["kind"] == "image":
                x0, y0, x1, y1 = it["rect"]
                bbox = self._bbox(it["rect"], it["page_height"])
                anchor_block_index = block_index
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="figure", text="",
                    page_number=page_no, bbox=bbox, section_key=current_section_key,
                    extra={"width_px": it["width"], "height_px": it["height"]},
                ))
                block_index += 1
                # 图注在后处理中关联；先记录原始信息
                figures.append(ParsedFigure(
                    anchor_order_index=anchor_block_index,
                    caption_order_index=None,
                    page_number=page_no,
                    bbox=bbox,
                    label=None,
                    image_bytes=it["bytes"],
                    mime_type=it["mime"],
                    width=it["width"],
                    height=it["height"],
                    sha256=it["sha256"],
                    extraction_source="embedded_image",
                    extraction_status=it["status"],
                ))
                continue

            if it["kind"] == "table":
                rows = it["rows"]
                reliable = bool(it.get("reliable", True))
                table_data = {
                    "rows": [[{"text": c, "rowspan": 1, "colspan": 1} for c in row]
                             for row in rows],
                    "caption": "",
                    "reliable": reliable,
                }
                if not reliable:
                    table_data["note"] = (
                        "表格结构自动提取可能不完整，请参考原始 PDF 页面"
                    )
                text = it.get("markdown") or " ".join(" | ".join(r) for r in rows)
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="table", text=text,
                    page_number=page_no, bbox=self._bbox(it["rect"], it["page_height"]),
                    section_key=current_section_key, table_data=table_data,
                ))
                block_index += 1
                continue

            text = it["text"]
            bbox = self._bbox(it["rect"], it["page_height"])

            # 标题块（文档标题本身只标记 heading，不新建章节）
            if i == title_index:
                blocks.append(ParsedBlock(
                    order_index=block_index, block_type="heading", text=text,
                    page_number=page_no, bbox=bbox, section_key=current_section_key,
                    extra={"document_title": True, "font_size": it["font_size"]},
                ))
                block_index += 1
                continue

            # CR-002：参考模式内的一切文本都并入同一 reference 段；
            # 只有“大字号且非引用条目样式”的章节标题才结束参考模式。
            if references_mode:
                if _is_reference_terminator(text, it["font_size"], body_size):
                    flush_reference()
                    references_mode = False
                    # 继续走下面的正常标题/章节分类
                else:
                    if reference_page is None:
                        reference_page = page_no
                        reference_bbox = bbox
                        reference_section_key = current_section_key
                    x0, y0, x1, y1 = it["rect"]
                    reference_entries.append({
                        "page": page_no,
                        "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "width": it.get("page_width") or 0,
                        "lines": list(it.get("lines") or [text]),
                    })
                    continue

            caption_match = _caption_match(text)
            is_heading, level, number = _headingish(
                text, it["font_size"], body_size, it["bold"]
            )
            if caption_match and len(text) <= 400:
                block_type = "caption"
                sections_current = current_section_key
            elif is_heading:
                block_type = "heading"
                key = number or text.lower().strip(":：").replace(" ", "-")
                title_text = text
                lowered_heading = text.lower().strip(":：")
                # “Abstract” 单独记录，供摘要提取
                if lowered_heading == "abstract":
                    abstract_section_key = key
                if lowered_heading in REFERENCE_HEADINGS:
                    # 进入参考模式；标题块保留英文、skip_translation
                    references_mode = True
                    reference_entries = []
                    reference_page = None
                    reference_bbox = None
                    reference_section_key = None
                add_section(key, title_text, level, page_no)
                sections_current = current_section_key
            elif _looks_like_formula(text):
                block_type = "formula"
                sections_current = current_section_key
            elif re.match(r"^([-•·▪◦]|\d+[.)])\s+", text):
                block_type = "list"
                sections_current = current_section_key
            else:
                block_type = "paragraph"
                sections_current = current_section_key

            extra = {"font_size": it["font_size"]}
            if block_type == "heading" and text.lower().strip(":：") in REFERENCE_HEADINGS:
                # CR-002 / CR-003：References 标题不翻译、不进入词汇
                extra["skip_translation"] = True
            # 纯标点/符号块不送翻译（模型对这类块容易返回 failed 或漏项）
            if block_type in ("heading", "paragraph", "caption", "list", "footnote") \
                    and not re.search(r"[A-Za-z]", text):
                extra["skip_translation"] = True
            # 图表可视化里的散落单词/短公式碎片：不当作可译段落
            stripped = text.strip()
            if (
                block_type == "paragraph"
                and len(stripped) < 20
                and not stripped.endswith((".", "!", "?", "。", "；", "："))
            ):
                extra["skip_translation"] = True
            blocks.append(ParsedBlock(
                order_index=block_index, block_type=block_type, text=text,
                page_number=page_no, bbox=bbox, section_key=sections_current,
                extra=extra,
            ))
            block_index += 1

        # 文末仍在参考模式：把剩余内容合并为一个 reference 块
        if references_mode:
            flush_reference()

        # ---------------- 图注与图片关联 ----------------
        caption_blocks = [b for b in blocks if b.block_type == "caption"]
        used_captions: set[int] = set()
        new_figures: list[ParsedFigure] = []
        for fig in figures:
            anchor = next((b for b in blocks if b.order_index == fig.anchor_order_index), None)
            if anchor is None:
                continue
            best_caption = None
            best_dist = 1e9
            for cap in caption_blocks:
                if cap.page_number != fig.page_number or cap.text.lower().startswith("table"):
                    continue
                # 同一图注块只能绑定一张图（DB 有唯一约束）；子图共享图注时只给第一张
                if cap.order_index in used_captions:
                    continue
                # 以页面 bbox 顶部坐标近似比较：figure bbox y2（上）与 caption y2
                if anchor.bbox and cap.bbox:
                    # 图注通常在图下方：caption 顶部低于图片底部
                    cap_top = cap.bbox.y2
                    fig_bottom = anchor.bbox.y1
                    if cap_top <= fig_bottom + 5:
                        dist = fig_bottom - cap_top
                    else:
                        dist = cap_top - fig_bottom
                    if dist < best_dist and dist <= 160:
                        best_dist = dist
                        best_caption = cap
            label = None
            if best_caption is not None:
                used_captions.add(best_caption.order_index)
                m = CAPTION_RE.match(best_caption.text)
                if m:
                    label = f"{m.group(1).rstrip('.')} {m.group(2)}"
            new_figures.append(ParsedFigure(
                anchor_order_index=fig.anchor_order_index,
                caption_order_index=best_caption.order_index if best_caption else None,
                page_number=fig.page_number, bbox=fig.bbox, label=label,
                image_bytes=fig.image_bytes, mime_type=fig.mime_type,
                width=fig.width, height=fig.height, sha256=fig.sha256,
                extraction_source=fig.extraction_source,
                extraction_status=fig.extraction_status,
            ))
        figures = new_figures

        # ---------------- 表注与表格相邻（BUG-07） ----------------
        block_by_order = {b.order_index: b for b in blocks}
        table_captions: list[tuple[ParsedBlock, Any]] = []
        for block in blocks:
            if block.block_type != "caption":
                continue
            match = _caption_match(block.text)
            if match and match.group(1).lower().startswith("table"):
                table_captions.append((block, match))
        for table in [b for b in blocks if b.block_type == "table"]:
            best_caption = None
            best_dist = 1e9
            for caption, _match in table_captions:
                if caption.page_number != table.page_number:
                    continue
                if table.bbox and caption.bbox:
                    dist = abs(caption.bbox.y2 - table.bbox.y2) + abs(
                        caption.bbox.x1 - table.bbox.x1
                    ) * 0.1
                else:
                    dist = abs(caption.order_index - table.order_index)
                if dist < best_dist:
                    best_dist = dist
                    best_caption = caption
            if best_caption is None:
                continue
            if table.table_data is not None:
                table.table_data["caption"] = best_caption.text
            # 表注在表格上方且中间隔了其它块：把表格换到表注下一块
            if best_caption.order_index < table.order_index:
                next_block = block_by_order.get(best_caption.order_index + 1)
                if (
                    next_block is not None
                    and next_block.order_index != table.order_index
                    and next_block.block_type not in ("figure", "caption")
                ):
                    new_table = replace(table, order_index=next_block.order_index)
                    new_next = replace(next_block, order_index=table.order_index)
                    for idx, block in enumerate(blocks):
                        if block is table:
                            blocks[idx] = new_table
                        elif block is next_block:
                            blocks[idx] = new_next
                    block_by_order[new_table.order_index] = new_table
                    block_by_order[new_next.order_index] = new_next
                    table = new_table
        blocks.sort(key=lambda b: b.order_index)

        # ---------------- 摘要 / 关键词 ----------------
        if abstract_section_key is not None and abstract_section_key in section_map:
            abs_idx = section_map[abstract_section_key]
            abs_key = [k for k, v in section_map.items() if v == abs_idx][0]
            abstract_parts = [
                b.text for b in blocks
                if b.section_key == abs_key and b.block_type in ("paragraph", "list")
            ]
            if abstract_parts:
                abstract = normalize_text(" ".join(abstract_parts))
        else:
            # 无 Abstract 标题：取 "Abstract" 开头的段落
            for b in blocks:
                if b.block_type == "paragraph" and b.text.lower().startswith("abstract"):
                    abstract = normalize_text(b.text[len("abstract"):].lstrip(":： "))
                    break
        for b in blocks:
            if b.block_type in ("paragraph", "heading"):
                m = re.match(r"^(keywords?|index terms)\s*[:：]\s*(.+)$", b.text, re.I)
                if m:
                    keywords = [k.strip() for k in re.split(r"[;；,，]", m.group(2)) if k.strip()]
                    break

        # ---------------- 章节页码收尾 ----------------
        section_list = sorted(sections, key=lambda s: s.order_index)
        fixed_sections: list[ParsedSection] = []
        for pos, sec in enumerate(section_list):
            page_start = sec.page_start
            page_end = page_data[-1]["page_number"]
            if pos + 1 < len(section_list) and section_list[pos + 1].page_start is not None:
                page_end = max(page_start or 1, section_list[pos + 1].page_start - 1)
            fixed_sections.append(ParsedSection(
                section_key=sec.section_key, title=sec.title, level=sec.level,
                order_index=sec.order_index, page_start=page_start, page_end=page_end,
            ))
        # BUG-04：无标题的 front section 不进入目录（目录应从 Abstract 开始）
        fixed_sections = [
            sec for sec in fixed_sections
            if sec.title is not None or sec.section_key not in (None, "")
        ]

        metadata = {
            "page_sizes": [
                {"page": p["page_number"], "width": p["width"], "height": p["height"]}
                for p in page_data
            ],
            "body_font_size": body_size,
            "title_block_index": title_index,
            "title_source": title_source,
            # CR-003：被排除的图表内部文字区域，供验收审计
            "excluded_text_regions": excluded_regions,
        }
        if arxiv_id:
            metadata["arxiv_id"] = arxiv_id
        if doi:
            metadata["doi"] = doi
        return ParsedDocument(
            title=title, authors=authors, abstract=abstract, keywords=keywords,
            page_count=page_count, sections=fixed_sections, blocks=blocks,
            figures=figures, parser_name=self.name, parser_version=self.version,
            metadata=metadata,
        )

    # ---------------- 辅助 ----------------
    @staticmethod
    def _merge_fragments(items: list[dict[str, Any]], page_width: float) -> list[dict[str, Any]]:
        """把同一栏内垂直相邻的文本碎片合并成段落。

        真实 PDF 的文本层可能把一段话拆成单词/行级 text block；
        若不合并，翻译批次会出现大量单字块，模型容易漏项或合并，
        导致 block_id 集合校验失败（JSON_INVALID）。
        每个原始片段保留在 lines 中，参考段可据此恢复换行。
        """
        # BUG-03：先按几何把公式与跨栏碎片聚成完整表达式，再做段落合并。
        items = _merge_formula_clusters(items, page_width)
        text_items = [it for it in items if it["kind"] == "text"]
        if not text_items:
            return items
        sizes = sorted(it["font_size"] for it in text_items if it["font_size"] > 0)
        body = float(median(sizes)) if sizes else 10.0

        def mergeable(a: dict, b: dict) -> bool:
            ta, tb = a["text"], b["text"]
            if _caption_match(ta) or _caption_match(tb):
                return False
            # BUG-03：公式碎片（√ d k、) V (1)、i , KW K 等）需要与相邻
            # 公式/数学碎片重组；公式与普通正文仍然禁止混合。
            a_form = _looks_like_formula(ta)
            b_form = _looks_like_formula(tb)
            formula_pair = False
            if a_form or b_form:
                a_math = _looks_like_math_fragment(ta)
                b_math = _looks_like_math_fragment(tb)
                if not (
                    (a_form and (b_form or b_math))
                    or (b_form and a_math)
                ):
                    return False
                # 公式可能横跨页面中线，或被拆成左右两片；
                # 公式对不再要求同栏，只需垂直相邻（下面单独判断）。
                formula_pair = True
            # 引用条目单独成行，避免把多条参考文献挤进一块
            if REFERENCE_ENTRY_RE.match(ta) or REFERENCE_ENTRY_RE.match(tb):
                return False
            fa, fb = a["font_size"], b["font_size"]
            # 标题/大字号不参与合并
            if max(fa, fb) > body * 1.15:
                return False
            if abs(fa - fb) > max(1.5, 0.15 * max(fa, fb)):
                return False
            ax0, ay0, ax1, ay1 = a["rect"]
            bx0, by0, bx1, by1 = b["rect"]
            wa, wb = ax1 - ax0, bx1 - bx0
            if not formula_pair:
                # 通栏块与栏内块不混合合并
                if (wa > page_width * 0.6) != (wb > page_width * 0.6):
                    return False
                if wa <= page_width * 0.6 and wb <= page_width * 0.6:
                    same_side = ((ax0 + ax1) / 2 < page_width / 2) == (
                        (bx0 + bx1) / 2 < page_width / 2
                    )
                    if not same_side:
                        return False
                # 水平不相交时要求左边界接近（换行后缩进/对齐）
                if bx1 <= ax0 or bx0 >= ax1:
                    if abs(bx0 - ax0) > max(24, 0.25 * page_width):
                        return False
            line = max(fa, fb, 8.0)
            gap = by0 - ay1
            # 行距足够小才视为同一段；公式碎片常上下重叠，只限制下方间距
            if formula_pair:
                if gap > 0.55 * line:
                    return False
            elif gap < -0.8 * line or gap > 0.55 * line:
                return False
            return True

        def merge_into(a: dict, b: dict) -> None:
            a_lines = a.get("lines")
            if a_lines is None:
                a_lines = [a["text"]]
            left = a["text"].rstrip()
            right = b["text"].lstrip()
            if left.endswith("-") and right[:1].islower():
                a["text"] = left[:-1] + right
            else:
                a["text"] = f"{left} {right}"
            ax0, ay0, ax1, ay1 = a["rect"]
            bx0, by0, bx1, by1 = b["rect"]
            a["rect"] = (min(ax0, bx0), min(ay0, by0), max(ax1, bx1), max(ay1, by1))
            a["font_size"] = max(a["font_size"], b["font_size"])
            a["bold"] = bool(a["bold"] or b["bold"])
            b_lines = b.get("lines") or [b["text"]]
            a["lines"] = list(a_lines) + list(b_lines)

        merged: list[dict[str, Any]] = []
        for it in items:
            if it["kind"] != "text" or not merged or merged[-1]["kind"] != "text":
                merged.append(dict(it))
                continue
            prev = merged[-1]
            if mergeable(prev, it):
                merge_into(prev, it)
            else:
                merged.append(dict(it))
        return merged

    @staticmethod
    def _body_font_size(items: list[dict[str, Any]]) -> float:
        sizes = [it["font_size"] for it in items
                 if it["kind"] == "text" and it["font_size"] > 0]
        if not sizes:
            return 10.0
        return float(median(sizes))

    @staticmethod
    def _bbox(rect: tuple[float, float, float, float], page_height: float) -> BBox:
        x0, y0, x1, y1 = rect
        # PyMuPDF 坐标系原点左上；数据库契约要求原点左下
        return BBox(x1=round(x0, 3), y1=round(page_height - y1, 3),
                    x2=round(x1, 3), y2=round(page_height - y0, 3))

    @staticmethod
    def _is_noise(text: str, rect: tuple[float, float, float, float],
                  page_height: float, edge_counter: dict[str, int]) -> bool:
        stripped = text.strip()
        if not stripped:
            return True
        if re.fullmatch(r"\d{1,4}", stripped):
            return True
        x0, y0, x1, y1 = rect
        if y0 < page_height * 0.1 and re.search(r"\b\d+ of \d+\s*$", stripped):
            return True
        at_edge = y0 < page_height * 0.05 or y1 > page_height * 0.95
        if at_edge and len(stripped) < 80 and edge_counter.get(text, 0) >= 2:
            return True
        return False

    @staticmethod
    def _inside(rect: tuple[float, float, float, float],
                container: tuple[float, float, float, float]) -> bool:
        cx = (rect[0] + rect[2]) / 2
        cy = (rect[1] + rect[3]) / 2
        return container[0] <= cx <= container[2] and container[1] <= cy <= container[3]
