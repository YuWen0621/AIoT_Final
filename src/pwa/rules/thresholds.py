"""模組 7 門檻定義：集中管理對應官方指引之版本化規則門檻（v1.0-mvp）。"""

from __future__ import annotations

RULE_VERSION = "v1.0-mvp"

# 降雨機率 (%) 門檻（對應 CWA 降雨機率風險觀念與個人雨具接受度）
RAIN_HIGH_POP_PCT = 70.0
RAIN_MOD_POP_PCT = 50.0
RAIN_LOW_POP_PCT = 30.0

# 紫外線指數（WHO / CWA 官方分級）
UV_VERY_HIGH = 8.0   # 過量/危險級 -> critical_health
UV_HIGH = 6.0        # 高量級 -> standard/mandatory health
UV_MODERATE = 3.0    # 中量級 -> WHO 建議防曬起點

# 空氣品質 AQI（MOENV 分級）
AQI_UNHEALTHY_ALL = 151
AQI_UNHEALTHY_SENSITIVE = 101
AQI_MODERATE = 51

# 冷熱舒適基礎溫度（°C）
TEMP_HEAT_CRITICAL = 35.0
TEMP_HEAT_WARM = 30.0
TEMP_HUMID_WARM = 28.0
HUMIDITY_MUGGY = 75.0
TEMP_COOL = 20.0
TEMP_COLD = 16.0
TEMP_EXTREME_COLD = 10.0
