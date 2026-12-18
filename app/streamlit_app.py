"""個人化天氣主播 (Personalized Weather Assistant) Web Application。"""

from __future__ import annotations

import copy
import os
import re
import sys
import time as time_mod
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

import streamlit as st

# 確保無論從何路徑啟動 streamlit，皆能正確匯入 src/pwa 與 app/
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
for p in (str(SRC_DIR), str(PROJECT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.components.recommendation_cards import (  # noqa: E402
    inject_design_system_css,
    render_brand_and_stepper,
    render_brand_header_html,
    render_hero_card,
    render_travel_guide,
)
from pwa.clients.llm_client import build_llm_client  # noqa: E402
from pwa.clients.mock_env_provider import TW_TZ  # noqa: E402
from pwa.config import (  # noqa: E402
    API_COOLDOWN_SECONDS,
    IN_FLIGHT_STALE_SECONDS,
    MAX_ITINERARY_STOPS,
    MAX_NL_INPUT_CHARS,
    MAX_QA_INPUT_CHARS,
    get_config,
)
from pwa.llm.explainer import GroundedExplainer  # noqa: E402
from pwa.models import ExplicitPreferences, OutdoorExposureLevel  # noqa: E402
from pwa.normalization.taiwan_geo import list_selectable_locations  # noqa: E402
from pwa.parsing.itinerary_parser import parse_natural_language  # noqa: E402
from pwa.pipeline import LiveModeSetupError, run_itinerary_pipeline  # noqa: E402
from pwa.storage.memory_store import apply_preference_update, get_preset_profiles  # noqa: E402

st.set_page_config(
    page_title="個人化天氣主播",
    page_icon="🌤️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

inject_design_system_css()

_EXPOSURE_OPTIONS = {
    "室內為主（短程移動）": OutdoorExposureLevel.LOW,
    "一般戶外（步行／逛街／通勤）": OutdoorExposureLevel.MODERATE,
    "長時間戶外（運動／健行／旅遊）": OutdoorExposureLevel.HIGH,
}
_EXPOSURE_TO_LABEL = {v: k for k, v in _EXPOSURE_OPTIONS.items()}
_ACTIVITY_PRESETS = [
    "步行上課",
    "上課",
    "戶外通勤",
    "騎車返家",
    "逛街",
    "吃飯",
    "戶外活動",
    "戶外運動",
    "戶外參訪",
    "戶外健行",
]
_SAMPLE_TRIPS = [
    (
        "臺中上課＋彰化逛街",
        "明天早上九點到臺中市南區上課，下午兩點到五點去彰化市逛街，晚上七點回臺中吃飯。",
    ),
    (
        "臺北通勤＋高雄運動",
        "今天上午十點到十二點在臺北市大安區戶外通勤，下午兩點到四點半在高雄市前鎮區戶外運動。",
    ),
]


def _active_backend_modes() -> tuple[str, str]:
    """正式網站預設使用 Live 官方資料與 Google Gemini；僅供內部自動化測試環境覆寫。"""
    if os.getenv("PWA_UI_TEST_MOCK", "").strip() == "1":
        return "mock", "mock"
    return "live", "gemini"


def _init_session_state() -> None:
    if "presets" not in st.session_state:
        st.session_state.presets = get_preset_profiles()
    if "profile" not in st.session_state:
        st.session_state.profile = st.session_state.presets["balanced_commuter"]
    if "step" not in st.session_state:
        st.session_state.step = "create"
    if "itinerary_rows" not in st.session_state:
        # 正式已確認行程（未確認草稿不得寫入此處）
        st.session_state.itinerary_rows = []
    if "draft_rows" not in st.session_state:
        # 確認頁顯示與編輯的獨立草稿清單
        st.session_state.draft_rows = []
    if "draft_origin" not in st.session_state:
        # "new_parsed" | "manual" | "edit_existing"
        st.session_state.draft_origin = "new_parsed"
    if "merge_strategy" not in st.session_state:
        # 當 itinerary_rows 非空且來源為 new_parsed/manual 時："replace" | "append"
        st.session_state.merge_strategy = "replace"
    if "nl_input" not in st.session_state:
        st.session_state.nl_input = ""
    if "nl_error" not in st.session_state:
        st.session_state.nl_error = None
    if "confirm_notice" not in st.session_state:
        st.session_state.confirm_notice = None
    if "editing_idx" not in st.session_state:
        st.session_state.editing_idx = None
    if "show_add_stop" not in st.session_state:
        st.session_state.show_add_stop = False
    if "last_result" not in st.session_state:
        st.session_state.last_result = None
    if "service_error" not in st.session_state:
        st.session_state.service_error = None
    if "qa_run_id" not in st.session_state:
        st.session_state.qa_run_id = None
    if "qa_history" not in st.session_state:
        st.session_state.qa_history = []
    if "cooldown_timestamps" not in st.session_state:
        st.session_state.cooldown_timestamps = {}
    if "in_flight_locks" not in st.session_state:
        # 依功能分桶記錄 (token, monotonic_ts)，避免單一請求中斷鎖死所有操作
        st.session_state.in_flight_locks = {}
    if "cooldown_notices" not in st.session_state:
        st.session_state.cooldown_notices = {}


def _clear_transient_notices() -> None:
    """切換頁面或離開當前步驟時清除暫時性錯誤與冷卻提示，避免過期警告殘留。"""
    st.session_state.nl_error = None
    st.session_state.confirm_notice = None
    st.session_state.cooldown_notices = {}


def _consume_cooldown_notice(bucket: str) -> str | None:
    notices = st.session_state.get("cooldown_notices")
    if isinstance(notices, dict):
        return notices.pop(bucket, None)
    return None


def _busy_or_cooldown_message(bucket: str, *, in_flight: bool) -> str:
    if bucket == "qa":
        return "請等待回應完成，不要連續點按快捷提問或發送訊息，請稍後再重新點按快捷提問或發送訊息。"
    if in_flight:
        return "上一筆請求仍在處理中，請等待完成後再重新點按。"
    return "請求過於頻繁，請稍後再重新點按。"


def _check_cooldown(bucket: str) -> bool:
    """檢查指定功能是否處於處理中或 3 秒冷卻期間（自動回收逾時殘留鎖）。"""
    now_mono = time_mod.monotonic()
    locks: dict[str, tuple[str, float]] = st.session_state.in_flight_locks
    active = locks.get(bucket)
    if active is not None:
        _, started_at = active
        elapsed = now_mono - started_at
        if elapsed >= IN_FLIGHT_STALE_SECONDS:
            locks.pop(bucket, None)
        else:
            st.session_state.cooldown_notices[bucket] = _busy_or_cooldown_message(
                bucket, in_flight=True
            )
            return False

    last_ts = st.session_state.cooldown_timestamps.get(bucket)
    if last_ts is not None and (now_mono - last_ts) < API_COOLDOWN_SECONDS:
        st.session_state.cooldown_notices[bucket] = _busy_or_cooldown_message(
            bucket, in_flight=False
        )
        return False

    st.session_state.cooldown_notices.pop(bucket, None)
    return True


def _acquire_request_slot(bucket: str) -> tuple[str, dict[str, tuple[str, float]]] | None:
    """取得分桶請求鎖與冷卻額度，失敗回傳 None。"""
    if not _check_cooldown(bucket):
        return None

    locks: dict[str, tuple[str, float]] = st.session_state.in_flight_locks
    token = uuid.uuid4().hex
    now_mono = time_mod.monotonic()
    locks[bucket] = (token, now_mono)
    st.session_state.cooldown_timestamps[bucket] = now_mono
    st.session_state.cooldown_notices.pop(bucket, None)
    return token, locks


def _release_request_slot(
    bucket: str,
    slot: tuple[str, dict[str, tuple[str, float]]] | None,
) -> None:
    """僅釋放與本次 token 相符的鎖；直接操作字典參考以確保流程中斷時仍能安全釋放。"""
    if slot is None:
        return
    token, locks = slot
    cur = locks.get(bucket)
    if cur is not None and cur[0] == token:
        locks.pop(bucket, None)
    state_locks = st.session_state.get("in_flight_locks")
    if isinstance(state_locks, dict) and state_locks is not locks:
        state_cur = state_locks.get(bucket)
        if state_cur is not None and state_cur[0] == token:
            state_locks.pop(bucket, None)


def _invalidate_analysis() -> None:
    """正式行程確認變更或偏好異動後清除過期分析結果與問答上下文。"""
    st.session_state.last_result = None
    st.session_state.service_error = None
    st.session_state.qa_run_id = None
    st.session_state.qa_history = []


def _drafts_to_confirm_rows(drafts) -> list[dict[str, Any]]:
    today = datetime.now(TW_TZ).date()
    rows: list[dict[str, Any]] = []
    for d in drafts:
        d_date = d.target_date or (
            d.start_time.date() if d.start_time else (d.end_time.date() if d.end_time else today)
        )
        s_clk = d.start_time.time() if d.start_time else None
        e_clk = d.end_time.time() if d.end_time else None
        rows.append(
            {
                "row_id": uuid.uuid4().hex[:6],
                "place_name": d.place_name,
                "date": d_date,
                "start_clock": s_clk,
                "end_clock": e_clk,
                "activity_type": d.activity_type or "一般活動",
                "outdoor_exposure_level": d.outdoor_exposure_level or OutdoorExposureLevel.MODERATE,
                "ambiguous_fields": list(d.ambiguous_fields),
                "validation_errors": list(d.validation_errors),
            }
        )
    return rows


def _row_missing_fields(row: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if not row.get("place_name"):
        missing.append("地點")
    if row.get("start_clock") is None:
        missing.append("開始時間")
    if row.get("end_clock") is None:
        missing.append("結束時間")
    elif row.get("start_clock") is not None and row["end_clock"] <= row["start_clock"]:
        missing.append("結束時間須晚於開始時間")
    if not (row.get("activity_type") or "").strip():
        missing.append("活動")
    return missing


def _execute_analysis() -> bool:
    if not st.session_state.itinerary_rows:
        return False
    if len(st.session_state.itinerary_rows) > MAX_ITINERARY_STOPS:
        st.session_state.service_error = f"單次行程最多支援 {MAX_ITINERARY_STOPS} 個停留站點，請精簡後再分析。"
        return False
    slot = _acquire_request_slot("analyze")
    if slot is None:
        return False

    cfg = get_config()
    data_mode, llm_mode = _active_backend_modes()
    raw_segments = []
    for row in st.session_state.itinerary_rows:
        start_dt = datetime.combine(row["date"], row["start_clock"], tzinfo=TW_TZ)
        end_dt = datetime.combine(row["date"], row["end_clock"], tzinfo=TW_TZ)
        raw_segments.append(
            {
                "place_name": row["place_name"],
                "start_time": start_dt,
                "end_time": end_dt,
                "activity_type": row["activity_type"],
                "outdoor_exposure_level": row["outdoor_exposure_level"],
            }
        )

    try:
        out = run_itinerary_pipeline(
            raw_segments=raw_segments,
            profile=st.session_state.profile,
            data_mode=data_mode,
            llm_mode=llm_mode,
            config=cfg,
        )
        st.session_state.service_error = None
        st.session_state.last_result = {
            "drafts": out.drafts,
            "recommendation": out.recommendation,
            "presentation": out.presentation,
            "api_errors": out.api_errors,
        }
        st.session_state.qa_run_id = out.recommendation.run_id if out.recommendation else None
        st.session_state.qa_history = []
        return True
    except LiveModeSetupError:
        st.session_state.service_error = (
            "目前尚未完成官方氣象與空氣品質服務設定，暫時無法取得即時預報。請稍後再試或檢查服務設定。"
        )
        st.session_state.last_result = None
        return False
    except ValueError as exc:
        st.session_state.service_error = str(exc)
        st.session_state.last_result = None
        return False
    except Exception:
        st.session_state.service_error = (
            "取得天氣與空氣品質資料時發生暫時性異常，請稍後再試一次。"
        )
        st.session_state.last_result = None
        return False
    finally:
        _release_request_slot("analyze", slot)


def _render_top_bar() -> None:
    col_brand, col_pref = st.columns([4.5, 1.5], vertical_alignment="center")
    with col_brand:
        st.markdown(render_brand_header_html(), unsafe_allow_html=True)

    with col_pref:
        with st.popover("我的偏好", use_container_width=True):
            st.markdown("#### 個人出行偏好")
            st.caption("調整後會依你的感受調整雨具、防曬與穿搭建議；重要健康提醒仍會保留。")
            profile = st.session_state.profile
            prefs = profile.explicit_preferences

            rain_map = {
                "averse": "容易擔心淋雨（提早提醒帶傘）",
                "balanced": "一般標準",
                "tolerant": "非必要不想多帶傘",
            }
            sun_map = {"high": "非常重視防曬", "medium": "一般防曬", "low": "較不在意日曬"}
            aq_map = {"high": "對空氣品質較敏感", "medium": "一般標準", "low": "僅空氣不佳時提醒"}
            thermal_map = {
                "cold_sensitive": "比較怕冷",
                "balanced": "冷熱感受適中",
                "heat_sensitive": "比較怕熱",
            }

            new_rain = st.selectbox(
                "雨具習慣",
                options=list(rain_map.keys()),
                index=list(rain_map.keys()).index(prefs.rain_tolerance),
                format_func=lambda x: rain_map[x],
            )
            new_sun = st.selectbox(
                "防曬程度",
                options=list(sun_map.keys()),
                index=list(sun_map.keys()).index(prefs.sun_protection_priority),
                format_func=lambda x: sun_map[x],
            )
            new_aq = st.selectbox(
                "空氣敏感度",
                options=list(aq_map.keys()),
                index=list(aq_map.keys()).index(prefs.air_quality_alert_sensitivity),
                format_func=lambda x: aq_map[x],
            )
            new_thermal = st.selectbox(
                "冷熱體感",
                options=list(thermal_map.keys()),
                index=list(thermal_map.keys()).index(prefs.thermal_preference),
                format_func=lambda x: thermal_map[x],
            )

            new_prefs = ExplicitPreferences(
                rain_tolerance=new_rain,
                sun_protection_priority=new_sun,
                air_quality_alert_sensitivity=new_aq,
                thermal_preference=new_thermal,
            )
            if new_prefs != prefs:
                st.session_state.profile = apply_preference_update(profile, new_prefs)
                if st.session_state.step == "guide" and st.session_state.itinerary_rows:
                    # 偏好調整立即重新計算；避免因短時間冷卻阻斷偏好切換更新
                    st.session_state.cooldown_timestamps.pop("analyze", None)
                    _execute_analysis()
                    st.rerun()
                else:
                    _invalidate_analysis()
                    st.success("已更新你的個人偏好。")


def _parse_and_enter_confirm(text: str) -> None:
    cleaned = text.strip()
    if not cleaned:
        st.session_state.nl_error = "請先輸入你想去的地點、時間與活動。"
        st.rerun()
        return
    if len(cleaned) > MAX_NL_INPUT_CHARS:
        st.session_state.nl_error = f"行程描述請勿超過 {MAX_NL_INPUT_CHARS} 字（目前為 {len(cleaned)} 字）。"
        st.rerun()
        return
    slot = _acquire_request_slot("nl")
    if slot is None:
        st.session_state.nl_error = _consume_cooldown_notice("nl")
        st.rerun()
        return

    cfg = get_config()
    _, llm_mode = _active_backend_modes()
    try:
        llm = build_llm_client(provider=llm_mode, config=cfg)
        res = parse_natural_language(cleaned, llm_client=llm, reference_now=datetime.now(TW_TZ))
    except Exception:
        st.session_state.nl_error = "解析行程時發生暫時性異常，請稍後再試或改用「手動建立行程」。"
        st.rerun()
        return
    finally:
        _release_request_slot("nl", slot)

    if not res.drafts:
        err_msg = "；".join(res.warnings) if res.warnings else "暫時無法從這段文字辨識出行程，請換個方式描述，或改用「手動建立行程」。"
        st.session_state.nl_error = err_msg
        st.rerun()
        return

    # 僅更新 draft_rows，確認前絕不更動原本正式行程 itinerary_rows；解析警示僅於確認頁顯示
    new_drafts = _drafts_to_confirm_rows(res.drafts)
    st.session_state.nl_error = None
    st.session_state.cooldown_notices.pop("nl", None)
    st.session_state.confirm_notice = "；".join(res.warnings) if res.warnings else None
    st.session_state.draft_rows = new_drafts
    st.session_state.draft_origin = "new_parsed"
    st.session_state.merge_strategy = "replace"
    st.session_state.show_add_stop = False
    st.session_state.editing_idx = next(
        (i for i, r in enumerate(new_drafts) if _row_missing_fields(r)),
        None,
    )
    st.session_state.step = "confirm"
    st.rerun()


def _render_stage_create() -> None:
    render_hero_card()

    if st.session_state.itinerary_rows:
        st.caption(
            f"你目前已有 {len(st.session_state.itinerary_rows)} 站正式行程；輸入新行程後，可在下一步選擇取代或追加。"
        )

    with st.container(border=True):
        nl_text = st.text_area(
            "告訴我你的行程",
            key="nl_input",
            max_chars=MAX_NL_INPUT_CHARS,
            placeholder="例如：明天早上九點到臺中市南區上課，下午兩點到五點去彰化市逛街，晚上七點回臺中吃飯。",
            height=110,
        )
        if st.session_state.nl_error:
            err_notice = st.session_state.nl_error
            st.session_state.nl_error = None
            st.warning(err_notice)

        c_cta, c_man = st.columns([2.5, 1.5])
        with c_cta:
            if st.button("建立我的行程", type="primary", use_container_width=True, key="btn_build_nl"):
                _parse_and_enter_confirm(nl_text)
        with c_man:
            if st.button("手動建立行程", use_container_width=True, key="btn_go_manual"):
                _clear_transient_notices()
                st.session_state.draft_rows = []
                st.session_state.draft_origin = "manual"
                st.session_state.merge_strategy = "replace"
                st.session_state.editing_idx = None
                st.session_state.show_add_stop = True
                st.session_state.step = "confirm"
                st.rerun()

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    st.caption("還沒有具體規劃？可以先試用常見行程範例：")
    s_cols = st.columns(len(_SAMPLE_TRIPS))
    for idx, (label, sample_text) in enumerate(_SAMPLE_TRIPS):
        if s_cols[idx].button(f"試用範例：{label}", key=f"sample_btn_{idx}", use_container_width=True):
            _parse_and_enter_confirm(sample_text)


def _render_stage_confirm() -> None:
    locations = list_selectable_locations()
    today = datetime.now(TW_TZ).date()
    max_date = today + timedelta(days=10)

    has_existing = bool(st.session_state.itinerary_rows)
    is_new_incoming = st.session_state.draft_origin in {"new_parsed", "manual"} and has_existing

    if is_new_incoming:
        st.markdown("### 確認新行程草稿")
        st.caption("以下為剛建立的新行程草稿，你可以直接修改、刪除或補充，確認後再決定取代或追加至原本行程。")
    else:
        st.markdown("### 確認你的行程細節")
        st.caption("請確認每一站的地點、起訖時間與活動，確認無誤後即可查看專屬出門指南。")

    if st.session_state.confirm_notice:
        st.warning(st.session_state.confirm_notice)

    rows = st.session_state.draft_rows
    if not rows:
        st.info("目前草稿內沒有站點，請新增一個站點或返回首頁重新輸入。")
    else:
        for idx, row in enumerate(rows):
            missing = _row_missing_fields(row)
            ambiguous = [
                a
                for a in row.get("ambiguous_fields", [])
                if not (a == "結束時間" and "結束時間" in missing)
            ]
            with st.container(border=True):
                left, right = st.columns([4.2, 1.8])
                with left:
                    place_disp = row["place_name"] or "尚未指定地點"
                    st_str = row["start_clock"].strftime("%H:%M") if row["start_clock"] else "未設定"
                    et_str = row["end_clock"].strftime("%H:%M") if row["end_clock"] else "未設定"
                    exp_label = _EXPOSURE_TO_LABEL[row["outdoor_exposure_level"]]

                    st.markdown(f"**{idx + 1}. {place_disp}**")
                    st.caption(
                        f"{row['date'].strftime('%Y-%m-%d')} ｜ {st_str} – {et_str} ｜ "
                        f"{row['activity_type']}（{exp_label}）"
                    )
                    if missing:
                        st.warning(f"請補齊並確認：{'、'.join(missing)}")
                    elif ambiguous:
                        st.caption(f"建議確認：{'、'.join(ambiguous)}")
                    elif (row["date"] - today).days > 7:
                        st.caption("所選日期超出未來 7 天預報範圍，部分天氣與空品將無法查詢。")
                with right:
                    b1, b2 = st.columns(2)
                    if b1.button("編輯", key=f"edit_{row['row_id']}", use_container_width=True):
                        st.session_state.editing_idx = (
                            None if st.session_state.editing_idx == idx else idx
                        )
                        st.rerun()
                    if b2.button("移除", key=f"del_{row['row_id']}", use_container_width=True):
                        st.session_state.draft_rows.pop(idx)
                        if st.session_state.editing_idx == idx:
                            st.session_state.editing_idx = None
                        st.rerun()

                # 僅於編輯該站點時展開表單（僅更新草稿 draft_rows）
                if st.session_state.editing_idx == idx:
                    with st.form(key=f"edit_form_{row['row_id']}"):
                        ec1, ec2, ec3 = st.columns(3)
                        loc_idx = (
                            locations.index(row["place_name"])
                            if row.get("place_name") in locations
                            else 0
                        )
                        new_place = ec1.selectbox("停留地點", options=locations, index=loc_idx)
                        new_date = ec2.date_input(
                            "日期",
                            value=max(today, min(max_date, row["date"])),
                            min_value=today,
                            max_value=max_date,
                        )
                        act_options = list(dict.fromkeys([row["activity_type"], *_ACTIVITY_PRESETS]))
                        new_act = ec3.selectbox("活動內容", options=act_options, index=0)

                        ec4, ec5, ec6 = st.columns(3)
                        default_st = row["start_clock"] or time(9, 0)
                        default_et = row["end_clock"] or time(
                            min(23, default_st.hour + 2), default_st.minute
                        )
                        new_start = ec4.time_input("開始時間", value=default_st)
                        new_end = ec5.time_input("結束時間", value=default_et)
                        exp_labels = list(_EXPOSURE_OPTIONS.keys())
                        cur_exp = _EXPOSURE_TO_LABEL[row["outdoor_exposure_level"]]
                        new_exp = ec6.selectbox(
                            "戶外程度", options=exp_labels, index=exp_labels.index(cur_exp)
                        )

                        s_col, c_col = st.columns([1.4, 4.6])
                        if s_col.form_submit_button("儲存站點", type="primary", use_container_width=True):
                            if new_end <= new_start:
                                st.error("結束時間必須晚於開始時間。")
                            else:
                                st.session_state.draft_rows[idx] = {
                                    "row_id": row["row_id"],
                                    "place_name": new_place,
                                    "date": new_date,
                                    "start_clock": new_start,
                                    "end_clock": new_end,
                                    "activity_type": new_act,
                                    "outdoor_exposure_level": _EXPOSURE_OPTIONS[new_exp],
                                    "ambiguous_fields": [],
                                    "validation_errors": [],
                                }
                                st.session_state.editing_idx = None
                                st.rerun()
                        elif c_col.form_submit_button("取消"):
                            st.session_state.editing_idx = None
                            st.rerun()

    # 補充新站點（受限於單次最多 10 站）
    if len(rows) >= MAX_ITINERARY_STOPS:
        st.caption(f"已達單次行程上限（最多 {MAX_ITINERARY_STOPS} 站），若需新增請先移除不需要的站點。")
    elif not st.session_state.show_add_stop:
        if st.button("＋ 新增其他站點", key="open_add_stop"):
            st.session_state.show_add_stop = True
            st.rerun()
    else:
        with st.container(border=True):
            st.markdown("**新增停留站點**")
            with st.form(key="manual_add_form"):
                ac1, ac2, ac3 = st.columns(3)
                add_place = ac1.selectbox(
                    "停留地點",
                    options=locations,
                    index=locations.index("臺北市大安區") if "臺北市大安區" in locations else 0,
                )
                add_date = ac2.date_input(
                    "日期", value=today, min_value=today, max_value=max_date
                )
                add_act = ac3.selectbox("活動內容", options=_ACTIVITY_PRESETS, index=0)

                ac4, ac5, ac6 = st.columns(3)
                add_start = ac4.time_input("開始時間", value=time(9, 0))
                add_end = ac5.time_input("結束時間", value=time(11, 30))
                add_exp = ac6.selectbox(
                    "戶外程度", options=list(_EXPOSURE_OPTIONS.keys()), index=1
                )

                b_add, b_cancel = st.columns([1.6, 4.4])
                if b_add.form_submit_button("加入草稿", type="primary", use_container_width=True):
                    if len(st.session_state.draft_rows) >= MAX_ITINERARY_STOPS:
                        st.error(f"單次行程最多 {MAX_ITINERARY_STOPS} 站，無法再新增站點。")
                    elif add_end <= add_start:
                        st.error("結束時間必須晚於開始時間。")
                    else:
                        st.session_state.draft_rows.append(
                            {
                                "row_id": uuid.uuid4().hex[:6],
                                "place_name": add_place,
                                "date": add_date,
                                "start_clock": add_start,
                                "end_clock": add_end,
                                "activity_type": add_act,
                                "outdoor_exposure_level": _EXPOSURE_OPTIONS[add_exp],
                                "ambiguous_fields": [],
                                "validation_errors": [],
                            }
                        )
                        st.session_state.show_add_stop = False
                        st.rerun()
                elif b_cancel.form_submit_button("收合"):
                    st.session_state.show_add_stop = False
                    st.rerun()

    # 若已有正式行程且目前為新行程草稿，提供收合檢視舊行程 + 整合的取代/追加選項
    if is_new_incoming:
        with st.expander(
            f"查看原本正式行程（目前共有 {len(st.session_state.itinerary_rows)} 站，預設收合）",
            expanded=False,
        ):
            for o_idx, old in enumerate(st.session_state.itinerary_rows, start=1):
                o_st = old["start_clock"].strftime("%H:%M") if old.get("start_clock") else "—"
                o_et = old["end_clock"].strftime("%H:%M") if old.get("end_clock") else "—"
                st.markdown(
                    f"**{o_idx}. {old['place_name']}** · {old['date'].strftime('%Y-%m-%d')} {o_st}–{o_et}（{old['activity_type']}）"
                )

        with st.container(border=True):
            strategy_map = {
                "replace": "取代原本行程（以本次新草稿作為正式行程）",
                "append": "追加至原本行程（保留舊行程並接續新站點）",
            }
            chosen = st.radio(
                "整合至正式行程的方式",
                options=["replace", "append"],
                index=0 if st.session_state.merge_strategy == "replace" else 1,
                format_func=lambda k: strategy_map[k],
                horizontal=True,
                key="merge_strategy_radio",
            )
            st.session_state.merge_strategy = chosen

    append_total = (
        len(st.session_state.itinerary_rows) + len(rows)
        if (is_new_incoming and st.session_state.merge_strategy == "append")
        else len(rows)
    )
    exceeds_max_stops = append_total > MAX_ITINERARY_STOPS
    if exceeds_max_stops:
        st.warning(
            f"合併後總計 {append_total} 站，已超過單次行程上限（最多 {MAX_ITINERARY_STOPS} 站）。請改選「取代原本行程」或移除部分站點。"
        )

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    all_ready = bool(rows) and all(not _row_missing_fields(r) for r in rows) and not exceeds_max_stops

    if has_existing:
        back_col, cancel_col, go_col = st.columns([1.3, 1.7, 2.8])
    else:
        back_col, go_col = st.columns([1.6, 3.4])
        cancel_col = None

    if back_col.button("← 返回首頁", use_container_width=True, key="btn_back_create"):
        _clear_transient_notices()
        st.session_state.draft_rows = []
        st.session_state.editing_idx = None
        st.session_state.show_add_stop = False
        st.session_state.step = "create"
        st.rerun()

    if cancel_col is not None and cancel_col.button(
        "取消並保留原本行程", use_container_width=True, key="btn_cancel_draft"
    ):
        # 捨棄草稿，保留原本正式行程不變並回到出門指南
        _clear_transient_notices()
        st.session_state.draft_rows = []
        st.session_state.editing_idx = None
        st.session_state.step = "guide"
        st.rerun()

    if go_col.button(
        "確認行程並查看建議",
        type="primary",
        use_container_width=True,
        disabled=not all_ready,
        key="btn_confirm_and_analyze",
    ):
        committed = copy.deepcopy(rows)
        if is_new_incoming and st.session_state.merge_strategy == "append":
            candidate_rows = copy.deepcopy(st.session_state.itinerary_rows) + committed
        else:
            candidate_rows = committed

        if len(candidate_rows) > MAX_ITINERARY_STOPS:
            st.error(f"單次行程最多支援 {MAX_ITINERARY_STOPS} 站，請減少站點後再確認。")
            return
        if not _check_cooldown("analyze"):
            st.rerun()

        _clear_transient_notices()
        st.session_state.itinerary_rows = candidate_rows
        st.session_state.draft_rows = []
        st.session_state.editing_idx = None
        st.session_state.show_add_stop = False
        _invalidate_analysis()
        _execute_analysis()
        st.session_state.step = "guide"
        st.rerun()

    confirm_cd = _consume_cooldown_notice("analyze")
    if confirm_cd and st.session_state.step == "confirm":
        st.info(confirm_cd)

    if rows and not all_ready:
        st.caption("請先確認或補齊標示黃色提示的站點欄位，才能產生出門指南。")


def _build_quick_questions(rec) -> list[str]:
    """依行程內容提供自然實用的快捷提問。"""
    questions = ["建議穿什麼樣的衣服？", "這次出門需要帶傘嗎？"]
    has_daytime = any(6 <= d.start_time.hour < 17 for d in rec.segment_decisions)
    if has_daytime:
        questions.append("哪一站最需要注意防曬？")
    has_afternoon = any(12 <= d.start_time.hour <= 17 for d in rec.segment_decisions)
    if has_afternoon:
        questions.append("下午適合進行戶外活動嗎？")
    if rec.global_limitations:
        questions.append("為什麼部分站點沒有完整預報資料？")
    elif len(questions) < 4:
        questions.append("空氣品質對這次行程有什麼影響？")
    return questions[:4]


def _ask_assistant(rec, question_text: str) -> None:
    q = question_text.strip()
    if not q:
        return
    if len(q) > MAX_QA_INPUT_CHARS:
        st.session_state.cooldown_notices["qa"] = f"提問請勿超過 {MAX_QA_INPUT_CHARS} 字（目前為 {len(q)} 字）。"
        return
    if st.session_state.qa_run_id != rec.run_id:
        st.session_state.qa_run_id = rec.run_id
        st.session_state.qa_history = []
    slot = _acquire_request_slot("qa")
    if slot is None:
        return

    cfg = get_config()
    _, llm_mode = _active_backend_modes()
    try:
        llm = build_llm_client(provider=llm_mode, config=cfg)
        explainer = GroundedExplainer(llm_client=llm)

        # 畫面保留完整 qa_history，後端 GeminiLLMClient 會自動裁切最近 8 輪送出
        prior_turns = [
            {"role": t["role"], "content": t["content"]}
            for t in st.session_state.qa_history
        ]
        ans = explainer.answer_question(
            rec,
            q,
            chat_history=prior_turns,
            profile=st.session_state.profile,
        )

        reply_text = re.sub(r"（規則[：:]\s*`?[A-Z0-9_]+`?）", "", ans.summary_text).strip()
        st.session_state.qa_history.append({"role": "user", "content": q})
        st.session_state.qa_history.append({"role": "assistant", "content": reply_text})
    except Exception:
        st.session_state.cooldown_notices["qa"] = "天氣助理暫時忙碌中，請稍候再試一次。"
    finally:
        _release_request_slot("qa", slot)


def _render_stage_guide() -> None:
    if not st.session_state.itinerary_rows:
        st.session_state.step = "create"
        st.rerun()

    top_l, top_r1, top_r2 = st.columns([3.4, 1.3, 1.3])
    with top_l:
        st.caption(f"目前共有 {len(st.session_state.itinerary_rows)} 個已確認停留站點")
    if top_r1.button("修改行程", use_container_width=True, key="btn_edit_trip"):
        _clear_transient_notices()
        st.session_state.draft_rows = copy.deepcopy(st.session_state.itinerary_rows)
        st.session_state.draft_origin = "edit_existing"
        st.session_state.editing_idx = None
        st.session_state.show_add_stop = False
        st.session_state.step = "confirm"
        st.rerun()
    if top_r2.button("規劃新行程", use_container_width=True, key="btn_new_trip"):
        # 保留原本正式行程於背景，直到使用者確認新草稿取代／追加
        _clear_transient_notices()
        st.session_state.draft_rows = []
        st.session_state.nl_input = ""
        st.session_state.editing_idx = None
        st.session_state.show_add_stop = False
        st.session_state.step = "create"
        st.rerun()

    if st.session_state.last_result is None and st.session_state.service_error is None:
        with st.spinner("正在為你整理各地天氣與空氣品質..."):
            _execute_analysis()

    if st.session_state.service_error:
        st.error(st.session_state.service_error)
        return

    result = st.session_state.last_result
    if result is None:
        return

    if result.get("api_errors"):
        st.warning(
            "部分官方資料暫時無法連線取得，系統已如實標示缺漏的站點，不會以推測數值代替。"
        )

    view = result["presentation"]
    rec = result["recommendation"]
    if view is None or rec is None:
        return

    render_travel_guide(view)

    st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)
    st.markdown("### 問問天氣助理")
    st.caption("針對這趟行程的任何天氣、穿搭或空氣品質疑問，都可以直接詢問。")

    st.markdown("**快捷提問**")
    quick_list = _build_quick_questions(rec)
    q_cols = st.columns(2)
    for idx, q_text in enumerate(quick_list):
        with q_cols[idx % 2]:
            if st.button(q_text, key=f"quick_ask_{idx}", use_container_width=True):
                with st.spinner("天氣助理思考中..."):
                    _ask_assistant(rec, q_text)
                st.rerun()

    if st.session_state.qa_run_id == rec.run_id and st.session_state.qa_history:
        st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
        for turn in st.session_state.qa_history:
            with st.chat_message(turn["role"]):
                st.markdown(turn["content"])

    qa_notice = _consume_cooldown_notice("qa")
    if qa_notice and st.session_state.step == "guide":
        st.info(qa_notice)

    with st.form("qa_chat_form", clear_on_submit=True):
        in_col, send_col, clr_col = st.columns([4.6, 1.2, 1.2])
        user_q = in_col.text_input(
            "想問什麼？",
            max_chars=MAX_QA_INPUT_CHARS,
            placeholder="例如：下午出門需要擦防曬嗎？或 這趟適合騎車嗎？",
            label_visibility="collapsed",
        )
        send_btn = send_col.form_submit_button("送出", type="primary", use_container_width=True)
        clr_btn = clr_col.form_submit_button("清除對話", use_container_width=True)

        if send_btn and user_q.strip():
            with st.spinner("天氣助理思考中..."):
                _ask_assistant(rec, user_q)
            st.rerun()
        elif clr_btn:
            st.session_state.qa_history = []
            st.rerun()


def main() -> None:
    _init_session_state()
    _render_top_bar()
    render_brand_and_stepper(st.session_state.step)

    if st.session_state.step == "create":
        _render_stage_create()
    elif st.session_state.step == "confirm":
        _render_stage_confirm()
    else:
        _render_stage_guide()


if __name__ == "__main__":
    main()
