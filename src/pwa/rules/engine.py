"""模組 7：版本化確定性規則決策引擎（健康防護與舒適偏好嚴格分離）。"""

from __future__ import annotations

from pwa.models import (
    AlertCategory,
    AlertItem,
    AlertPriority,
    DataSourceType,
    EnvironmentalSnapshot,
    ItinerarySegment,
    OutdoorExposureLevel,
    SegmentDecision,
    UserProfile,
)
from pwa.rules.thresholds import (
    AQI_MODERATE,
    AQI_UNHEALTHY_ALL,
    AQI_UNHEALTHY_SENSITIVE,
    HUMIDITY_MUGGY,
    RAIN_HIGH_POP_PCT,
    RAIN_LOW_POP_PCT,
    RAIN_MOD_POP_PCT,
    RULE_VERSION,
    TEMP_COLD,
    TEMP_COOL,
    TEMP_EXTREME_COLD,
    TEMP_HEAT_CRITICAL,
    TEMP_HEAT_WARM,
    TEMP_HUMID_WARM,
    UV_HIGH,
    UV_MODERATE,
    UV_VERY_HIGH,
)

_PRIORITY_ORDER = {
    AlertPriority.CRITICAL_HEALTH: 0,
    AlertPriority.STANDARD_PROTECTION: 1,
    AlertPriority.LIMITATION_NOTICE: 2,
    AlertPriority.COMFORT: 3,
}


