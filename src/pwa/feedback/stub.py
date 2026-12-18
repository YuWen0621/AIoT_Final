"""模組 11 預留介面：行後問卷與待確認偏好更新候選（第一階段原型延後實作）。"""

from __future__ import annotations

from pwa.models import FeedbackRecord, PreferenceUpdateCandidate


def submit_feedback_stub(record: FeedbackRecord) -> list[PreferenceUpdateCandidate]:
    """預留行後回饋入口，於後續階段結合 SQLite 與使用者確認流程實作。"""
    raise NotImplementedError("行後回饋與偏好更新候選將於後續階段實作。")
