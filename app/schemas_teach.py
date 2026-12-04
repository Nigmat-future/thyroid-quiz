"""AI 教学评估站的 API 契约。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import (
    AI_SOURCE_CLASSIFIER,
    AI_SOURCE_LLM,
    ALL_AI_CONFIDENCE_LEVELS,
    ALL_AI_SOURCES,
    ALL_ATTEMPT_MODES,
    MODE_INDEPENDENT,
)


class TeachAttemptCreate(BaseModel):
    task_code: str = Field(min_length=1, max_length=64)
    batch_index: int = Field(default=0, ge=0)
    mode: str = MODE_INDEPENDENT

    @field_validator("mode")
    @classmethod
    def _validate_mode(cls, value: str) -> str:
        if value not in ALL_ATTEMPT_MODES:
            raise ValueError("无效的作答模式")
        return value


class FinalAnswerInput(BaseModel):
    """看完 AI 建议后的最终判读；与首答相同即“维持”，不同即“修改”。"""

    answer_text: str = Field(min_length=1, max_length=64)


class AiSuggestionView(BaseModel):
    """判读者查看 AI 建议时拿到的内容；不含标准答案。"""

    question_id: int
    suggested_label: str
    confidence_level: str = ""
    features: list[str] = Field(default_factory=list)
    rationale: str = ""
    source_kind: str = AI_SOURCE_LLM
    model_name: str = ""
    # 只有真正输出分类概率的模型（source_kind=classifier）才会有值
    probabilities: dict[str, float] | None = None
    pre_ai_answer_text: str | None = None
    revealed_at: datetime


class AiSuggestionItem(BaseModel):
    """导入的一条 AI 建议；question_id 与 image_sha256 二选一定位题目。"""

    question_id: int | None = Field(default=None, ge=1)
    image_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    suggested_label: str = Field(min_length=1, max_length=64)
    confidence_level: str = ""
    features: list[str] = Field(default_factory=list, max_length=12)
    rationale: str = Field(default="", max_length=2000)
    probabilities: dict[str, float] | None = None

    @field_validator("confidence_level")
    @classmethod
    def _validate_confidence(cls, value: str) -> str:
        if value not in ALL_AI_CONFIDENCE_LEVELS:
            raise ValueError("confidence_level 只能是 high / medium / low 或留空")
        return value

    @field_validator("features")
    @classmethod
    def _clean_features(cls, value: list[str]) -> list[str]:
        return [item.strip()[:200] for item in value if item and item.strip()]

    @model_validator(mode="after")
    def _needs_locator(self) -> AiSuggestionItem:
        if self.question_id is None and self.image_sha256 is None:
            raise ValueError("需要 question_id 或 image_sha256")
        return self


class AiSuggestionImport(BaseModel):
    model_name: str = Field(min_length=1, max_length=128)
    source_kind: str = AI_SOURCE_LLM
    prompt_version: str = Field(default="", max_length=64)
    items: list[AiSuggestionItem] = Field(min_length=1, max_length=5000)

    @field_validator("source_kind")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        if value not in ALL_AI_SOURCES:
            raise ValueError("source_kind 只能是 llm 或 classifier")
        return value

    @model_validator(mode="after")
    def _llm_has_no_probabilities(self) -> AiSuggestionImport:
        # 大语言模型自报的百分比不是校准过的分类概率，不允许当作概率展示。
        if self.source_kind != AI_SOURCE_CLASSIFIER and any(
            item.probabilities for item in self.items
        ):
            raise ValueError("只有 source_kind=classifier 的模型才能提供 probabilities")
        return self


class AiSuggestionImportResult(BaseModel):
    created: int = 0
    updated: int = 0
    # 已有判读者看过的建议不再覆盖，保证所有人看到同一份内容
    locked: list[int] = Field(default_factory=list)
    not_found: list[str] = Field(default_factory=list)


class AiCoverage(BaseModel):
    total: int
    with_ai: int
    locked: int = 0
    model_names: list[str]
    source_kinds: list[str] = Field(default_factory=list)
    prompt_versions: list[str] = Field(default_factory=list)


class AiSuggestionAdminItem(BaseModel):
    question_id: int
    image_sha256: str
    suggested_label: str
    confidence_level: str = ""
    features: list[str] = Field(default_factory=list)
    rationale: str = ""
    probabilities: dict[str, float] | None = None
    source_kind: str = AI_SOURCE_LLM
    model_name: str = ""
    prompt_version: str = ""
    locked: bool = False
