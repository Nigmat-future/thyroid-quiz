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


class AiRevealInput(BaseModel):
    """锁定首答并查看 AI：首答随同一个请求提交，省掉先保存、再解锁的一次往返。

    可省略（旧版前端不带请求体），此时沿用库里已自动保存的首答。
    """

    answer_text: str | None = Field(default=None, max_length=64)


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


# ===== 受试者知情同意与基线信息表 =====

BASELINE_GENDERS = ("男", "女")
BASELINE_HUKOU = ("城镇", "农村")
BASELINE_GRADES = ("大一", "大二", "大三", "大四", "大五", "研究生阶段")
BASELINE_MAJORS = (
    "临床医学",
    "麻醉学",
    "医学影像学",
    "医学检验技术",
    "护理学",
    "药学",
    "预防医学",
    "口腔医学",
    "其他",
)
BASELINE_COURSE_STATUS = ("未修读", "在修", "已修完")
BASELINE_PATHOLOGY_SCORES = ("85 分及以上", "75–84 分", "60–74 分", "记不清")
BASELINE_THYROID_LEARNING = ("未接触", "学过部分章节", "系统学过")
BASELINE_AI_FREQ = ("从未使用", "每月数次", "每周 1–2 次", "每周 3 次及以上")
BASELINE_YES_NO = ("有", "无")
BASELINE_AI_PURPOSES = ("学习查资料", "写作业/论文", "临床知识查询", "娱乐聊天")
BASELINE_ACADEMIC_RANKS = ("前 10%", "11%–30%", "31%–50%", "51%–70%", "70% 以后", "不清楚")
BASELINE_SLIDES_VIEWED = ("0 张", "1–9 张", "≥10 张")
BASELINE_PTC_FAMILIARITY = (
    "完全没听说过",
    "听说过，但认不出来",
    "能辨认出部分",
    "能较准确辨认",
)
BASELINE_MICROSCOPE_EXP = ("从未", "实验课看过", "自己独立阅片过")
BASELINE_RESEARCH_EXP = ("均未参加", "参加过 1 项", "参加过 2 项及以上")
BASELINE_EYE_CONDITIONS = ("正常", "近视或散光", "远视", "色弱或色盲", "其他眼病")


class BaselineConsent(BaseModel):
    voluntary: bool
    randomization: bool
    independent: bool

    @model_validator(mode="after")
    def _must_confirm_all(self) -> BaselineConsent:
        if not (self.voluntary and self.randomization and self.independent):
            raise ValueError("请先勾选确认全部三项知情同意条款")
        return self


class BaselineSubmitInput(BaseModel):
    consent: BaselineConsent
    # 一、基本信息
    name: str = Field(min_length=1, max_length=128)
    school: str = Field(min_length=1, max_length=256)
    gender: str
    age: int = Field(ge=14, le=80)
    hukou: str
    grade: str
    major: str
    major_other: str | None = Field(default=None, max_length=128)
    class_name: str = Field(min_length=1, max_length=128)
    # 二、课程学习情况
    pathology_status: str
    pathology_score: str | None = None
    imaging_status: str
    thyroid_learning: str
    stats_ebm_status: str
    # 三、AI 使用经验与态度
    ai_usage_freq: str
    used_medical_imaging_ai: str
    ai_main_purpose: str | None = None
    ai_attitude: list[int] = Field(min_length=10, max_length=10)
    # 四、学业情况
    academic_rank: str
    # 五、阅片与科研经验
    thyroid_fna_slides_viewed: str
    ptc_features_familiarity: str
    microscope_experience: str
    research_experience: str
    # 六、身体条件与当前状态
    eye_condition: str
    cfq_fatigue: list[int] = Field(min_length=11, max_length=11)

    @field_validator("name", "school", "class_name")
    @classmethod
    def _clean_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("此项不可为空")
        return cleaned

    @field_validator("major_other")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("ai_attitude")
    @classmethod
    def _validate_ai_attitude(cls, values: list[int]) -> list[int]:
        if len(values) != 10 or any(v not in (1, 2, 3, 4, 5) for v in values):
            raise ValueError("人工智能使用态度量表共 10 题，每题须为 1–5 分")
        return values

    @field_validator("cfq_fatigue")
    @classmethod
    def _validate_cfq(cls, values: list[int]) -> list[int]:
        if len(values) != 11 or any(v not in (0, 1, 2, 3) for v in values):
            raise ValueError("最近一周疲劳情况量表共 11 题，每题须为 0–3 分")
        return values

    @model_validator(mode="after")
    def _validate_choices_and_conditionals(self) -> BaselineSubmitInput:
        checks: list[tuple[str, str, tuple[str, ...]]] = [
            ("性别", self.gender, BASELINE_GENDERS),
            ("户籍", self.hukou, BASELINE_HUKOU),
            ("年级", self.grade, BASELINE_GRADES),
            ("专业", self.major, BASELINE_MAJORS),
            ("病理学修读状态", self.pathology_status, BASELINE_COURSE_STATUS),
            ("医学影像学/超声诊断学修读状态", self.imaging_status, BASELINE_COURSE_STATUS),
            ("甲状腺/内分泌内容学习程度", self.thyroid_learning, BASELINE_THYROID_LEARNING),
            ("医学统计学/循证医学修读状态", self.stats_ebm_status, BASELINE_COURSE_STATUS),
            ("AI 工具使用频率", self.ai_usage_freq, BASELINE_AI_FREQ),
            ("是否用过医学影像 AI 辅助系统", self.used_medical_imaging_ai, BASELINE_YES_NO),
            ("学习成绩在专业中的大致位置", self.academic_rank, BASELINE_ACADEMIC_RANKS),
            ("甲状腺 FNA 涂片阅片量", self.thyroid_fna_slides_viewed, BASELINE_SLIDES_VIEWED),
            ("甲状腺乳头状癌典型镜下特征", self.ptc_features_familiarity, BASELINE_PTC_FAMILIARITY),
            ("显微镜阅片经历", self.microscope_experience, BASELINE_MICROSCOPE_EXP),
            ("科研项目/大创/学科竞赛", self.research_experience, BASELINE_RESEARCH_EXP),
            ("眼睛情况", self.eye_condition, BASELINE_EYE_CONDITIONS),
        ]
        for label, val, allowed in checks:
            if val not in allowed:
                raise ValueError(f"「{label}」选项无效")

        if self.major == "其他":
            if not self.major_other:
                raise ValueError("选择「其他」专业时请填写具体专业名称")
        else:
            self.major_other = None

        if self.pathology_status == "已修完":
            if not self.pathology_score or self.pathology_score not in BASELINE_PATHOLOGY_SCORES:
                raise ValueError("病理学已修完者请选择成绩大致档位")
        else:
            self.pathology_score = None

        if self.ai_usage_freq == "从未使用":
            self.ai_main_purpose = None
        else:
            if not self.ai_main_purpose or self.ai_main_purpose not in BASELINE_AI_PURPOSES:
                raise ValueError("请选择 AI 工具的主要用途")

        return self


