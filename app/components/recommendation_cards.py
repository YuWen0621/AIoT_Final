"""Soft Minimalist & Editorial Design System 與三層式出門指南呈現元件。"""

from __future__ import annotations

import html
import re
import streamlit as st

from app.assets.weather_svgs import (
    BRAND_LOGO_SVG,
    HERO_SCENE_SVG,
    PREP_ICONS,
    WEATHER_ICONS,
)
from pwa.models import (
    AlertCategory,
    AlertPriority,
    DataSourceType,
    EnvironmentalSnapshot,
    OutdoorExposureLevel,
    SegmentDecision,
    SummaryActionItem,
    ThreeLayerPresentation,
)

_PRIORITY_STYLE = {
    AlertPriority.CRITICAL_HEALTH: {
        "tag": "重要健康提醒",
        "bg": "#FDF2F2",
        "border": "#F2C6C6",
        "pill_bg": "#C94A4A",
        "pill_fg": "#FFFFFF",
    },
    AlertPriority.STANDARD_PROTECTION: {
        "tag": "行前防護準備",
        "bg": "#FDF7EB",
        "border": "#EFE0BC",
        "pill_bg": "#B57214",
        "pill_fg": "#FFFFFF",
    },
    AlertPriority.LIMITATION_NOTICE: {
        "tag": "資料提醒",
        "bg": "#F2F6FA",
        "border": "#DCE6F0",
        "pill_bg": "#5A7188",
        "pill_fg": "#FFFFFF",
    },
    AlertPriority.COMFORT: {
        "tag": "穿著與舒適",
        "bg": "#EEF5FB",
        "border": "#D2E3F3",
        "pill_bg": "#3E7CB1",
        "pill_fg": "#FFFFFF",
    },
}

_CATEGORY_NAME = {
    AlertCategory.RAIN: "雨具",
    AlertCategory.UV: "防曬",
    AlertCategory.AIR_QUALITY: "空氣防護",
    AlertCategory.THERMAL_COMFORT: "衣物補水",
    AlertCategory.DATA_QUALITY: "預報狀態",
}

_EXPOSURE_ZH = {
    OutdoorExposureLevel.LOW: "室內為主",
    OutdoorExposureLevel.MODERATE: "一般戶外",
    OutdoorExposureLevel.HIGH: "長時間戶外",
}

_SOURCE_FRIENDLY_NAME = {
    DataSourceType.CWA_TOWNSHIP_3D: "中央氣象署鄉鎮天氣預報（逐 3 小時）",
    DataSourceType.CWA_TOWNSHIP_7D: "中央氣象署鄉鎮天氣預報（未來一週）",
    DataSourceType.MOENV_REALTIME_STATION: "環境部即時空氣品質監測站",
    DataSourceType.MOENV_AQF_P_01: "環境部空品區每日預報",
    DataSourceType.UNAVAILABLE: "目前無官方可用資料",
}


