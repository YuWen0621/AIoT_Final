"""回歸測試：跨 Session Gemini 頻率限制、503/429/逾時退回與 Streamlit 鎖定／頁面狀態恢復。"""

from __future__ import annotations

import json
import os
import sys
import time as time_mod
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pwa.clients.llm_client import (  # noqa: E402
    GeminiLLMClient,
    LLMError,
    LLMQuotaError,
    SlidingWindowRateLimiter,
    get_shared_gemini_rate_limiter,
)
from pwa.clients.mock_env_provider import TW_TZ  # noqa: E402
from pwa.config import AppConfig, GEMINI_RPM_LIMIT, IN_FLIGHT_STALE_SECONDS  # noqa: E402
from pwa.llm.explainer import GroundedExplainer  # noqa: E402
from pwa.parsing.itinerary_parser import parse_natural_language  # noqa: E402
from pwa.pipeline import run_itinerary_pipeline  # noqa: E402
from pwa.storage.memory_store import get_preset_profiles  # noqa: E402


def _gemini_ok_json(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{"text": text}]}}]},
    )


class RateLimitAndLockTests(unittest.TestCase):
    def setUp(self) -> None:
        get_shared_gemini_rate_limiter().reset()
        self.fake_key = "AIzaSyFakeUnitTestKey1234567890"
        self.cfg = AppConfig(llm_provider="gemini", llm_api_key=self.fake_key)

    def tearDown(self) -> None:
        get_shared_gemini_rate_limiter().reset()

    def test_cross_session_thread_safe_rate_limit_12_rpm_and_recovery(self) -> None:
        fake_now = [1000.0]
        limiter = SlidingWindowRateLimiter(
            max_requests=GEMINI_RPM_LIMIT,
            window_seconds=60.0,
            clock=lambda: fake_now[0],
        )
        http_calls = [0]

        def handler(_request: httpx.Request) -> httpx.Response:
            http_calls[0] += 1
            return _gemini_ok_json("ok")

        # 模擬 4 個不同 Session 的 GeminiLLMClient 併發送出 16 次請求
        def worker(idx: int) -> str:
            client = GeminiLLMClient(
                config=self.cfg,
                http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                rate_limiter=limiter,
            )
            try:
                return client.generate_text("system", f"q-{idx}")
            except LLMQuotaError:
                return "rate_limited"

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(worker, range(16)))

        self.assertEqual(results.count("ok"), 12)
        self.assertEqual(results.count("rate_limited"), 4)
        self.assertEqual(http_calls[0], 12)

        # 第 17 次立即呼叫同樣不應發送實際 HTTP 請求
        extra_client = GeminiLLMClient(
            config=self.cfg,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            rate_limiter=limiter,
        )
        with self.assertRaises(LLMQuotaError):
            extra_client.generate_text("system", "q-17")
        self.assertEqual(http_calls[0], 12)

        # 跨過 60 秒滑動視窗後，跨 Session 請求可正常恢復
        fake_now[0] += 61.0
        self.assertEqual(extra_client.generate_text("system", "after-window"), "ok")
        self.assertEqual(http_calls[0], 13)

    def test_503_429_timeout_bounded_retries_and_fallback_recovery(self) -> None:
        now = datetime.now(TW_TZ)
        limiter = SlidingWindowRateLimiter(max_requests=12, window_seconds=60.0)
        attempts = [0]
        mode = ["503"]

        def handler(_request: httpx.Request) -> httpx.Response:
            attempts[0] += 1
            if mode[0] == "503":
                return httpx.Response(503, json={"error": {"code": 503}})
            if mode[0] == "429":
                return httpx.Response(429, json={"error": {"code": 429}})
            if mode[0] == "timeout":
                raise httpx.ReadTimeout("timed out")
            return _gemini_ok_json(
                json.dumps(
                    [
                        {
                            "place_name": "臺北市大安區",
                            "date": now.date().isoformat(),
                            "start_time": "09:00",
                            "end_time": "11:00",
                            "activity_type": "上課",
                            "outdoor_exposure_level": "low",
                            "ambiguous_fields": [],
                        }
                    ],
                    ensure_ascii=False,
                )
            )

        llm = GeminiLLMClient(
            config=self.cfg,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            rate_limiter=limiter,
            max_transient_retries=1,
            retry_delay_seconds=0.0,
        )

        # 503 僅允許最多 1 次重試（合計 2 次 HTTP 請求），並觸發離線草稿退回
        parsed_503 = parse_natural_language(
            "明天早上九點到十一點在臺北市大安區上課",
            llm_client=llm,
            reference_now=now,
        )
        self.assertEqual(attempts[0], 2)
        self.assertTrue(parsed_503.is_fallback)
        self.assertTrue(any("503" in w for w in parsed_503.warnings))
        self.assertEqual(limiter.remaining(), 10)

        # 429 與逾時皆不重試（各僅 1 次 HTTP），且可正常退回
        mode[0] = "429"
        with self.assertRaises(LLMQuotaError):
            llm.generate_text("sys", "hi")
        self.assertEqual(attempts[0], 3)

        mode[0] = "timeout"
        with self.assertRaises(LLMError):
            llm.generate_text("sys", "hi")
        self.assertEqual(attempts[0], 4)

        # 服務恢復後立即成功
        mode[0] = "ok"
        parsed_ok = parse_natural_language(
            "今天早上九點到十一點在臺北市大安區上課",
            llm_client=llm,
            reference_now=now,
        )
        self.assertFalse(parsed_ok.is_fallback)
        self.assertEqual(attempts[0], 5)
        self.assertEqual(len(parsed_ok.drafts), 1)

        # 頻率上限不影響 Mock/官方環境與規則引擎運作
        presets = get_preset_profiles()
        out = run_itinerary_pipeline(
            raw_segments=[
                {
                    "place_name": "臺北市大安區",
                    "start_time": datetime.combine(now.date(), datetime.min.time().replace(hour=9), tzinfo=TW_TZ),
                    "end_time": datetime.combine(now.date(), datetime.min.time().replace(hour=11), tzinfo=TW_TZ),
                    "activity_type": "上課",
                    "outdoor_exposure_level": "low",
                }
            ],
            profile=presets["balanced_commuter"],
            data_mode="mock",
            llm_mode="mock",
            now=now,
        )
        self.assertIsNotNone(out.recommendation)

    def test_streamlit_rapid_triple_clicks_stale_lock_recovery_and_isolation(self) -> None:
        with patch.dict(os.environ, {"PWA_UI_TEST_MOCK": "1"}):
            at = AppTest.from_file(str(PROJECT_ROOT / "app" / "streamlit_app.py"), default_timeout=20)
            at.run()
            self.assertEqual(at.session_state["step"], "create")

            # 使用範例 2（起訖時間完整）建立並進入出門指南
            at.button(key="sample_btn_1").click().run()
            self.assertEqual(at.session_state["step"], "confirm")
            at.button(key="btn_confirm_and_analyze").click().run()
            self.assertEqual(at.session_state["step"], "guide")

            # 1) 驗證已遺留的逾時請求鎖會自動回收，不致永久鎖死
            at.session_state["in_flight_locks"] = {
                "qa": ("stale-tok", time_mod.monotonic() - (IN_FLIGHT_STALE_SECONDS + 2.0))
            }
            at.button(key="quick_ask_0").click().run()
            self.assertEqual(len(at.session_state["qa_history"]), 2)
            self.assertNotIn("qa", at.session_state["in_flight_locks"])

            expected_qa_notice = (
                "請等待回應完成，不要連續點按快捷提問或發送訊息，請稍後再重新點按快捷提問或發送訊息。"
            )

            # 2) 驗證連續點擊三次（冷卻期間內）只會成功送出第 1 次、顯示友善提示，且不破壞狀態或鎖死
            for _ in range(3):
                at.button(key="quick_ask_1").click().run()
            self.assertEqual(len(at.session_state["qa_history"]), 2)
            self.assertNotIn("qa", at.session_state["in_flight_locks"])
            self.assertTrue(any(expected_qa_notice in info.value for info in at.info))

            # 3) 模擬 QA 正在處理中：提示文字不含倒數秒數，但無關的修改行程按鈕仍完全不受阻擋
            at.session_state["in_flight_locks"] = {"qa": ("active-tok", time_mod.monotonic())}
            at.button(key="quick_ask_0").click().run()
            self.assertTrue(any(expected_qa_notice in info.value for info in at.info))

            # 切換到修改行程仍可正常進入（未被 QA 鎖阻擋）
            at.button(key="btn_edit_trip").click().run()
            self.assertEqual(at.session_state["step"], "confirm")
            at.button(key="btn_cancel_draft").click().run()
            self.assertEqual(at.session_state["step"], "guide")

            # 4) 模擬等待超過 3 秒後重新提問，可順利完成
            at.session_state["in_flight_locks"] = {}
            at.session_state["cooldown_timestamps"]["qa"] = time_mod.monotonic() - 4.0
            at.button(key="quick_ask_1").click().run()
            self.assertEqual(len(at.session_state["qa_history"]), 4)
            self.assertFalse(at.exception)

    def test_streamlit_503_fallback_and_repeated_page_returns_clean_state(self) -> None:
        http_calls = [0]
        return_503 = [True]

        def fake_handler(_request: httpx.Request) -> httpx.Response:
            http_calls[0] += 1
            if return_503[0]:
                return httpx.Response(503, json={"error": {"code": 503}})
            today_str = datetime.now(TW_TZ).date().isoformat()
            return _gemini_ok_json(
                json.dumps(
                    [
                        {
                            "place_name": "臺北市大安區",
                            "date": today_str,
                            "start_time": "09:00",
                            "end_time": "11:00",
                            "activity_type": "上課",
                            "outdoor_exposure_level": "low",
                            "ambiguous_fields": [],
                        }
                    ],
                    ensure_ascii=False,
                )
            )

        mock_transport = httpx.MockTransport(fake_handler)
        limiter = SlidingWindowRateLimiter(max_requests=12, window_seconds=60.0)

        def fake_build_llm_client(provider: str = "gemini", config=None):
            return GeminiLLMClient(
                config=AppConfig(llm_provider="gemini", llm_api_key=self.fake_key),
                http_client=httpx.Client(transport=mock_transport),
                rate_limiter=limiter,
                max_transient_retries=1,
                retry_delay_seconds=0.0,
            )

        with (
            patch.dict(os.environ, {"PWA_UI_TEST_MOCK": "0"}),
            patch("pwa.clients.llm_client.build_llm_client", side_effect=fake_build_llm_client),
        ):
            at = AppTest.from_file(str(PROJECT_ROOT / "app" / "streamlit_app.py"), default_timeout=20)
            at.run()

            # 輸入自然語言並遇 Gemini 503（應僅呼叫 2 次 HTTP 後退回離線草稿並進入確認頁）
            at.text_area(key="nl_input").input("今天早上九點到十一點在臺北市大安區上課").run()
            at.button(key="btn_build_nl").click().run()

            self.assertEqual(http_calls[0], 2)
            self.assertEqual(at.session_state["step"], "confirm")
            self.assertIsNone(at.session_state["nl_error"])
            self.assertTrue(any("503" in w.value for w in at.warning))

            # 反覆返回建立行程頁面、清空輸入與切換頁面，不應再呼叫 API 也不得殘留 503 警告
            for _ in range(3):
                at.button(key="btn_back_create").click().run()
                self.assertEqual(at.session_state["step"], "create")
                at.text_area(key="nl_input").input("").run()
                self.assertEqual(len(at.warning), 0)
                self.assertIsNone(at.session_state["nl_error"])
                self.assertIsNone(at.session_state["confirm_notice"])
                self.assertEqual(http_calls[0], 2)

                # 來回切換手動建立頁再返回首頁，同樣不應觸發 API 或殘留錯誤
                at.button(key="btn_go_manual").click().run()
                self.assertEqual(at.session_state["step"], "confirm")
                self.assertEqual(http_calls[0], 2)

            at.button(key="btn_back_create").click().run()
            self.assertEqual(len(at.warning), 0)

            # Gemini 恢復正常並過冷卻後重新送出可立即成功
            return_503[0] = False
            at.session_state["cooldown_timestamps"]["nl"] = time_mod.monotonic() - 4.0
            at.text_area(key="nl_input").input("今天早上九點到十一點在臺北市大安區上課").run()
            at.button(key="btn_build_nl").click().run()

            self.assertEqual(http_calls[0], 3)
            self.assertEqual(at.session_state["step"], "confirm")
            self.assertIsNone(at.session_state["confirm_notice"])
            self.assertNotIn("nl", at.session_state["in_flight_locks"])
            self.assertFalse(at.exception)


if __name__ == "__main__":
    unittest.main()
