"""DeepSeek 适配器：通用 JSON 调用 + 学术翻译 Provider。

业务层只依赖 TranslationProvider / LlmClient 端口；
本文件是唯一直接接触 httpx 与 DeepSeek 请求格式的地方。
"""
from __future__ import annotations

import json
import logging
import math
import random
import time
from typing import Any

import httpx

from app.config import settings
from app.translators.base import (
    TranslationBatchResult, TranslationBlockResult, TranslationRequest,
)
from app.translators.prompts import (
    CATEGORY_LABELS, TRANSLATION_PROMPT_VERSION, TRANSLATION_SYSTEM_PROMPT,
    TRANSLATION_USER_TEMPLATE,
)

logger = logging.getLogger("paperlingo.deepseek")


class LlmError(Exception):
    """LLM 调用/解析错误；code 对应 job.error.code 或内部错误分类。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_json_lenient(text: str) -> Any:
    """解析模型 JSON：剥离代码围栏、提取首个平衡对象，禁止夹带文本。"""
    if text is None:
        raise LlmError("E_JSON", "空响应")
    raw = text.strip()
    if raw.startswith("```"):
        # 去掉 ```json ... ``` 围栏
        raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        if raw.rstrip().endswith("```"):
            raw = raw.rstrip()[:-3]
    start = raw.find("{")
    if start < 0:
        raise LlmError("E_JSON", "响应中没有 JSON 对象")
    depth = 0
    in_string = False
    escape = False
    end = -1
    for i in range(start, len(raw)):
        ch = raw[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        raise LlmError("E_JSON", "JSON 不完整")
    try:
        return json.loads(raw[start:end])
    except json.JSONDecodeError as exc:
        raise LlmError("E_JSON", f"JSON 解析失败: {exc.msg}")


class DeepSeekLlmClient:
    """DeepSeek Chat Completions（JSON mode）同步客户端。"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self.api_key = api_key or settings.deepseek_api_key
        self.base_url = (base_url or settings.deepseek_base).rstrip("/")
        self.model = model or settings.deepseek_model
        self.timeout = timeout or settings.deepseek_timeout_seconds
        # 最近一次调用的 token 用量，供服务层写入 TranslationSegment
        self.last_usage: dict[str, int] = {}

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=httpx.Timeout(self.timeout)) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions", headers=headers, json=payload
            )
        if resp.status_code == 401 or resp.status_code == 403:
            raise LlmError("E_AUTH", "DeepSeek 鉴权失败")
        if resp.status_code == 429:
            raise LlmError("E_RATE_LIMIT", "DeepSeek 限流")
        if resp.status_code >= 500:
            raise LlmError("E_SERVER", f"DeepSeek 服务端错误 {resp.status_code}")
        if resp.status_code >= 400:
            raise LlmError("E_SERVER", f"DeepSeek 请求失败 {resp.status_code}")
        try:
            return resp.json()
        except ValueError:
            raise LlmError("E_JSON", "DeepSeek 响应不是 JSON")

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> str:
        """带上限的退避重试：超时/429/5xx ≤3 次，空内容 ≤2 次。"""
        attempts = 0
        empty_attempts = 0
        while True:
            attempts += 1
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": temperature,
                "response_format": {"type": "json_object"},
                "stream": False,
            }
            if max_tokens:
                payload["max_tokens"] = max_tokens
            try:
                data = self._post(payload)
            except httpx.TimeoutException:
                if attempts >= 4:
                    raise LlmError("E_TIMEOUT", "DeepSeek 请求超时")
                self._backoff(attempts)
                continue
            except httpx.HTTPError as exc:
                if attempts >= 4:
                    raise LlmError("E_SERVER", f"网络错误: {type(exc).__name__}")
                self._backoff(attempts)
                continue
            except LlmError as exc:
                if exc.code in ("E_TIMEOUT", "E_RATE_LIMIT", "E_SERVER") and attempts < 4:
                    self._backoff(attempts)
                    continue
                raise

            usage = data.get("usage") or {}
            self.last_usage = {
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0),
            }
            choices = data.get("choices") or []
            content = ""
            if choices:
                content = (choices[0].get("message") or {}).get("content") or ""
            if not content.strip():
                empty_attempts += 1
                if empty_attempts >= 3:
                    raise LlmError("E_EMPTY", "DeepSeek 返回空内容")
                continue
            return content

    def complete_json_once(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> tuple[str, dict[str, int]]:
        """单次尝试（不重试）：供并发批处理在服务层控制退避与并发槽。

        成功返回 (content, usage)；429/5xx/超时转 LlmError，由调用方退避。
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens
        try:
            data = self._post(payload)
        except httpx.TimeoutException:
            raise LlmError("E_TIMEOUT", "DeepSeek 请求超时")
        except httpx.HTTPError as exc:
            raise LlmError("E_SERVER", f"网络错误: {type(exc).__name__}")
        usage = data.get("usage") or {}
        result_usage = {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        }
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = (choices[0].get("message") or {}).get("content") or ""
        if not content.strip():
            raise LlmError("E_EMPTY", "DeepSeek 返回空内容")
        return content, result_usage

    @staticmethod
    def _backoff(attempt: int) -> None:
        # 2s / 4s / 8s，±20% 抖动
        base = min(30.0, 2.0 ** attempt)
        time.sleep(base * random.uniform(0.8, 1.2))


class DeepSeekTranslationProvider:
    """学术翻译 Provider：构建提示词、解析与结构校验（占位符校验在服务层）。"""

    name = "deepseek"

    def __init__(self, client: DeepSeekLlmClient | None = None) -> None:
        self.client = client or DeepSeekLlmClient()
        self.model = self.client.model
        self.prompt_version = TRANSLATION_PROMPT_VERSION
        self.last_usage: dict[str, int] = {}

    def build_prompts(
        self, request: TranslationRequest
    ) -> tuple[str, str, int]:
        """构建 System/User Prompt 与 max_tokens（逐字提示词，不做改写）。"""
        term_lines = []
        for ref in request.term_table:
            label = CATEGORY_LABELS.get(ref.category, "其他")
            term_lines.append(f"- {ref.placeholder} = {ref.term_en}（类别：{label}）")
        term_table_text = "\n".join(term_lines) if term_lines else "无"
        blocks_json = json.dumps(
            [
                {
                    "block_id": b.block_id,
                    "block_type": b.block_type,
                    "text": b.protected_text,
                }
                for b in request.blocks
            ],
            ensure_ascii=False,
        )
        user_prompt = (
            TRANSLATION_USER_TEMPLATE
            .replace("{{paper_title}}", request.paper_title or "无")
            .replace("{{section_title}}", request.section_title or "无")
            .replace("{{prev_tail}}", request.prev_tail or "无")
            .replace("{{term_table}}", term_table_text)
            .replace("{{blocks_json}}", blocks_json)
        )
        estimated_input = sum(len(b.protected_text) for b in request.blocks) // 4
        max_tokens = min(8192, math.ceil(estimated_input * 2) + 256)
        return TRANSLATION_SYSTEM_PROMPT, user_prompt, max_tokens

    def parse_response(
        self, content: str, request: TranslationRequest
    ) -> TranslationBatchResult:
        """解析并做 S1–S4 结构校验（占位符校验在服务层）。"""
        data = parse_json_lenient(content)
        if not isinstance(data, dict) or set(data.keys()) != {"translations"}:
            raise LlmError("E_JSON", "响应字段不符合 Schema")
        items = data.get("translations")
        if not isinstance(items, list):
            raise LlmError("E_JSON", "translations 不是数组")

        expected_ids = [b.block_id for b in request.blocks]
        if len(items) != len(expected_ids):
            raise LlmError("E_BLOCK_MISMATCH", "返回块数与请求不一致")
        seen: set[str] = set()
        results: list[TranslationBlockResult] = []
        for item in items:
            if not isinstance(item, dict) or set(item.keys()) != {
                "block_id", "translated_text", "status"
            }:
                raise LlmError("E_JSON", "条目字段不符合 Schema")
            block_id = item.get("block_id")
            translated = item.get("translated_text")
            status = item.get("status")
            if not isinstance(block_id, str) or block_id not in expected_ids:
                raise LlmError("E_BLOCK_MISMATCH", "block_id 集合不一致")
            if block_id in seen:
                raise LlmError("E_BLOCK_MISMATCH", "block_id 重复")
            seen.add(block_id)
            if status not in ("success", "failed"):
                raise LlmError("E_JSON", "status 非法")
            if not isinstance(translated, str):
                raise LlmError("E_JSON", "translated_text 非字符串")
            error_code = None
            if status == "success" and not translated.strip():
                status = "failed"
                error_code = "E_EMPTY_TRANSLATION"
            if status == "failed":
                # S4：失败条目的译文必须为空，避免半成品入库
                translated = ""
            results.append(TranslationBlockResult(
                block_id=block_id, translated_text=translated, status=status,
                error_code=error_code,
            ))
        return TranslationBatchResult(results=results)

    def translate_batch(self, request: TranslationRequest) -> TranslationBatchResult:
        """同步路径（单块重译/串行回退）：客户端内部负责退避。"""
        system, user, max_tokens = self.build_prompts(request)
        content = self.client.complete_json(
            system_prompt=system, user_prompt=user,
            temperature=0.1, max_tokens=max_tokens,
        )
        self.last_usage = dict(self.client.last_usage)
        return self.parse_response(content, request)

    def translate_batch_once(
        self, request: TranslationRequest
    ) -> tuple[TranslationBatchResult, dict[str, int]]:
        """并发路径的单次尝试：不内部重试，退避由服务层在并发槽外完成。"""
        system, user, max_tokens = self.build_prompts(request)
        content, usage = self.client.complete_json_once(
            system_prompt=system, user_prompt=user,
            temperature=0.1, max_tokens=max_tokens,
        )
        self.last_usage = dict(usage)
        return self.parse_response(content, request), usage