def inject_design_system_css() -> None:
    """注入 Soft Minimalism & Editorial Design System（修正上方 header 裁切與主按鈕高對比）。"""
    css = (
        "<style>"
        "[data-testid='stSidebar'],[data-testid='collapsedControl']{display:none!important;}"
        "header[data-testid='stHeader']{background:transparent!important;height:2.75rem!important;}"
        ".stApp{background-color:#F7FAFC;color:#1B3650;}"
        ".block-container,.stMainBlockContainer{padding-top:3.85rem!important;padding-bottom:4rem!important;max-width:1040px!important;}"
        "h1,h2,h3,h4{color:#1B3650!important;letter-spacing:-0.015em;}"
        ".stMarkdown p,.stMarkdown li{color:#35506B;line-height:1.65;}"
        ".brand-row{display:flex;align-items:center;gap:0.75rem;padding:0.2rem 0;min-height:2.8rem;}"
        ".brand-name{font-size:1.15rem;font-weight:700;color:#1B3650;line-height:1.3;}"
        ".brand-sub{font-size:0.86rem;color:#627A92;line-height:1.35;margin-top:0.1rem;}"
        ".stepper-wrap{display:flex;align-items:center;gap:0.6rem;flex-wrap:wrap;"
        "margin:0.75rem 0 1.35rem 0;padding:0.55rem 0.9rem;background:#FFFFFF;"
        "border:1px solid #E1ECF6;border-radius:999px;}"
        ".step-pill{display:inline-flex;align-items:center;gap:0.4rem;padding:0.3rem 0.85rem;"
        "border-radius:999px;font-size:0.84rem;font-weight:600;color:#6B839B;background:transparent;}"
        ".step-pill.active{background:#3E7CB1;color:#FFFFFF;}"
        ".step-pill.done{background:#E8F1FA;color:#2E6392;}"
        ".step-sep{color:#B8CCE0;font-size:0.85rem;}"
        ".editorial-hero{position:relative;overflow:hidden;display:flex;align-items:center;"
        "justify-content:space-between;gap:1.5rem;"
        "background:linear-gradient(155deg,#ECF4FA 0%,#F9FCFF 65%,#F5F9F6 100%);"
        "border:1px solid #DCE8F4;border-radius:26px;padding:1.85rem 2.2rem;margin-bottom:1.2rem;}"
        ".hero-wave{position:absolute;left:0;right:0;bottom:-1px;width:100%;height:34px;pointer-events:none;opacity:0.65;}"
        ".hero-text{position:relative;z-index:1;flex:1;min-width:240px;}"
        ".hero-art{position:relative;z-index:1;flex-shrink:0;display:flex;align-items:center;justify-content:center;}"
        ".hero-scene-svg{width:215px;height:182px;display:block;}"
        "@keyframes cloudDriftA{0%,100%{transform:translateX(0px);}50%{transform:translateX(5px);}}"
        "@keyframes cloudDriftB{0%,100%{transform:translateX(0px);}50%{transform:translateX(-4px);}}"
        "@keyframes sunPulse{0%,100%{transform:scale(1);}50%{transform:scale(1.03);}}"
        ".cloud-float-a{animation:cloudDriftA 7s ease-in-out infinite;}"
        ".cloud-float-b{animation:cloudDriftB 9s ease-in-out infinite;}"
        ".sun-glow{transform-origin:172px 68px;animation:sunPulse 6s ease-in-out infinite;}"
        ".hero-eyebrow{display:inline-block;background:#FFFFFF;color:#3E7CB1;"
        "border:1px solid #D5E4F2;border-radius:999px;padding:0.24rem 0.85rem;"
        "font-size:0.78rem;font-weight:600;margin-bottom:0.8rem;}"
        ".hero-title{font-size:2.02rem;font-weight:700;color:#1B3650;line-height:1.25;"
        "margin:0 0 0.55rem 0;letter-spacing:-0.02em;}"
        ".hero-desc{font-size:0.97rem;color:#4E6983;margin:0;max-width:560px;line-height:1.65;}"
        ".guide-summary-card{background:#EEF5FB;border:1px solid #D5E4F2;"
        "border-radius:20px;padding:1.35rem 1.5rem;margin-bottom:1rem;}"
        ".guide-label{font-size:0.82rem;font-weight:700;color:#3E7CB1;"
        "letter-spacing:0.04em;margin-bottom:0.45rem;}"
        ".guide-body{font-size:1.02rem;color:#1B3650;line-height:1.7;}"
        ".prep-card{display:flex;align-items:flex-start;gap:0.85rem;border-radius:16px;"
        "padding:0.95rem 1.1rem;margin-bottom:0.65rem;border:1px solid #E1ECF6;"
        "box-sizing:border-box;overflow-wrap:anywhere;}"
        ".prep-icon-box{width:42px;height:42px;border-radius:13px;background:#FFFFFF;"
        "border:1px solid #E1ECF6;display:flex;align-items:center;justify-content:center;flex-shrink:0;}"
        ".prep-tag{display:inline-block;padding:0.12rem 0.55rem;border-radius:999px;"
        "font-size:0.73rem;font-weight:600;margin-right:0.35rem;white-space:nowrap;}"
        ".prep-cat{display:inline-block;padding:0.12rem 0.52rem;border-radius:999px;"
        "font-size:0.73rem;font-weight:600;background:#FFFFFF;color:#47637E;"
        "border:1px solid #D5E4F2;white-space:nowrap;}"
        ".metric-soft{background:#F7FAFD;border:1px solid #E3EDF7;border-radius:14px;"
        "padding:0.75rem 0.85rem;box-sizing:border-box;overflow-wrap:anywhere;}"
        ".metric-soft-lbl{font-size:0.76rem;color:#667E96;margin-bottom:0.2rem;}"
        ".metric-soft-val{font-size:1.12rem;font-weight:700;color:#1B3650;line-height:1.25;}"
        ".metric-soft-sub{font-size:0.75rem;color:#526C85;margin-top:0.2rem;}"
        ".stop-head{display:flex;align-items:center;justify-content:space-between;"
        "gap:0.85rem;flex-wrap:wrap;margin-bottom:0.75rem;}"
        ".stop-title-wrap{display:flex;align-items:center;gap:0.85rem;}"
        ".stButton>button,[data-testid='stPopover'] button{border-radius:999px!important;"
        "padding:0.5rem 1.15rem!important;font-weight:600!important;white-space:normal!important;"
        "height:auto!important;line-height:1.35!important;min-height:2.45rem!important;}"
        "button[data-testid='stBaseButton-primary'],button[data-testid='baseButton-primary'],"
        "button[kind='primary']{background-color:#3E7CB1!important;border-color:#3E7CB1!important;color:#FFFFFF!important;}"
        "button[data-testid='stBaseButton-primary'] p,button[data-testid='baseButton-primary'] p,"
        "button[kind='primary'] p{color:#FFFFFF!important;}"
        "button[data-testid='stBaseButton-primary']:hover,button[data-testid='baseButton-primary']:hover,"
        "button[kind='primary']:hover{background-color:#2F6899!important;border-color:#2F6899!important;color:#FFFFFF!important;}"
        "div[data-testid='stVerticalBlockBorderWrapper']{border-radius:18px!important;"
        "border-color:#DFEAF4!important;background:#FFFFFF!important;}"
        "@media (max-width:768px){"
        ".block-container,.stMainBlockContainer{padding-top:3.5rem!important;}"
        ".editorial-hero{flex-direction:column;align-items:flex-start;padding:1.4rem 1.25rem;}"
        ".hero-art{align-self:center;}"
        ".hero-scene-svg{width:170px;height:145px;}"
        ".hero-title{font-size:1.58rem;}"
        "}"
        "</style>"
    )
    st.markdown(css, unsafe_allow_html=True)


