"""模組 2 & 9 共用 LLM Client 介面與 Google Gemini / Mock 實作。"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from typing import Any, Callable, Protocol

import httpx

from pwa.config import (
    AppConfig,
    DEFAULT_GEMINI_MODEL,
    GEMINI_RATE_WINDOW_SECONDS,
    GEMINI_RPM_LIMIT,
    MAX_LLM_HISTORY_TURNS,
    get_config,
)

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


class SlidingWindowRateLimiter:
    """跨 Session 共用、執行緒安全的滑動視窗頻率限制器。"""

    def __init__(
        self,
        max_requests: int = GEMINI_RPM_LIMIT,
        window_seconds: float = GEMINI_RATE_WINDOW_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._timestamps: deque[float] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()

    def acquire(self) -> tuple[bool, float]:
        """嘗試取得一次實際 HTTP 請求額度；回傳 (是否允許, 建議等待秒數)。"""
        with self._lock:
            now = self._clock()
            self._prune(now)
            if len(self._timestamps) >= self.max_requests:
                oldest = self._timestamps[0]
                retry_after = max(1.0, self.window_seconds - (now - oldest))
                return False, retry_after
            self._timestamps.append(now)
            return True, 0.0

    def remaining(self) -> int:
        with self._lock:
            self._prune(self._clock())
            return max(0, self.max_requests - len(self._timestamps))

    def reset(self) -> None:
        with self._lock:
            self._timestamps.clear()


_SHARED_LIMITER_LOCK = threading.Lock()
_SHARED_GEMINI_RATE_LIMITER: SlidingWindowRateLimiter | None = None


def get_shared_gemini_rate_limiter() -> SlidingWindowRateLimiter:
    """取得跨 Streamlit Session 共用的 Gemini RPM 頻率限制器（12 次 / 60 秒）。"""
    global _SHARED_GEMINI_RATE_LIMITER
    with _SHARED_LIMITER_LOCK:
        if _SHARED_GEMINI_RATE_LIMITER is None:
            _SHARED_GEMINI_RATE_LIMITER = SlidingWindowRateLimiter(
                max_requests=GEMINI_RPM_LIMIT,
                window_seconds=GEMINI_RATE_WINDOW_SECONDS,
            )
        return _SHARED_GEMINI_RATE_LIMITER


class GeminiLLMClient:
    """Google Gemini API 客戶端（透過 REST v1beta 串接，不洩漏任何 API Key）。"""

    provider_name = "gemini"

    def __init__(
        self,
        config: AppConfig | None = None,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 20.0,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        max_transient_retries: int = 1,
        retry_delay_seconds: float = 0.25,
    ) -> None:
        self.config = config or get_config()
        self.model_name = self.config.llm_model.strip() or DEFAULT_GEMINI_MODEL
        self._external_client = http_client
        self.timeout_seconds = timeout_seconds
        self.rate_limiter = rate_limiter or get_shared_gemini_rate_limiter()
        self.max_transient_retries = max(0, min(2, int(max_transient_retries)))
        self.retry_delay_seconds = max(0.0, float(retry_delay_seconds))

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

        resp: httpx.Response | None = None
        total_attempts = 1 + self.max_transient_retries
        for attempt in range(total_attempts):
            allowed, retry_after = self.rate_limiter.acquire()
            if not allowed:
                wait_sec = max(1, int(round(retry_after)))
                raise LLMQuotaError(
                    f"目前 AI 助理每分鐘請求次數已達上限，請稍候約 {wait_sec} 秒後再試，系統已自動提供離線規則建議。"
                )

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

            if resp.status_code == 503 and attempt < total_attempts - 1:
                if self.retry_delay_seconds > 0:
                    time.sleep(self.retry_delay_seconds)
                continue
            break

        assert resp is not None
        if resp.status_code in {401, 403}:
            raise LLMError("Google Gemini API 金鑰無效或權限不足，請檢查 .env 中的 LLM_API_KEY。")
        if resp.status_code == 429:
            raise LLMQuotaError("Google Gemini API 已達免費額度或速率限制（429），已自動退回。")
        if resp.status_code == 503:
            raise LLMError("Google Gemini 服務目前暫時忙碌（503），已自動改用離線保護模式。")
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
