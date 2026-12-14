"""K12 中小学智能学习辅导、改试卷、错题闭环与学习方案系统 — 核心数据模型（Phase 1）。

全部基于 Pydantic v2 定义，贯穿：
1. 试卷与分步评分标准（ExamPaper / ExamQuestion / RubricStep）
2. 逐题与整卷批改报告（StepEvaluation / QuestionGradingResult / ExamGradingReport）
3. 错题本状态机与知识点掌握度（MistakeRecord / StudentMastery / KnowledgeEdge）
4. 个性化阶段学习方案（DailyTask / StudyPlan）
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class K12QuestionType(str, Enum):
    """中小学常见题型枚举（用于改卷分流：确定性验算 vs Rubric 步骤核验）。"""

    CHOICE = "choice"                      # 选择 / 判断
    FILL_BLANK = "fill_blank"              # 填空（支持数学数值或英语词汇精确比对）
    CALCULATION = "calculation"            # 数学计算题（走 Fraction 精确验算 + 约分/单位检查）
    WORD_PROBLEM = "word_problem"          # 数学应用题（列式 / 计算 / 单位 / 作答 4 步采分）
    READING_WRITING = "reading_writing"    # 语文/英语阅读理解、主观简答或作文
    LISTENING_CHOICE = "listening_choice"  # 英语听录音选词 / 选图 / 选答语
    DICTATION = "dictation"                # 英语听音拼写单词 / 短语 / 句子听写
    SENTENCE_ORDER = "sentence_order"      # 英语连词成句 / 句型改写


class K12MistakeType(str, Enum):
    """中小学专属 6 类错因诊断标签。"""

    CONCEPT_GAP = "concept_gap"                    # 概念/公式不清（如把分母也相加）
    PREREQUISITE_WEAK = "prerequisite_weak"        # 前置基础薄弱（如通分错源于最小公倍数）
    CARELESS_CALCULATION = "careless_calculation"  # 计算粗心 / 抄错数
    MISREAD_CONDITION = "misread_condition"        # 审题漏条件 / 看错单位
    STRATEGY_STUCK = "strategy_stuck"              # 思路卡壳 / 空白不会做
    FORMAT_INCOMPLETE = "format_incomplete"        # 规范扣分（未约分、漏单位、缺“答”）


class MistakeStatus(str, Enum):
    """错题本三步消错法状态机。"""

    NEW = "new"              # 刚从试卷/练习沉淀入错题本
    RETRYING = "retrying"    # 提示引导重做原题阶段
    VERIFYING = "verifying"  # 原题已对，进入同类变式题验证
    MASTERED = "mastered"    # 变式通过，按艾宾浩斯遗忘曲线排复测


class KnowledgeRelationType(str, Enum):
    """知识点之间的三维关系边类型（支撑拓展、补基础与学习方案拓扑排序）。"""

    PREREQ = "prereq"          # 前置依赖（A 是 B 的基础）
    CONTRAST = "contrast"      # 横向易混对比（A 与 B 容易混淆）
    EXTENSION = "extension"    # 向上拔高/迁移应用


class KnowledgeEdge(BaseModel):
    """知识点关系边。"""

    from_key: str
    to_key: str
    relation_type: KnowledgeRelationType
    note: str = ""


class RubricStep(BaseModel):
    """单个采分点（如应用题的列式分、计算分、单位分、作答分）。"""

    step_id: str = Field(description="采分点编号，如 P1_FORMULA / P2_CALC / P3_UNIT / P4_ANSWER")
    description: str = Field(description="采分点要求")
    max_score: float = Field(gt=0, description="该采分点满分")
    rule_hint: str = Field(default="", description="给满分 / 部分分 / 0 分的具体判定标准")


class ExamQuestion(BaseModel):
    """试卷中的单道题目（含知识点锚点与评分规则）。"""

    question_id: str
    seq_no: int = Field(ge=1, description="题号")
    question_type: K12QuestionType
    prompt: str = Field(description="题干内容")
    max_score: float = Field(gt=0, description="本题满分")
    knowledge_keys: list[str] = Field(
        default_factory=list,
        description="关联知识点 key，如 ['08_分数加减法'] 或 ['18_平面图形与周长']",
    )
    source_doc_ids: list[str] = Field(default_factory=list, description="关联 doc_chunking 教材 doc_id")
    exact_answer: str | None = Field(default=None, description="客观题/计算题标准答案，如 '5/8' 或 'B' 或 '20厘米'")
    require_simplified: bool = Field(default=True, description="分数结果是否要求化简为最简分数")
    require_unit: str | None = Field(default=None, description="要求作答包含的单位，如 '厘米'")
    rubric_steps: list[RubricStep] = Field(default_factory=list, description="分步评分标准（应用题/主观题）")
    reference_solution: str = Field(default="", description="规范高分参考解析")
    audio_script: str | None = Field(
        default=None,
        description="英语听力/听写音频脚本文本或分角色对话脚本（学生卷严格隐藏防剧透，批改后解锁）",
    )
    audio_voice: str = Field(default="teacher_bilingual", description="音频默认教学音色角色")
    audio_rate: float = Field(default=1.0, ge=0.5, le=2.0, description="音频默认语速（0.75 慢速 / 1.0 常速）")
    audio_repeat: int = Field(default=2, ge=1, le=3, description="听写/听力自动播报遍数")
    audio_play_limit: int | None = Field(default=None, description="模拟考限播次数（None 表示练习模式不限次）")
    accepted_answers: list[str] = Field(
        default_factory=list,
        description="英语等价正确答案清单（如缩写/完整表达兼容）",
    )
    visual_diagram: dict[str, Any] = Field(
        default_factory=dict,
        description="无剧透题目配图规格（前端渲染生动 SVG 示意图帮助理解，严禁泄露答案）",
    )


class ExamPaper(BaseModel):
    """待批改的整份试卷（含题目清单与学生对应作答）。"""

    paper_id: str
    title: str
    student_id: str = "default_student"
    grade: str = "小学三年级"
    subject: str = "数学"
    questions: list[ExamQuestion]
    student_answers: dict[str, str] = Field(
        default_factory=dict,
        description="按 question_id 映射的学生作答原文",
    )


class StepEvaluation(BaseModel):
    """单个采分点的判分明细。"""

    step_id: str
    description: str = ""
    max_score: float = Field(gt=0)
    awarded_score: float = Field(ge=0)
    status: str = Field(description="full | partial | missing | incorrect")
    student_quote: str = Field(default="", description="引用学生答案中的原话（防幻觉判分）")
    comment: str = ""


class QuestionGradingResult(BaseModel):
    """单题完整批改结果。"""

    question_id: str
    seq_no: int
    question_type: K12QuestionType
    prompt: str
    student_answer: str
    awarded_score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    is_full_score: bool
    grading_method: str = Field(default="deterministic", description="deterministic | hybrid_rubric | llm_rubric | llm_assisted")
    grading_provider: str = Field(default="", description="实际执行批改的模型提供商（如 gemini / qwen / openai；确定性判分为空）")
    grading_model: str = Field(default="", description="实际执行批改的模型名称")
    needs_human_review: bool = False
    step_evaluations: list[StepEvaluation] = Field(default_factory=list)
    mistake_types: list[K12MistakeType] = Field(default_factory=list)
    knowledge_keys: list[str] = Field(default_factory=list)
    evidence_doc_ids: list[str] = Field(default_factory=list)
    evidence_paths: list[str] = Field(default_factory=list, description="教材与知识点出处路径")
    kid_friendly_feedback: str = Field(description="符合学生年级的鼓励式批改反馈")
    rewrite_demo: str = Field(default="", description="规范高分改写/步骤示范")


class ExamGradingReport(BaseModel):
    """整卷批改与学情诊断报告（同时包含学生版与家长/老师版总结）。"""

    paper_id: str
    title: str
    student_id: str
    grade: str
    subject: str
    total_score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    accuracy_rate: float = Field(ge=0, le=1)
    question_results: list[QuestionGradingResult] = Field(default_factory=list)
    weak_knowledge_ranking: list[str] = Field(default_factory=list)
    mistake_type_distribution: dict[str, int] = Field(default_factory=dict)
    auto_recorded_mistakes: int = 0
    summary_for_student: str = ""
    summary_for_parent: str = ""
    grading_provider: str = Field(default="", description="本卷批改主要使用的 LLM 提供商（如 gemini / qwen / deterministic）")
    grading_model: str = Field(default="", description="本卷批改主要使用的 LLM 模型名称")

    def to_markdown(self) -> str:
        """导出清晰直观的整卷批改与学情诊断 Markdown 报告。"""
        pct = round(self.accuracy_rate * 100, 1)
        lines = [
            f"# 📝 整卷批改诊断报告：{self.title}",
            "",
            f"> **学生**：`{self.student_id}` ｜ **学段**：{self.grade} · {self.subject} ｜ "
            f"**总分**：**{self.total_score:g} / {self.max_score:g}**（得分率 {pct}%）｜ "
            f"**自动入错题本**：{self.auto_recorded_mistakes} 题",
            "",
            "## 🌟 给同学的鼓励与反馈",
            self.summary_for_student,
            "",
            "## 📊 给家长/老师的学情诊断",
            self.summary_for_parent,
        ]
        if self.weak_knowledge_ranking:
            lines.append(f"- **优先补弱知识点**：{' → '.join(self.weak_knowledge_ranking)}")
        if self.mistake_type_distribution:
            dist = "、".join(f"`{k}` × {v}" for k, v in self.mistake_type_distribution.items())
            lines.append(f"- **错因分布**：{dist}")

        lines.append("\n## 🔍 逐题批改明细\n")
        for qr in self.question_results:
            badge = "✅ 满分" if qr.is_full_score else ("⚠️ 部分得分" if qr.awarded_score > 0 else "❌ 需攻克")
            lines.append(
                f"### 第 {qr.seq_no} 题（{badge}：{qr.awarded_score:g} / {qr.max_score:g} 分 | 方式={qr.grading_method}）"
            )
            lines.append(f"- **题目**：{qr.prompt}")
            lines.append(f"- **作答**：`{qr.student_answer or '（未作答）'}`")
            if qr.mistake_types:
                tags = ", ".join(m.value for m in qr.mistake_types)
                lines.append(f"- **错因标签**：`{tags}`")
            if qr.step_evaluations:
                lines.append("- **分步采分明细**：")
                for st in qr.step_evaluations:
                    lines.append(
                        f"  - `{st.step_id}` ({st.status}): {st.awarded_score:g}/{st.max_score:g} — {st.comment}"
                    )
            lines.append(f"- **老师点评**：{qr.kid_friendly_feedback}")
            if qr.rewrite_demo and not qr.is_full_score:
                lines.append(f"- **规范示范**：{qr.rewrite_demo}")
            if qr.evidence_paths:
                lines.append(f"- **📖 回看教材出处**：{'；'.join(qr.evidence_paths[:3])}")
            lines.append("")
        return "\n".join(lines)


class MistakeRecord(BaseModel):
    """错题本中的单条错题记录。"""

    mistake_id: str
    student_id: str
    paper_id: str
    question_id: str
    knowledge_key: str
    mistake_type: K12MistakeType
    status: MistakeStatus = MistakeStatus.NEW
    review_stage: int = Field(default=0, ge=0)
    next_review_at: str = ""
    pitfall_note: str = ""
    student_answer: str = ""
    question_snapshot: dict[str, Any] = Field(default_factory=dict)
    is_favorite: bool = Field(default=False, description="用户是否收藏该错题（用于收藏夹筛选与一键打印错题卷）")
    favorite_at: str = Field(default="", description="收藏时间 ISO 字符串")
    created_at: str = ""
    updated_at: str = ""


class StudentMastery(BaseModel):
    """学生在单个知识点上的掌握度档案（EMA 动态更新）。"""

    student_id: str
    knowledge_key: str
    mastery_score: float = Field(ge=0.0, le=1.0)
    attempt_count: int = Field(default=0, ge=0)
    wrong_count: int = Field(default=0, ge=0)
    last_practiced_at: str = ""


class DailyTask(BaseModel):
    """学习方案中的单日可执行任务。"""

    day_index: int = Field(ge=1)
    focus_knowledge_key: str
    estimated_minutes: int = Field(gt=0)
    tasks: list[str] = Field(default_factory=list)
    goal_check: str = ""


class StudyPlan(BaseModel):
    """个性化阶段学习方案。"""

    plan_id: str
    student_id: str
    horizon_days: int = 7
    diagnosis_summary: str
    priority_knowledge_order: list[str] = Field(default_factory=list)
    daily_schedule: list[DailyTask] = Field(default_factory=list)
    parent_guidance: list[str] = Field(default_factory=list)
