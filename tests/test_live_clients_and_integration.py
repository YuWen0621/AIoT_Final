"""第二階段 CWA / MOENV 真實格式解析與 Live/Mock 雙模式整合測試。"""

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

from pwa.clients.cache import TTLCache  # noqa: E402
from pwa.clients.cwa_client import CWAClient, TW_TZ, parse_cwa_payload  # noqa: E402
from pwa.clients.moenv_client import (  # noqa: E402
    MOENVAPIError,
    MOENVClient,
    parse_aqf_p_01_records,
    parse_aqx_p_432_records,
)
from pwa.config import AppConfig  # noqa: E402
from pwa.models import DataSourceType, OutdoorExposureLevel, QualityFlag  # noqa: E402
from pwa.pipeline import LiveModeSetupError, run_itinerary_pipeline  # noqa: E402
from pwa.storage.memory_store import get_preset_profiles  # noqa: E402


def _make_cwa_payload(
    location_name: str,
    start_dt: datetime,
    end_dt: datetime,
    *,
    is_weekly: bool = False,
    temp: str = "29",
    rh: str = "72",
    pop: str = "60",
    uvi: str = "8",
    wx: str = "多雲午後短暫陣雨",
) -> dict:
    s_iso = start_dt.isoformat()
    e_iso = end_dt.isoformat()
    issue_iso = (start_dt - timedelta(hours=2)).isoformat()
    if is_weekly:
        elements = [
            {
                "ElementName": "平均溫度",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"Temperature": temp}]}],
            },
            {
                "ElementName": "平均相對濕度",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"RelativeHumidity": rh}]}],
            },
            {
                "ElementName": "12小時降雨機率",
                "Time": [
                    {
                        "StartTime": s_iso,
                        "EndTime": e_iso,
                        "ElementValue": [{"ProbabilityOfPrecipitation": pop}],
                    }
                ],
            },
            {
                "ElementName": "紫外線指數",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"UVIndex": uvi}]}],
            },
            {
                "ElementName": "天氣現象",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"Weather": wx}]}],
            },
        ]
    else:
        elements = [
            {
                "ElementName": "溫度",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"Temperature": temp}]}],
            },
            {
                "ElementName": "相對濕度",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"RelativeHumidity": rh}]}],
            },
            {
                "ElementName": "3小時降雨機率",
                "Time": [
                    {
                        "StartTime": s_iso,
                        "EndTime": e_iso,
                        "ElementValue": [{"ProbabilityOfPrecipitation": pop}],
                    }
                ],
            },
            {
                "ElementName": "天氣現象",
                "Time": [{"StartTime": s_iso, "EndTime": e_iso, "ElementValue": [{"Weather": wx}]}],
            },
        ]

    return {
        "success": "true",
        "records": {
            "Locations": [
                {
                    "DatasetInfo": {"IssueTime": issue_iso},
                    "Location": [
                        {
                            "LocationName": location_name,
                            "WeatherElement": elements,
                        }
                    ],
                }
            ]
        },
    }


class LiveClientsAndIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 18, 9, 0, tzinfo=TW_TZ)
        self.today = self.now.date()
        self.tomorrow = self.today + timedelta(days=1)
        self.day3 = self.today + timedelta(days=3)
        self.presets = get_preset_profiles()

    def _build_mock_clients(self, *, fail_cwa: bool = False, fail_moenv: bool = False):
        call_counts = {"cwa": 0, "moenv": 0}

        def cwa_handler(request: httpx.Request) -> httpx.Response:
            call_counts["cwa"] += 1
            if fail_cwa:
                return httpx.Response(503, json={"message": "CWA temporarily down"})
            path = request.url.path
            loc = request.url.params.get("LocationName", "")
            # 模擬桃園市鄉鎮端點查無資料，驗證自動退回 F-D0047-089 / 091 縣市資料集
            if path.endswith("F-D0047-005") or path.endswith("F-D0047-007"):
                return httpx.Response(200, json={"success": "true", "records": {"Locations": [{"Location": []}]}})
            if path.endswith("F-D0047-089") or path.endswith("F-D0047-073") or path.endswith("F-D0047-065"):
                payload = _make_cwa_payload(
                    loc,
                    datetime.combine(self.today, time(9, 0), tzinfo=TW_TZ),
                    datetime.combine(self.today, time(18, 0), tzinfo=TW_TZ),
                    is_weekly=False,
                    temp="30",
                    rh="78",
                    pop="75",
                )
                return httpx.Response(200, json=payload)
            # 1 週預報提供紫外線與第 2-7 天資料
            target_day = self.day3 if "花蓮" in loc else self.tomorrow
            if loc in {"南區", "桃園市"}:
                target_day = self.today
            payload = _make_cwa_payload(
                loc,
                datetime.combine(target_day, time(6, 0), tzinfo=TW_TZ),
                datetime.combine(target_day, time(18, 0), tzinfo=TW_TZ),
                is_weekly=True,
                temp="28",
                rh="70",
                pop="35",
                uvi="8",
            )
            return httpx.Response(200, json=payload)

        def moenv_handler(request: httpx.Request) -> httpx.Response:
            call_counts["moenv"] += 1
            if fail_moenv:
                return httpx.Response(500, json={"error": "MOENV error"})
            # 採用環境部 API v2 實際回傳之頂層 list 格式進行測試
            if "AQX_P_432" in request.url.path:
                return httpx.Response(
                    200,
                    json=[
                        {
                            "sitename": "忠明",
                            "county": "臺中市",
                            "aqi": "116",
                            "pollutant": "細懸浮微粒",
                            "status": "對敏感族群不健康",
                            "pm2.5": "41",
                            "o3": "35",
                            "publishtime": "2026-12-18 08:00",
                            "latitude": "24.1519",
                            "longitude": "120.6411",
                        },
                        {
                            "sitename": "桃園",
                            "county": "桃園市",
                            "aqi": "45",
                            "pollutant": "",
                            "status": "良好",
                            "pm2.5": "12",
                            "publishtime": "2026-12-18 08:00",
                            "latitude": "24.9954",
                            "longitude": "121.3042",
                        },
                    ],
                )
            return httpx.Response(
                200,
                json=[
                    {
                        "area": "中部",
                        "forecastdate": self.tomorrow.isoformat(),
                        "timeperiod": "整日",
                        "aqi": "110-125",
                        "majorpollutant": "臭氧八小時",
                        "publishtime": "2026-12-18 07:30",
                        "content": "明日中部擴散不佳",
                    },
                    {
                        "area": "高屏",
                        "forecastdate": self.tomorrow.isoformat(),
                        "timeperiod": "整日",
                        "aqi": "80-105",
                        "majorpollutant": "臭氧或細懸浮微粒",
                        "publishtime": "2026-12-18 07:30",
                    },
                ],
            )

        cfg = AppConfig(
            data_mode="live",
            cwa_api_key="test-cwa-key-placeholder",
            moenv_api_key="test-moenv-key-placeholder",
        )
        cwa_client = CWAClient(
            config=cfg,
            cache=TTLCache(),
            http_client=httpx.Client(transport=httpx.MockTransport(cwa_handler)),
        )
        moenv_client = MOENVClient(
            config=cfg,
            cache=TTLCache(),
            http_client=httpx.Client(transport=httpx.MockTransport(moenv_handler)),
        )
        return cfg, cwa_client, moenv_client, call_counts

    def test_live_mode_requires_api_keys_without_silent_mock_fallback(self) -> None:
        cfg_no_keys = AppConfig(data_mode="live", cwa_api_key="", moenv_api_key="")
        raw = [
            {
                "place_name": "臺中市南區",
                "start_time": datetime.combine(self.today, time(10, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.today, time(12, 0), tzinfo=TW_TZ),
                "activity_type": "步行上課",
                "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
            }
        ]
        with self.assertRaises(LiveModeSetupError) as ctx:
            run_itinerary_pipeline(
                raw, self.presets["balanced_commuter"], data_mode="live", now=self.now, config=cfg_no_keys
            )
        self.assertIn("CWA_API_KEY", str(ctx.exception))
        self.assertIn("MOENV_API_KEY", str(ctx.exception))

    def test_live_pipeline_multi_county_today_tomorrow_and_beyond_horizon(self) -> None:
        cfg, cwa, moenv, counts = self._build_mock_clients()
        raw = [
            # 今日臺中（鄉鎮端點 + 即時測站 PM2.5）
            {
                "place_name": "臺中市南區",
                "start_time": datetime.combine(self.today, time(10, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.today, time(12, 0), tzinfo=TW_TZ),
                "activity_type": "步行上課",
                "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
            },
            # 今日桃園（驗證退回 F-D0047-089/091 縣市端點）
            {
                "place_name": "桃園市桃園區",
                "start_time": datetime.combine(self.today, time(14, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.today, time(16, 0), tzinfo=TW_TZ),
                "activity_type": "戶外通勤",
                "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
            },
            # 明日彰化（驗證 AQF_P_01 區間 AQI 110-125 -> 保守 125 臭氧 O3）
            {
                "place_name": "彰化縣彰化市",
                "start_time": datetime.combine(self.tomorrow, time(13, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.tomorrow, time(16, 0), tzinfo=TW_TZ),
                "activity_type": "戶外活動",
                "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
            },
            # 第 3 天後花蓮（超出空品預報範圍 -> unavailable，但保留氣象預報）
            {
                "place_name": "花蓮縣花蓮市",
                "start_time": datetime.combine(self.day3, time(10, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.day3, time(12, 0), tzinfo=TW_TZ),
                "activity_type": "戶外健行",
                "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
            },
        ]

        out = run_itinerary_pipeline(
            raw,
            self.presets["balanced_commuter"],
            data_mode="live",
            now=self.now,
            config=cfg,
            cwa_client=cwa,
            moenv_client=moenv,
        )
        self.assertEqual(out.api_errors, [])
        assert out.recommendation is not None
        self.assertFalse(out.recommendation.is_mock_data)

        s_taichung, s_taoyuan, s_changhua, s_hualien = out.recommendation.snapshots
        self.assertFalse(s_taichung.weather_metadata.is_mock)
        self.assertEqual(s_taichung.weather.uv_index, 8.0)
        self.assertEqual(s_taichung.air_quality_metadata.source_type, DataSourceType.MOENV_REALTIME_STATION)
        self.assertEqual(s_taichung.air_quality.major_pollutant, "PM2.5")

        self.assertIn("F-D0047-089", s_taoyuan.weather_metadata.source_name)
        self.assertEqual(s_changhua.air_quality_metadata.source_type, DataSourceType.MOENV_AQF_P_01)
        self.assertEqual(s_changhua.air_quality.aqi, 125)
        self.assertEqual(s_changhua.air_quality.major_pollutant, "O3")

        self.assertEqual(s_hualien.air_quality_metadata.source_type, DataSourceType.UNAVAILABLE)
        self.assertIn(QualityFlag.UNAVAILABLE, s_hualien.quality_flags)
        self.assertIsNotNone(s_hualien.weather.temperature)

        # 驗證快取：重複執行相同地點查詢，MOENV 與 CWA 呼叫次數不增加
        prev_cwa, prev_moenv = counts["cwa"], counts["moenv"]
        run_itinerary_pipeline(
            raw,
            self.presets["sensitive_outdoor"],
            data_mode="live",
            now=self.now,
            config=cfg,
            cwa_client=cwa,
            moenv_client=moenv,
        )
        self.assertEqual(counts["cwa"], prev_cwa)
        self.assertEqual(counts["moenv"], prev_moenv)

    def test_same_live_data_different_preferences_yield_different_advice(self) -> None:
        cfg, cwa, moenv, _ = self._build_mock_clients()
        raw = [
            {
                "place_name": "彰化縣彰化市",
                "start_time": datetime.combine(self.tomorrow, time(13, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.tomorrow, time(15, 0), tzinfo=TW_TZ),
                "activity_type": "市區逛街",
                "outdoor_exposure_level": OutdoorExposureLevel.LOW,
            }
        ]
        out_sensitive = run_itinerary_pipeline(
            raw,
            self.presets["sensitive_outdoor"],
            data_mode="live",
            now=self.now,
            config=cfg,
            cwa_client=cwa,
            moenv_client=moenv,
        )
        out_tolerant = run_itinerary_pipeline(
            raw,
            self.presets["cold_tolerant_rider"],
            data_mode="live",
            now=self.now,
            config=cfg,
            cwa_client=cwa,
            moenv_client=moenv,
        )
        assert out_sensitive.recommendation and out_tolerant.recommendation
        rules_sensitive = {
            a.rule_id for a in out_sensitive.recommendation.segment_decisions[0].alerts
        }
        rules_tolerant = {
            a.rule_id for a in out_tolerant.recommendation.segment_decisions[0].alerts
        }
        # sensitive_outdoor 在 28°C & PoP 35% 會觸發 RAIN_PERSONALIZED_02 與 THERMAL_WARM_COMFORT_03
        self.assertIn("RAIN_PERSONALIZED_02", rules_sensitive)
        self.assertIn("THERMAL_WARM_COMFORT_03", rules_sensitive)
        self.assertNotIn("RAIN_PERSONALIZED_02", rules_tolerant)
        # 但強制健康防護（高 UVI & AQI > 100）兩者都不可移除
        self.assertIn("UV_CRITICAL_01", rules_tolerant)
        self.assertIn("AQ_O3_SPECIFIC_SENSITIVE_02", rules_tolerant)

    def test_live_api_failure_reports_error_and_never_uses_mock_data(self) -> None:
        cfg, cwa, moenv, _ = self._build_mock_clients(fail_cwa=True, fail_moenv=True)
        raw = [
            {
                "place_name": "臺中市南區",
                "start_time": datetime.combine(self.today, time(10, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(self.today, time(12, 0), tzinfo=TW_TZ),
                "activity_type": "步行上課",
                "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
            }
        ]
        out = run_itinerary_pipeline(
            raw,
            self.presets["balanced_commuter"],
            data_mode="live",
            now=self.now,
            config=cfg,
            cwa_client=cwa,
            moenv_client=moenv,
        )
        self.assertTrue(len(out.api_errors) >= 2)
        assert out.recommendation is not None
        self.assertFalse(out.recommendation.is_mock_data)
        snap = out.recommendation.snapshots[0]
        self.assertEqual(snap.weather_metadata.source_type, DataSourceType.UNAVAILABLE)
        self.assertEqual(snap.air_quality_metadata.source_type, DataSourceType.UNAVAILABLE)
        self.assertIn(QualityFlag.UNAVAILABLE, snap.quality_flags)

    def test_moenv_parsers_support_both_list_dict_empty_and_errors(self) -> None:
        # 1) 支援頂層 list 與 dict({'records': ...})
        sample_station = {
            "sitename": "忠明",
            "county": "臺中市",
            "aqi": "48",
            "pollutant": "",
            "publishtime": "2026-12-18 20:00",
            "latitude": "24.1519",
            "longitude": "120.6411",
        }
        res_list = parse_aqx_p_432_records([sample_station])
        res_dict = parse_aqx_p_432_records({"records": [sample_station]})
        self.assertEqual(len(res_list), 1)
        self.assertEqual(res_list[0]["station_name"], "忠明測站")
        self.assertEqual(res_dict[0]["aqi"], 48)

        sample_fc = {
            "area": "中部",
            "forecastdate": "2026-12-19",
            "timeperiod": "整日",
            "aqi": "60-80",
            "majorpollutant": "細懸浮微粒",
            "publishtime": "2026-12-18 10:30",
        }
        fc_list = parse_aqf_p_01_records([sample_fc])
        fc_dict = parse_aqf_p_01_records({"records": [sample_fc]})
        self.assertIn(("中部", datetime(2026, 12, 19).date()), fc_list)
        self.assertEqual(fc_dict[("中部", datetime(2026, 12, 19).date())]["aqi"], 80)

        # 2) 空資料不會崩潰
        self.assertEqual(parse_aqx_p_432_records([]), [])
        self.assertEqual(parse_aqf_p_01_records({"records": []}), {})

        # 3) 異常格式或 API 錯誤訊息應明確拋出 MOENVAPIError
        with self.assertRaises(MOENVAPIError):
            parse_aqx_p_432_records({"error": "Invalid api_key"})
        with self.assertRaises(MOENVAPIError):
            parse_aqf_p_01_records("unexpected-string")

    def test_cwa_uvindex_variant_and_missing_issuetime_without_fabrication(self) -> None:
        s_dt = datetime.combine(self.tomorrow, time(10, 0), tzinfo=TW_TZ)
        e_dt = datetime.combine(self.tomorrow, time(14, 0), tzinfo=TW_TZ)
        payload = {
            "success": "true",
            "records": {
                "Locations": [
                    {
                        "LocationsName": "臺中市",
                        "Location": [
                            {
                                "LocationName": "南區",
                                "WeatherElement": [
                                    {
                                        "ElementName": "UVIndex",
                                        "Time": [
                                            {
                                                "StartTime": datetime.combine(self.tomorrow, time(6, 0), tzinfo=TW_TZ).isoformat(),
                                                "EndTime": datetime.combine(self.tomorrow, time(18, 0), tzinfo=TW_TZ).isoformat(),
                                                "ElementValue": [{"UVIndex": "6", "UVExposureLevel": "高量級"}],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        }
        parsed = parse_cwa_payload(payload, "南區", s_dt, e_dt)
        self.assertTrue(parsed["found"])
        self.assertIsNone(parsed["published_at"])
        self.assertEqual(parsed["elements"]["uv_index"], 6.0)


if __name__ == "__main__":
    unittest.main()
