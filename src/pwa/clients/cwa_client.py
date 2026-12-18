"""模組 5（CWA 真實 API Client）：串接中央氣象署 F-D0047 系列鄉鎮與縣市天氣預報。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from pwa.clients.cache import TTLCache, get_shared_cache
from pwa.config import AppConfig, get_config
from pwa.models import (
    DataSourceType,
    ItinerarySegment,
    SourceMetadata,
    WeatherSnapshotData,
)

TW_TZ = timezone(timedelta(hours=8))
CWA_BASE_URL = "https://opendata.cwa.gov.tw/api/v1/rest/datastore"

# 中央氣象署各縣市鄉鎮預報代碼對照（3 天逐 3 小時, 1 週逐 12 小時）
CWA_COUNTY_DATASET_IDS: dict[str, tuple[str, str]] = {
    "宜蘭縣": ("F-D0047-001", "F-D0047-003"),
    "桃園市": ("F-D0047-005", "F-D0047-007"),
    "新竹縣": ("F-D0047-009", "F-D0047-011"),
    "苗栗縣": ("F-D0047-013", "F-D0047-015"),
    "彰化縣": ("F-D0047-017", "F-D0047-019"),
    "南投縣": ("F-D0047-021", "F-D0047-023"),
    "雲林縣": ("F-D0047-025", "F-D0047-027"),
    "嘉義縣": ("F-D0047-029", "F-D0047-031"),
    "屏東縣": ("F-D0047-033", "F-D0047-035"),
    "臺東縣": ("F-D0047-037", "F-D0047-039"),
    "花蓮縣": ("F-D0047-041", "F-D0047-043"),
    "澎湖縣": ("F-D0047-045", "F-D0047-047"),
    "基隆市": ("F-D0047-049", "F-D0047-051"),
    "新竹市": ("F-D0047-053", "F-D0047-055"),
    "嘉義市": ("F-D0047-057", "F-D0047-059"),
    "臺北市": ("F-D0047-061", "F-D0047-063"),
    "高雄市": ("F-D0047-065", "F-D0047-067"),
    "新北市": ("F-D0047-069", "F-D0047-071"),
    "臺中市": ("F-D0047-073", "F-D0047-075"),
    "臺南市": ("F-D0047-077", "F-D0047-079"),
    "連江縣": ("F-D0047-081", "F-D0047-083"),
    "金門縣": ("F-D0047-085", "F-D0047-087"),
}


class CWAAPIError(RuntimeError):
    """中央氣象署 API 呼叫或解析失敗時拋出。"""


class CWAMissingKeyError(CWAAPIError):
    """缺少 CWA_API_KEY 時拋出。"""


def _safe_http_error(exc: Exception | None) -> str:
    """回傳不包含請求 URL 與金鑰查詢參數的安全錯誤摘要。"""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code} ({type(exc).__name__})"
    if exc is None:
        return "UnknownError"
    return type(exc).__name__


def _get_ci(mapping: dict[str, Any], *keys: str) -> Any:
    """大小寫不敏感查詢字典欄位。"""
    lowered = {k.lower(): v for k, v in mapping.items()}
    for k in keys:
        if k.lower() in lowered:
            return lowered[k.lower()]
    return None


def _parse_dt(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=TW_TZ)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(text, fmt).replace(tzinfo=TW_TZ)
            except ValueError:
                continue
    return None


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip()
    if text in {"", "-", "NA", "N/A", "null", "None"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _extract_element_value(element_name: str, time_slot: dict[str, Any]) -> tuple[str | None, float | None]:
    """相容 CWA 新舊版 ElementValue 與 parameter 結構，回傳 (文字值, 數值)。"""
    ev_raw = _get_ci(time_slot, "ElementValue", "elementValue")
    if ev_raw is None:
        ev_raw = _get_ci(time_slot, "parameter", "Parameter")
    ev_raw = ev_raw or []
    ev_list = [ev_raw] if isinstance(ev_raw, dict) else ev_raw
    if not ev_list:
        return None, None

    first = ev_list[0] if isinstance(ev_list[0], dict) else {}
    el_upper = element_name.upper()
    # 新版 PascalCase 語意鍵值對照
    semantic_keys_by_hint = [
        "Temperature",
        "ApparentTemperature",
        "RelativeHumidity",
        "ProbabilityOfPrecipitation",
        "UVIndex",
        "Weather",
        "WeatherDescription",
        "value",
        "Value",
    ]
    # 若為特定要素，優先取對應鍵值
    if "溫度" in element_name or el_upper in {"T", "AT"}:
        if "體感" in element_name or el_upper == "AT":
            v = _get_ci(first, "ApparentTemperature", "MaxAT", "MinAT", "Temperature", "value")
            return (str(v) if v is not None else None), _safe_float(v)
        v = _get_ci(first, "Temperature", "MaxT", "MinT", "value")
        return (str(v) if v is not None else None), _safe_float(v)

    if "濕度" in element_name or el_upper == "RH":
        v = _get_ci(first, "RelativeHumidity", "value")
        return (str(v) if v is not None else None), _safe_float(v)

    if "降雨" in element_name or "POP" in el_upper:
        v = _get_ci(first, "ProbabilityOfPrecipitation", "value")
        return (str(v) if v is not None else None), _safe_float(v)

    if "紫外線" in element_name or el_upper in {"UVI", "UVINDEX"}:
        v = _get_ci(first, "UVIndex", "uvIndex", "value")
        return (str(v) if v is not None else None), _safe_float(v)

    if "天氣現象" in element_name or el_upper == "WX":
        v = _get_ci(first, "Weather", "value")
        return (str(v) if v is not None else None), None

    if "天氣預報綜合描述" in element_name or el_upper == "WEATHERDESCRIPTION":
        v = _get_ci(first, "WeatherDescription", "value")
        return (str(v) if v is not None else None), None

    for key in semantic_keys_by_hint:
        v = _get_ci(first, key)
        if v is not None:
            return str(v), _safe_float(v)
    return None, None


def _match_time_slot(
    times: list[dict[str, Any]], target_start: datetime, target_end: datetime
) -> dict[str, Any] | None:
    """找出與行程區間重疊或最接近的 CWA 預報時段。"""
    midpoint = target_start + (target_end - target_start) / 2
    best_overlap: dict[str, Any] | None = None
    best_overlap_seconds = -1.0
    nearest_slot: dict[str, Any] | None = None
    nearest_diff = float("inf")

    for slot in times:
        st = _parse_dt(_get_ci(slot, "StartTime", "startTime", "DataTime", "dataTime"))
        et = _parse_dt(_get_ci(slot, "EndTime", "endTime"))
        if st is None:
            continue
        if et is None:
            et = st + timedelta(hours=3)

        # 若時段有重疊，優先選擇重疊最長者
        overlap_start = max(st, target_start)
        overlap_end = min(et, target_end)
        if overlap_end > overlap_start:
            overlap_sec = (overlap_end - overlap_start).total_seconds()
            if overlap_sec > best_overlap_seconds:
                best_overlap_seconds = overlap_sec
                best_overlap = slot

        slot_mid = st + (et - st) / 2
        diff = abs((slot_mid - midpoint).total_seconds())
        if diff < nearest_diff:
            nearest_diff = diff
            nearest_slot = slot

    if best_overlap is not None:
        return best_overlap
    # 若完全無重疊，僅允許距離中心點 6 小時內之相鄰時段（避免遠期誤配）
    if nearest_slot is not None and nearest_diff <= 6 * 3600:
        return nearest_slot
    return None


def parse_cwa_payload(
    payload: dict[str, Any],
    target_location_name: str,
    target_start: datetime,
    target_end: datetime,
) -> dict[str, Any]:
    """從 CWA OpenData JSON 解析指定地點與時段的氣象要素與 metadata。"""
    if str(payload.get("success", "")).lower() not in {"true", "1"}:
        raise CWAAPIError("中央氣象署 API 回傳 success 非 true，請確認授權碼與查詢參數。")

    records = _get_ci(payload, "records") or {}
    locations_list = _get_ci(records, "Locations", "locations") or []
    if not locations_list:
        raise CWAAPIError("中央氣象署回傳資料缺少 Locations 區段。")

    matched_loc: dict[str, Any] | None = None
    matched_dataset_info: dict[str, Any] = {}
    matched_group: dict[str, Any] = {}
    target_norm = target_location_name.replace("台", "臺").strip()

    for group in locations_list:
        ds_info = _get_ci(group, "DatasetInfo", "datasetInfo") or {}
        loc_items = _get_ci(group, "Location", "location") or []
        for item in loc_items:
            name = str(_get_ci(item, "LocationName", "locationName") or "").replace("台", "臺").strip()
            if name == target_norm:
                matched_loc = item
                matched_dataset_info = ds_info
                matched_group = group
                break
        if matched_loc is not None:
            break

    if matched_loc is None:
        return {"found": False, "published_at": None, "elements": {}}

    published_at = _parse_dt(
        _get_ci(matched_dataset_info, "IssueTime", "issueTime", "Update", "update", "UpdateTime", "updateTime")
        or _get_ci(matched_group, "IssueTime", "issueTime", "Update", "update", "UpdateTime", "updateTime")
        or _get_ci(records, "IssueTime", "issueTime", "Update", "update", "UpdateTime", "updateTime")
    )
    weather_elements = _get_ci(matched_loc, "WeatherElement", "weatherElement") or []

    parsed: dict[str, Any] = {}
    forecast_windows: list[str] = []

    for el in weather_elements:
        el_name = str(_get_ci(el, "ElementName", "elementName") or "").strip()
        times = _get_ci(el, "Time", "time") or []
        slot = _match_time_slot(times, target_start, target_end)
        if slot is None:
            continue

        st_str = _get_ci(slot, "StartTime", "startTime", "DataTime", "dataTime")
        et_str = _get_ci(slot, "EndTime", "endTime")
        st_dt = _parse_dt(st_str)
        et_dt = _parse_dt(et_str)
        if st_dt and et_dt:
            forecast_windows.append(f"{st_dt.strftime('%Y-%m-%d %H:%M')} ~ {et_dt.strftime('%H:%M')}")
        elif st_dt:
            forecast_windows.append(st_dt.strftime("%Y-%m-%d %H:%M"))

        txt, num = _extract_element_value(el_name, slot)
        el_upper = el_name.upper()
        if el_name in {"溫度", "平均溫度", "T"} and num is not None:
            parsed["temperature"] = num
        elif el_name in {"體感溫度", "最高體感溫度", "AT"} and num is not None:
            parsed["apparent_temperature"] = num
        elif el_name in {"相對濕度", "平均相對濕度", "RH"} and num is not None:
            parsed["humidity"] = num
        elif "降雨機率" in el_name or el_upper in {"POP", "POP6H", "POP12H"}:
            if num is not None:
                parsed["precipitation_probability"] = num
        elif "紫外線指數" in el_name or el_upper in {"UVI", "UVINDEX"}:
            if num is not None:
                parsed["uv_index"] = num
        elif "天氣現象" in el_name or el_upper == "WX":
            if txt:
                parsed["weather_description"] = txt
        elif ("天氣預報綜合描述" in el_name or el_upper == "WEATHERDESCRIPTION") and "weather_description" not in parsed:
            if txt:
                parsed["weather_description"] = txt.split("。")[0]

    return {
        "found": True,
        "location_name": _get_ci(matched_loc, "LocationName", "locationName"),
        "published_at": published_at,
        "forecast_window": forecast_windows[0] if forecast_windows else None,
        "elements": parsed,
    }


class CWAClient:
    """中央氣象署 OpenData API 客戶端（支援鄉鎮預報與 F-D0047-089/091 縣市備援）。"""

    def __init__(
        self,
        config: AppConfig | None = None,
        cache: TTLCache | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config or get_config()
        self.cache = cache or get_shared_cache()
        self._external_client = http_client

    def _get_dataset(self, dataset_id: str, location_name: str) -> dict[str, Any]:
        if not self.config.cwa_api_key:
            raise CWAMissingKeyError(
                "未設定 CWA_API_KEY，無法連線中央氣象署 API。請於 .env 填入 CWA_API_KEY。"
            )

        cache_key = f"cwa:{dataset_id}:{location_name}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{CWA_BASE_URL}/{dataset_id}"
        params = {
            "Authorization": self.config.cwa_api_key,
            "LocationName": location_name,
            "format": "JSON",
        }

        last_exc: Exception | None = None
        for _attempt in range(2):
            try:
                if self._external_client is not None:
                    resp = self._external_client.get(url, params=params)
                else:
                    with httpx.Client(timeout=10.0) as client:
                        resp = client.get(url, params=params)

                if resp.status_code == 401 or resp.status_code == 403:
                    raise CWAAPIError("中央氣象署 API 授權失敗（401/403），請確認 CWA_API_KEY 是否有效。")
                resp.raise_for_status()
                data = resp.json()
                self.cache.set(cache_key, data, ttl_seconds=600)
                return data
            except CWAAPIError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc

        raise CWAAPIError(f"連線中央氣象署資料集 {dataset_id} 失敗（{_safe_http_error(last_exc)}）。")

    def fetch_weather_for_segment(
        self, segment: ItinerarySegment, now: datetime
    ) -> tuple[WeatherSnapshotData, SourceMetadata, list[str]]:
        """依行程地點與日期抓取 3 日預報與 1 週預報（含紫外線指數），保留完整來源 metadata。"""
        days_ahead = (segment.start_time.date() - now.date()).days
        notes: list[str] = []

        if days_ahead < 0 or days_ahead > 7:
            return (
                WeatherSnapshotData(),
                SourceMetadata(
                    source_type=DataSourceType.UNAVAILABLE,
                    source_name="中央氣象署 OpenData（超出 7 日預報範圍）",
                    is_mock=False,
                    spatial_reference="none",
                    fetched_at=now,
                ),
                ["行程日期超出中央氣象署 7 日天氣預報範圍，無法取得預報數據。"],
            )

        county_pair = CWA_COUNTY_DATASET_IDS.get(segment.county)
        used_datasets: list[str] = []
        spatial_ref: str = "township"
        merged_elements: dict[str, Any] = {}
        published_at: datetime | None = None
        forecast_window: str | None = None

        # 1. 優先查詢該縣市對應的「鄉鎮層級」資料集（F-D0047-001~087），失敗或無對應時退回 F-D0047-089/091 縣市資料集
        if county_pair is not None:
            ds_3d, ds_7d = county_pair
            if days_ahead <= 2:
                try:
                    payload_3d = self._get_dataset(ds_3d, segment.township)
                    res_3d = parse_cwa_payload(
                        payload_3d, segment.township, segment.start_time, segment.end_time
                    )
                    if res_3d["found"]:
                        used_datasets.append(ds_3d)
                        merged_elements.update(res_3d["elements"])
                        published_at = res_3d["published_at"] or published_at
                        forecast_window = res_3d.get("forecast_window") or forecast_window
                except CWAMissingKeyError:
                    raise
                except CWAAPIError:
                    # 若單一縣市鄉鎮端點未命中，保留給全臺 F-D0047-089 接手
                    pass

            # 1 週預報用於補齊紫外線指數（F-D0047-089/3日無紫外線）及第 3–7 天預報
            try:
                payload_7d = self._get_dataset(ds_7d, segment.township)
                res_7d = parse_cwa_payload(
                    payload_7d, segment.township, segment.start_time, segment.end_time
                )
                if res_7d["found"]:
                    used_datasets.append(ds_7d)
                    for k, v in res_7d["elements"].items():
                        merged_elements.setdefault(k, v)
                    published_at = published_at or res_7d["published_at"]
                    forecast_window = forecast_window or res_7d.get("forecast_window")
            except CWAMissingKeyError:
                raise
            except CWAAPIError:
                pass

        # 2. 若縣市鄉鎮資料集未命中，使用全臺 F-D0047-089 / F-D0047-091（縣市層級）
        if not merged_elements:
            spatial_ref = "township"
            if days_ahead <= 2:
                p89 = self._get_dataset("F-D0047-089", segment.county)
                r89 = parse_cwa_payload(p89, segment.county, segment.start_time, segment.end_time)
                if r89["found"]:
                    used_datasets.append("F-D0047-089")
                    merged_elements.update(r89["elements"])
                    published_at = r89["published_at"] or published_at
                    forecast_window = r89.get("forecast_window") or forecast_window

            p91 = self._get_dataset("F-D0047-091", segment.county)
            r91 = parse_cwa_payload(p91, segment.county, segment.start_time, segment.end_time)
            if r91["found"]:
                used_datasets.append("F-D0047-091")
                for k, v in r91["elements"].items():
                    merged_elements.setdefault(k, v)
                published_at = published_at or r91["published_at"]
                forecast_window = forecast_window or r91.get("forecast_window")
            if used_datasets:
                notes.append(
                    f"氣象預報採用中央氣象署全臺彙整資料集（{', '.join(used_datasets)}）之「{segment.county}」代表預報。"
                )

        if not merged_elements:
            return (
                WeatherSnapshotData(),
                SourceMetadata(
                    source_type=DataSourceType.UNAVAILABLE,
                    source_name="中央氣象署 OpenData（無對應時段預報）",
                    is_mock=False,
                    spatial_reference="none",
                    fetched_at=now,
                ),
                ["中央氣象署 API 回傳資料中找不到符合該地點或時段的預報數值。"],
            )

        # 夜間時段 CWA 1 週預報可能無紫外線欄位，夜間預設可視為 0 並註明
        hour = segment.start_time.hour
        if "uv_index" not in merged_elements and (hour >= 18 or hour < 6):
            merged_elements["uv_index"] = 0.0

        source_type = (
            DataSourceType.CWA_TOWNSHIP_3D if days_ahead <= 2 else DataSourceType.CWA_TOWNSHIP_7D
        )
        ds_label = " + ".join(used_datasets) if used_datasets else "F-D0047"

        weather = WeatherSnapshotData(
            temperature=merged_elements.get("temperature"),
            apparent_temperature=merged_elements.get("apparent_temperature"),
            humidity=merged_elements.get("humidity"),
            precipitation_probability=merged_elements.get("precipitation_probability"),
            uv_index=merged_elements.get("uv_index"),
            weather_description=merged_elements.get("weather_description"),
        )
        meta = SourceMetadata(
            source_type=source_type,
            source_name=f"中央氣象署 OpenData（{ds_label}）",
            is_mock=False,
            spatial_reference=spatial_ref,
            observed_or_forecast_time=forecast_window
            or f"{segment.start_time.strftime('%Y-%m-%d %H:%M')} ~ {segment.end_time.strftime('%H:%M')}",
            published_at=published_at,
            fetched_at=now,
        )
        return weather, meta, notes
