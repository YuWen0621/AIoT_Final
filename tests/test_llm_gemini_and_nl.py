"""第三階段測試：Google Gemini Client、自然語言解析、主播摘要、多輪問答與退回機制。"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, time, timedelta
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pwa.clients.llm_client import GeminiLLMClient, MockLLMClient  # noqa: E402
from pwa.clients.mock_env_provider import TW_TZ, get_demo_scenarios  # noqa: E402
from pwa.config import AppConfig, DEFAULT_GEMINI_MODEL  # noqa: E402
from pwa.llm.explainer import GroundedExplainer  # noqa: E402
from pwa.llm.verifier import FidelityVerifier  # noqa: E402
from pwa.parsing.itinerary_parser import TAIPEI_TZ, parse_natural_language  # noqa: E402
from pwa.pipeline import run_itinerary_pipeline  # noqa: E402
from pwa.storage.memory_store import get_preset_profiles  # noqa: E402


def _gemini_ok_response(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [{"text": text}],
                    }
                }
            ]
        },
    )


class GeminiAndNaturalLanguageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 18, 21, 0, tzinfo=TAIPEI_TZ)
        self.presets = get_preset_profiles()
        self.cfg_gemini = AppConfig(
            data_mode="mock",
            llm_provider="gemini",
            llm_api_key="test-gemini-key-placeholder",
            llm_model="",
        )

    def test_default_model_comes_from_central_config_and_can_be_overridden(self) -> None:
        client_default = GeminiLLMClient(config=self.cfg_gemini)
        self.assertEqual(client_default.model_name, DEFAULT_GEMINI_MODEL)

        cfg_override = AppConfig(
            llm_provider="gemini",
            llm_api_key="test-gemini-key-placeholder",
            llm_model="gemini-custom-lite",
        )
        client_override = GeminiLLMClient(config=cfg_override)
        self.assertEqual(client_override.model_name, "gemini-custom-lite")

    def test_nl_parsing_with_gemini_and_ambiguity_confirmation(self) -> None:
        tomorrow_str = (self.now.date() + timedelta(days=1)).isoformat()
        fake_segments = [
            {
                "place_name": "臺中市南區",
                "date": tomorrow_str,
                "start_time": "09:00",
                "end_time": None,
                "activity_type": "上課",
                "outdoor_exposure_level": "moderate",
                "ambiguous_fields": ["結束時間"],
            },
            {
                "place_name": "彰化縣彰化市",
                "date": tomorrow_str,
                "start_time": "14:00",
                "end_time": "17:00",
                "activity_type": "逛街",
                "outdoor_exposure_level": "moderate",
                "ambiguous_fields": [],
            },
            {
                "place_name": "臺中市",
                "date": tomorrow_str,
                "start_time": "19:00",
                "end_time": None,
                "activity_type": "吃飯",
                "outdoor_exposure_level": "low",
                "ambiguous_fields": ["地點", "結束時間"],
            },
        ]

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertIn("x-goog-api-key", request.headers)
            return _gemini_ok_response(json.dumps(fake_segments, ensure_ascii=False))

        client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        res = parse_natural_language(
            "明天早上九點到臺中市南區上課，下午兩點到五點去彰化市逛街，晚上七點回臺中吃飯。",
            llm_client=client,
            reference_now=self.now,
        )
        self.assertEqual(res.provider, "gemini")
        self.assertFalse(res.is_fallback)
        self.assertEqual(len(res.drafts), 3)

        # 未指定結束時間時不得捏造，必須保持 None 並要求確認
        self.assertIsNone(res.drafts[0].end_time)
        self.assertTrue(res.drafts[0].needs_confirmation)
        self.assertIn("結束時間", res.drafts[0].ambiguous_fields)

        self.assertEqual(res.drafts[1].start_time.hour, 14)
        self.assertEqual(res.drafts[1].end_time.hour, 17)
        self.assertTrue(res.drafts[2].needs_confirmation)

    def test_nl_parsing_mock_and_gemini_failure_fallback(self) -> None:
        # 1) Mock 離線中文解析也能拆出多站與待確認欄位
        mock_res = parse_natural_language(
            "明天早上九點到臺中市南區上課，下午兩點到五點去彰化市逛街，晚上七點回臺中吃飯。",
            llm_client=MockLLMClient(),
            reference_now=self.now,
        )
        self.assertEqual(mock_res.provider, "mock")
        self.assertEqual(len(mock_res.drafts), 3)
        self.assertIsNone(mock_res.drafts[0].end_time)
        self.assertEqual(mock_res.drafts[1].start_time.hour, 14)
        self.assertEqual(mock_res.drafts[1].end_time.hour, 17)

        # 2) Gemini 逾時或失敗時自動退回離線草稿並附警示
        def fail_handler(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout")

        client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(fail_handler)),
        )
        fb_res = parse_natural_language("明天上午九點去臺北市大安區上課", llm_client=client, reference_now=self.now)
        self.assertTrue(fb_res.is_fallback)
        self.assertEqual(fb_res.provider, "fallback")
        self.assertTrue(len(fb_res.warnings) >= 1)
        self.assertEqual(len(fb_res.drafts), 1)

    def test_gemini_anchor_summary_and_multiturn_qa(self) -> None:
        captured_bodies: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            captured_bodies.append(body)
            # 根據 prompt 回覆符合資料的繁體中文
            if "請產出簡潔實用的行前提醒" in body["contents"][-1]["parts"][0]["text"]:
                return _gemini_ok_response(
                    "目前是依據模擬展示資料為您播報：臺北與高雄今天 AQI 達 118，請務必做好空品防護；"
                    "高雄午後紫外線也達危險級，請做好防曬與補水。以上均已附上資料限制說明供參考。"
                )
            # 第二輪追問
            if len(body["contents"]) >= 3:
                return _gemini_ok_response(
                    "延續剛剛的說明，因為高雄前鎮區的主要污染物為臭氧 O3，一般醫用口罩無法有效過濾臭氧，建議避免午後戶外劇烈運動。"
                )
            return _gemini_ok_response(
                "臺北市大安區的主要污染物是 PM2.5（AQI 118），建議配戴口罩；高雄市前鎮區則是臭氧 O3。"
            )

        client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        demo = get_demo_scenarios(datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ))[
            "same_aqi_different_pollutant"
        ]
        out = run_itinerary_pipeline(
            demo["segments"],
            self.presets["balanced_commuter"],
            data_mode="mock",
            llm_mode="gemini",
            now=datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ),
            config=self.cfg_gemini,
            llm_client=client,
        )
        assert out.presentation is not None and out.recommendation is not None
        exp = out.presentation.layer2_summary_explanation
        self.assertEqual(exp.provider, "gemini")
        self.assertFalse(exp.is_fallback)
        self.assertTrue(out.presentation.is_mock_data)  # Mock 環境資料不得變為真實資料

        # 多輪問答
        explainer = GroundedExplainer(llm_client=client)
        a1 = explainer.answer_question(out.recommendation, "這兩個地方的空品差在哪？")
        self.assertEqual(a1.provider, "gemini")
        a2 = explainer.answer_question(
            out.recommendation,
            "那高雄為什麼不能只戴一般口罩？",
            chat_history=[
                {"role": "user", "content": "這兩個地方的空品差在哪？"},
                {"role": "assistant", "content": a1.summary_text},
            ],
        )
        self.assertEqual(a2.provider, "gemini")
        self.assertIn("臭氧", a2.summary_text)
        self.assertEqual(len(captured_bodies[-1]["contents"]), 3)

    def test_verifier_and_quota_missing_key_fallback(self) -> None:
        demo = get_demo_scenarios(datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ))[
            "same_aqi_different_pollutant"
        ]
        # 1) 缺少 LLM_API_KEY 時，選擇 gemini 模式仍可安全退回結構化模板而不破壞規則結果
        cfg_no_llm_key = AppConfig(data_mode="mock", llm_provider="gemini", llm_api_key="")
        out_nokey = run_itinerary_pipeline(
            demo["segments"],
            self.presets["balanced_commuter"],
            data_mode="mock",
            llm_mode="gemini",
            now=datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ),
            config=cfg_no_llm_key,
        )
        assert out_nokey.presentation is not None
        self.assertTrue(out_nokey.presentation.layer2_summary_explanation.is_fallback)
        self.assertTrue(len(out_nokey.presentation.layer1_primary_actions) >= 1)

        # 2) Gemini 回傳 429 額度不足 -> 退回確定性模板
        def quota_handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})

        quota_client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(quota_handler)),
        )
        out_quota = run_itinerary_pipeline(
            demo["segments"],
            self.presets["balanced_commuter"],
            data_mode="mock",
            llm_mode="gemini",
            now=datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ),
            config=self.cfg_gemini,
            llm_client=quota_client,
        )
        assert out_quota.presentation is not None
        self.assertTrue(out_quota.presentation.layer2_summary_explanation.is_fallback)
        self.assertIn("額度", out_quota.presentation.layer2_summary_explanation.warnings[0])

        # 3) Gemini 捏造數值（例如把溫度改成 42°C 或宣稱官方即時連線）-> FidelityVerifier 攔截退回
        def hallucinate_handler(_req: httpx.Request) -> httpx.Response:
            return _gemini_ok_response(
                "中央氣象署官方即時連線顯示今天高達 42°C、AQI 999，但沒有任何資料限制。"
            )

        bad_client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(hallucinate_handler)),
        )
        out_bad = run_itinerary_pipeline(
            demo["segments"],
            self.presets["balanced_commuter"],
            data_mode="mock",
            llm_mode="gemini",
            now=datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ),
            config=self.cfg_gemini,
            llm_client=bad_client,
        )
        assert out_bad.presentation is not None
        bad_exp = out_bad.presentation.layer2_summary_explanation
        self.assertTrue(bad_exp.is_fallback)
        self.assertEqual(bad_exp.provider, "fallback")
        self.assertIn("請優先留意", bad_exp.summary_text)

    def test_qa_under_normal_weather_gives_distinct_practical_answers_and_allows_thresholds(self) -> None:
        # 構造所有指標皆正常（alerts 為空）的行程：24°C, PoP 10%, UVI 2, AQI 42
        from pwa.models import (
            AirQualitySnapshotData,
            DataSourceType,
            EnvironmentalSnapshot,
            ItinerarySegment,
            SourceMetadata,
            WeatherSnapshotData,
        )
        from pwa.rules.aggregator import TripAggregator
        from pwa.rules.engine import RuleEngine

        now = datetime(2026, 12, 18, 12, 0, tzinfo=TAIPEI_TZ)
        seg = ItinerarySegment(
            segment_id="seg-1",
            itinerary_id="itin-normal",
            place_name="臺南市東區",
            latitude=22.9897,
            longitude=120.2233,
            county="臺南市",
            township="東區",
            air_quality_area="雲嘉南",
            start_time=datetime(2026, 12, 18, 14, 0, tzinfo=TAIPEI_TZ),
            end_time=datetime(2026, 12, 18, 16, 0, tzinfo=TAIPEI_TZ),
            activity_type="散步逛街",
            outdoor_exposure_level="moderate",
        )
        snap = EnvironmentalSnapshot(
            segment_id="seg-1",
            weather_metadata=SourceMetadata(
                source_type=DataSourceType.CWA_TOWNSHIP_3D,
                source_name="中央氣象署",
                is_mock=False,
                spatial_reference="township",
                observed_or_forecast_time="2026-12-18 12:00 ~ 18:00",
                fetched_at=now,
            ),
            air_quality_metadata=SourceMetadata(
                source_type=DataSourceType.MOENV_REALTIME_STATION,
                source_name="環境部測站",
                is_mock=False,
                spatial_reference="station",
                observed_or_forecast_time="2026-12-18 12:00",
                fetched_at=now,
            ),
            weather=WeatherSnapshotData(
                temperature=24.0,
                apparent_temperature=24.5,
                humidity=65.0,
                precipitation_probability=10.0,
                uv_index=2.0,
                weather_description="晴時多雲",
            ),
            air_quality=AirQualitySnapshotData(
                aqi=42,
                major_pollutant=None,
                station_name="臺南測站",
                station_distance_km=2.1,
                air_quality_area="雲嘉南",
            ),
        )
        profile = self.presets["balanced_commuter"]
        dec = RuleEngine().evaluate(seg, snap, profile)
        self.assertEqual(dec.alerts, [])  # 正常氣候無警示
        rec = TripAggregator().aggregate("run-normal", "itin-normal", profile, [dec], [snap])

        # 1) 驗證 FidelityVerifier 允許合理門檻比較用語（如未達 30% 門檻），不會誤殺退回
        verifier = FidelityVerifier()
        reasonable_gemini_text = (
            "臺南市東區下午氣溫 24°C、濕度 65%，十分舒適，建議穿短袖或薄長袖即可（若怕冷低於 20°C 再加外套）。"
            "降雨機率僅 10%，未達 30% 帶傘門檻，暫時不需帶傘。"
        )
        self.assertTrue(verifier.verify(reasonable_gemini_text, rec, mode="qa").passed)

        # 但真正捏造氣象數值仍須被攔截
        fake_gemini_text = "臺南市東區下午氣溫高達 38°C，且降雨機率 85%。"
        self.assertFalse(verifier.verify(fake_gemini_text, rec, mode="qa").passed)

        # 2) 驗證備用／Mock 問答在正常天氣下，對不同問題產生差異化、具體生活建議且無制式開場
        explainer = GroundedExplainer(llm_client=MockLLMClient())
        ans_clothes = explainer.answer_question(rec, "建議穿什麼樣的衣服？", profile=profile).summary_text
        ans_rain = explainer.answer_question(rec, "這次出門需要帶傘嗎？", profile=profile).summary_text
        ans_outdoor = explainer.answer_question(rec, "下午適合進行戶外活動嗎？", profile=profile).summary_text
        ans_aq = explainer.answer_question(rec, "空氣品質對這次行程有什麼影響？", profile=profile).summary_text

        for txt in (ans_clothes, ans_rain, ans_outdoor, ans_aq):
            self.assertNotIn("以下依據本次行程的結構化分析紀錄為您說明", txt)
            self.assertNotIn("本站各項指標皆在舒適安全範圍內", txt)

        self.assertNotEqual(ans_clothes, ans_rain)
        self.assertNotEqual(ans_clothes, ans_outdoor)
        self.assertNotEqual(ans_rain, ans_outdoor)
        self.assertIn("24°C", ans_clothes)
        self.assertIn("10%", ans_rain)
        self.assertIn("適合", ans_outdoor)
        self.assertIn("42", ans_aq)

        # 3) 驗證 Gemini 正常回覆在正常天氣下也能直接通過且不退回
        def good_qa_handler(_req: httpx.Request) -> httpx.Response:
            return _gemini_ok_response(reasonable_gemini_text)

        gemini_qa_client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(good_qa_handler)),
        )
        gemini_ans = GroundedExplainer(llm_client=gemini_qa_client).answer_question(
            rec, "建議穿什麼樣的衣服？", profile=profile
        )
        self.assertFalse(gemini_ans.is_fallback)
        self.assertEqual(gemini_ans.provider, "gemini")
        self.assertIn("24°C", gemini_ans.summary_text)

    def test_relative_dates_preserved_even_without_start_time_and_across_clauses(self) -> None:
        today = self.now.date()
        tomorrow = today + timedelta(days=1)
        day_after = today + timedelta(days=2)
        three_days_after = today + timedelta(days=3)

        # 1) 離線／Mock 解析：明天、後天、大後天在缺少 start_time 時仍須保留正確 target_date，不退回今天
        for phrase, expected_date in [
            ("明天去臺北市大安區吃飯", tomorrow),
            ("後天到臺中市南區散步", day_after),
            ("大後天去花蓮縣花蓮市健行", three_days_after),
        ]:
            res = parse_natural_language(phrase, llm_client=MockLLMClient(), reference_now=self.now)
            self.assertEqual(len(res.drafts), 1)
            self.assertEqual(res.drafts[0].target_date, expected_date)
            self.assertIsNone(res.drafts[0].start_time)

        # 2) Gemini 回傳中，若第 2 站缺 start_time 且模型誤把 date 填成今天或 null，仍須正確沿用／校正為明天
        bad_date_from_llm = [
            {
                "place_name": "臺中市中區",
                "relative_day_keyword": "明天",
                "date": today.isoformat(),  # 模型故意算錯成今天，應由 relative_day_keyword 校正為明天
                "start_time": "08:00",
                "end_time": None,
                "activity_type": "回家",
                "outdoor_exposure_level": "moderate",
                "ambiguous_fields": ["結束時間"],
            },
            {
                "place_name": "屏東縣潮州鎮",
                "relative_day_keyword": None,
                "date": today.isoformat(),  # 第 2 站未寫時間且模型誤填成今天，應保留為明天
                "start_time": None,
                "end_time": None,
                "activity_type": "抵達",
                "outdoor_exposure_level": "low",
                "ambiguous_fields": ["開始時間", "結束時間"],
            },
        ]

        def handler(_req: httpx.Request) -> httpx.Response:
            return _gemini_ok_response(json.dumps(bad_date_from_llm, ensure_ascii=False))

        client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        gemini_res = parse_natural_language(
            "明天早上八點回臺中中區，之後抵達屏東潮州。",
            llm_client=client,
            reference_now=self.now,
        )
        self.assertEqual(len(gemini_res.drafts), 2)
        self.assertEqual(gemini_res.drafts[0].target_date, tomorrow)
        self.assertEqual(gemini_res.drafts[0].start_time.date(), tomorrow)
        self.assertEqual(gemini_res.drafts[1].target_date, tomorrow)
        self.assertIsNone(gemini_res.drafts[1].start_time)

        # 3) 多句混合不同相對日期（今天 + 後天 + 大後天，且後段無 start_time）
        mixed_llm = [
            {
                "place_name": "臺北市中正區",
                "relative_day_keyword": "今天",
                "date": today.isoformat(),
                "start_time": "10:00",
                "end_time": "12:00",
                "activity_type": "開會",
                "outdoor_exposure_level": "low",
                "ambiguous_fields": [],
            },
            {
                "place_name": "臺南市東區",
                "relative_day_keyword": "後天",
                "date": tomorrow.isoformat(),  # 模型故意算錯一天，應由「後天」校正為 today+2
                "start_time": None,
                "end_time": None,
                "activity_type": "散步",
                "outdoor_exposure_level": "moderate",
                "ambiguous_fields": ["開始時間", "結束時間"],
            },
            {
                "place_name": "花蓮縣花蓮市",
                "relative_day_keyword": "大後天",
                "date": None,
                "start_time": None,
                "end_time": None,
                "activity_type": "旅遊",
                "outdoor_exposure_level": "high",
                "ambiguous_fields": ["開始時間", "結束時間"],
            },
        ]

        def mixed_handler(_req: httpx.Request) -> httpx.Response:
            return _gemini_ok_response(json.dumps(mixed_llm, ensure_ascii=False))

        mixed_client = GeminiLLMClient(
            config=self.cfg_gemini,
            http_client=httpx.Client(transport=httpx.MockTransport(mixed_handler)),
        )
        mixed_res = parse_natural_language(
            "今天十點在臺北中正區開會，後天去臺南東區散步，大後天去花蓮市旅遊。",
            llm_client=mixed_client,
            reference_now=self.now,
        )
        self.assertEqual(mixed_res.drafts[0].target_date, today)
        self.assertEqual(mixed_res.drafts[1].target_date, day_after)
        self.assertEqual(mixed_res.drafts[2].target_date, three_days_after)


if __name__ == "__main__":
    unittest.main()
