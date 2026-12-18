"""模組 4：帳號、偏好與記憶管理（第一階段原型使用記憶體/Session 預設角色，延後完整 SQLite 儲存）。"""

from __future__ import annotations

from copy import deepcopy

from pwa.models import ExplicitPreferences, UserProfile, utc_now


def get_preset_profiles() -> dict[str, UserProfile]:
    """提供可切換展示的預設使用者偏好檔案（利於快速比較個人化差異）。"""
    now = utc_now()
    return {
        "balanced_commuter": UserProfile(
            user_id="user_balanced",
            display_name="一般通勤族（預設均衡）",
            explicit_preferences=ExplicitPreferences(
                rain_tolerance="balanced",
                sun_protection_priority="medium",
                air_quality_alert_sensitivity="medium",
                thermal_preference="balanced",
            ),
            confirmed_preference_version=1,
            created_at=now,
            updated_at=now,
        ),
        "sensitive_outdoor": UserProfile(
            user_id="user_sensitive",
            display_name="高度敏感／重視防曬族群",
            explicit_preferences=ExplicitPreferences(
                rain_tolerance="averse",
                sun_protection_priority="high",
                air_quality_alert_sensitivity="high",
                thermal_preference="heat_sensitive",
            ),
            confirmed_preference_version=1,
            created_at=now,
            updated_at=now,
        ),
        "cold_tolerant_rider": UserProfile(
            user_id="user_cold_rider",
            display_name="怕冷且不愛帶傘的機車族",
            explicit_preferences=ExplicitPreferences(
                rain_tolerance="tolerant",
                sun_protection_priority="low",
                air_quality_alert_sensitivity="low",
                thermal_preference="cold_sensitive",
            ),
            confirmed_preference_version=1,
            created_at=now,
            updated_at=now,
        ),
    }


def apply_preference_update(
    profile: UserProfile, new_prefs: ExplicitPreferences
) -> UserProfile:
    """更新明確偏好並遞增 confirmed_preference_version，確保每次判斷版本可追溯。"""
    updated = deepcopy(profile)
    if updated.explicit_preferences != new_prefs:
        updated.explicit_preferences = new_prefs
        updated.confirmed_preference_version += 1
        updated.updated_at = utc_now()
    return updated
