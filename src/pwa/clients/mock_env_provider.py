"""模組 5（Mock 資料提供器）：產生明確標記為模擬展示之天氣與空品資料與一鍵示範行程。

注意：本模組所有數值均為開發與展示用模擬資料（is_mock=True），
嚴格禁止標示為中央氣象署或環境部官方即時連線資料。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from pwa.models import (
    AirQualitySnapshotData,
    DataSourceType,
    ItinerarySegment,
    OutdoorExposureLevel,
    SourceMetadata,
    WeatherSnapshotData,
)

TW_TZ = timezone(timedelta(hours=8))


def get_demo_scenarios(reference_now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """回傳可供 UI 一鍵載入的示範行程組合。"""
    now = reference_now or datetime.now(TW_TZ)
    today = now.date()
    tomorrow = today + timedelta(days=1)
    day_plus_3 = today + timedelta(days=3)

    return {
        "multi_stop_taichung_changhua": {
            "title": "示範 1：跨縣市多站日常行程（臺中 ↔ 彰化）",
            "description": "展示上午步行降雨、下午長時間戶外高 UV 與悶熱、晚上騎車返家空品提醒的多站整合建議。",
            "segments": [
                {
                    "place_name": "臺中市南區",
                    "start_time": datetime.combine(today, time(9, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(12, 0), tzinfo=TW_TZ),
                    "activity_type": "步行上課",
                    "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
                },
                {
                    "place_name": "彰化縣彰化市",
                    "start_time": datetime.combine(today, time(14, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(17, 0), tzinfo=TW_TZ),
                    "activity_type": "戶外活動",
                    "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
                },
                {
                    "place_name": "臺中市南區",
                    "start_time": datetime.combine(today, time(19, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(21, 0), tzinfo=TW_TZ),
                    "activity_type": "騎車返家",
                    "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
                },
            ],
        },
        "same_aqi_different_pollutant": {
            "title": "示範 2：相同 AQI、不同主要污染物（PM2.5 vs O3）",
            "description": "兩站 AQI 同為 118，但臺北以 PM2.5 為主（建議戴口罩）、高雄午後以 O3 為主（提醒一般口罩無法過濾臭氧）。",
            "segments": [
                {
                    "place_name": "臺北市大安區",
                    "start_time": datetime.combine(today, time(10, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(12, 0), tzinfo=TW_TZ),
                    "activity_type": "戶外通勤",
                    "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
                },
                {
                    "place_name": "高雄市前鎮區",
                    "start_time": datetime.combine(today, time(14, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(16, 30), tzinfo=TW_TZ),
                    "activity_type": "戶外運動",
                    "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
                },
            ],
        },
        "data_horizon_and_quality_flags": {
            "title": "示範 3：時空切換與資料品質限制（即時／隔日預報／超出範圍）",
            "description": "展示今日即時測站（含距離較遠旗標）、隔日空品區預報（AQF_P_01 模擬）與 3 天後超出空品預報範圍的誠實降級。",
            "segments": [
                {
                    "place_name": "南投縣埔里鎮",
                    "start_time": datetime.combine(today, time(10, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(today, time(12, 0), tzinfo=TW_TZ),
                    "activity_type": "戶外參訪",
                    "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
                },
                {
                    "place_name": "新北市板橋區",
                    "start_time": datetime.combine(tomorrow, time(13, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(tomorrow, time(16, 0), tzinfo=TW_TZ),
                    "activity_type": "市區逛街",
                    "outdoor_exposure_level": OutdoorExposureLevel.MODERATE,
                },
                {
                    "place_name": "花蓮縣花蓮市",
                    "start_time": datetime.combine(day_plus_3, time(9, 0), tzinfo=TW_TZ),
                    "end_time": datetime.combine(day_plus_3, time(15, 0), tzinfo=TW_TZ),
                    "activity_type": "戶外健行",
                    "outdoor_exposure_level": OutdoorExposureLevel.HIGH,
                },
            ],
        },
    }


def _mock_station_catalog() -> list[dict[str, Any]]:
    """模擬環境部測站清單（供距離與時效示範使用）。"""
    return [
        {
            "station_name": "忠明測站（模擬）",
            "lat": 24.1519,
            "lon": 120.6411,
            "aqi": 96,
            "major_pollutant": "PM2.5",
            "pollutant_values": {"PM2.5": 34.0, "PM10": 58.0, "O3": 42.0},
            "age_hours": 0.5,
        },
        {
            "station_name": "彰化測站（模擬）",
            "lat": 24.0660,
            "lon": 120.5415,
            "aqi": 82,
            "major_pollutant": "PM2.5",
            "pollutant_values": {"PM2.5": 28.0, "PM10": 49.0, "O3": 55.0},
            "age_hours": 0.8,
        },
        {
            "station_name": "古亭測站（模擬）",
            "lat": 25.0206,
            "lon": 121.5295,
            "aqi": 118,
            "major_pollutant": "PM2.5",
            "pollutant_values": {"PM2.5": 42.5, "PM10": 68.0, "O3": 38.0},
            "age_hours": 0.5,
        },
        {
            "station_name": "前鎮測站（模擬）",
            "lat": 22.6054,
            "lon": 120.3081,
            "aqi": 118,
            "major_pollutant": "O3",
            "pollutant_values": {"O3": 78.0, "O3_8hr": 74.0, "PM2.5": 21.0},
            "age_hours": 0.6,
        },
        {
            "station_name": "板橋測站（模擬）",
            "lat": 25.0129,
            "lon": 121.4586,
            "aqi": 64,
            "major_pollutant": "PM2.5",
            "pollutant_values": {"PM2.5": 20.5, "O3": 40.0},
            "age_hours": 0.7,
        },
        {
            # 特意與埔里拉開距離並模擬稍舊發布時間，以展示 spatially-coarse 與 stale 檢核
            "station_name": "草屯測站（模擬）",
            "lat": 23.9806,
            "lon": 120.6844,
            "aqi": 74,
            "major_pollutant": "PM2.5",
            "pollutant_values": {"PM2.5": 24.0, "O3": 45.0},
            "age_hours": 3.2,
        },
        {
            "station_name": "花蓮測站（模擬）",
            "lat": 23.9713,
            "lon": 121.5998,
            "aqi": 32,
            "major_pollutant": None,
            "pollutant_values": {"PM2.5": 9.0, "O3": 28.0},
            "age_hours": 0.5,
        },
    ]


def fetch_mock_weather(
    segment: ItinerarySegment, now: datetime
) -> tuple[WeatherSnapshotData, SourceMetadata, list[str]]:
    """依地點與時段回傳模擬氣象預報（含明確模擬標記）。"""
    hour = segment.start_time.hour
    days_ahead = (segment.start_time.date() - now.date()).days
    warnings: list[str] = []

    # 預設情境參數
    temp = 27.0
    humidity = 70.0
    pop = 20.0
    uvi: float | None = 4.0
    desc = "多雲時晴"
    published_at = now - timedelta(hours=2)

    if "彰化" in segment.township or "彰化" in segment.county:
        if 12 <= hour <= 17:
            temp, humidity, pop, uvi, desc = 32.5, 76.0, 20.0, 9.0, "晴朗炎熱"
        else:
            temp, humidity, pop, uvi, desc = 25.5, 74.0, 30.0, 2.0, "多雲"
    elif "臺中" in segment.county:
        if hour < 12:
            temp, humidity, pop, uvi, desc = 22.0, 82.0, 65.0, 3.0, "陰有短暫陣雨"
        elif hour >= 18:
            temp, humidity, pop, uvi, desc = 23.5, 78.0, 35.0, 0.0, "多雲偶飄雨"
        else:
            temp, humidity, pop, uvi, desc = 29.0, 68.0, 25.0, 7.0, "多雲時晴"
    elif "大安" in segment.township or "臺北" in segment.county or "新北" in segment.county:
        if 11 <= hour <= 16:
            temp, humidity, pop, uvi, desc = 29.5, 65.0, 30.0, 6.0, "晴到多雲"
        else:
            temp, humidity, pop, uvi, desc = 21.0, 78.0, 50.0, 2.0, "陰天偶陣雨"
    elif "高雄" in segment.county or "屏東" in segment.county:
        temp, humidity, pop, uvi, desc = 33.0, 64.0, 10.0, 10.0, "晴朗高溫（強日照易生臭氧）"
    elif "埔里" in segment.township:
        temp, humidity, pop, uvi, desc = 24.0, 74.0, 45.0, None, "山區多雲（模擬缺紫外線欄位）"
        warnings.append("紫外線欄位缺漏（模擬展示）")
    elif "花蓮" in segment.county:
        temp, humidity, pop, uvi, desc = 26.0, 75.0, 40.0, 5.0, "多雲偶陣雨"

    if hour >= 18 or hour < 6:
        uvi = 0.0

    source_type = (
        DataSourceType.CWA_TOWNSHIP_3D if days_ahead <= 2 else DataSourceType.CWA_TOWNSHIP_7D
    )
    dataset_code = "F-D0047-089" if days_ahead <= 2 else "F-D0047-091"

    metadata = SourceMetadata(
        source_type=source_type,
        source_name=f"模擬展示資料：對應 CWA {dataset_code} 鄉鎮預報架構",
        is_mock=True,
        spatial_reference="township",
        observed_or_forecast_time=(
            f"{segment.start_time.strftime('%Y-%m-%d %H:%M')} ~ {segment.end_time.strftime('%H:%M')}"
        ),
        published_at=published_at,
        fetched_at=now,
    )
    weather = WeatherSnapshotData(
        temperature=temp,
        apparent_temperature=round(temp + (1.5 if humidity >= 75 else 0.0), 1),
        humidity=humidity,
        precipitation_probability=pop,
        uv_index=uvi,
        weather_description=desc,
    )
    return weather, metadata, warnings


def fetch_mock_air_quality_pool(now: datetime) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """回傳模擬即時測站資料與模擬 AQF_P_01 隔日空品區預報資料。"""
    stations = _mock_station_catalog()
    for st in stations:
        st["published_at"] = now - timedelta(hours=st["age_hours"])

    tomorrow_str = (now.date() + timedelta(days=1)).isoformat()
    forecasts: dict[str, dict[str, Any]] = {
        "北部": {
            "area": "北部",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 72,
            "major_pollutant": "PM2.5",
            "published_at": now - timedelta(hours=4),
            "content": f"{tomorrow_str} 北部空品區擴散條件普通，午後局部地區臭氧及細懸浮微粒略增。",
        },
        "竹苗": {
            "area": "竹苗",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 58,
            "major_pollutant": "PM2.5",
            "published_at": now - timedelta(hours=4),
        },
        "中部": {
            "area": "中部",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 108,
            "major_pollutant": "PM2.5",
            "published_at": now - timedelta(hours=4),
        },
        "雲嘉南": {
            "area": "雲嘉南",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 112,
            "major_pollutant": "O3",
            "published_at": now - timedelta(hours=4),
        },
        "高屏": {
            "area": "高屏",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 124,
            "major_pollutant": "O3",
            "published_at": now - timedelta(hours=4),
        },
        "宜蘭": {
            "area": "宜蘭",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 38,
            "major_pollutant": None,
            "published_at": now - timedelta(hours=4),
        },
        "花東": {
            "area": "花東",
            "forecast_date": now.date() + timedelta(days=1),
            "time_period": "全日",
            "aqi": 34,
            "major_pollutant": None,
            "published_at": now - timedelta(hours=4),
        },
    }
    return stations, forecasts
