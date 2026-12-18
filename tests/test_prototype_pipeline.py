"""第一階段模擬原型核心管線自動化測試（相容 unittest 與 pytest）。"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, time, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pwa.clients.mock_env_provider import TW_TZ, get_demo_scenarios  # noqa: E402
from pwa.llm.explainer import GroundedExplainer  # noqa: E402
from pwa.llm.verifier import FidelityVerifier  # noqa: E402
from pwa.models import (  # noqa: E402
    DataSourceType,
    ExplicitPreferences,
    OutdoorExposureLevel,
    QualityFlag,
)
from pwa.normalization.taiwan_geo import LocationOutOfScopeError, resolve_taiwan_location  # noqa: E402
from pwa.parsing.itinerary_parser import validate_form_segment  # noqa: E402
from pwa.pipeline import run_mock_itinerary_pipeline  # noqa: E402
from pwa.storage.memory_store import apply_preference_update, get_preset_profiles  # noqa: E402


class PrototypePipelineTests(unittest.TestCase):
    """涵蓋模組 2–10 之核心規格與第一階段原型驗證。"""

    def setUp(self) -> None:
        self.now = datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ)
        self.presets = get_preset_profiles()

    def test_taiwan_normalization_and_rejection(self) -> None:
        res = resolve_taiwan_location("台中市南區")
        self.assertEqual(res["county"], "臺中市")
        self.assertEqual(res["township"], "南區")
        self.assertEqual(res["air_quality_area"], "中部")

        with self.assertRaises(LocationOutOfScopeError):
            resolve_taiwan_location("日本東京新宿")

    def test_form_validation_rejects_invalid_timeframe(self) -> None:
        draft = validate_form_segment(
            {
                "place_name": "臺中市南區",
                "start_time": datetime(2026, 12, 18, 12, 0, tzinfo=TW_TZ),
                "end_time": datetime(2026, 12, 18, 10, 0, tzinfo=TW_TZ),
                "activity_type": "步行上課",
                "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
            }
        )
        self.assertTrue(len(draft.validation_errors) >= 1)

    def test_same_aqi_different_pollutants_produce_distinct_advice(self) -> None:
        demo = get_demo_scenarios(self.now)["same_aqi_different_pollutant"]
        profile = self.presets["balanced_commuter"]
        _drafts, rec, _view = run_mock_itinerary_pipeline(
            demo["segments"], profile, now=self.now
        )
        self.assertIsNotNone(rec)
        assert rec is not None
        self.assertTrue(rec.is_mock_data)

        taipei_dec, kaohsiung_dec = rec.segment_decisions
        taipei_aq = [a for a in taipei_dec.alerts if a.category.value == "air_quality"][0]
        kaohsiung_aq = [a for a in kaohsiung_dec.alerts if a.category.value == "air_quality"][0]

        self.assertEqual(taipei_aq.source_fields["aqi"], 118)
        self.assertEqual(kaohsiung_aq.source_fields["aqi"], 118)
        self.assertEqual(taipei_aq.source_fields["major_pollutant"], "PM2.5")
        self.assertEqual(kaohsiung_aq.source_fields["major_pollutant"], "O3")
        self.assertIn("口罩", taipei_aq.recommended_action)
        self.assertIn("臭氧", kaohsiung_aq.recommended_action)
        self.assertNotEqual(taipei_aq.recommended_action, kaohsiung_aq.recommended_action)

    def test_low_sensitivity_cannot_suppress_mandatory_health_alerts(self) -> None:
        # 使用極低敏感度預設使用者測試高 UV 與高 AQI 是否仍強制保留
        low_sens_profile = self.presets["cold_tolerant_rider"]
        demo = get_demo_scenarios(self.now)["same_aqi_different_pollutant"]
        _drafts, rec, _view = run_mock_itinerary_pipeline(
            demo["segments"], low_sens_profile, now=self.now
        )
        assert rec is not None
        mandatory_actions = [a for a in rec.summary_actions if a.is_mandatory_health]
        self.assertTrue(len(mandatory_actions) >= 2)
        categories = {a.category.value for a in mandatory_actions}
        self.assertIn("air_quality", categories)
        self.assertIn("uv", categories)

    def test_timeframe_switching_and_quality_flags(self) -> None:
        demo = get_demo_scenarios(self.now)["data_horizon_and_quality_flags"]
        profile = self.presets["balanced_commuter"]
        _drafts, rec, _view = run_mock_itinerary_pipeline(
            demo["segments"], profile, now=self.now
        )
        assert rec is not None
        snap_today, snap_tomorrow, snap_day3 = rec.snapshots

        # 第 1 站：埔里（今日測站距離 >15km + 資料過期 + 缺 UV）
        self.assertEqual(
            snap_today.air_quality_metadata.source_type, DataSourceType.MOENV_REALTIME_STATION
        )
        self.assertIn(QualityFlag.MISSING, snap_today.quality_flags)
        self.assertIn(QualityFlag.STALE, snap_today.quality_flags)
        self.assertIn(QualityFlag.SPATIALLY_COARSE, snap_today.quality_flags)

        # 第 2 站：隔日板橋（AQF_P_01 空品區預報）
        self.assertEqual(
            snap_tomorrow.air_quality_metadata.source_type, DataSourceType.MOENV_AQF_P_01
        )
        self.assertEqual(snap_tomorrow.air_quality_metadata.spatial_reference, "air-quality-area")

        # 第 3 站：3 天後花蓮（超出空品預報範圍 -> unavailable，但仍保有氣象建議）
        self.assertEqual(
            snap_day3.air_quality_metadata.source_type, DataSourceType.UNAVAILABLE
        )
        self.assertIn(QualityFlag.UNAVAILABLE, snap_day3.quality_flags)
        day3_dec = rec.segment_decisions[2]
        self.assertTrue(any(a.rule_id == "AQ_UNAVAILABLE_00" for a in day3_dec.alerts))

    def test_deterministic_reproducibility_and_preference_versioning(self) -> None:
        demo = get_demo_scenarios(self.now)["multi_stop_taichung_changhua"]
        profile = self.presets["balanced_commuter"]
        _, rec1, _ = run_mock_itinerary_pipeline(demo["segments"], profile, now=self.now)
        _, rec2, _ = run_mock_itinerary_pipeline(demo["segments"], profile, now=self.now)
        assert rec1 is not None and rec2 is not None
        self.assertEqual(
            [a.model_dump() for a in rec1.summary_actions],
            [a.model_dump() for a in rec2.summary_actions],
        )

        updated = apply_preference_update(
            profile,
            ExplicitPreferences(
                rain_tolerance="averse",
                sun_protection_priority="high",
                air_quality_alert_sensitivity="high",
                thermal_preference="balanced",
            ),
        )
        self.assertEqual(updated.confirmed_preference_version, 2)

    def test_fidelity_verifier_rejects_fabricated_aqi(self) -> None:
        demo = get_demo_scenarios(self.now)["same_aqi_different_pollutant"]
        _, rec, _ = run_mock_itinerary_pipeline(
            demo["segments"], self.presets["balanced_commuter"], now=self.now
        )
        assert rec is not None
        verifier = FidelityVerifier()
        bad = verifier.verify("今天各地 AQI: 999，紫外線很好不用防曬。", rec)
        self.assertFalse(bad.passed)
        self.assertTrue(len(bad.reasons) >= 1)

        explainer = GroundedExplainer()
        why = explainer.answer_why(rec, "為什麼高雄要這樣建議？")
        self.assertFalse(why.is_fallback)
        self.assertTrue(len(why.cited_rule_ids) >= 1)


if __name__ == "__main__":
    unittest.main()
