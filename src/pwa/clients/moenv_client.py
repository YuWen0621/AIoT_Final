"""模組 5（MOENV 真實 API Client）：串接環境部 AQX_P_432 即時測站與 AQF_P_01 空品區預報。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from pwa.clients.cache import TTLCache, get_shared_cache
from pwa.config import AppConfig, get_config

TW_TZ = timezone(timedelta(hours=8))
MOENV_BASE_URL = "https://data.moenv.gov.tw/api/v2"


class MOENVAPIError(RuntimeError):
    """環境部 API 呼叫或解析失敗時拋出。"""


class MOENVMissingKeyError(MOENVAPIError):
    """缺少 MOENV_API_KEY 時拋出。"""


def _safe_http_error(exc: Exception | None) -> str:
    """回傳不包含請求 URL 與金鑰查詢參數的安全錯誤摘要。"""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code} ({type(exc).__name__})"
    if exc is None:
        return "UnknownError"
    return type(exc).__name__


def _ci_dict(record: dict[str, Any]) -> dict[str, Any]:
    return {str(k).lower(): v for k, v in record.items()}


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    text = str(val).strip()
    if text in {"", "-", "ND", "N/A", "null", "None"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _safe_int(val: Any) -> int | None:
    f = _safe_float(val)
    return int(round(f)) if f is not None else None


def _parse_aqi_or_range(val: Any) -> tuple[int | None, str | None]:
    """解析單一 AQI 整數或預報區間（例如 '50-70'），回傳 (保守上限數值, 原始區間字串)。"""
    if val is None:
        return None, None
    text = str(val).strip()
    if not text or text in {"-", "ND", "N/A"}:
        return None, None

    range_match = re.match(r"^(\d+)\s*[-~～]\s*(\d+)$", text)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        return max(low, high), f"{low}–{high}"

    single = _safe_int(text)
    return single, None


def _normalize_pollutant_name(raw: str | None) -> str | None:
    """將環境部中文／英文污染物名稱正規化為一致代號，同時保留關鍵辨識（PM2.5 vs O3）。"""
    if not raw:
        return None
    text = raw.strip()
    if not text or text in {"-", "無"}:
        return None
    upper = text.upper()
    if "細懸浮微粒" in text or "PM2.5" in upper:
        if "臭氧" in text or "O3" in upper:
            return "O3 / PM2.5"
        return "PM2.5"
    if "懸浮微粒" in text or "PM10" in upper:
        return "PM10"
    if "臭氧" in text or "O3" in upper:
        return "O3"
    if "二氧化氮" in text or "NO2" in upper:
        return "NO2"
    if "二氧化硫" in text or "SO2" in upper:
        return "SO2"
    if "一氧化碳" in text or upper == "CO":
        return "CO"
    return text


def _parse_moenv_dt(val: str | None) -> datetime | None:
    if not val or not isinstance(val, str):
        return None
    text = val.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=TW_TZ)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=TW_TZ)
    except ValueError:
        return None


def _extract_records(payload: Any, dataset_id: str) -> list[dict[str, Any]]:
    """相容環境部 API v2 回傳頂層 list 或 dict({'records': [...]}) 結構，並檢查異常回應。"""
    if isinstance(payload, list):
        if payload and not any(isinstance(item, dict) for item in payload):
            raise MOENVAPIError(f"環境部 {dataset_id} 回傳列表內容格式異常，無法解析測站/預報物件。")
        return [item for item in payload if isinstance(item, dict)]

    if isinstance(payload, dict):
        for key in ("records", "Records", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return [item for item in val if isinstance(item, dict)]
        for err_key in ("error", "message", "detail", "msg", "Message"):
            if payload.get(err_key):
                raise MOENVAPIError(f"環境部 {dataset_id} API 回應錯誤：{payload[err_key]}")
        raise MOENVAPIError(f"環境部 {dataset_id} 回傳格式異常：缺少 records 陣列。")

    raise MOENVAPIError(
        f"環境部 {dataset_id} 回傳非預期資料型別（{type(payload).__name__}）。"
    )


def parse_aqx_p_432_records(payload: Any) -> list[dict[str, Any]]:
    """將環境部 AQX_P_432 JSON（list 或 dict）轉換為與 QualityAligner 相容之測站清單。"""
    records = _extract_records(payload, "AQX_P_432")

    stations: list[dict[str, Any]] = []
    for raw in records:
        row = _ci_dict(raw)
        lat = _safe_float(row.get("latitude"))
        lon = _safe_float(row.get("longitude"))
        sitename = str(row.get("sitename") or "").strip()
        if not sitename or lat is None or lon is None:
            continue

        pollutant_values: dict[str, float] = {}
        for key, label in [
            ("pm2.5", "PM2.5"),
            ("pm10", "PM10"),
            ("o3", "O3"),
            ("o3_8hr", "O3_8hr"),
            ("so2", "SO2"),
            ("co", "CO"),
            ("no2", "NO2"),
        ]:
            num = _safe_float(row.get(key))
            if num is not None:
                pollutant_values[label] = num

        stations.append(
            {
                "station_name": f"{sitename}測站",
                "county": str(row.get("county") or "").strip(),
                "lat": lat,
                "lon": lon,
                "aqi": _safe_int(row.get("aqi")),
                "major_pollutant": _normalize_pollutant_name(row.get("pollutant")),
                "status": str(row.get("status") or "").strip(),
                "pollutant_values": pollutant_values,
                "published_at": _parse_moenv_dt(row.get("publishtime")),
            }
        )
    return stations


def parse_aqf_p_01_records(payload: Any) -> dict[tuple[str, date], dict[str, Any]]:
    """將環境部 AQF_P_01 空品預報 JSON（list 或 dict）轉換為 (空品區, 預報日期) 索引。"""
    records = _extract_records(payload, "AQF_P_01")

    forecasts: dict[tuple[str, date], dict[str, Any]] = {}
    for raw in records:
        row = _ci_dict(raw)
        area = str(row.get("area") or "").strip()
        fc_date_str = str(row.get("forecastdate") or "").strip()
        if not area or not fc_date_str:
            continue
        try:
            fc_date = date.fromisoformat(fc_date_str[:10])
        except ValueError:
            continue

        aqi_val, aqi_range = _parse_aqi_or_range(row.get("aqi"))
        pub_dt = _parse_moenv_dt(row.get("publishtime"))
        time_period = str(row.get("timeperiod") or "全日").strip()

        key = (area, fc_date)
        # 若同區同日有多筆時段（例如整日/上午/下午），優先保留「整日/全日」或較新發布者
        existing = forecasts.get(key)
        if existing is not None:
            existing_pub = existing.get("published_at")
            if existing.get("time_period") in {"整日", "全日"} and (
                pub_dt is None or (existing_pub and pub_dt <= existing_pub)
            ):
                continue

        forecasts[key] = {
            "area": area,
            "forecast_date": fc_date,
            "time_period": time_period,
            "aqi": aqi_val,
            "aqi_range": aqi_range,
            "major_pollutant": _normalize_pollutant_name(row.get("majorpollutant")),
            "minor_pollutant": _normalize_pollutant_name(row.get("minorpollutant")),
            "published_at": pub_dt,
            "content": str(row.get("content") or "").strip(),
        }
    return forecasts


class MOENVClient:
    """環境部 OpenData API 客戶端（AQX_P_432 即時測站與 AQF_P_01 空品區預報）。"""

    def __init__(
        self,
        config: AppConfig | None = None,
        cache: TTLCache | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config or get_config()
        self.cache = cache or get_shared_cache()
        self._external_client = http_client

    def _fetch_dataset(self, data_id: str, ttl_seconds: int) -> Any:
        if not self.config.moenv_api_key:
            raise MOENVMissingKeyError(
                "未設定 MOENV_API_KEY，無法連線環境部 API。請於 .env 填入 MOENV_API_KEY。"
            )

        cache_key = f"moenv:{data_id}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{MOENV_BASE_URL}/{data_id}"
        params = {
            "api_key": self.config.moenv_api_key,
            "limit": 1000,
            "format": "json",
        }

        last_exc: Exception | None = None
        for _attempt in range(2):
            try:
                if self._external_client is not None:
                    resp = self._external_client.get(url, params=params)
                else:
                    with httpx.Client(timeout=10.0) as client:
                        resp = client.get(url, params=params)

                if resp.status_code in {401, 403}:
                    raise MOENVAPIError("環境部 API 金鑰驗證失敗（401/403），請確認 MOENV_API_KEY。")
                resp.raise_for_status()
                data = resp.json()
                self.cache.set(cache_key, data, ttl_seconds=ttl_seconds)
                return data
            except MOENVAPIError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc

        raise MOENVAPIError(f"連線環境部資料集 {data_id} 失敗（{_safe_http_error(last_exc)}）。")

    def fetch_realtime_stations(self) -> list[dict[str, Any]]:
        """取得全臺環境部即時空氣品質測站資料（AQX_P_432）。"""
        payload = self._fetch_dataset("AQX_P_432", ttl_seconds=600)
        return parse_aqx_p_432_records(payload)

    def fetch_area_forecasts(self) -> dict[tuple[str, date], dict[str, Any]]:
        """取得全臺空品區預報資料（AQF_P_01）。"""
        payload = self._fetch_dataset("AQF_P_01", ttl_seconds=1800)
        return parse_aqf_p_01_records(payload)
