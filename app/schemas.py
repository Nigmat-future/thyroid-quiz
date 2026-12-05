"""Pydantic schemas — API 入参出参契约。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    ALL_CAREER_STAGES,
    ALL_IMAGE_FEEDBACK,
    ALL_SUBMIT_EVENT_OUTCOMES,
    ALL_SUBMIT_EVENT_STAGES,
    CAREER_GRADUATE,
    CAREER_OTHER,
    CAREER_PRACTITIONER,
)

# ===== Auth =====


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _career_stage_error() -> str:
    return f"无效身份类型，应为 {CAREER_GRADUATE}、{CAREER_PRACTITIONER} 或 {CAREER_OTHER}"


class UserProfileFields(BaseModel):
    display_name: str = Field(min_length=1, max_length=128)
    work_hospital: str = Field(min_length=1, max_length=256)
    physician_title: str = Field(min_length=1, max_length=64)
    career_stage: str = Field(min_length=1, max_length=32)
    career_stage_other: str | None = Field(default=None, max_length=128)
    license_years: int = Field(ge=0, le=80)

    @field_validator("display_name", "work_hospital", "physician_title")
    @classmethod
    def _strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("不可为空")
        return cleaned

    @field_validator("career_stage_other")
    @classmethod
    def _strip_career_other(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage")
    @classmethod
    def _validate_career_stage(cls, v: str) -> str:
        if v not in ALL_CAREER_STAGES:
            raise ValueError(_career_stage_error())
        return v

    @model_validator(mode="after")
    def _validate_career_other_required(self) -> UserProfileFields:
        if self.career_stage == CAREER_OTHER:
            if not self.career_stage_other:
                raise ValueError("选择「其他」时请填写身份说明")
        else:
            self.career_stage_other = None
        return self


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    # 研究站注册时全部必填（由路由按 SITE_PROFILE 严格校验）；教学站可精简为用户名+密码，
    # 姓名/院校等真实信息紧接着在《知情同意与基线信息表》中填写并同步。
    display_name: str | None = Field(default=None, max_length=128)
    work_hospital: str | None = Field(default=None, max_length=256)
    physician_title: str | None = Field(default=None, max_length=64)
    career_stage: str | None = Field(default=None, max_length=32)
    career_stage_other: str | None = Field(default=None, max_length=128)
    license_years: int | None = Field(default=None, ge=0, le=80)

    @field_validator("display_name", "work_hospital", "physician_title", "career_stage_other")
    @classmethod
    def _strip_optional_create_text(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage")
    @classmethod
    def _validate_optional_create_career(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in ALL_CAREER_STAGES:
            raise ValueError(_career_stage_error())
        return v


class UserLogin(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class PasswordResetRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=128)
    work_hospital: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=6, max_length=128)

    @field_validator("username", "display_name", "work_hospital")
    @classmethod
    def _strip_reset_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("不可为空")
        return cleaned


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str | None
    work_hospital: str | None
    physician_title: str | None
    career_stage: str | None
    career_stage_other: str | None
    license_years: int | None
    profile_complete: bool
    role: str
    trial_arm: str | None = None
    baseline_completed: bool = False
    post_training_completed: bool = False
    is_active: int
    created_at: datetime


class UserProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    work_hospital: str | None = Field(default=None, min_length=1, max_length=256)
    physician_title: str | None = Field(default=None, min_length=1, max_length=64)
    career_stage: str | None = Field(default=None, min_length=1, max_length=32)
    career_stage_other: str | None = Field(default=None, max_length=128)
    license_years: int | None = Field(default=None, ge=0, le=80)

    @field_validator("display_name", "work_hospital", "physician_title")
    @classmethod
    def _strip_optional_text(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage_other")
    @classmethod
    def _strip_optional_career_other(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage")
    @classmethod
    def _validate_optional_career_stage(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in ALL_CAREER_STAGES:
            raise ValueError(_career_stage_error())
        return v


class AdminUserSummary(UserPublic):
    submitted_attempts: int = 0
    total: int = 0
    answered: int = 0
    correct: int = 0
    accuracy: float | None = None
    auc: float | None = None
    auc_positive: int = 0
    auc_negative: int = 0


# ===== Admin user mgmt =====


class UserAdminUpdate(BaseModel):
    role: str | None = None
    trial_arm: str | None = None
    is_active: int | None = None
    new_password: str | None = Field(default=None, min_length=6, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    work_hospital: str | None = Field(default=None, max_length=256)
    physician_title: str | None = Field(default=None, max_length=64)
    career_stage: str | None = Field(default=None, max_length=32)
    career_stage_other: str | None = Field(default=None, max_length=128)
    license_years: int | None = Field(default=None, ge=0, le=80)

    @field_validator("display_name", "work_hospital", "physician_title")
    @classmethod
    def _strip_admin_text(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage_other")
    @classmethod
    def _strip_admin_career_other(cls, v: str | None) -> str | None:
        return _clean_text(v)

    @field_validator("career_stage")
    @classmethod
    def _validate_admin_career_stage(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in ALL_CAREER_STAGES:
            raise ValueError(_career_stage_error())
        return v


# ===== Tasks =====


class TaskCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    answer_options: list[str] = Field(min_length=2, max_length=20)
    randomize_options: bool = False
    is_published: bool = False

    @field_validator("answer_options")
    @classmethod
    def _options_unique_nonempty(cls, v: list[str]) -> list[str]:
        cleaned = [s.strip() for s in v]
        if any(not s for s in cleaned):
            raise ValueError("答案选项不可为空字符串")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("答案选项不能重复")
        return cleaned


class TaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    answer_options: list[str] | None = Field(default=None, min_length=2, max_length=20)
    randomize_options: bool | None = None
    is_published: bool | None = None


class TaskPublic(BaseModel):
    """暴露给医生的任务字段；不含未发布任务。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None
    answer_options: list[str]
    randomize_options: bool
    is_published: bool
    n_questions: int = 0
    n_batches: int = 1


