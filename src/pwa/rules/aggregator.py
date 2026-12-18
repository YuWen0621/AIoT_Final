"""模組 8：行程建議彙整器（跨站去重、保留分段證據並強制防護優先於舒適）。"""

from __future__ import annotations

from collections import defaultdict

from pwa.models import (
    AlertPriority,
    EnvironmentalSnapshot,
    SegmentDecision,
    SummaryActionItem,
    TripRecommendation,
    UserProfile,
)

_PRIORITY_ORDER = {
    AlertPriority.CRITICAL_HEALTH: 0,
    AlertPriority.STANDARD_PROTECTION: 1,
    AlertPriority.LIMITATION_NOTICE: 2,
    AlertPriority.COMFORT: 3,
}


class TripAggregator:
    """彙整各站 SegmentDecision 產出全行程 TripRecommendation。"""

    def aggregate(
        self,
        run_id: str,
        itinerary_id: str,
        profile: UserProfile,
        decisions: list[SegmentDecision],
        snapshots: list[EnvironmentalSnapshot],
    ) -> TripRecommendation:
        grouped: dict[tuple[str, str], list[tuple[SegmentDecision, object]]] = defaultdict(list)

        for dec in decisions:
            for alert in dec.alerts:
                key = (alert.category.value, alert.recommended_action)
                grouped[key].append((dec, alert))

        summary_actions: list[SummaryActionItem] = []
        for (_cat, _action), pairs in grouped.items():
            # 取該群組最高優先級
            best_priority = min(
                (p[1].priority for p in pairs), key=lambda pr: _PRIORITY_ORDER[pr]
            )
            first_alert = pairs[0][1]
            is_mandatory = any(p[1].is_mandatory_health for p in pairs)
            stops = []
            timeframes = []
            rule_ids = []
            reasons = []

            for dec, alert in pairs:
                stop_label = f"{dec.place_name}"
                if stop_label not in stops:
                    stops.append(stop_label)
                tf_label = f"{dec.start_time.strftime('%m/%d %H:%M')}–{dec.end_time.strftime('%H:%M')} ({dec.place_name})"
                if tf_label not in timeframes:
                    timeframes.append(tf_label)
                if alert.rule_id not in rule_ids:
                    rule_ids.append(alert.rule_id)
                if alert.short_reason not in reasons:
                    reasons.append(alert.short_reason)

            summary_actions.append(
                SummaryActionItem(
                    category=first_alert.category,
                    priority=best_priority,
                    recommended_action=first_alert.recommended_action,
                    is_mandatory_health=is_mandatory,
                    affected_stops=stops,
                    affected_timeframes=timeframes,
                    supporting_rule_ids=rule_ids,
                    reasons=reasons,
                )
            )

        summary_actions.sort(
            key=lambda s: (_PRIORITY_ORDER[s.priority], not s.is_mandatory_health)
        )

        global_limitations: list[str] = []
        for dec in decisions:
            for note in dec.limitations:
                tagged = f"[{dec.place_name} {dec.start_time.strftime('%H:%M')}] {note}"
                if tagged not in global_limitations:
                    global_limitations.append(tagged)

        is_mock = any(
            snap.weather_metadata.is_mock or snap.air_quality_metadata.is_mock
            for snap in snapshots
        )
        rule_version = decisions[0].rule_version if decisions else "v1.0-mvp"

        return TripRecommendation(
            run_id=run_id,
            itinerary_id=itinerary_id,
            user_id=profile.user_id,
            preference_version=profile.confirmed_preference_version,
            rule_version=rule_version,
            is_mock_data=is_mock,
            summary_actions=summary_actions,
            segment_decisions=decisions,
            snapshots=snapshots,
            global_limitations=global_limitations,
        )
