"""翻译与 LLM 端口抽象（契约 2.3）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class TranslationBlock:
    block_id: str
    block_type: str
    protected_text: str


@dataclass(frozen=True)
class TermRef:
    placeholder: str
    term_en: str
    category: str


@dataclass(frozen=True)
class TranslationRequest:
    paper_title: str
    section_title: str | None
    prev_tail: str | None
    blocks: list[TranslationBlock]
    term_table: list[TermRef]
    target_language: str
    style: str


@dataclass(frozen=True)
class TranslationBlockResult:
    block_id: str
    translated_text: str
    status: Literal["success", "failed"]
    error_code: str | None = None


@dataclass(frozen=True)
class TranslationBatchResult:
    results: list[TranslationBlockResult]


class TranslationProvider(Protocol):
    name: str
    model: str
    prompt_version: str

    def translate_batch(self, request: TranslationRequest) -> TranslationBatchResult: ...


class LlmClient(Protocol):
    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> str: ...