class TaskAdminPublic(TaskPublic):
    """author/admin 视角，含创建人 + 计数。"""

    created_by: int
    created_at: datetime
    updated_at: datetime
    n_questions: int = 0


# ===== Questions =====


class QuestionUpdate(BaseModel):
    ground_truth: str | None = None
    order_index: int | None = None
    note: str | None = None


class QuestionPublic(BaseModel):
    """医生视角；不含 ground_truth。"""

    id: int
    image_url: str
    order_index: int
    batch_index: int = 0
    batch_position: int = 0
    note: str | None = None
    ai_available: bool = False


class QuestionAdminPublic(BaseModel):
    """author/admin 视角；含 ground_truth。"""

    id: int
    task_id: int
    image_url: str
    image_sha256: str
    ground_truth: str
    order_index: int
    batch_index: int = 0
    batch_position: int = 0
    note: str | None
    uploaded_by: int
    created_at: datetime


# ===== Attempts =====


class AttemptCreate(BaseModel):
    task_code: str = Field(min_length=1, max_length=64)
    batch_index: int | None = Field(default=None, ge=0)


class AnswerInput(BaseModel):
    answer_text: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=2000)
    image_feedback: str = Field(default="", max_length=16)
    review_flag: bool = False
    time_spent_seconds: int = Field(default=0, ge=0)
    pre_ai_time_seconds: int | None = Field(default=None, ge=0)
    post_ai_time_seconds: int | None = Field(default=None, ge=0)
    zoom_count: int | None = Field(default=None, ge=0)
    pre_ai_zoom_count: int | None = Field(default=None, ge=0)
    post_ai_zoom_count: int | None = Field(default=None, ge=0)
    blur_count: int | None = Field(default=None, ge=0)
    away_seconds: int | None = Field(default=None, ge=0)
    # None = 不改动（研究站与旧版前端不会带这个字段）
    ai_disagree_reason: str | None = Field(default=None, max_length=1000)

    @field_validator("image_feedback")
    @classmethod
    def validate_image_feedback(cls, value: str) -> str:
        if value not in ALL_IMAGE_FEEDBACK:
            raise ValueError("无效的图像反馈类型")
        return value


class BulkAnswerItem(AnswerInput):
    question_id: int = Field(ge=1)


class BulkAnswersInput(BaseModel):
    answers: list[BulkAnswerItem] = Field(default_factory=list, max_length=500)


