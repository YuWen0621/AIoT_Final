"""從中央氣象署官方 F-D0047-001~087 資料集同步全臺 368 個鄉鎮市區及座標至 data/taiwan_locations.json。

使用方式（需先於 .env 設定 CWA_API_KEY）：
    python scripts/sync_cwa_townships.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pwa.clients.cwa_client import CWA_BASE_URL, CWA_COUNTY_DATASET_IDS  # noqa: E402
from pwa.config import get_config  # noqa: E402
from pwa.normalization.taiwan_geo import COUNTY_AIR_QUALITY_MAP  # noqa: E402


def main() -> None:
    cfg = get_config()
    if not cfg.cwa_api_key:
        raise SystemExit("錯誤：請先在 .env 設定有效的 CWA_API_KEY 後再執行同步。")

    rows: list[dict[str, object]] = []
    with httpx.Client(timeout=15.0) as client:
        for county, (ds_3d, _ds_7d) in CWA_COUNTY_DATASET_IDS.items():
            resp = client.get(
                f"{CWA_BASE_URL}/{ds_3d}",
                params={"Authorization": cfg.cwa_api_key, "format": "JSON"},
            )
            resp.raise_for_status()
            payload = resp.json()
            locs = payload.get("records", {}).get("Locations", []) or payload.get("records", {}).get("locations", [])
            for group in locs:
                items = group.get("Location", []) or group.get("location", [])
                for item in items:
                    name = item.get("LocationName") or item.get("locationName")
                    lat = item.get("Latitude") or item.get("latitude")
                    lon = item.get("Longitude") or item.get("longitude")
                    if name and lat and lon:
                        rows.append(
                            {
                                "county": county,
                                "township": str(name).strip(),
                                "air_quality_area": COUNTY_AIR_QUALITY_MAP[county],
                                "lat": round(float(lat), 5),
                                "lon": round(float(lon), 5),
                            }
                        )

    out_path = cfg.data_dir / "taiwan_locations.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    print(f"已成功從 CWA 官方端點同步 {len(rows)} 筆鄉鎮市區資料至 {out_path}")


if __name__ == "__main__":
    main()
