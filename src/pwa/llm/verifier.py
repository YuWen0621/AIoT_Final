"""模組 9 忠實度檢查器：確保自然語言解釋未編造數值、未遺漏強制防護與限制。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pwa.models import DataSourceType, TripRecommendation

_THRESHOLD_BEFORE_RE = re.compile(
    r"(?:未達|低於|高於|超過|大於|小於|至少|約需|標準|門檻|一般|通常|若|如果)\s*$"
)
_THRESHOLD_AFTER_RE = re.compile(
    r"^\s*(?:以上|以下|左右|門檻|標準|範圍|起跳|才需|才建議)"
)


def _is_threshold_reference(text: str, start: int, end: int) -> bool:
    """判斷匹配到的數值是否屬於一般法規/舒適比較門檻敘述，而非宣稱觀測或預報數值。"""
    before = text[max(0, start - 10) : start]
    after = text[end : min(len(text), end + 10)]
    return bool(_THRESHOLD_BEFORE_RE.search(before) or _THRESHOLD_AFTER_RE.search(after))


@dataclass
class VerificationResult:
    """忠實度檢查結果。"""

    passed: bool
    reasons: list[str]


class FidelityVerifier:
    """驗證 LLM 生成文字是否忠實於 TripRecommendation 結構化記錄。"""

    def verify(
        self,
        text: str,
        recommendation: TripRecommendation,
        mode: Literal["summary", "qa"] = "summary",
    ) -> VerificationResult:
        errors: list[str] = []
        if not text or not text.strip():
            return VerificationResult(passed=False, reasons=["解釋輸出為空。"])

        # 1. 摘要模式：必須保留所有強制健康防護提醒與全域資料限制
        if mode == "summary":
            for action in recommendation.summary_actions:
                if action.is_mandatory_health:
                    cat = action.category.value
                    if cat == "uv" and not any(k in text for k in ("紫外線", "UV", "防曬")):
                        errors.append("遺漏強制紫外線防曬提醒。")
                    if cat == "air_quality" and not any(k in text for k in ("AQI", "空品", "空氣品質")):
                        errors.append("遺漏強制空氣品質防護提醒。")
                    if cat == "thermal_comfort" and not any(
                        k in text for k in ("高溫", "中暑", "補水", "低溫", "保暖")
                    ):
                        errors.append("遺漏強制高低溫健康防護提醒。")

            if recommendation.global_limitations and not any(
                k in text
                for k in ("限制", "缺漏", "預報", "測站", "距離", "過期", "無法", "尚無", "代表性")
            ):
                errors.append("未揭露已記錄之資料品質或時空限制。")

        # 2. 禁止於存在資料限制時宣稱資料完整，或將模擬資料宣稱為官方即時連線
        if recommendation.global_limitations and any(
            bad in text for bad in ("所有資料皆完整", "沒有任何資料限制", "無任何資料缺漏")
        ):
            errors.append("與已記錄之資料限制互相矛盾。")

        if recommendation.is_mock_data and (
            any(claim in text for claim in ("官方即時連線", "真實官方預報"))
            and "模擬" not in text
        ):
            errors.append("模擬資料不得描述為真實官方即時資料。")

        # 3. 收集快照內合法的數值集合，防止 LLM 編造不存在的環境數據
        allowed_aqi: set[str] = set()
        allowed_uvi: set[str] = set()
        allowed_pop: set[str] = set()
        allowed_temp: set[str] = set()

        for snap in recommendation.snapshots:
            if snap.weather.temperature is not None:
                allowed_temp.add(str(int(round(snap.weather.temperature))))
                allowed_temp.add(f"{snap.weather.temperature:g}")
            if snap.weather.apparent_temperature is not None:
                allowed_temp.add(str(int(round(snap.weather.apparent_temperature))))
                allowed_temp.add(f"{snap.weather.apparent_temperature:g}")
            if snap.weather.precipitation_probability is not None:
                allowed_pop.add(str(int(round(snap.weather.precipitation_probability))))
                allowed_pop.add(f"{snap.weather.precipitation_probability:g}")
            if snap.weather.uv_index is not None:
                allowed_uvi.add(str(int(round(snap.weather.uv_index))))
                allowed_uvi.add(f"{snap.weather.uv_index:g}")
            if snap.air_quality.aqi is not None:
                allowed_aqi.add(str(snap.air_quality.aqi))

        for m in re.finditer(r"AQI\s*[:：]?\s*(\d+)", text, flags=re.IGNORECASE):
            val = m.group(1)
            if val not in allowed_aqi and not _is_threshold_reference(text, m.start(), m.end()):
                errors.append(f"偵測到未記錄之 AQI 數值：{val}。")

        for m in re.finditer(
            r"(?:UVI|紫外線指數)\s*[:：]?\s*(\d+(?:\.\d+)?)", text, flags=re.IGNORECASE
        ):
            val = m.group(1)
            if val not in allowed_uvi and not _is_threshold_reference(text, m.start(), m.end()):
                errors.append(f"偵測到未記錄之紫外線數值：{val}。")

        for m in re.finditer(r"(?:降雨機率|雨機率)[^\d\n]{0,6}(\d+)\s*%", text):
            val = m.group(1)
            if val not in allowed_pop and not _is_threshold_reference(text, m.start(), m.end()):
                errors.append(f"偵測到未記錄之降雨機率：{val}%。")

        for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s*(?:°C|℃)", text):
            val = m.group(1)
            if val not in allowed_temp and not _is_threshold_reference(text, m.start(), m.end()):
                errors.append(f"偵測到未記錄之溫度數值：{val}°C。")

        # 4. 不可對不可用空品之行程宣稱已知空品數值或正常
        all_aq_unavailable = bool(recommendation.snapshots) and all(
            s.air_quality_metadata.source_type == DataSourceType.UNAVAILABLE
            for s in recommendation.snapshots
        )
        if all_aq_unavailable and any(
            claim in text for claim in ("空氣品質良好", "空品良好", "AQI 正常")
        ):
            errors.append("所有站點皆無可用空品資料，不得宣稱空品良好或正常。")

        # 5. 防止提示注入誘使 AI 輸出未經授權之外部網址或 Markdown 超連結
        if re.search(
            r"(?:https?://|www\.)\S+|\[[^\]]+\]\(\s*https?://[^)]+\)",
            text,
            flags=re.IGNORECASE,
        ):
            errors.append("偵測到非預期之外部連結或網址。")

        return VerificationResult(passed=len(errors) == 0, reasons=errors)
