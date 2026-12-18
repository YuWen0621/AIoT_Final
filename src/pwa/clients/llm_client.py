"""模組 2 & 9 共用 LLM Client 介面與 Google Gemini / Mock 實作。"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from pwa.config import AppConfig, DEFAULT_GEMINI_MODEL, MAX_LLM_HISTORY_TURNS, get_config

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class LLMError(RuntimeError):
    """LLM 呼叫或回應解析失敗時拋出。"""


class LLMMissingKeyError(LLMError):
    """未設定 LLM_API_KEY 時拋出。"""


class LLMQuotaError(LLMError):
    """API 額度不足或觸發速率限制（429）時拋出。"""


class LLMTimeoutError(LLMError):
    """API 連線逾時時拋出。"""


class LLMClient(Protocol):
    """統一 LLM 呼叫介面。"""

    provider_name: str
    model_name: str

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        """產生文字回應。"""

    def generate_json(self, system_prompt: str, user_prompt: str) -> Any:
        """產生並解析 JSON 結構化回應。"""


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", text, flags=re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


class GeminiLLMClient:
    """Google Gemini API 客戶端（透過 REST v1beta 串接，不洩漏任何 API Key）。"""

    provider_name = "gemini"

    def __init__(
        self,
        config: AppConfig | None = None,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.config = config or get_config()
        self.model_name = self.config.llm_model.strip() or DEFAULT_GEMINI_MODEL
        self._external_client = http_client
        self.timeout_seconds = timeout_seconds

    def _build_contents(
        self,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        if history:
            # 僅送出最近 N 輪對話至 LLM，降低 token 消耗與提示注入累積風險
            recent_history = history[-(MAX_LLM_HISTORY_TURNS * 2) :]
            for turn in recent_history:
                role = "model" if turn.get("role") == "assistant" else "user"
                text = (turn.get("content") or "").strip()
                if text:
                    contents.append({"role": role, "parts": [{"text": text}]})
        contents.append({"role": "user", "parts": [{"text": user_prompt}]})
        return contents

    def _invoke(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        history: list[dict[str, str]] | None = None,
        expect_json: bool = False,
    ) -> str:
        if not self.config.has_llm_key:
            raise LLMMissingKeyError("未設定 LLM_API_KEY，無法呼叫 Google Gemini API。")

        url = f"{GEMINI_API_BASE}/{self.model_name}:generateContent"
        headers = {
            "x-goog-api-key": self.config.llm_api_key,
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": self._build_contents(user_prompt, history=history),
        }
        if expect_json:
            body["generationConfig"] = {"responseMimeType": "application/json"}

        try:
            if self._external_client is not None:
                resp = self._external_client.post(url, headers=headers, json=body)
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("Google Gemini API 連線逾時，已啟用確定性退回保護。") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Google Gemini API 連線失敗：{type(exc).__name__}") from exc

        if resp.status_code in {401, 403}:
            raise LLMError("Google Gemini API 金鑰無效或權限不足，請檢查 .env 中的 LLM_API_KEY。")
        if resp.status_code == 429:
            raise LLMQuotaError("Google Gemini API 已達免費額度或速率限制（429），已自動退回。")
        if resp.status_code == 404:
            raise LLMError(
                f"找不到指定的 Gemini 模型（{self.model_name}），請確認 .env 中的 LLM_MODEL 設定。"
            )
        if resp.status_code >= 400:
            raise LLMError(f"Google Gemini API 回傳錯誤狀態碼 {resp.status_code}。")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise LLMError("Google Gemini API 回傳非有效 JSON 格式。") from exc

        candidates = payload.get("candidates") or []
        if not candidates:
            prompt_fb = payload.get("promptFeedback") or {}
            block_reason = prompt_fb.get("blockReason")
            if block_reason:
                raise LLMError(f"Gemini 回應受限（{block_reason}）。")
            raise LLMError("Google Gemini API 未回傳任何可用候選內容。")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
        combined = "\n".join(texts).strip()
        if not combined:
            raise LLMError("Google Gemini API 回應內容為空。")
        return combined

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        return self._invoke(system_prompt, user_prompt, history=history, expect_json=False)

    def generate_json(self, system_prompt: str, user_prompt: str) -> Any:
        raw = self._invoke(system_prompt, user_prompt, expect_json=True)
        cleaned = _strip_json_fences(raw)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise LLMError("Google Gemini API 未回傳合法的 JSON 結構。") from exc


class MockLLMClient:
    """離線與展示用 Mock LLM Client。"""

    provider_name = "mock"
    model_name = "mock-deterministic"

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        return ""

    def generate_json(self, system_prompt: str, user_prompt: str) -> Any:
        return []


def build_llm_client(
    provider: str | None = None,
    config: AppConfig | None = None,
) -> LLMClient:
    """依設定建立 Gemini 或 Mock LLM Client。"""
    cfg = config or get_config()
    selected = (provider or cfg.llm_provider or "mock").strip().lower()
    if selected == "gemini":
        return GeminiLLMClient(config=cfg)
    return MockLLMClient()