def _evaluate_rain(
    segment: ItinerarySegment, snapshot: EnvironmentalSnapshot, profile: UserProfile
) -> list[AlertItem]:
    pop = snapshot.weather.precipitation_probability
    if pop is None:
        return [
            AlertItem(
                category=AlertCategory.DATA_QUALITY,
                priority=AlertPriority.LIMITATION_NOTICE,
                recommended_action="降雨機率資料缺漏，請於出發前另行確認即時雷達回波",
                short_reason="目前無法取得該時段降雨機率預報。",
                rule_id="RAIN_MISSING_00",
                source_fields={"precipitation_probability": None},
            )
        ]

    tol = profile.explicit_preferences.rain_tolerance
    exp = segment.outdoor_exposure_level

    # 計算個人化提醒門檻（不影響高機率必帶雨具警示）
    threshold = RAIN_MOD_POP_PCT
    if tol == "averse" or exp == OutdoorExposureLevel.HIGH:
        threshold = RAIN_LOW_POP_PCT
    elif tol == "tolerant" and exp == OutdoorExposureLevel.LOW:
        threshold = RAIN_MOD_POP_PCT

    source_fields = {
        "precipitation_probability_pct": pop,
        "forecast_period": snapshot.weather_metadata.observed_or_forecast_time,
    }
    profile_factors = {"rain_tolerance": tol, "outdoor_exposure": exp.value}

    if pop >= RAIN_HIGH_POP_PCT:
        return [
            AlertItem(
                category=AlertCategory.RAIN,
                priority=AlertPriority.STANDARD_PROTECTION,
                recommended_action=f"務必攜帶雨具（降雨機率 {int(pop)}%）",
                short_reason=(
                    f"預報顯示該時段降雨機率達 {int(pop)}%（高降雨風險），"
                    "即使偏好少帶傘，仍建議備妥摺疊傘或雨衣；注意降雨機率非降雨強度。"
                ),
                is_mandatory_health=False,
                rule_id="RAIN_HIGH_POP_01",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if pop >= threshold:
        return [
            AlertItem(
                category=AlertCategory.RAIN,
                priority=AlertPriority.STANDARD_PROTECTION,
                recommended_action=f"建議隨身攜帶輕便雨具（降雨機率 {int(pop)}%）",
                short_reason=(
                    f"降雨機率為 {int(pop)}%，結合您的雨具偏好（{tol}）與"
                    f"戶外暴露程度（{exp.value}），已達建議攜帶門檻（{int(threshold)}%）。"
                ),
                rule_id="RAIN_PERSONALIZED_02",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    return []


def _evaluate_uv(
    segment: ItinerarySegment, snapshot: EnvironmentalSnapshot, profile: UserProfile
) -> list[AlertItem]:
    uvi = snapshot.weather.uv_index
    if uvi is None:
        return [
            AlertItem(
                category=AlertCategory.DATA_QUALITY,
                priority=AlertPriority.LIMITATION_NOTICE,
                recommended_action="紫外線指數資料缺漏，戶外活動建議依現場日照自行防曬",
                short_reason="此資料來源目前缺少紫外線指數欄位，不進行 UVI 風險判定。",
                rule_id="UV_MISSING_00",
                source_fields={"uv_index": None},
            )
        ]

    prio_pref = profile.explicit_preferences.sun_protection_priority
    exp = segment.outdoor_exposure_level
    source_fields = {"uv_index": uvi}
    profile_factors = {"sun_protection_priority": prio_pref, "outdoor_exposure": exp.value}

    if uvi >= UV_VERY_HIGH:
        return [
            AlertItem(
                category=AlertCategory.UV,
                priority=AlertPriority.CRITICAL_HEALTH,
                recommended_action=f"強化防曬與遮蔽（紫外線過量/危險級 UVI {uvi:g}）",
                short_reason=(
                    f"UVI 達 {uvi:g}（過量級以上），短時間曝曬即可能曬傷；"
                    "此為強制健康防護提醒，建議使用防曬乳、太陽眼鏡、遮陽帽並盡量避開正午直射。"
                ),
                is_mandatory_health=True,
                rule_id="UV_CRITICAL_01",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if uvi >= UV_HIGH:
        return [
            AlertItem(
                category=AlertCategory.UV,
                priority=AlertPriority.STANDARD_PROTECTION,
                recommended_action=f"需做好防曬措施（紫外線高量級 UVI {uvi:g}）",
                short_reason=(
                    f"UVI 為 {uvi:g}（高量級），依官方防曬指引建議塗抹防曬並配戴遮陽配備"
                    "（個人偏好不可關閉高量級防曬警示）。"
                ),
                is_mandatory_health=True,
                rule_id="UV_HIGH_MANDATORY_02",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if uvi >= UV_MODERATE and (
        prio_pref == "high" or exp == OutdoorExposureLevel.HIGH
    ):
        return [
            AlertItem(
                category=AlertCategory.UV,
                priority=AlertPriority.STANDARD_PROTECTION,
                recommended_action=f"建議基本防曬準備（UVI {uvi:g}）",
                short_reason=(
                    f"UVI 為 {uvi:g}（中量級，達 WHO 防曬起點），"
                    "因您重視防曬或屬長時間戶外暴露，建議準備帽子或防曬乳。"
                ),
                rule_id="UV_PERSONALIZED_MOD_03",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    return []


def _pollutant_guidance(major_pollutant: str | None) -> tuple[str, str, str]:
    """依據主要污染物產生差異化防護語意（不得對 PM2.5 與 O3 給出相同建議）。"""
    pol = (major_pollutant or "").upper()
    if "O3" in pol and "PM2.5" in pol:
        return (
            "配戴防護口罩並避開午後強日照戶外劇烈運動（O3 / PM2.5 複合影響）",
            "主要污染物同時包含臭氧（O3）與細懸浮微粒（PM2.5）：外出請配戴醫療或防護口罩阻隔微粒，且一般口罩無法過濾臭氧，建議避開午後強日照戶外劇烈活動。",
            "AQ_O3_PM25_MIXED",
        )
    if "O3" in pol:
        return (
            "避開午後強日照戶外劇烈運動（臭氧 O3 主導）",
            "主要污染物為臭氧（O3），⚠️ 一般醫用或布口罩無法有效過濾臭氧氣體；建議減少午後戶外劇烈活動或改至室內。",
            "AQ_O3_SPECIFIC",
        )
    if "PM2.5" in pol or "PM10" in pol:
        return (
            f"配戴密合度良好之防護口罩（{major_pollutant} 主導）",
            f"主要污染物為懸浮微粒（{major_pollutant}），建議外出配戴醫療或 N95 口罩並減少長時間戶外滯留。",
            "AQ_PM_SPECIFIC",
        )
    return (
        "減少長時間戶外劇烈活動並留意呼吸道狀況",
        f"空氣品質指標偏高（主要污染物：{major_pollutant or '未標明'}），建議減少戶外暴露時間。",
        "AQ_GENERAL",
    )


def _evaluate_air_quality(
    segment: ItinerarySegment, snapshot: EnvironmentalSnapshot, profile: UserProfile
) -> list[AlertItem]:
    if snapshot.air_quality_metadata.source_type == DataSourceType.UNAVAILABLE:
        return [
            AlertItem(
                category=AlertCategory.DATA_QUALITY,
                priority=AlertPriority.LIMITATION_NOTICE,
                recommended_action="尚無官方空品預報，本時段不提供空品風險判定",
                short_reason="行程日期超出環境部隔日空品預報範圍，系統不推測未來空品數值。",
                rule_id="AQ_UNAVAILABLE_00",
                source_fields={"source_type": "unavailable"},
            )
        ]

    aqi = snapshot.air_quality.aqi
    if aqi is None:
        return [
            AlertItem(
                category=AlertCategory.DATA_QUALITY,
                priority=AlertPriority.LIMITATION_NOTICE,
                recommended_action="空品 AQI 數值缺漏，請改查環境部即時監測網",
                short_reason="取得之空品資料缺少 AQI 數值。",
                rule_id="AQ_MISSING_00",
                source_fields={"aqi": None},
            )
        ]

    sens = profile.explicit_preferences.air_quality_alert_sensitivity
    major_pol = snapshot.air_quality.major_pollutant
    action_tail, reason_tail, pol_code = _pollutant_guidance(major_pol)

    source_fields = {
        "aqi": aqi,
        "major_pollutant": major_pol,
        "source_type": snapshot.air_quality_metadata.source_type.value,
        "station_or_area": snapshot.air_quality.station_name or snapshot.air_quality.air_quality_area,
    }
    profile_factors = {"air_quality_alert_sensitivity": sens}

    if aqi >= AQI_UNHEALTHY_ALL:
        return [
            AlertItem(
                category=AlertCategory.AIR_QUALITY,
                priority=AlertPriority.CRITICAL_HEALTH,
                recommended_action=f"【所有族群注意】{action_tail}（AQI {aqi}）",
                short_reason=f"AQI 達 {aqi}（對所有族群不健康）。{reason_tail}",
                is_mandatory_health=True,
                rule_id=f"{pol_code}_ALL_UNHEALTHY_01",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if aqi >= AQI_UNHEALTHY_SENSITIVE:
        return [
            AlertItem(
                category=AlertCategory.AIR_QUALITY,
                priority=AlertPriority.CRITICAL_HEALTH,
                recommended_action=f"【空品警示】{action_tail}（AQI {aqi}）",
                short_reason=(
                    f"AQI 為 {aqi}（對敏感族群不健康），屬官方強制健康提醒（個人偏好不可關閉）。{reason_tail}"
                ),
                is_mandatory_health=True,
                rule_id=f"{pol_code}_SENSITIVE_02",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if aqi >= AQI_MODERATE and (
        sens == "high" or segment.outdoor_exposure_level == OutdoorExposureLevel.HIGH
    ):
        return [
            AlertItem(
                category=AlertCategory.AIR_QUALITY,
                priority=AlertPriority.STANDARD_PROTECTION,
                recommended_action=f"空品普通偏高，敏感族群留意：{action_tail}（AQI {aqi}）",
                short_reason=(
                    f"AQI 為 {aqi}（普通等級），因您設定高度空品敏感或屬長時間戶外暴露，提醒留意。{reason_tail}"
                ),
                rule_id=f"{pol_code}_MODERATE_PREF_03",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    return []


def _evaluate_thermal(
    segment: ItinerarySegment, snapshot: EnvironmentalSnapshot, profile: UserProfile
) -> list[AlertItem]:
    temp = snapshot.weather.temperature
    rh = snapshot.weather.humidity
    if temp is None:
        return []

    pref = profile.explicit_preferences.thermal_preference
    source_fields = {"temperature_c": temp, "humidity_pct": rh}
    profile_factors = {"thermal_preference": pref, "activity": segment.activity_type}

    if temp >= TEMP_HEAT_CRITICAL:
        return [
            AlertItem(
                category=AlertCategory.THERMAL_COMFORT,
                priority=AlertPriority.CRITICAL_HEALTH,
                recommended_action=f"注意高溫熱傷害風險，務必頻繁補水降溫（{temp:g}°C）",
                short_reason=f"氣溫達 {temp:g}°C（高溫風險門檻），不論個人耐受度皆須防範熱中暑。",
                is_mandatory_health=True,
                rule_id="THERMAL_EXTREME_HEAT_01",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if temp <= TEMP_EXTREME_COLD:
        return [
            AlertItem(
                category=AlertCategory.THERMAL_COMFORT,
                priority=AlertPriority.CRITICAL_HEALTH,
                recommended_action=f"低溫保暖警示：請穿戴防風保暖衣物（{temp:g}°C）",
                short_reason=f"氣溫降至 {temp:g}°C 以下，屬低溫健康風險邊界。",
                is_mandatory_health=True,
                rule_id="THERMAL_EXTREME_COLD_02",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    warm_cutoff = 27.0 if pref == "heat_sensitive" else TEMP_HEAT_WARM
    muggy_cutoff = 26.0 if pref == "heat_sensitive" else TEMP_HUMID_WARM
    cool_cutoff = 22.0 if pref == "cold_sensitive" else TEMP_COOL

    if temp >= warm_cutoff or (rh is not None and temp >= muggy_cutoff and rh >= HUMIDITY_MUGGY):
        return [
            AlertItem(
                category=AlertCategory.THERMAL_COMFORT,
                priority=AlertPriority.COMFORT,
                recommended_action=f"穿著透氣排汗衣物並攜帶飲水（{temp:g}°C / 濕度 {int(rh or 0)}%）",
                short_reason=(
                    f"氣溫 {temp:g}°C、相對濕度 {int(rh or 0)}% 體感偏悶熱，"
                    f"已依您的冷熱偏好（{pref}）提供穿著與補水建議。"
                ),
                rule_id="THERMAL_WARM_COMFORT_03",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if temp <= TEMP_COLD:
        return [
            AlertItem(
                category=AlertCategory.THERMAL_COMFORT,
                priority=AlertPriority.COMFORT,
                recommended_action=f"建議穿著保暖外套或長袖（{temp:g}°C）",
                short_reason=f"氣溫 {temp:g}°C 偏冷，建議採洋蔥式穿法維持舒適。",
                rule_id="THERMAL_COLD_COMFORT_04",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    if temp <= cool_cutoff:
        return [
            AlertItem(
                category=AlertCategory.THERMAL_COMFORT,
                priority=AlertPriority.COMFORT,
                recommended_action=f"建議多備一件薄外套（{temp:g}°C）",
                short_reason=(
                    f"氣溫 {temp:g}°C 略涼，配合您偏冷敏感或騎乘/步行活動提供加衣提醒。"
                ),
                rule_id="THERMAL_COOL_COMFORT_05",
                source_fields=source_fields,
                profile_factors=profile_factors,
            )
        ]

    return []


class RuleEngine:
    """版本化確定性規則決策引擎（模組 7）。"""

    def __init__(self, rule_version: str = RULE_VERSION) -> None:
        self.rule_version = rule_version

    def evaluate(
        self,
        segment: ItinerarySegment,
        snapshot: EnvironmentalSnapshot,
        profile: UserProfile,
    ) -> SegmentDecision:
        """對單一行程段執行確定性規則評估，保證同輸入產生完全一致之輸出。"""
        alerts: list[AlertItem] = []
        alerts.extend(_evaluate_rain(segment, snapshot, profile))
        alerts.extend(_evaluate_uv(segment, snapshot, profile))
        alerts.extend(_evaluate_air_quality(segment, snapshot, profile))
        alerts.extend(_evaluate_thermal(segment, snapshot, profile))

        # 強制安全優先排序：重要健康防護 > 一般防護 > 資料限制通知 > 舒適提醒
        alerts.sort(key=lambda item: _PRIORITY_ORDER[item.priority])

        return SegmentDecision(
            segment_id=segment.segment_id,
            place_name=segment.place_name,
            county=segment.county,
            township=segment.township,
            air_quality_area=segment.air_quality_area,
            start_time=segment.start_time,
            end_time=segment.end_time,
            activity_type=segment.activity_type,
            outdoor_exposure_level=segment.outdoor_exposure_level,
            alerts=alerts,
            limitations=list(snapshot.quality_notes),
            rule_version=self.rule_version,
            preference_version=profile.confirmed_preference_version,
        )