def render_brand_header_html() -> str:
    """回傳頂部極簡品牌列 HTML。"""
    return (
        '<div class="brand-row">'
        f'{BRAND_LOGO_SVG}'
        '<div>'
        '<div class="brand-name">個人化天氣主播</div>'
        '<div class="brand-sub">依你的行程與感受，整理出門前的天氣提醒</div>'
        '</div>'
        '</div>'
    )


def render_hero_card() -> None:
    """呈現結合柔和風景 SVG 插圖與自然曲線波浪的首頁主視覺。"""
    wave_svg = (
        '<svg class="hero-wave" viewBox="0 0 1000 40" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M0 24C220 4 420 38 660 20C820 8 920 26 1000 18V40H0V24Z" fill="#FFFFFF" fill-opacity="0.72"/>'
        '</svg>'
    )
    hero_html = (
        '<div class="editorial-hero">'
        f'{wave_svg}'
        '<div class="hero-text">'
        '<div class="hero-eyebrow">每日出行 · 氣象與空品整理</div>'
        '<h1 class="hero-title">讓每一次出門，都有準備。</h1>'
        '<p class="hero-desc">用一句話說出你的目的地、時間與活動，我們會為你查詢最新天氣與空氣品質，整理成一目了然的準備清單。</p>'
        '</div>'
        f'<div class="hero-art">{HERO_SCENE_SVG}</div>'
        '</div>'
    )
    st.markdown(hero_html, unsafe_allow_html=True)


def render_brand_and_stepper(current_step: str) -> None:
    """呈現 3 階段進度指示器。"""
    steps = [
        ("create", "1", "建立行程"),
        ("confirm", "2", "確認行程"),
        ("guide", "3", "出門指南"),
    ]
    order = {"create": 0, "confirm": 1, "guide": 2}
    cur_idx = order.get(current_step, 0)

    parts: list[str] = ['<div class="stepper-wrap">']
    for idx, (_key, num, label) in enumerate(steps):
        if idx == cur_idx:
            cls = "step-pill active"
        elif idx < cur_idx:
            cls = "step-pill done"
        else:
            cls = "step-pill"
        parts.append(f'<span class="{cls}">{num}. {label}</span>')
        if idx < len(steps) - 1:
            parts.append('<span class="step-sep">→</span>')
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def _pick_weather_svg(desc: str | None, pop: float | None, hour: int) -> str:
    text = desc or ""
    if "雨" in text or (pop is not None and pop >= 60):
        return WEATHER_ICONS["rain"]
    if hour >= 18 or hour < 6:
        return WEATHER_ICONS["night"]
    if "晴" in text and "雲" not in text:
        return WEATHER_ICONS["sun"]
    if "陰" in text or ("多雲" in text and "晴" not in text):
        return WEATHER_ICONS["cloudy"]
    return WEATHER_ICONS["partly_cloudy"]


