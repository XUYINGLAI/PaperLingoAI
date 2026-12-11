"""词汇筛选：停用词、A1–A2 基础词、专名排除、词形归并辅助。"""
from __future__ import annotations

import re

# 停用词（与 PROMPT-词汇提取 §6.2 示例一致）
STOPWORDS = {
    "the", "a", "an", "of", "and", "or", "to", "in", "on", "at", "for",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
    "being", "this", "that", "these", "those", "it", "its", "we", "our",
    "they", "their", "can", "may", "will", "would", "should", "not", "no",
    "but", "if", "then", "than", "so", "such", "very", "more", "most",
    "also", "has", "have", "had", "do", "does", "did", "which", "who",
    "what", "when", "where", "how", "all", "any", "each", "other", "into",
    "over", "under", "between", "during", "after", "before", "about",
}

# A1–A2 基础词（示意表；出现语境义时由模型 context_meaning 说明，这里只做保守拦截）
BASIC_WORDS = {
    "use", "show", "make", "get", "give", "take", "find", "work", "help",
    "need", "result", "method", "model", "data", "number", "large", "small",
    "good", "high", "low", "important", "possible", "different", "new",
    "old", "first", "last", "many", "much", "often", "usually", "one", "two",
    "three", "see", "like", "well", "way", "time", "part", "end", "name",
}


def normalize_word(word: str) -> str:
    return word.strip().lower()


def _term_hits_word(term: str, word: str) -> bool:
    """专名命中判断：单词相等，或短语包含，或整词边界匹配。"""
    t = term.strip().lower()
    w = word.strip().lower()
    if not t or not w:
        return False
    if t == w:
        return True
    if " " in t:
        return t in w
    return re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", w) is not None


def is_excluded_term(word: str, lemma: str, excluded_terms: list[str]) -> bool:
    """V-S4：word/lemma 不得命中专名清单（硬规则）。"""
    for term in excluded_terms:
        if _term_hits_word(term, word) or _term_hits_word(term, lemma):
            return True
    return False


def is_low_value(word: str, lemma: str) -> bool:
    """V-S8：停用词与 A1–A2 基础词（词形精确匹配）。"""
    w, l = normalize_word(word), normalize_word(lemma)
    return w in STOPWORDS or l in STOPWORDS or w in BASIC_WORDS or l in BASIC_WORDS


def map_category(prompt_category: str, pos: str) -> tuple[str, bool]:
    """提示词类别 → 数据库类别；返回 (category, is_technical)。"""
    if pos == "phrase":
        return "phrase", prompt_category == "technical"
    if prompt_category == "technical":
        return "technical", True
    if prompt_category == "general_academic":
        return "academic", False
    return "other", False
