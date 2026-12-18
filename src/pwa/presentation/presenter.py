"""模組 10：三層式結果呈現組裝器（Layer 1 行動 → Layer 2 原因 → Layer 3 來源與限制）。"""

from __future__ import annotations

from pwa.models import (
    ExplanationResult,
    ThreeLayerPresentation,
    TripRecommendation,
)


def build_three_layer_view(
    recommendation: TripRecommendation,
    explanation: ExplanationResult,
) -> ThreeLayerPresentation:
    """組裝嚴格分層之呈現視圖模型。"""
    return ThreeLayerPresentation(
        layer1_primary_actions=recommendation.summary_actions,
        layer2_summary_explanation=explanation,
        layer2_segment_decisions=recommendation.segment_decisions,
        layer3_snapshots=recommendation.snapshots,
        layer3_limitations=recommendation.global_limitations,
        is_mock_data=recommendation.is_mock_data,
    )
