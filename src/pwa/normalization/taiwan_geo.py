"""模組 3：臺灣地點與時段標準化（排除站間移動路徑分析）。"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from pwa.config import get_config
from pwa.models import DraftItinerarySegment, ItinerarySegment

# 全臺 22 縣市對應環境部 10 大空品區對照表
COUNTY_AIR_QUALITY_MAP: dict[str, str] = {
    "臺北市": "北部",
    "新北市": "北部",
    "基隆市": "北部",
    "桃園市": "北部",
    "新竹市": "竹苗",
    "新竹縣": "竹苗",
    "苗栗縣": "竹苗",
    "臺中市": "中部",
    "彰化縣": "中部",
    "南投縣": "中部",
    "雲林縣": "雲嘉南",
    "嘉義市": "雲嘉南",
    "嘉義縣": "雲嘉南",
    "臺南市": "雲嘉南",
    "高雄市": "高屏",
    "屏東縣": "高屏",
    "宜蘭縣": "宜蘭",
    "花蓮縣": "花東",
    "臺東縣": "花東",
    "澎湖縣": "澎湖",
    "金門縣": "金門",
    "連江縣": "馬祖",
}


class LocationOutOfScopeError(ValueError):
    """地點非臺灣範圍或無法解析時拋出。"""


class SegmentValidationError(ValueError):
    """行程段欄位未通過驗證時拋出。"""


def _normalize_tai_char(text: str) -> str:
    """將常見異體字『台』標準化為官方寫法『臺』。"""
    return text.strip().replace("台", "臺").replace(" ", "")


def load_taiwan_locations(path: Path | None = None) -> list[dict[str, Any]]:
    """載入內建或已由 CWA 官方同步之臺灣行政區與空品區對照表。"""
    target = path or (get_config().data_dir / "taiwan_locations.json")
    with target.open("r", encoding="utf-8") as f:
        return json.load(f)


def list_selectable_locations() -> list[str]:
    """回傳可供 UI 下拉選單顯示的標準地點名稱列表（縣市 + 鄉鎮市區）。"""
    rows = load_taiwan_locations()
    labels: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if "alias_of" in row:
            continue
        label = f"{row['county']}{row['township']}"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def resolve_taiwan_location(place_name: str) -> dict[str, Any]:
    """將使用者輸入地名解析為臺灣標準縣市、鄉鎮市區、座標與空品區。"""
    cleaned = _normalize_tai_char(place_name)
    if not cleaned:
        raise LocationOutOfScopeError("地點不可為空白。")

    rows = load_taiwan_locations()

    # 1. 完全比對「縣市+鄉鎮」或「鄉鎮」
    for row in rows:
        full_name = _normalize_tai_char(f"{row['county']}{row['township']}")
        township = _normalize_tai_char(row["township"])
        if cleaned == full_name or cleaned == township:
            return row

    # 2. 包含比對（例如「臺中市南區中興大學」或「彰化市火車站」）
    for row in rows:
        full_name = _normalize_tai_char(f"{row['county']}{row['township']}")
        if full_name in cleaned:
            return row

    for row in rows:
        township = _normalize_tai_char(row["township"])
        if len(township) >= 2 and township in cleaned:
            return row

    # 3. 僅輸入縣市時，對應到該縣市代表座標
    for row in rows:
        county = _normalize_tai_char(row["county"])
        county_short = county.rstrip("縣市")
        if cleaned == county or (len(county_short) >= 2 and cleaned == county_short):
            return row

    raise LocationOutOfScopeError(
        f"無法將「{place_name}」解析為臺灣境內有效行政區或地點（系統僅服務臺灣地區且不提供跨國位置）。"
    )


def normalize_segment(
    draft: DraftItinerarySegment,
    itinerary_id: str,
    segment_id: str | None = None,
) -> ItinerarySegment:
    """將已驗證的草稿轉換為標準化 ItinerarySegment；僅處理停留站點，不分析站間移動路線。"""
    if draft.validation_errors:
        raise SegmentValidationError("；".join(draft.validation_errors))
    if draft.needs_confirmation:
        raise SegmentValidationError("此行程段尚有待確認欄位，確認前不可進入標準化流程。")
    if not (
        draft.place_name
        and draft.start_time
        and draft.end_time
        and draft.activity_type
        and draft.outdoor_exposure_level
    ):
        raise SegmentValidationError("行程段缺少必要欄位。")

    geo = resolve_taiwan_location(draft.place_name)
    resolved_township = geo.get("alias_of", geo["township"])

    return ItinerarySegment(
        segment_id=segment_id or f"seg-{uuid.uuid4().hex[:8]}",
        itinerary_id=itinerary_id,
        place_name=draft.place_name,
        latitude=float(geo["lat"]),
        longitude=float(geo["lon"]),
        county=geo["county"],
        township=resolved_township,
        air_quality_area=geo.get("air_quality_area")
        or COUNTY_AIR_QUALITY_MAP.get(geo["county"], "未知"),
        start_time=draft.start_time,
        end_time=draft.end_time,
        activity_type=draft.activity_type,
        outdoor_exposure_level=draft.outdoor_exposure_level,
    )