def _aqi_level_zh(aqi: int | None) -> str:
    if aqi is None:
        return "無數值"
    if aqi <= 50:
        return "良好"
    if aqi <= 100:
        return "普通"
    if aqi <= 150:
        return "對敏感族群不健康"
    return "對所有族群不健康"


def _uv_level_zh(uvi: float | None) -> str:
    if uvi is None:
        return "無預報數值"
    if uvi <= 2:
        return "低量級"
    if uvi <= 5:
        return "中量級"
    if uvi <= 7:
        return "高量級"
    if uvi <= 10:
        return "過量級"
    return "危險級"


def _clean_consumer_copy(text: str) -> str:
    """移除不應出現在消費者介面的內部標籤、規則編號或技術提示。"""
    cleaned = re.sub(r"\（?規則[：:]\s*`?[A-Z0-9_]+`?\）?", "", text)
    cleaned = re.sub(r"`?[A-Z]{2,}_[A-Z0-9_]+`?", "", cleaned)
    cleaned = cleaned.replace("（目前依據模擬展示資料為您整理重點，非官方即時預報）", "")
    cleaned = cleaned.replace("（目前為模擬展示資料模式，所有環境數值僅供原型測試功能展示）", "")
    cleaned = cleaned.replace("（目前為模擬展示資料模式，所有環境數值僅供原型測試與功能展示）", "")
    cleaned = cleaned.replace("【個人化行前重點摘要（確定性規則模板）】", "")
    return cleaned.strip()


def _synthesize_natural_summary(view: ThreeLayerPresentation) -> str:
    """當後端退回模板或包含技術字詞時，重整為自然簡潔的消費者行前提醒。"""
    exp = view.layer2_summary_explanation
    if not exp.is_fallback:
        text = _clean_consumer_copy(exp.summary_text)
        if text:
            return text

    actions = view.layer1_primary_actions
    if not actions:
        base = "這趟行程沿途天氣與空氣品質都相當穩定，依照平時的舒適穿著出門即可。"
    else:
        mandatory = [a.recommended_action for a in actions if a.is_mandatory_health]
        others = [a.recommended_action for a in actions if not a.is_mandatory_health]
        segments: list[str] = []
        if mandatory:
            segments.append("請優先留意健康防護：" + "、".join(mandatory) + "。")
        if others:
            segments.append("行前建議準備：" + "、".join(others[:3]) + "。")
        base = "".join(segments)

    if view.layer3_limitations:
        base += " 部分時段或地區的預報資料有限制，已於下方各站標示提醒。"
    return base


