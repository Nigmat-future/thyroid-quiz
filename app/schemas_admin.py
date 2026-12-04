"""Admin-facing API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas import UserPublic


class AdminPerformanceMetrics(BaseModel):
    total: int
    answered: int
    correct: int
    accuracy: float | None
    auc: float | None
    auc_positive: int
    auc_negative: int
    uncertain: int
    ppv: float | None
    npv: float | None
    sensitivity: float | None
    specificity: float | None
    feedback_unclear: int = 0
    feedback_incorrect: int = 0


class AdminUserSummary(UserPublic):
    submitted_attempts: int = 0
    in_progress_attempts: int = 0
    submitted_answered: int = 0
    in_progress_answered: int = 0
    total: int = 0
    answered: int = 0
    correct: int = 0
    accuracy: float | None = None
    auc: float | None = None
    auc_positive: int = 0
    auc_negative: int = 0
    uncertain: int = 0
    ppv: float | None = None
    npv: float | None = None
    sensitivity: float | None = None
    specificity: float | None = None


class AttemptSummary(BaseModel):
    """admin 视角的 attempt 摘要。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    username: str
    display_name: str | None
    task_id: int
    task_code: str
    task_name: str
    status: str
    mode: str = "independent"
    batch_index: int = 0
    score: float | None
    total: int | None
    correct: int | None
    answered: int | None = None
    auc: float | None = None
    feedback_unclear: int = 0
    feedback_incorrect: int = 0
    total_time_seconds: int = 0
    avg_time_seconds: float | None = None
    pre_ai_accuracy: float | None = None
    pre_ai_auc: float | None = None
    ai_changed_count: int = 0
    ai_wrong_to_right: int = 0
    ai_right_to_wrong: int = 0
    ai_stayed_right: int = 0
    ai_stayed_wrong: int = 0
    submit_click_count: int = 0
    blocked_unanswered_count: int = 0
    modal_opened_count: int = 0
    confirm_clicked_count: int = 0
    api_success_count: int = 0
    last_submit_event_at: datetime | None = None
    started_at: datetime
    submitted_at: datetime | None


class AdminAttemptUserSummary(BaseModel):
    user_id: int
    username: str
    display_name: str | None
    work_hospital: str | None = None
    physician_title: str | None = None
    career_stage: str | None = None
    career_stage_other: str | None = None
    trial_arm: str | None = None
    submitted_attempts: int = 0
    in_progress_attempts: int = 0
    submitted_answered: int = 0
    in_progress_answered: int = 0
    total: int = 0
    answered: int = 0
    correct: int = 0
    accuracy: float | None = None
    auc: float | None = None
    auc_positive: int = 0
    auc_negative: int = 0
    uncertain: int = 0
    ppv: float | None = None
    npv: float | None = None
    sensitivity: float | None = None
    specificity: float | None = None
    total_time_seconds: int = 0
    avg_time_seconds: float | None = None
    pre_ai_accuracy: float | None = None
    pre_ai_auc: float | None = None
    ai_changed_count: int = 0
    ai_wrong_to_right: int = 0
    ai_right_to_wrong: int = 0
    ai_stayed_right: int = 0
    ai_stayed_wrong: int = 0
    feedback_unclear: int = 0
    feedback_incorrect: int = 0


class AdminAttemptDedupeAction(BaseModel):
    username: str
    display_name: str | None = None
    task_code: str
    batch_index: int
    kept_attempt_id: int
    removed_attempt_ids: list[int]


class AdminAttemptDedupeResult(BaseModel):
    dry_run: bool
    duplicate_slots: int
    removed_attempts: int
    actions: list[AdminAttemptDedupeAction]


class AdminAttemptDedupeRequest(BaseModel):
    usernames: list[str] | None = None
    task_code: str | None = "fna_binary_5class"
    dry_run: bool = True


class AdminAttemptReopenAction(BaseModel):
    attempt_id: int
    username: str
    display_name: str | None = None
    task_code: str
    batch_index: int
    answered: int
    total: int
    unanswered: int


class AdminAttemptReopenResult(BaseModel):
    dry_run: bool
    matched_attempts: int
    reopened_attempts: int
    actions: list[AdminAttemptReopenAction]


class AdminAttemptReopenRequest(BaseModel):
    usernames: list[str] | None = None
    attempt_ids: list[int] | None = None
    task_code: str | None = "fna_binary_5class"
    dry_run: bool = True


class AdminAttemptDetailUser(BaseModel):
    id: int
    username: str
    display_name: str | None


class AdminAttemptDetailTask(BaseModel):
    id: int
    code: str
    name: str


class AdminAttemptDetailRow(BaseModel):
    question_id: int
    order_index: int
    batch_index: int = 0
    batch_position: int = 0
    image_url: str
    ground_truth: str
    answer_text: str
    note: str
    image_feedback: str = ""
    review_flag: bool
    time_spent_seconds: int
    is_correct: bool
    truth_binary: int | None
    doctor_malignancy_score: float | None
    source_center: str
    source_file_path: str
    pre_ai_answer_text: str | None = None
    ai_suggested_label: str | None = None
    ai_disagree_reason: str = ""


class AdminSubmitEventItem(BaseModel):
    id: int
    source: str
    stage: str
    outcome: str
    answered: int | None = None
    unanswered: int | None = None
    total: int | None = None
    detail: str | None = None
    created_at: datetime


class AdminSubmitEventStats(BaseModel):
    submit_click_count: int = 0
    blocked_unanswered_count: int = 0
    modal_opened_count: int = 0
    confirm_clicked_count: int = 0
    api_success_count: int = 0
    last_submit_event_at: datetime | None = None


class AdminAttemptDetail(BaseModel):
    id: int
    user: AdminAttemptDetailUser
    task: AdminAttemptDetailTask
    status: str
    batch_index: int = 0
    score: float | None
    total: int | None
    correct: int | None
    started_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    metrics: AdminPerformanceMetrics
    submit_stats: AdminSubmitEventStats = AdminSubmitEventStats()
    submit_events: list[AdminSubmitEventItem] = []
    rows: list[AdminAttemptDetailRow]
