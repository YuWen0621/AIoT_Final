"""模組 6：資料品質與時空對齊（依時段切換即時測站 / AQF_P_01 / 不可用並賦予品質旗標）。"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

from pwa.config import AppConfig, get_config
from pwa.models import (
    AirQualitySnapshotData,
    DataSourceType,
    EnvironmentalSnapshot,
    ItinerarySegment,
    QualityFlag,
    SourceMetadata,
    WeatherSnapshotData,
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """計算兩經緯度間之球面距離（公里）。"""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def _select_nearest_station(
    segment: ItinerarySegment, stations: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, float | None]:
    if not stations:
        return None, None
    best_station = None
    best_dist = float("inf")
    for st in stations:
        dist = haversine_km(segment.latitude, segment.longitude, st["lat"], st["lon"])
        if dist < best_dist:
            best_dist = dist
            best_station = st
    return best_station, best_dist


def _lookup_area_forecast(
    area_forecasts: dict[Any, dict[str, Any]], area: str, target_date: date
) -> dict[str, Any] | None:
    """相容 Live 索引 `(area, forecast_date)` 與 Mock 索引 `area`。"""
    if (area, target_date) in area_forecasts:
        return area_forecasts[(area, target_date)]
    if area in area_forecasts:
        fc = area_forecasts[area]
        if fc.get("forecast_date") == target_date:
            return fc
    return None


def align_and_assess(
    segment: ItinerarySegment,
    weather: WeatherSnapshotData,
    weather_meta: SourceMetadata,
    stations: list[dict[str, Any]],
    area_forecasts: dict[Any, dict[str, Any]],
    now: datetime,
    config: AppConfig | None = None,
    weather_notes: list[str] | None = None,
    moenv_error: str | None = None,
) -> EnvironmentalSnapshot:
    """對齊氣象與空品資料並進行完整性、新鮮度與空間粒度品質檢核。"""
    cfg = config or get_config()
    quality_flags: list[QualityFlag] = []
    quality_notes: list[str] = list(weather_notes or [])

    # 1. 檢核氣象是否完全不可用、欄位缺漏或過期
    if weather_meta.source_type == DataSourceType.UNAVAILABLE:
        quality_flags.append(QualityFlag.UNAVAILABLE)
    elif (
        weather.temperature is None
        or weather.humidity is None
        or weather.precipitation_probability is None
        or weather.uv_index is None
    ):
        quality_flags.append(QualityFlag.MISSING)
        missing_cols = [
            name
            for name, val in [
                ("氣溫", weather.temperature),
                ("相對濕度", weather.humidity),
                ("降雨機率", weather.precipitation_probability),
                ("紫外線指數", weather.uv_index),
            ]
            if val is None
        ]
        quality_notes.append(f"氣象資料缺少部分欄位（{', '.join(missing_cols)}），缺漏項目將不產生推論。")

    if weather_meta.published_at and (now - weather_meta.published_at) > timedelta(
        hours=cfg.cwa_stale_hours
    ):
        quality_flags.append(QualityFlag.STALE)
        quality_notes.append("氣象預報發布時間超過新鮮度門檻，請於出發前再次確認最新預報。")

    # 2. 依行程日期判斷空品資料來源（不以即時測站冒充未來預報）
    segment_date = segment.start_time.date()
    today = now.date()

    # 僅於純模擬展示模式時，替示範一晚間臺中行程設定較高空品風險情境
    is_mock_evening_taichung = (
        weather_meta.is_mock
        and "臺中" in segment.county
        and segment.start_time.hour >= 18
        and segment_date == today
    )

    if moenv_error:
        if QualityFlag.UNAVAILABLE not in quality_flags:
            quality_flags.append(QualityFlag.UNAVAILABLE)
        quality_notes.append(f"環境部空品 API 取得失敗：{moenv_error}")
        aq_data = AirQualitySnapshotData(air_quality_area=segment.air_quality_area)
        aq_meta = SourceMetadata(
            source_type=DataSourceType.UNAVAILABLE,
            source_name="環境部 OpenData（連線失敗）",
            is_mock=weather_meta.is_mock,
            spatial_reference="none",
            fetched_at=now,
        )
    elif segment_date <= today:
        nearest, dist_km = _select_nearest_station(segment, stations)
        if nearest is None:
            if QualityFlag.UNAVAILABLE not in quality_flags:
                quality_flags.append(QualityFlag.UNAVAILABLE)
            quality_notes.append("目前無法取得可用之環境部測站資料，不產生空品風險判定。")
            aq_data = AirQualitySnapshotData(air_quality_area=segment.air_quality_area)
            aq_meta = SourceMetadata(
                source_type=DataSourceType.UNAVAILABLE,
                source_name="無可用空品測站",
                is_mock=weather_meta.is_mock,
                spatial_reference="none",
                fetched_at=now,
            )
        else:
            aqi_val = 112 if is_mock_evening_taichung else nearest.get("aqi")
            major_pol = "PM2.5" if is_mock_evening_taichung else nearest.get("major_pollutant")
            pol_values = dict(nearest.get("pollutant_values", {}))
            if is_mock_evening_taichung:
                pol_values["PM2.5"] = 40.0

            if aqi_val is None and QualityFlag.MISSING not in quality_flags:
                quality_flags.append(QualityFlag.MISSING)
                quality_notes.append(f"最近空品測站「{nearest['station_name']}」目前缺少有效 AQI 數值。")

            pub_time = nearest.get("published_at")
            if pub_time and (now - pub_time) > timedelta(
                hours=cfg.moenv_realtime_stale_hours
            ):
                if QualityFlag.STALE not in quality_flags:
                    quality_flags.append(QualityFlag.STALE)
                quality_notes.append(
                    f"空品測站「{nearest['station_name']}」資料發布已超過 {cfg.moenv_realtime_stale_hours} 小時（過期提示）。"
                )

            if dist_km is not None and dist_km > cfg.max_station_distance_km:
                if QualityFlag.SPATIALLY_COARSE not in quality_flags:
                    quality_flags.append(QualityFlag.SPATIALLY_COARSE)
                quality_notes.append(
                    f"最近空品測站「{nearest['station_name']}」距離目標地點 {dist_km} 公里（超過 {cfg.max_station_distance_km} 公里門檻），僅具區域參考性。"
                )

            if segment_date == today and segment.start_time > now + timedelta(hours=3):
                quality_notes.append(
                    "本行程段為今日稍晚時段，空品僅呈現最近測站當前觀測，未將觀測值外推為未來確定預報。"
                )

            src_prefix = "模擬展示資料：對應 " if weather_meta.is_mock else ""
            aq_data = AirQualitySnapshotData(
                aqi=aqi_val,
                major_pollutant=major_pol,
                pollutant_values=pol_values,
                station_name=nearest["station_name"],
                station_distance_km=dist_km,
                air_quality_area=segment.air_quality_area,
            )
            aq_meta = SourceMetadata(
                source_type=DataSourceType.MOENV_REALTIME_STATION,
                source_name=f"{src_prefix}環境部 AQX_P_432 即時測站（{nearest['station_name']}）",
                is_mock=weather_meta.is_mock,
                spatial_reference="station",
                observed_or_forecast_time=pub_time.strftime("%Y-%m-%d %H:%M") if pub_time else None,
                published_at=pub_time,
                fetched_at=now,
            )
    else:
        matched_fc = _lookup_area_forecast(area_forecasts, segment.air_quality_area, segment_date)
        if matched_fc is not None:
            if QualityFlag.SPATIALLY_COARSE not in quality_flags:
                quality_flags.append(QualityFlag.SPATIALLY_COARSE)
            quality_notes.append(
                f"未來空品採用環境部 AQF_P_01「{segment.air_quality_area}」空品區預報（非單一地點逐時觀測值）。"
            )
            if matched_fc.get("aqi_range"):
                quality_notes.append(
                    f"官方空品預報區間為 AQI {matched_fc['aqi_range']}，規則引擎採區間上限 {matched_fc['aqi']} 進行保守防護評估。"
                )
            src_prefix = "模擬展示資料：對應 " if weather_meta.is_mock else ""
            aq_data = AirQualitySnapshotData(
                aqi=matched_fc.get("aqi"),
                major_pollutant=matched_fc.get("major_pollutant"),
                air_quality_area=segment.air_quality_area,
                forecast_date=matched_fc["forecast_date"],
                time_period=matched_fc.get("time_period", "全日"),
            )
            aq_meta = SourceMetadata(
                source_type=DataSourceType.MOENV_AQF_P_01,
                source_name=f"{src_prefix}環境部 AQF_P_01 空品區預報（{segment.air_quality_area}）",
                is_mock=weather_meta.is_mock,
                spatial_reference="air-quality-area",
                observed_or_forecast_time=f"{matched_fc['forecast_date']} ({matched_fc.get('time_period', '全日')})",
                published_at=matched_fc.get("published_at"),
                fetched_at=now,
            )
        else:
            if QualityFlag.UNAVAILABLE not in quality_flags:
                quality_flags.append(QualityFlag.UNAVAILABLE)
            quality_notes.append(
                "行程日期超出環境部空品預報（AQF_P_01）涵蓋範圍，尚無官方空品預報；系統維持天氣建議，並停止空品風險判定。"
            )
            aq_data = AirQualitySnapshotData(air_quality_area=segment.air_quality_area)
            aq_meta = SourceMetadata(
                source_type=DataSourceType.UNAVAILABLE,
                source_name="尚無官方空品預報（超出預報範圍）",
                is_mock=weather_meta.is_mock,
                spatial_reference="none",
                fetched_at=now,
            )

    return EnvironmentalSnapshot(
        segment_id=segment.segment_id,
        weather_metadata=weather_meta,
        air_quality_metadata=aq_meta,
        weather=weather,
        air_quality=aq_data,
        quality_flags=quality_flags,
        quality_notes=quality_notes,
    )