def _render_prep_checklist_item(item: SummaryActionItem) -> None:
    style = _PRIORITY_STYLE[item.priority]
    icon_svg = PREP_ICONS[item.category.value]
    cat_name = _CATEGORY_NAME[item.category]
    stops = "、".join(html.escape(s) for s in item.affected_stops)
    timeframes = " ｜ ".join(html.escape(t) for t in item.affected_timeframes)
    action_text = html.escape(_clean_consumer_copy(item.recommended_action))

    card_html = (
        f'<div class="prep-card" style="background:{style["bg"]};border-color:{style["border"]};">'
        f'<div class="prep-icon-box">{icon_svg}</div>'
        f'<div style="flex:1;min-width:0;">'
        f'<div style="margin-bottom:0.3rem;">'
        f'<span class="prep-tag" style="background:{style["pill_bg"]};color:{style["pill_fg"]};">{style["tag"]}</span>'
        f'<span class="prep-cat">{cat_name}</span>'
        f'</div>'
        f'<div style="font-size:0.98rem;font-weight:700;color:#1B3650;margin-bottom:0.18rem;">{action_text}</div>'
        f'<div style="font-size:0.82rem;color:#526C85;">{stops} · {timeframes}</div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)


def _friendly_limitation_text(note: str) -> str:
    """將資料限制轉為一般使用者易懂的自然敘述，隱藏程式碼與資料集代號。"""
    text = note.replace("AQF_P_01", "空品區預報").replace("AQX_P_432", "即時測站")
    text = re.sub(r"F-D0047-\d+", "鄉鎮天氣預報", text)
    text = text.replace("（模擬）", "")
    return text.strip()


def _render_stop_bento_card(
    idx: int, decision: SegmentDecision, snap: EnvironmentalSnapshot
) -> None:
    w = snap.weather
    aq = snap.air_quality
    weather_svg = _pick_weather_svg(
        w.weather_description, w.precipitation_probability, decision.start_time.hour
    )
    exp_zh = _EXPOSURE_ZH.get(decision.outdoor_exposure_level, "一般活動")
    time_range = f"{decision.start_time.strftime('%m/%d %H:%M')} – {decision.end_time.strftime('%H:%M')}"

    with st.container(border=True):
        head_html = (
            '<div class="stop-head">'
            '<div class="stop-title-wrap">'
            f'{weather_svg}'
            '<div>'
            f'<div style="font-size:1.06rem;font-weight:700;color:#1B3650;">{idx}. {html.escape(decision.place_name)}</div>'
            f'<div style="font-size:0.84rem;color:#5A7188;">{html.escape(time_range)} · {html.escape(decision.activity_type)}（{html.escape(exp_zh)}）</div>'
            '</div>'
            '</div>'
            f'<div style="font-size:0.86rem;font-weight:600;color:#3E7CB1;background:#EEF5FB;padding:0.28rem 0.78rem;border-radius:999px;">{html.escape(w.weather_description or "天氣資訊")}</div>'
            '</div>'
        )
        st.markdown(head_html, unsafe_allow_html=True)

        temp_val = f"{w.temperature:g}°C" if w.temperature is not None else "暫無資料"
        temp_sub = (
            f"體感 {w.apparent_temperature:g}°C"
            if w.apparent_temperature is not None
            else (f"濕度 {int(w.humidity)}%" if w.humidity is not None else "—")
        )
        pop_val = f"{int(w.precipitation_probability)}%" if w.precipitation_probability is not None else "暫無資料"
        uvi_val = f"{w.uv_index:g}" if w.uv_index is not None else "暫無資料"
        uvi_sub = _uv_level_zh(w.uv_index)

        if snap.air_quality_metadata.source_type == DataSourceType.UNAVAILABLE:
            aqi_val = "暫無預報"
            aqi_sub = "超出預報天數"
        elif aq.aqi is not None:
            aqi_val = f"AQI {aq.aqi}"
            pol_note = f" · {aq.major_pollutant}" if aq.major_pollutant else ""
            aqi_sub = f"{_aqi_level_zh(aq.aqi)}{pol_note}"
        else:
            aqi_val = "暫無資料"
            aqi_sub = "未提供數值"

        c1, c2, c3, c4 = st.columns(4)
        tiles = [
            (c1, "氣溫", temp_val, temp_sub),
            (c2, "降雨機率", pop_val, "預報降雨機會"),
            (c3, "紫外線", uvi_val, uvi_sub),
            (c4, "空氣品質", aqi_val, aqi_sub),
        ]
        for col, lbl, val, sub in tiles:
            with col:
                tile_html = (
                    '<div class="metric-soft">'
                    f'<div class="metric-soft-lbl">{html.escape(lbl)}</div>'
                    f'<div class="metric-soft-val">{html.escape(val)}</div>'
                    f'<div class="metric-soft-sub">{html.escape(sub)}</div>'
                    '</div>'
                )
                st.markdown(tile_html, unsafe_allow_html=True)

        actionable_alerts = [
            a for a in decision.alerts if a.category != AlertCategory.DATA_QUALITY
        ]
        if actionable_alerts:
            st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
            for alert in actionable_alerts:
                prefix = "**重要提醒：** " if alert.is_mandatory_health else "• "
                st.markdown(
                    f"{prefix}**{_clean_consumer_copy(alert.recommended_action)}** — {_clean_consumer_copy(alert.short_reason)}"
                )
        elif not decision.limitations:
            st.caption("這個時段氣候條件良好，依一般方式出行即可。")

        if decision.limitations:
            friendly_notes = "；".join(_friendly_limitation_text(n) for n in decision.limitations)
            st.caption(f"資料提醒：{friendly_notes}")


def render_travel_guide(view: ThreeLayerPresentation) -> None:
    """呈現三層式『出門指南』：1. 行前提醒與準備清單 → 2. 各站天氣 → 3. 收合詳細資料。"""
    st.markdown("### 第一層｜出門指南")
    summary_text = _synthesize_natural_summary(view)

    col_summary, col_prep = st.columns([1.05, 1.15], gap="large")
    with col_summary:
        summary_html = (
            '<div class="guide-summary-card">'
            '<div class="guide-label">你的行前提醒</div>'
            f'<div class="guide-body">{html.escape(summary_text)}</div>'
            '</div>'
        )
        st.markdown(summary_html, unsafe_allow_html=True)

        if view.layer3_limitations:
            st.caption("部分站點或天數受限於官方預報範圍，已於對應站點與詳細資訊中說明。")

    with col_prep:
        if not view.layer1_primary_actions:
            ok_html = (
                '<div class="prep-card" style="background:#EAF4EE;border-color:#CBE4D5;">'
                '<div class="prep-icon-box">'
                + PREP_ICONS["thermal_comfort"]
                + '</div>'
                '<div><div style="font-size:0.98rem;font-weight:700;color:#27593D;">沿途氣候溫和</div>'
                '<div style="font-size:0.84rem;color:#3B7A57;">目前沒有需要特別攜帶的防護裝備，保持舒適穿搭即可。</div></div>'
                '</div>'
            )
            st.markdown(ok_html, unsafe_allow_html=True)
        else:
            for item in view.layer1_primary_actions:
                _render_prep_checklist_item(item)

    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)

    st.markdown("### 第二層｜各站天氣")
    for idx, (dec, snap) in enumerate(
        zip(view.layer2_segment_decisions, view.layer3_snapshots), start=1
    ):
        _render_stop_bento_card(idx, dec, snap)

    with st.expander("查看完整天氣數據、官方來源與資料限制", expanded=False):
        for idx, (dec, snap) in enumerate(
            zip(view.layer2_segment_decisions, view.layer3_snapshots), start=1
        ):
            w = snap.weather
            aq = snap.air_quality
            w_meta = snap.weather_metadata
            aq_meta = snap.air_quality_metadata

            st.markdown(f"**{idx}. {dec.place_name}（{dec.county}{dec.township} · 空品區：{dec.air_quality_area}）**")
            d1, d2 = st.columns(2)
            with d1:
                w_pub = (
                    w_meta.published_at.strftime("%Y-%m-%d %H:%M")
                    if w_meta.published_at
                    else "官方未提供發布時間"
                )
                st.markdown(
                    f"- **氣象來源**：{_SOURCE_FRIENDLY_NAME.get(w_meta.source_type, '氣象預報')}\n"
                    f"- **預報有效時段**：{w_meta.observed_or_forecast_time or '—'}\n"
                    f"- **資料發布時間**：{w_pub}\n"
                    f"- **詳細數值**：氣溫 {w.temperature if w.temperature is not None else '—'}°C、"
                    f"體感 {w.apparent_temperature if w.apparent_temperature is not None else '—'}°C、"
                    f"相對濕度 {int(w.humidity) if w.humidity is not None else '—'}%、"
                    f"降雨機率 {int(w.precipitation_probability) if w.precipitation_probability is not None else '—'}%、"
                    f"紫外線指數 {w.uv_index if w.uv_index is not None else '—'}"
                )
            with d2:
                aq_pub = (
                    aq_meta.published_at.strftime("%Y-%m-%d %H:%M")
                    if aq_meta.published_at
                    else "—"
                )
                dist_note = (
                    f"（距離目標約 {aq.station_distance_km} 公里）"
                    if aq.station_distance_km is not None
                    else ""
                )
                st_or_area = aq.station_name or aq.air_quality_area or "—"
                st.markdown(
                    f"- **空品來源**：{_SOURCE_FRIENDLY_NAME.get(aq_meta.source_type, '空氣品質資料')}\n"
                    f"- **測站／空品區**：{st_or_area}{dist_note}\n"
                    f"- **資料時間**：{aq_meta.observed_or_forecast_time or '—'}（發布：{aq_pub}）\n"
                    f"- **空品數值**：AQI {aq.aqi if aq.aqi is not None else '—'}、"
                    f"主要污染物 {aq.major_pollutant or '無'}"
                )

            if dec.alerts:
                reasons = "；".join(_clean_consumer_copy(a.short_reason) for a in dec.alerts)
                st.caption(f"判斷原因：{reasons}")
            if dec.limitations:
                st.caption("資料限制：" + "；".join(_friendly_limitation_text(n) for n in dec.limitations))
            if idx < len(view.layer2_segment_decisions):
                st.divider()
