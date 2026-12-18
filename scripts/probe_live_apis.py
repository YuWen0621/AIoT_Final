"""驗證中央氣象署 (CWA) 與環境部 (MOENV) 真實 API 連線與回傳欄位（絕不輸出金鑰）。

執行方式（先於 .env 設定 CWA_API_KEY 與 MOENV_API_KEY）：
    python scripts/probe_live_apis.py
"""

from __future__ import annotations

import sys
from datetime import datetime, time, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pwa.clients.cwa_client import CWAClient, TW_TZ  # noqa: E402
from pwa.clients.moenv_client import MOENVClient  # noqa: E402
from pwa.config import get_config  # noqa: E402
from pwa.models import ItinerarySegment, OutdoorExposureLevel  # noqa: E402


def main() -> None:
    cfg = get_config()
    now = datetime.now(TW_TZ)
    tomorrow = now.date() + timedelta(days=1)
    print(f"CWA_API_KEY 設定狀態: {cfg.has_cwa_key}")
    print(f"MOENV_API_KEY 設定狀態: {cfg.has_moenv_key}")

    if cfg.has_cwa_key:
        cwa = CWAClient(config=cfg)
        # 1) 檢查今日未來或最近時段
        seg_today = ItinerarySegment(
            segment_id="probe-today",
            itinerary_id="probe",
            place_name="臺中市南區",
            latitude=24.1194,
            longitude=120.6634,
            county="臺中市",
            township="南區",
            air_quality_area="中部",
            start_time=datetime.combine(now.date(), time(14, 0), tzinfo=TW_TZ),
            end_time=datetime.combine(now.date(), time(17, 0), tzinfo=TW_TZ),
            activity_type="戶外活動",
            outdoor_exposure_level=OutdoorExposureLevel.MODERATE,
        )
        w1, m1, n1 = cwa.fetch_weather_for_segment(seg_today, now)
        print("CWA 今日(14:00-17:00):", w1.model_dump(), "| 來源:", m1.source_name, "| 發布時間:", m1.published_at)
        if n1:
            print("CWA 今日備註:", n1)

        # 2) 檢查明日白天時段（確認 F-D0047-075 / 091 白天紫外線指數是否正確解析）
        seg_tomorrow = seg_today.model_copy(
            update={
                "segment_id": "probe-tomorrow",
                "start_time": datetime.combine(tomorrow, time(10, 0), tzinfo=TW_TZ),
                "end_time": datetime.combine(tomorrow, time(14, 0), tzinfo=TW_TZ),
            }
        )
        w2, m2, _ = cwa.fetch_weather_for_segment(seg_tomorrow, now)
        print("CWA 明日(10:00-14:00):", w2.model_dump(), "| 來源:", m2.source_name, "| 發布時間:", m2.published_at)

        # 3) 診斷 F-D0047-075 實際頂層鍵與氣象要素名稱（不包含金鑰）
        raw_7d = cwa._get_dataset("F-D0047-075", "南區")
        rec = raw_7d.get("records", {})
        locs = rec.get("Locations") or rec.get("locations") or []
        if locs:
            grp = locs[0]
            print("F-D0047-075 Locations[0] keys:", list(grp.keys()))
            loc_list = grp.get("Location") or grp.get("location") or []
            if loc_list:
                el_names = [
                    e.get("ElementName") or e.get("elementName")
                    for e in (loc_list[0].get("WeatherElement") or loc_list[0].get("weatherElement") or [])
                ]
                print("F-D0047-075 ElementName 清單:", el_names)
    else:
        print("略過 CWA 實測：未設定 CWA_API_KEY")

    if cfg.has_moenv_key:
        moenv = MOENVClient(config=cfg)
        stations = moenv.fetch_realtime_stations()
        forecasts = moenv.fetch_area_forecasts()
        print(
            f"MOENV AQX_P_432 測站筆數: {len(stations)}；範例: "
            f"{stations[0]['station_name'] if stations else None} "
            f"(AQI={stations[0]['aqi'] if stations else None}, pub={stations[0]['published_at'] if stations else None})"
        )
        print(f"MOENV AQF_P_01 預報筆數: {len(forecasts)}")
        print("明日中部空品預報:", forecasts.get(("中部", tomorrow)))
    else:
        print("略過 MOENV 實測：未設定 MOENV_API_KEY")


if __name__ == "__main__":
    main()
