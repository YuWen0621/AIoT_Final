"""個人化天氣助理核心資料模型（對應 DESIGN.md §6 與 OpenSpec 規格）。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """回傳目前 UTC 時間（相容 Python 3.10+）。"""
    return datetime.now(timezone.utc)


class QualityFlag(str, Enum):
    """資料品質旗標（OpenSpec environmental-data-and-quality）。"""

    MISSING = "missing"
    STALE = "stale"
    SPATIALLY_COARSE = "spatially-coarse"
    UNAVAILABLE = "unavailable"


class AlertCategory(str, Enum):
    """規則引擎警示類別。"""

    RAIN = "rain"
    UV = "uv"
    AIR_QUALITY = "air_quality"
    THERMAL_COMFORT = "thermal_comfort"
    DATA_QUALITY = "data_quality"


class AlertPriority(str, Enum):
    """警示優先等級：健康防護必高於舒適提醒。"""

    CRITICAL_HEALTH = "critical_health"
    STANDARD_PROTECTION = "standard_protection"
    COMFORT = "comfort"
    LIMITATION_NOTICE = "limitation_notice"


class OutdoorExposureLevel(str, Enum):
    """戶外暴露程度。"""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class DataSourceType(str, Enum):
    """環境資料來源型態，嚴格區分即時觀測、空品區預報與模擬資料。"""

    CWA_TOWNSHIP_3D = "cwa_township_3d"
    CWA_TOWNSHIP_7D = "cwa_township_7d"
    MOENV_REALTIME_STATION = "moenv_realtime_station"
    MOENV_AQF_P_01 = "moenv_aqf_p_01"
    UNAVAILABLE = "unavailable"


class ExplicitPreferences(BaseModel):
    """使用者明確設定的 4 項個人偏好。"""

    rain_tolerance: Literal["averse", "balanced", "tolerant"] = "balanced"
    sun_protection_priority: Literal["high", "medium", "low"] = "medium"
    air_quality_alert_sensitivity: Literal["high", "medium", "low"] = "medium"
    thermal_preference: Literal["cold_sensitive", "balanced", "heat_sensitive"] = "balanced"


class UserProfile(BaseModel):
    """使用者偏好檔案（實體 1）。"""

    user_id: str
    display_name: str
    explicit_preferences: ExplicitPreferences = Field(default_factory=ExplicitPreferences)
    confirmed_preference_version: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DraftItinerarySegment(BaseModel):
    """行程段草稿，用於表單驗證與自然語言解析確認前暫存。"""

    place_name: str | None = None
    target_date: date | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    activity_type: str | None = None
    outdoor_exposure_level: OutdoorExposureLevel | None = None
    ambiguous_fields: list[str] = Field(default_factory=list)
    needs_confirmation: bool = False
    validation_errors: list[str] = Field(default_factory=list)


class ItinerarySegment(BaseModel):
    """標準化後的行程段（實體 2）。"""

    segment_id: str
    itinerary_id: str
    place_name: str
    latitude: float
    longitude: float
    county: str
    township: str
    air_quality_area: str
    start_time: datetime
    end_time: datetime
    activity_type: str
    outdoor_exposure_level: OutdoorExposureLevel


class WeatherSnapshotData(BaseModel):
    """氣象數值快照。"""

    temperature: float | None = None
    apparent_temperature: float | None = None
    humidity: float | None = None
    precipitation_probability: float | None = None
    uv_index: float | None = None
    weather_description: str | None = None


class AirQualitySnapshotData(BaseModel):
    """空氣品質數值快照（含主要污染物）。"""

    aqi: int | None = None
    major_pollutant: str | None = None
    pollutant_values: dict[str, float] = Field(default_factory=dict)
    station_name: str | None = None
    station_distance_km: float | None = None
    air_quality_area: str | None = None
    forecast_date: date | None = None
    time_period: str | None = None


class SourceMetadata(BaseModel):
    """來源詮釋資料，強制標示是否為模擬資料以避免與官方即時資料混淆。"""

    source_type: DataSourceType
    source_name: str
    is_mock: bool = True
    spatial_reference: Literal["township", "station", "air-quality-area", "none"]
    observed_or_forecast_time: str | None = None
    published_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=utc_now)


class EnvironmentalSnapshot(BaseModel):
    """對齊與品質檢查後的環境快照（實體 3）。"""

    segment_id: str
    weather_metadata: SourceMetadata
    air_quality_metadata: SourceMetadata
    weather: WeatherSnapshotData
    air_quality: AirQualitySnapshotData
    quality_flags: list[QualityFlag] = Field(default_factory=list)
    quality_notes: list[str] = Field(default_factory=list)


class AlertItem(BaseModel):
    """單條規則產生之結構化建議與溯源證據。"""

    category: AlertCategory
    priority: AlertPriority
    recommended_action: str
    short_reason: str
    is_mandatory_health: bool = False
    rule_id: str
    source_fields: dict[str, Any] = Field(default_factory=dict)
    profile_factors: dict[str, Any] = Field(default_factory=dict)


class SegmentDecision(BaseModel):
    """單一行程段的規則決策結果（實體 4）。"""

    segment_id: str
    place_name: str
    county: str
    township: str
    air_quality_area: str
    start_time: datetime
    end_time: datetime
    activity_type: str
    outdoor_exposure_level: OutdoorExposureLevel
    alerts: list[AlertItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    rule_version: str
    preference_version: int


class SummaryActionItem(BaseModel):
    """跨站彙整後的全程行動項目。"""

    category: AlertCategory
    priority: AlertPriority
    recommended_action: str
    is_mandatory_health: bool
    affected_stops: list[str]
    affected_timeframes: list[str]
    supporting_rule_ids: list[str]
    reasons: list[str]


class TripRecommendation(BaseModel):
    """全行程彙整建議。"""

    run_id: str
    itinerary_id: str
    user_id: str
    preference_version: int
    rule_version: str
    is_mock_data: bool = True
    summary_actions: list[SummaryActionItem] = Field(default_factory=list)
    segment_decisions: list[SegmentDecision] = Field(default_factory=list)
    snapshots: list[EnvironmentalSnapshot] = Field(default_factory=list)
    global_limitations: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class ExplanationResult(BaseModel):
    """模組 9 解釋與追問輸出。"""

    summary_text: str
    is_fallback: bool = False
    is_mock_llm: bool = True
    provider: Literal["gemini", "mock", "fallback"] = "mock"
    model_name: str | None = None
    cited_rule_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ThreeLayerPresentation(BaseModel):
    """模組 10 三層式呈現視圖模型。"""

    layer1_primary_actions: list[SummaryActionItem]
    layer2_summary_explanation: ExplanationResult
    layer2_segment_decisions: list[SegmentDecision]
    layer3_snapshots: list[EnvironmentalSnapshot]
    layer3_limitations: list[str]
    is_mock_data: bool = True


class FeedbackRecord(BaseModel):
    """行後回饋紀錄（實體 5，預留後續階段擴充）。"""

    feedback_id: str
    run_id: str
    itinerary_id: str
    segment_id: str
    user_id: str
    submitted_at: datetime = Field(default_factory=utc_now)
    perceived_weather_match: int = Field(ge=1, le=5)
    perceived_air_quality_match: int = Field(ge=1, le=5)
    recommendation_usefulness: int = Field(ge=1, le=5)
    comfort_feedback: Literal[
        "too_hot", "too_cold", "rain_gear_unnecessary", "accurate", "other"
    ] = "accurate"
    free_text: str | None = None


class PreferenceUpdateCandidate(BaseModel):
    """待確認偏好更新候選（實體 6，預留後續階段擴充）。"""

    candidate_id: str
    user_id: str
    preference_key: Literal[
        "rain_tolerance",
        "sun_protection_priority",
        "air_quality_alert_sensitivity",
        "thermal_preference",
    ]
    current_value: str
    proposed_value: str
    reason: str
    evidence_summary: str
    status: Literal["pending-confirmation", "accepted", "rejected"] = "pending-confirmation"
    created_at: datetime = Field(default_factory=utc_now)
    resolved_at: datetime | None = None
