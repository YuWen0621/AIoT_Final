"""端到端執行管線（對應 DESIGN.md §8 Algorithm 1），支援 Mock 與 Live 官方 API 模式。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pwa.alignment.quality_aligner import align_and_assess
from pwa.clients.cwa_client import CWAAPIError, CWAClient
from pwa.clients.llm_client import LLMClient, build_llm_client
from pwa.clients.mock_env_provider import TW_TZ, fetch_mock_air_quality_pool, fetch_mock_weather
from pwa.clients.moenv_client import MOENVAPIError, MOENVClient
from pwa.config import AppConfig, MAX_ITINERARY_STOPS, get_config
from pwa.llm.explainer import GroundedExplainer
from pwa.models import (
    DataSourceType,
    DraftItinerarySegment,
    EnvironmentalSnapshot,
    ItinerarySegment,
    SegmentDecision,
    SourceMetadata,
    ThreeLayerPresentation,
    TripRecommendation,
    UserProfile,
    WeatherSnapshotData,
)
from pwa.normalization.taiwan_geo import normalize_segment
from pwa.parsing.itinerary_parser import validate_form_segment
from pwa.presentation.presenter import build_three_layer_view
from pwa.rules.aggregator import TripAggregator
from pwa.rules.engine import RuleEngine


class LiveModeSetupError(RuntimeError):
    """Live 模式缺少必要 API Key 時拋出，絕不默默退回 Mock 資料。"""


@dataclass
class PipelineExecutionOutput:
    """管線執行完整結果（含明確的 API 錯誤紀錄以利 UI 誠實呈現）。"""

    drafts: list[DraftItinerarySegment]
    recommendation: TripRecommendation | None
    presentation: ThreeLayerPresentation | None
    api_errors: list[str] = field(default_factory=list)


def run_itinerary_pipeline(
    raw_segments: list[dict[str, Any]],
    profile: UserProfile,
    data_mode: Literal["mock", "live"] = "mock",
    llm_mode: Literal["mock", "gemini"] | None = None,
    now: datetime | None = None,
    config: AppConfig | None = None,
    cwa_client: CWAClient | None = None,
    moenv_client: MOENVClient | None = None,
    llm_client: LLMClient | None = None,
) -> PipelineExecutionOutput:
    """依選擇模式執行行程分析。Live 模式失敗時明確回報錯誤，絕不以 Mock 充當真實資料。"""
    if len(raw_segments) > MAX_ITINERARY_STOPS:
        raise ValueError(
            f"單次行程最多支援 {MAX_ITINERARY_STOPS} 個停留站點（目前為 {len(raw_segments)} 站）。"
        )
    cfg = config or get_config()
    ref_now = now or datetime.now(TW_TZ)
    itinerary_id = f"itin-{uuid.uuid4().hex[:8]}"
    run_id = f"run-{uuid.uuid4().hex[:8]}"

    drafts = [validate_form_segment(raw) for raw in raw_segments]
    if any(d.validation_errors for d in drafts):
        return PipelineExecutionOutput(drafts=drafts, recommendation=None, presentation=None)

    normalized_segments: list[ItinerarySegment] = [
        normalize_segment(d, itinerary_id=itinerary_id, segment_id=f"seg-{idx+1}")
        for idx, d in enumerate(drafts)
    ]

    api_errors: list[str] = []

    if data_mode == "live":
        missing_vars: list[str] = []
        if not cfg.has_cwa_key:
            missing_vars.append("CWA_API_KEY")
        if not cfg.has_moenv_key:
            missing_vars.append("MOENV_API_KEY")
        if missing_vars:
            raise LiveModeSetupError(
                f"Live 模式需要設定環境變數：{', '.join(missing_vars)}。"
                "請於專案根目錄建立 .env 並填入金鑰，或切換回模擬展示模式（Mock）。"
            )

        cwa = cwa_client or CWAClient(config=cfg)
        moenv = moenv_client or MOENVClient(config=cfg)

        stations: list[dict[str, Any]] = []
        area_forecasts: dict[Any, dict[str, Any]] = {}
        moenv_error: str | None = None

        try:
            stations = moenv.fetch_realtime_stations()
        except MOENVAPIError as exc:
            moenv_error = str(exc)
            api_errors.append(f"環境部即時測站（AQX_P_432）：{exc}")

        try:
            area_forecasts = moenv.fetch_area_forecasts()
        except MOENVAPIError as exc:
            msg = f"環境部空品預報（AQF_P_01）：{exc}"
            api_errors.append(msg)
            if moenv_error is None and any(
                s.start_time.date() > ref_now.date() for s in normalized_segments
            ):
                moenv_error = str(exc)
    else:
        cwa = None
        stations, area_forecasts = fetch_mock_air_quality_pool(ref_now)
        moenv_error = None

    engine = RuleEngine(rule_version=cfg.rule_version)
    aggregator = TripAggregator()
    active_llm = llm_client or build_llm_client(provider=llm_mode or "mock", config=cfg)
    explainer = GroundedExplainer(llm_client=active_llm)

    snapshots: list[EnvironmentalSnapshot] = []
    decisions: list[SegmentDecision] = []

    for seg in normalized_segments:
        if data_mode == "live":
            assert cwa is not None
            try:
                weather_data, weather_meta, weather_notes = cwa.fetch_weather_for_segment(
                    seg, ref_now
                )
            except CWAAPIError as exc:
                err_msg = f"中央氣象署（{seg.place_name}）：{exc}"
                api_errors.append(err_msg)
                weather_data = WeatherSnapshotData()
                weather_meta = SourceMetadata(
                    source_type=DataSourceType.UNAVAILABLE,
                    source_name="中央氣象署 OpenData（連線失敗）",
                    is_mock=False,
                    spatial_reference="none",
                    fetched_at=ref_now,
                )
                weather_notes = [f"中央氣象署預報取得失敗：{exc}"]
        else:
            weather_data, weather_meta, weather_notes = fetch_mock_weather(seg, ref_now)

        snapshot = align_and_assess(
            segment=seg,
            weather=weather_data,
            weather_meta=weather_meta,
            stations=stations,
            area_forecasts=area_forecasts,
            now=ref_now,
            config=cfg,
            weather_notes=weather_notes,
            moenv_error=moenv_error,
        )
        decision = engine.evaluate(seg, snapshot, profile)
        snapshots.append(snapshot)
        decisions.append(decision)

    recommendation = aggregator.aggregate(
        run_id=run_id,
        itinerary_id=itinerary_id,
        profile=profile,
        decisions=decisions,
        snapshots=snapshots,
    )
    explanation = explainer.summarize(recommendation, profile=profile)
    presentation = build_three_layer_view(recommendation, explanation)
    return PipelineExecutionOutput(
        drafts=drafts,
        recommendation=recommendation,
        presentation=presentation,
        api_errors=api_errors,
    )


def run_mock_itinerary_pipeline(
    raw_segments: list[dict[str, Any]],
    profile: UserProfile,
    now: datetime | None = None,
    config: AppConfig | None = None,
) -> tuple[list[DraftItinerarySegment], TripRecommendation | None, ThreeLayerPresentation | None]:
    """保留向後相容介面，預設執行模擬展示管線。"""
    out = run_itinerary_pipeline(
        raw_segments=raw_segments,
        profile=profile,
        data_mode="mock",
        now=now,
        config=config,
    )
    return out.drafts, out.recommendation, out.presentation
