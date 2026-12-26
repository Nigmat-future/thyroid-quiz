"""SQLAlchemy ORM 模型。M1: User；M2: Task/Question；M3: Attempt/Answer。"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# 角色常量
ROLE_ADMIN = "admin"
ROLE_AUTHOR = "author"
ROLE_DOCTOR = "doctor"
ALL_ROLES = (ROLE_ADMIN, ROLE_AUTHOR, ROLE_DOCTOR)

# 职业阶段
CAREER_GRADUATE = "graduate"
CAREER_PRACTITIONER = "practitioner"
CAREER_OTHER = "other"
ALL_CAREER_STAGES = (CAREER_GRADUATE, CAREER_PRACTITIONER, CAREER_OTHER)

# Attempt 状态常量
STATUS_IN_PROGRESS = "in_progress"
STATUS_SUBMITTED = "submitted"

# 作答模式（AI 教学评估站）；研究站只有 independent
MODE_INDEPENDENT = "independent"  # 独立作答：全程不提供 AI 建议
MODE_AI_ASSIST = "ai_assist"  # AI 辅助：作答时可同时参考 AI 建议
MODE_AI_REVIEW = "ai_review"  # AI 后复核：先独立作答并锁定首答，再看 AI 建议后定稿
ALL_ATTEMPT_MODES = (MODE_INDEPENDENT, MODE_AI_ASSIST, MODE_AI_REVIEW)

# 四组随机对照（每组上限见 settings.trial_arm_capacity）。
# 1,000 题 = 前 500 题训练（批次 1–5）+ 后 500 题测试（批次 6–10）；
# AI 按整批分配：从第 1 批起连续 N 批全部带 AI，其余训练批与全部测试批独立作答。
TRIAL_ARM_G1 = "g1_ai0"  # 第一组：全程无 AI
TRIAL_ARM_G2 = "g2_ai100"  # 第二组：第 1 批（100 题）全部有 AI
TRIAL_ARM_G3 = "g3_ai300"  # 第三组：第 1–3 批（300 题）全部有 AI
TRIAL_ARM_G4 = "g4_ai500"  # 第四组：第 1–5 批（500 题）全部有 AI
ALL_TRIAL_ARMS = (TRIAL_ARM_G1, TRIAL_ARM_G2, TRIAL_ARM_G3, TRIAL_ARM_G4)
# 从第 1 批起，整批提供 AI 的批次数
TRIAL_ARM_AI_BATCHES: dict[str, int] = {
    TRIAL_ARM_G1: 0,
    TRIAL_ARM_G2: 1,
    TRIAL_ARM_G3: 3,
    TRIAL_ARM_G4: 5,
}
TRIAL_ARM_LABELS: dict[str, str] = {
    TRIAL_ARM_G1: "第一组 · 全程无 AI",
    TRIAL_ARM_G2: "第二组 · 第 1 批有 AI",
    TRIAL_ARM_G3: "第三组 · 第 1–3 批有 AI",
    TRIAL_ARM_G4: "第四组 · 第 1–5 批有 AI",
}

# AI 建议来源：LLM 只给等级与文字依据；classifier 才允许带分类概率
AI_SOURCE_LLM = "llm"
AI_SOURCE_CLASSIFIER = "classifier"
ALL_AI_SOURCES = (AI_SOURCE_LLM, AI_SOURCE_CLASSIFIER)
ALL_AI_CONFIDENCE_LEVELS = ("", "high", "medium", "low")

# 图像反馈（医生在判读页标记）
IMAGE_FEEDBACK_UNCLEAR = "unclear"
IMAGE_FEEDBACK_INCORRECT = "incorrect"
ALL_IMAGE_FEEDBACK = ("", IMAGE_FEEDBACK_UNCLEAR, IMAGE_FEEDBACK_INCORRECT)

# 提交尝试事件
SUBMIT_EVENT_SOURCE_CLIENT = "client"
SUBMIT_EVENT_SOURCE_SERVER = "server"
ALL_SUBMIT_EVENT_SOURCES = (SUBMIT_EVENT_SOURCE_CLIENT, SUBMIT_EVENT_SOURCE_SERVER)

SUBMIT_EVENT_STAGE_REVIEW = "review"
SUBMIT_EVENT_STAGE_CONFIRM = "confirm"
SUBMIT_EVENT_STAGE_API = "api"
ALL_SUBMIT_EVENT_STAGES = (
    SUBMIT_EVENT_STAGE_REVIEW,
    SUBMIT_EVENT_STAGE_CONFIRM,
    SUBMIT_EVENT_STAGE_API,
)

SUBMIT_OUTCOME_BLOCKED_UNANSWERED = "blocked_unanswered"
SUBMIT_OUTCOME_MODAL_OPENED = "modal_opened"
SUBMIT_OUTCOME_CONFIRM_CLICKED = "confirm_clicked"
SUBMIT_OUTCOME_SAVE_FAILED = "save_failed"
SUBMIT_OUTCOME_API_ERROR = "api_error"
SUBMIT_OUTCOME_API_SUCCESS = "api_success"
SUBMIT_OUTCOME_API_INCOMPLETE = "api_incomplete"
SUBMIT_OUTCOME_ALREADY_SUBMITTED = "already_submitted"
ALL_SUBMIT_EVENT_OUTCOMES = (
    SUBMIT_OUTCOME_BLOCKED_UNANSWERED,
    SUBMIT_OUTCOME_MODAL_OPENED,
    SUBMIT_OUTCOME_CONFIRM_CLICKED,
    SUBMIT_OUTCOME_SAVE_FAILED,
    SUBMIT_OUTCOME_API_ERROR,
    SUBMIT_OUTCOME_API_SUCCESS,
    SUBMIT_OUTCOME_API_INCOMPLETE,
    SUBMIT_OUTCOME_ALREADY_SUBMITTED,
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    work_hospital: Mapped[str | None] = mapped_column(String(256), nullable=True)
    career_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    career_stage_other: Mapped[str | None] = mapped_column(String(128), nullable=True)
    license_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    physician_title: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default=ROLE_DOCTOR)
    trial_arm: Mapped[str | None] = mapped_column(String(24), nullable=True)
    baseline_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    post_training_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    @property
    def baseline_completed(self) -> bool:
        return self.baseline_completed_at is not None

    @property
    def post_training_completed(self) -> bool:
        return self.post_training_completed_at is not None

    @property
    def profile_complete(self) -> bool:
        return bool(
            self.display_name
            and self.display_name.strip()
            and self.work_hospital
            and self.work_hospital.strip()
            and self.career_stage in ALL_CAREER_STAGES
            and (
                self.career_stage != CAREER_OTHER
                or bool(self.career_stage_other and self.career_stage_other.strip())
            )
            and self.license_years is not None
            and self.physician_title
            and self.physician_title.strip()
        )

    def __repr__(self) -> str:
        return f"<User {self.id} {self.username} role={self.role}>"


class Task(Base):
    """一组题（题库）。"""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_options_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list
    randomize_options: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    creator: Mapped[User] = relationship("User", foreign_keys=[created_by])
    questions: Mapped[list[Question]] = relationship(
        "Question", back_populates="task", cascade="all, delete-orphan"
    )

    @property
    def answer_options(self) -> list[str]:
        try:
            value = json.loads(self.answer_options_json)
            return [str(x) for x in value] if isinstance(value, list) else []
        except (ValueError, TypeError):
            return []

    @answer_options.setter
    def answer_options(self, options: list[str]) -> None:
        self.answer_options_json = json.dumps(list(options), ensure_ascii=False)


class Question(Base):
    """单题 = 单图。"""

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tasks.id"), nullable=False, index=True
    )
    image_path: Mapped[str] = mapped_column(String(255), nullable=False)
    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ground_truth: Mapped[str] = mapped_column(String(64), nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    batch_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    batch_position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    is_deleted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    task: Mapped[Task] = relationship("Task", back_populates="questions")


class Attempt(Base):
    """一次答题会话。"""

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tasks.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=STATUS_IN_PROGRESS
    )
    batch_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default=MODE_INDEPENDENT, server_default=MODE_INDEPENDENT
    )
    ai_question_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 教学站：本次作答的题目顺序（question_id 列表）。同批题目相同，每人顺序不同。
    question_order_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship("User", foreign_keys=[user_id])
    task: Mapped[Task] = relationship("Task", foreign_keys=[task_id])
    answers: Mapped[list[Answer]] = relationship(
        "Answer", back_populates="attempt", cascade="all, delete-orphan"
    )
    submit_events: Mapped[list[AttemptSubmitEvent]] = relationship(
        "AttemptSubmitEvent",
        back_populates="attempt",
        cascade="all, delete-orphan",
    )

    @property
    def ai_question_ids(self) -> set[int] | None:
        if self.ai_question_ids_json is None:
            return None
        try:
            raw = json.loads(self.ai_question_ids_json)
        except (TypeError, ValueError):
            return set()
        if not isinstance(raw, list):
            return set()
        return {int(qid) for qid in raw}

    @property
    def question_order(self) -> list[int] | None:
        if not self.question_order_json:
            return None
        try:
            raw = json.loads(self.question_order_json)
        except (TypeError, ValueError):
            return None
        if not isinstance(raw, list):
            return None
        return [int(qid) for qid in raw]


class AttemptSubmitEvent(Base):
    """提交尝试事件：前端点击与后端 /submit 结果。"""

    __tablename__ = "attempt_submit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    answered: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unanswered: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False, index=True
    )

    attempt: Mapped[Attempt] = relationship("Attempt", back_populates="submit_events")
    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class Answer(Base):
    """单题作答。"""

    __tablename__ = "answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_answer_attempt_q"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("questions.id"), nullable=False
    )
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    image_feedback: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    review_flag: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    time_spent_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pre_ai_time_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    post_ai_time_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    zoom_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    pre_ai_zoom_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    post_ai_zoom_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    blur_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    away_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_correct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # AI 教学评估：查看 AI 建议那一刻的首答快照、查看时间、与 AI 不一致时的理由
    pre_ai_answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_revealed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # AI 后复核：看完 AI 建议后明确给出最终判读（维持或修改）的时间；之后不可再改
    ai_final_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 教学站：首答提交（锁定）的时间；之后自动保存不能再改 answer_text。
    # 有 AI 的题在“锁定首答、查看 AI”时写入，无 AI 的题在“确认本题”时写入。
    first_locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_disagree_reason: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    attempt: Mapped[Attempt] = relationship("Attempt", back_populates="answers")
    question: Mapped[Question] = relationship("Question", foreign_keys=[question_id])
    final_revisions: Mapped[list[AnswerFinalRevision]] = relationship(
        "AnswerFinalRevision",
        back_populates="answer",
        cascade="all, delete-orphan",
        order_by="AnswerFinalRevision.revision_no",
    )


class AnswerFinalRevision(Base):
    """AI 后复核第二次作答（终答）的每次确认/锁定历史，用于分析受试者犹豫程度。"""

    __tablename__ = "answer_final_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    answer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("answers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("questions.id"), nullable=False, index=True
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    answer: Mapped[Answer] = relationship("Answer", back_populates="final_revisions")


class TrialAllocation(Base):
    """One position of a private permuted block. Legacy learners have no sequence row."""

    __tablename__ = "trial_allocations"
    __table_args__ = (
        UniqueConstraint("stratum_key", "block_no", "position", name="uq_trial_alloc_slot"),
        UniqueConstraint("user_id", name="uq_trial_alloc_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    method: Mapped[str] = mapped_column(String(32), server_default="stratified_block_v1")
    stratum_key: Mapped[str] = mapped_column(String(128), index=True)
    block_no: Mapped[int] = mapped_column(Integer)
    block_size: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    arm: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16), server_default="open")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    strata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)


class UserBaseline(Base):
    """教学评估站受试者知情同意与基线信息表（注册后首次必填）。"""

    __tablename__ = "user_baselines"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    consent_confirmed: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    consent_items_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class UserPostSurvey(Base):
    """阶段一（前 500 题「测试一」）完成后的简短后测问卷：AI 信任/依赖变化 + 主观收获 + 疲劳感。"""

    __tablename__ = "user_post_surveys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class UserDeviceLog(Base):
    """无感设备与登录轨迹日志（不拦登录，用于事后核查同设备多号 / 同账号多设备）。"""

    __tablename__ = "user_device_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    user_agent: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    event_type: Mapped[str] = mapped_column(String(24), nullable=False, default="visit")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class AiSuggestion(Base):
    """单题的 AI 建议。离线预先生成并冻结，所有判读者看到同一份内容。"""

    __tablename__ = "ai_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("questions.id"), nullable=False, unique=True, index=True
    )
    suggested_label: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    probabilities_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    features_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False, default=AI_SOURCE_LLM)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    question: Mapped[Question] = relationship("Question", foreign_keys=[question_id])

    @property
    def features(self) -> list[str]:
        try:
            value = json.loads(self.features_json or "[]")
        except (ValueError, TypeError):
            return []
        return [str(x) for x in value] if isinstance(value, list) else []

    @property
    def probabilities(self) -> dict[str, float] | None:
        if not self.probabilities_json:
            return None
        try:
            value = json.loads(self.probabilities_json)
        except (ValueError, TypeError):
            return None
        if not isinstance(value, dict):
            return None
        return {str(k): float(v) for k, v in value.items()}