class HospitalList(BaseModel):
    hospitals: list[str]


class AnswerSnapshot(BaseModel):
    """attempt 详情里的单题答案。"""

    question_id: int
    answer_text: str
    note: str
    image_feedback: str = ""
    review_flag: bool = False
    time_spent_seconds: int = 0
    pre_ai_time_seconds: int = 0
    post_ai_time_seconds: int = 0
    zoom_count: int = 0
    pre_ai_zoom_count: int = 0
    post_ai_zoom_count: int = 0
    blur_count: int = 0
    away_seconds: int = 0
    updated_at: datetime
    pre_ai_answer_text: str | None = None
    ai_revealed: bool = False
    ai_final_confirmed: bool = False
    ai_disagree_reason: str = ""
    # 教学站：首答已提交锁定，不能再改；终答可回改，记录确认次数
    first_locked: bool = False
    final_confirm_count: int = 0


class BulkAnswersResult(BaseModel):
    answers: list[AnswerSnapshot]


class AttemptInProgress(BaseModel):
    """医生正在答题时的视图：题目列表（无 ground_truth）+ 已存答案。"""

    id: int
    task_code: str
    task_name: str
    answer_options: list[str]
    status: str
    mode: str = "independent"
    batch_index: int = 0
    batch_total: int = 1
    started_at: datetime
    updated_at: datetime
    questions: list[QuestionPublic]
    answers: list[AnswerSnapshot]
    # 教学站：每题首答需“确认”后锁定（研究站保持可改直到提交）
    lock_first_answer: bool = False
    # 教学站：training / test；研究站为空
    phase: str = ""


class AttemptResultRow(BaseModel):
    question_id: int
    image_url: str
    order_index: int
    batch_index: int = 0
    batch_position: int = 0
    answer_text: str
    note: str
    image_feedback: str = ""
    review_flag: bool = False
    time_spent_seconds: int = 0
    pre_ai_answer_text: str | None = None
    ai_suggested_label: str | None = None
    ai_final_confirmed: bool = False
    ai_disagree_reason: str = ""


class AttemptResult(BaseModel):
    """医生提交后的完成度视图；不含标准答案、对错或正确率。"""

    id: int
    task_code: str
    task_name: str
    status: str
    mode: str = "independent"
    batch_index: int = 0
    total: int
    answered: int
    submitted_at: datetime
    rows: list[AttemptResultRow]


class AttemptHistoryItem(BaseModel):
    """医生自己的答题历史；只展示完成进度。"""

    id: int
    task_code: str
    task_name: str
    status: str
    mode: str = "independent"
    batch_index: int = 0
    batch_total: int = 1
    answered: int
    total: int
    started_at: datetime
    submitted_at: datetime | None


class AttemptSubmitEventCreate(BaseModel):
    stage: str = Field(min_length=1, max_length=16)
    outcome: str = Field(min_length=1, max_length=32)
    answered: int | None = Field(default=None, ge=0)
    unanswered: int | None = Field(default=None, ge=0)
    total: int | None = Field(default=None, ge=0)
    detail: str | None = Field(default=None, max_length=255)

    @field_validator("stage")
    @classmethod
    def validate_stage(cls, value: str) -> str:
        if value not in ALL_SUBMIT_EVENT_STAGES:
            raise ValueError("无效的提交事件阶段")
        return value

    @field_validator("outcome")
    @classmethod
    def validate_outcome(cls, value: str) -> str:
        if value not in ALL_SUBMIT_EVENT_OUTCOMES:
            raise ValueError("无效的提交事件结果")
        return value


class AttemptSubmitEventCreated(BaseModel):
    ok: bool = True
    id: int


class AdminAttemptMetrics(BaseModel):
    total: int
    answered: int
    correct: int
    accuracy: float | None
    auc: float | None
    auc_positive: int
    auc_negative: int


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
    metrics: AdminAttemptMetrics
    rows: list[AdminAttemptDetailRow]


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
    batch_index: int = 0
    score: float | None
    total: int | None
    correct: int | None
    answered: int | None = None
    auc: float | None = None
    started_at: datetime
    submitted_at: datetime | None