class BaselineView(BaseModel):
    completed: bool
    completed_at: datetime | None = None
    consent: dict[str, bool] | None = None
    payload: dict | None = None


# ===== 阶段一（前 500 题）完成后测问卷 =====

POST_FATIGUE_CHANGES = ("明显减轻", "略有减轻", "基本不变", "略有加重", "明显加重")
POST_MOST_HELPFUL_AI_OPTION = "AI 给出的特征提示与解析"
POST_MOST_HELPFUL = (
    "大量阅片积累的形态直觉",
    "逐题判断后的思路复盘",
    POST_MOST_HELPFUL_AI_OPTION,
    "重复接触典型与不典型病例",
    "帮助不大",
)
POST_DIFFICULTY = ("太简单", "偏简单", "适中", "偏难", "太难")


class PostTrainingSurveyInput(BaseModel):
    # 与基线 Q12 同口径的 10 题 AI 态度与信任量表（1–5）；无 AI 组（g1_ai0）可为 None
    ai_attitude: list[int] | None = None
    # 疲劳感与当前状态
    fatigue_nrs: int = Field(ge=0, le=10)
    eye_fatigue: int = Field(ge=1, le=5)
    focus_level: int = Field(ge=1, le=5)
    fatigue_change: str
    # 主观收获
    perceived_gain: int = Field(ge=1, le=5)
    test_confidence: int = Field(ge=1, le=5)
    most_helpful: str
    perceived_difficulty: str
    feedback_text: str = Field(default="", max_length=1000)

    @field_validator("ai_attitude")
    @classmethod
    def _validate_post_ai_attitude(cls, values: list[int] | None) -> list[int] | None:
        if values is None:
            return None
        if len(values) != 10 or any(v not in (1, 2, 3, 4, 5) for v in values):
            raise ValueError("AI 信任与态度量表共 10 题，每题须为 1–5 分")
        return values

    @field_validator("feedback_text")
    @classmethod
    def _strip_feedback(cls, value: str) -> str:
        return (value or "").strip()

    @model_validator(mode="after")
    def _validate_post_choices(self) -> PostTrainingSurveyInput:
        if self.fatigue_change not in POST_FATIGUE_CHANGES:
            raise ValueError("「疲劳感变化」选项无效")
        if self.most_helpful not in POST_MOST_HELPFUL:
            raise ValueError("「最有帮助的方面」选项无效")
        if self.perceived_difficulty not in POST_DIFFICULTY:
            raise ValueError("「整体难度感受」选项无效")
        return self


class PostTrainingSurveyView(BaseModel):
    completed: bool
    completed_at: datetime | None = None
    include_ai_section: bool = True
    payload: dict | None = None
