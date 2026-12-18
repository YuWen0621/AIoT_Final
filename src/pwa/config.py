"""集中管理環境變數（.env / OS env 與 Streamlit Secrets）、資料模式與門檻設定。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 單一集中預設之 Google Gemini 免費額度輕量級模型，可透過環境變數或 Secrets 之 LLM_MODEL 覆寫
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

# 安全防護與資源使用上限
MAX_NL_INPUT_CHARS = 500
MAX_QA_INPUT_CHARS = 300
MAX_ITINERARY_STOPS = 10
MAX_LLM_HISTORY_TURNS = 8
API_COOLDOWN_SECONDS = 3.0
IN_FLIGHT_STALE_SECONDS = 25.0
GEMINI_RPM_LIMIT = 12
GEMINI_RATE_WINDOW_SECONDS = 60.0


def _read_setting(key: str, default: str = "") -> str:
    """依序從系統環境變數 / .env 及 Streamlit Secrets 讀取設定，缺少 secrets.toml 時不中斷。"""
    env_val = os.getenv(key)
    if env_val is not None and env_val.strip():
        return env_val.strip()

    try:
        from streamlit.runtime import exists as st_runtime_exists

        if st_runtime_exists():
            import streamlit as st

            if key in st.secrets:
                sec_val = st.secrets[key]
                if sec_val is not None:
                    return str(sec_val).strip()
    except Exception:
        # 非 Streamlit 執行環境、尚未設定 secrets.toml 或無權限讀取時安全忽略
        pass

    return default


@dataclass(frozen=True)
class AppConfig:
    """應用程式執行設定。"""

    data_mode: str = "live"
    cwa_api_key: str = ""
    moenv_api_key: str = ""
    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = ""
    db_path: Path = PROJECT_ROOT / "data/pwa_local.db"
    data_dir: Path = PROJECT_ROOT / "data"

    # 時空品質門檻（對齊 IMPLEMENTATION_PLAN.md）
    cwa_stale_hours: int = 12
    moenv_realtime_stale_hours: int = 2
    max_station_distance_km: float = 15.0
    rule_version: str = "v1.0-mvp"

    @property
    def has_cwa_key(self) -> bool:
        """是否已設定 CWA_API_KEY。"""
        return bool(self.cwa_api_key.strip())

    @property
    def has_moenv_key(self) -> bool:
        """是否已設定 MOENV_API_KEY。"""
        return bool(self.moenv_api_key.strip())

    @property
    def has_llm_key(self) -> bool:
        """是否已設定 LLM_API_KEY。"""
        return bool(self.llm_api_key.strip())

    @property
    def effective_llm_model(self) -> str:
        """回傳實際使用之模型名稱（優先讀取 LLM_MODEL，否則使用集中預設）。"""
        if self.llm_model.strip():
            return self.llm_model.strip()
        if self.llm_provider == "gemini":
            return DEFAULT_GEMINI_MODEL
        return "mock-deterministic"

    @property
    def is_mock_mode(self) -> bool:
        """目前是否處於純模擬展示資料模式。"""
        return self.data_mode == "mock" or (
            not self.has_cwa_key and not self.has_moenv_key
        )


def get_config() -> AppConfig:
    """每次讀取時載入 .env（若有）並支援 Streamlit Secrets，絕不輸出金鑰內容。"""
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)

    return AppConfig(
        data_mode=_read_setting("PWA_DATA_MODE", "live").lower(),
        cwa_api_key=_read_setting("CWA_API_KEY", ""),
        moenv_api_key=_read_setting("MOENV_API_KEY", ""),
        llm_provider=_read_setting("LLM_PROVIDER", "gemini").lower(),
        llm_api_key=_read_setting("LLM_API_KEY", ""),
        llm_model=_read_setting("LLM_MODEL", ""),
        db_path=PROJECT_ROOT / _read_setting("PWA_DB_PATH", "data/pwa_local.db"),
        data_dir=PROJECT_ROOT / "data",
    )
