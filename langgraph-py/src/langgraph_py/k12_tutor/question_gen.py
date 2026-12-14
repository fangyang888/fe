"""k12_tutor 按教材自动出题与确定性验算引擎（QuestionGenerator）。

核心能力：
1. 4 种出题模式（`QuestionGenMode`）：
   - `micro_quiz`（2~3 题随堂过关微测）
   - `unit_exam`（6~10 题单元整卷）
   - `mistake_variant`（针对错题的同考点、换场景/换数字变式题）
   - `deep_thinking`（说理 / 反例 / 一题多解思维拓展题）
2. 双层防错机制：
   - **防超纲硬护栏**：基于 `knowledge_map.get_grade_allowed_keys(grade, semester)` 既在 Prompt 约束，也在 Python 后置校验拦截跨年级超纲题；
   - **Python 确定性验算校验**：调用 `math_verifier.safe_eval_math_expr`（`Fraction` + `sympy`，严禁 `eval()`）复算每道题附带的 `verify_expr`，算错自动修正 `exact_answer` 并记入审计日志！
3. 一次产出双份结果：
   - 干净的 **学生卷 Markdown**（`render_student_paper_md`，零剧透）
   - 可直接交给 M1 `K12PaperGrader` 的 **`ExamPaper` 对象**（含 Rubric、知识点、教材出处）+ **教师解析卷 Markdown**。
"""

from __future__ import annotations

from enum import Enum
import hashlib
import re
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .knowledge_map import (
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .lesson_tutor import LessonItem
from .llm import BaseK12LLM, ModelTier
from .math_verifier import normalize_unit, parse_exact_math_value, safe_eval_math_expr
from .paper_grader import build_default_word_problem_rubric
from .schemas import (
    ExamPaper,
    ExamQuestion,
    K12QuestionType,
    MistakeRecord,
    RubricStep,
)

# 高年级专属敏感关键词 -> 对应知识点（用于二次拦截 LLM 在低年级出题时夹带超纲概念）
_OUT_OF_SYLLABUS_KEYWORD_GUARDS: tuple[tuple[str, str], ...] = (
    ("解方程", "13_用字母表示数与方程"),
    ("列方程", "13_用字母表示数与方程"),
    ("未知数 x", "13_用字母表示数与方程"),
    ("负数", "30_认识正数负数"),
    ("圆周率", "20_圆的周长与面积"),
    ("圆的面积", "20_圆的周长与面积"),
    ("百分数", "11_百分数与折扣"),
    ("打折", "11_百分数与折扣"),
    ("比例尺", "12_比与比例"),
    ("反比例", "12_比与比例"),
    ("正比例", "12_比与比例"),
    ("圆柱", "21_立体图形与表面积"),
    ("圆锥", "22_体积与容积"),
    ("最大公因数", "06_因数倍数与质数"),
    ("最小公倍数", "06_因数倍数与质数"),
)


class QuestionGenMode(str, Enum):
    """出题场景模式。"""

    MICRO_QUIZ = "micro_quiz"                # 2~4 题随堂过关
    UNIT_EXAM = "unit_exam"                  # 6~12 题单元整卷（按大题分组 + 整数 100 分）
    MISTAKE_VARIANT = "mistake_variant"      # 错题同考点换场景变式
    DEEP_THINKING = "deep_thinking"          # 说理/反例/一题多解拓展
    CALCULATION_SHEET = "calculation_sheet"  # 每日口算/计算 A4 打印卡（0 费用纯确定性 + SymPy 验算）


class _DraftQuestion(BaseModel):
    """出题草稿（含供 Python sympy 复算校验的 `verify_expr` 与常见错因提示）。"""

    question_type: K12QuestionType
    prompt: str
    max_score: float = Field(gt=0)
    knowledge_keys: list[str] = Field(default_factory=list)
    exact_answer: str | None = None
    verify_expr: str | None = Field(
        default=None,
        description="供 Python sympy 安全复算校验的算式，如 '1/7 + 3/7' 或 '(12 + 8) * 2'",
    )
    require_simplified: bool = True
    require_unit: str | None = None
    rubric_steps: list[RubricStep] = Field(default_factory=list)
    reference_solution: str = ""
    common_pitfall: str = ""


class _LLMPaperDraft(BaseModel):
    title: str
    questions: list[_DraftQuestion] = Field(default_factory=list)


class VerificationAuditEntry(BaseModel):
    """单道生成题目的防超纲与 Python 确定性验算审计记录。"""

    question_id: str
    verify_expr: str = ""
    original_answer: str = ""
    verified_answer: str = ""
    status: str  # verified_ok | auto_corrected | skipped | rejected_out_of_syllabus
    note: str = ""


class GeneratedPaperBundle(BaseModel):
    """一次出题产出的双份成果：可直接改卷的 `ExamPaper` + 学生卷 Markdown + 教师卷 Markdown + 质检审计。"""

    mode: QuestionGenMode
    paper: ExamPaper
    student_paper_md: str
    teacher_key_md: str
    common_pitfalls: dict[str, str] = Field(default_factory=dict)
    verification_audit: list[VerificationAuditEntry] = Field(default_factory=list)
    rejected_out_of_syllabus: int = 0
    generation_source: str = Field(default="offline", description="llm | offline | mistakes_bookmark")
    generation_provider: str = Field(default="", description="实际出卷引擎提供商，如 gemini / qwen / openai / offline")
    generation_model: str = Field(default="", description="实际出卷模型名称")
    fallback_reason: str = Field(default="", description="若降级为离线出卷，记录降级原因")


def render_student_paper_md(paper: ExamPaper) -> str:
    """渲染干净的学生练习卷 Markdown（严禁泄露任何答案、参考解析或采分点剧透）。"""
    total = round(sum(q.max_score for q in paper.questions), 2)
    lines = [
        f"# 📝 {paper.title}",
        "",
        f"> **学段**：{paper.grade} · {paper.subject} ｜ **题量**：{len(paper.questions)} 题 ｜ **满分**：{total:g} 分",
        "",
        "---",
        "",
    ]
    type_label = {
        K12QuestionType.CHOICE: "选择题",
        K12QuestionType.FILL_BLANK: "填空题",
        K12QuestionType.CALCULATION: "计算题",
        K12QuestionType.WORD_PROBLEM: "应用题",
        K12QuestionType.READING_WRITING: "说理/拓展题",
    }
    for q in sorted(paper.questions, key=lambda x: x.seq_no):
        label = type_label.get(q.question_type, "题目")
        unit_tip = f"（注意写出单位：{q.require_unit}）" if q.require_unit else ""
        lines.append(f"### 第 {q.seq_no} 题【{label} · {q.max_score:g} 分】")
        lines.append(f"{q.prompt}{unit_tip}")
        if q.question_type in (K12QuestionType.WORD_PROBLEM, K12QuestionType.READING_WRITING):
            lines.append("\n_请写出完整算式、计算过程、单位与“答：……”：_\n")
        else:
            lines.append("\n**你的作答**：____________________\n")
    return "\n".join(lines).strip()


def render_teacher_key_md(
    paper: ExamPaper,
    *,
    common_pitfalls: dict[str, str] | None = None,
    verification_audit: list[VerificationAuditEntry] | None = None,
) -> str:
    """渲染教师/家长答案解析卷（含标准答案、Rubric、知识点、常见错因与 Python 验算状态）。"""
    pitfalls = common_pitfalls or {}
    audit_by_qid = {a.question_id: a for a in (verification_audit or [])}
    lines = [
        f"# 🧑‍🏫 教师参考解析与评分标准：{paper.title}",
        "",
        f"> **试卷 ID**：`{paper.paper_id}` ｜ **学段**：{paper.grade} · {paper.subject} ｜ **题量**：{len(paper.questions)} 题",
        "",
    ]
    for q in sorted(paper.questions, key=lambda x: x.seq_no):
        k_str = "、".join(f"`{k}`" for k in q.knowledge_keys) or "综合"
        lines.append(f"### 第 {q.seq_no} 题（{q.max_score:g} 分 | 知识点：{k_str}）")
        lines.append(f"- **题干**：{q.prompt}")
        if q.exact_answer:
            lines.append(f"- **标准答案**：`{q.exact_answer}`")
        if q.reference_solution:
            lines.append(f"- **参考解析**：{q.reference_solution}")
        if q.rubric_steps:
            steps_desc = "；".join(f"`{s.step_id}`({s.max_score:g}分:{s.description})" for s in q.rubric_steps)
            lines.append(f"- **分步采分点**：{steps_desc}")
        if pitfalls.get(q.question_id):
            lines.append(f"- **常见易错坑**：{pitfalls[q.question_id]}")
        audit = audit_by_qid.get(q.question_id)
        if audit and audit.verify_expr:
            lines.append(
                f"- **Python 验算校验**：`{audit.verify_expr}` -> `{audit.verified_answer}`（状态：`{audit.status}`）"
            )
        lines.append("")
    return "\n".join(lines).strip()


def _format_verified_answer(exact_str: str, require_unit: str | None) -> str:
    unit = normalize_unit(require_unit)
    return f"{exact_str}{unit}" if unit else exact_str


def build_question_visual(question: ExamQuestion) -> dict[str, Any]:
    """根据题干数字与知识点自动生成【无剧透】矢量配图规格，帮助小学生直观理解题意。"""
    if question.visual_diagram:
        return dict(question.visual_diagram)

    prompt = question.prompt or ""
    keys = set(question.knowledge_keys)

    # 1) 同分母分数相加/应用题（如 1/8 + 3/8 或 第一天 2/7、第二天 3/7）
    fracs = re.findall(r"(\d+)\s*/\s*(\d+)", prompt)
    if len(fracs) >= 2 and ("+" in prompt or "一共" in prompt or "合起来" in prompt or "08_分数加减法" in keys):
        n1, d1 = int(fracs[0][0]), int(fracs[0][1])
        n2, d2 = int(fracs[1][0]), int(fracs[1][1])
        if d1 == d2 and 2 <= d1 <= 12 and n1 + n2 <= d1:
            theme = "book" if any(w in prompt for w in ("书", "绘本", "页")) else ("garden" if "菜地" in prompt else "bar")
            return {
                "kind": "q_fraction_add",
                "theme": theme,
                "denominator": d1,
                "part_a": n1,
                "part_b": n2,
                "label_a": f"{n1}/{d1}",
                "label_b": f"{n2}/{d1}",
            }

    # 2) 分数初步认识（平均分成 N 份，取 M 份：月饼/蛋糕/彩带/巧克力）
    m_avg = re.search(r"平均(?:分成|剪成|折成|切成)\s*(\d+)\s*(?:份|段|小块|块)", prompt)
    if m_avg:
        den = int(m_avg.group(1))
        if 2 <= den <= 12:
            m_take = re.search(r"(?:其中(?:的)?|吃了(?:其中的)?|涂色(?:其中)?)\s*(\d+)\s*(?:份|段|小块|块)", prompt)
            filled = int(m_take.group(1)) if m_take else 1
            filled = max(1, min(den - 1, filled))
            shape = "ribbon" if any(w in prompt for w in ("彩带", "绳子", "纸条")) else (
                "chocolate" if any(w in prompt for w in ("巧克力", "长方形", "方格")) else "mooncake"
            )
            return {
                "kind": "q_fraction_part",
                "shape": shape,
                "denominator": den,
                "filled": filled,
            }

    # 3) 正方形周长/面积（兼容“正方形边长 15 厘米”与“边长 15 厘米的正方形”两种语序）
    if "正方形" in prompt:
        m_sq = re.search(r"边长(?:是|为)?\s*(\d+(?:\.\d+)?)\s*(厘米|分米|米|毫米)?", prompt)
        if m_sq:
            side = m_sq.group(1)
            unit = m_sq.group(2) or question.require_unit or "厘米"
            is_area = "面积" in prompt
            is_lace = any(w in prompt for w in ("花边", "蕾丝", "手帕", "桌布", "篱笆"))
            return {
                "kind": "q_square",
                "side": side,
                "unit": unit,
                "ask": "area" if is_area else "perimeter",
                "decorative": is_lace,
            }

    # 4) 长方形周长/面积（长 L 厘米、宽 W 厘米）
    m_rect = re.search(r"长(?:是)?\s*(\d+(?:\.\d+)?)\s*(厘米|分米|米|毫米)?[，、,\s]*宽(?:是)?\s*(\d+(?:\.\d+)?)", prompt)
    if m_rect:
        length = m_rect.group(1)
        unit = m_rect.group(2) or question.require_unit or "厘米"
        width = m_rect.group(3)
        is_area = "面积" in prompt
        return {
            "kind": "q_rect",
            "length": length,
            "width": width,
            "unit": unit,
            "ask": "area" if is_area else "perimeter",
        }

    # 5) 圆的周长/面积（半径 r 或 直径 d）
    m_circle = re.search(r"(半径|直径)(?:是|为)?\s*(\d+(?:\.\d+)?)\s*(厘米|分米|米)?", prompt)
    if m_circle:
        return {
            "kind": "q_circle",
            "measure_type": m_circle.group(1),
            "value": m_circle.group(2),
            "unit": m_circle.group(3) or question.require_unit or "厘米",
        }

    # 6) 时间加减（如 一节课 40 分钟 + 课间 25 分钟）
    mins = re.findall(r"(\d+)\s*分钟", prompt)
    if len(mins) >= 2 or "16_时间与时刻" in keys:
        return {
            "kind": "q_timeline",
            "seg_a": int(mins[0]) if len(mins) >= 1 else 40,
            "seg_b": int(mins[1]) if len(mins) >= 2 else 20,
            "unit": "分钟",
        }

    # 7) 整数加减法（如 18 + 7 =）
    m_add = re.search(r"(\d+)\s*([+\-])\s*(\d+)", prompt)
    if m_add:
        return {
            "kind": "q_number_bond",
            "a": int(m_add.group(1)),
            "op": m_add.group(2),
            "b": int(m_add.group(3)),
        }

    # 8) 带余除法 / 乘除法（如 17 ÷ 3）
    m_div = re.search(r"(\d+)\s*[÷×]\s*(\d+)", prompt)
    if m_div:
        op = "÷" if "÷" in prompt else "×"
        return {
            "kind": "q_group_model",
            "a": int(m_div.group(1)),
            "op": op,
            "b": int(m_div.group(2)),
        }

    # 9) 思维说理/兜底趣味小图标提示图
    if question.question_type == K12QuestionType.READING_WRITING:
        return {
            "kind": "q_thinking_badge",
            "label": "动脑想一想 · 举例说理由",
        }

    return {}


_SECTION_ORDER: dict[K12QuestionType, int] = {
    K12QuestionType.CHOICE: 1,
    K12QuestionType.FILL_BLANK: 2,
    K12QuestionType.CALCULATION: 3,
    K12QuestionType.WORD_PROBLEM: 4,
    K12QuestionType.READING_WRITING: 5,
    K12QuestionType.LISTENING_CHOICE: 0,
    K12QuestionType.DICTATION: 1,
    K12QuestionType.SENTENCE_ORDER: 3,
}


def _allocate_clean_100_scores(questions: list[ExamQuestion]) -> list[float]:
    """为单元整卷分配整洁的整数分值且严格合计 100 分（按题型权重配分，杜绝 16.7 分这种怪分数）。"""
    n = len(questions)
    if n == 0:
        return []
    weights_map = {
        K12QuestionType.CHOICE: 1.0,
        K12QuestionType.FILL_BLANK: 1.0,
        K12QuestionType.CALCULATION: 1.25,
        K12QuestionType.WORD_PROBLEM: 1.85,
        K12QuestionType.READING_WRITING: 1.85,
    }
    weights = [weights_map.get(q.question_type, 1.0) for q in questions]
    total_w = sum(weights) or float(n)
    raw_scores = [100.0 * w / total_w for w in weights]
    # 优先取整（题量 <= 10 时尽量贴近 5 的倍数或干净整数）
    int_scores = [max(2, int(round(s))) for s in raw_scores]
    diff = 100 - sum(int_scores)
    # 优先把余数微调到应用题/大题上，其次从后往前微调
    adjust_order = sorted(
        range(n),
        key=lambda i: (
            0 if questions[i].question_type in (K12QuestionType.WORD_PROBLEM, K12QuestionType.READING_WRITING) else 1,
            -i,
        ),
    )
    step = 1 if diff > 0 else -1
    idx_ptr = 0
    while diff != 0 and adjust_order:
        target_i = adjust_order[idx_ptr % len(adjust_order)]
        if int_scores[target_i] + step >= 2:
            int_scores[target_i] += step
            diff -= step
        idx_ptr += 1
        if idx_ptr > 500:
            break
    return [float(s) for s in int_scores]


class QuestionGenerator:
    """中小学防超纲 + Python 确定性验算自动出题引擎。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
    ) -> None:
        self.llm = llm
        self.knowledge_map = knowledge_map or get_default_knowledge_map()

    def generate(
        self,
        *,
        mode: QuestionGenMode | str = QuestionGenMode.MICRO_QUIZ,
        grade: str | int = "小学三年级",
        semester: str = "上册",
        subject: str = "数学",
        student_id: str = "default_student",
        knowledge_keys: list[str] | None = None,
        weak_knowledge_keys: list[str] | None = None,
        difficulty: str = "standard",
        lesson: LessonItem | None = None,
        mistake: MistakeRecord | None = None,
        num_questions: int | None = None,
        title: str | None = None,
        seed: int | None = None,
    ) -> GeneratedPaperBundle:
        """按模式与教材/知识点范围生成双份试卷（自动防超纲 + sympy 确定性验算）。"""
        gen_mode = QuestionGenMode(mode)
        if lesson is not None:
            grade = lesson.grade
            semester = lesson.semester
            subject = lesson.subject

        g_num, sem = normalize_grade_semester(grade, semester)
        grade_label = f"小学{_grade_cn(g_num)}{sem}"
        allowed_keys = self.knowledge_map.get_grade_allowed_keys(g_num, sem)
        allowed_set = set(allowed_keys)

        # 汇总目标知识点，并先过滤掉超纲 key
        raw_targets: list[str] = []
        if knowledge_keys:
            raw_targets.extend(knowledge_keys)
        if weak_knowledge_keys:
            raw_targets.extend(weak_knowledge_keys)
        if lesson and lesson.knowledge_keys:
            raw_targets.extend(lesson.knowledge_keys)
        if mistake and mistake.knowledge_key:
            raw_targets.append(mistake.knowledge_key)
        target_keys = [k for k in dict.fromkeys(raw_targets) if k in allowed_set]
        if not target_keys:
            # 默认取本学段最新引入的 2 个核心知识点
            target_keys = allowed_keys[-2:] if len(allowed_keys) >= 2 else list(allowed_keys)

        default_counts = {
            QuestionGenMode.MICRO_QUIZ: 3,
            QuestionGenMode.UNIT_EXAM: 6,
            QuestionGenMode.MISTAKE_VARIANT: 2,
            QuestionGenMode.DEEP_THINKING: 2,
            QuestionGenMode.CALCULATION_SHEET: 20,
        }
        desired_count = num_questions or default_counts[gen_mode]
        if gen_mode == QuestionGenMode.CALCULATION_SHEET:
            desired_count = max(8, min(36, int(desired_count)))
        else:
            desired_count = max(1, min(20, int(desired_count)))
        source_doc_ids = list(lesson.doc_ids[:3]) if lesson else []

        norm_diff = (difficulty or "standard").strip().lower()
        if norm_diff not in ("easy", "standard", "challenge"):
            norm_diff = "standard"

        draft_title: str = title or self._default_title(gen_mode, grade_label, lesson, target_keys)
        drafts: list[_DraftQuestion] = []
        gen_source = "offline"
        gen_provider = "offline"
        gen_model = "deterministic"
        fallback_reason = ""

        # 口算/计算打印卡永远走 0 API 费用纯确定性出题 + SymPy 验算
        if gen_mode == QuestionGenMode.CALCULATION_SHEET:
            drafts = self._generate_calculation_sheet_drafts(
                grade_num=g_num,
                semester=sem,
                allowed_keys=allowed_keys,
                num_questions=desired_count,
                difficulty=norm_diff,
                seed=seed,
            )
        elif self.llm is not None:
            llm_draft, llm_provider, llm_model, llm_err = self._generate_with_llm(
                mode=gen_mode,
                grade_label=grade_label,
                subject=subject,
                allowed_keys=allowed_keys,
                target_keys=target_keys,
                difficulty=norm_diff,
                lesson=lesson,
                mistake=mistake,
                num_questions=desired_count,
            )
            if llm_draft is not None and llm_draft.questions:
                draft_title = title or llm_draft.title or draft_title
                drafts = llm_draft.questions
                gen_source = "llm"
                gen_provider = llm_provider or "llm"
                gen_model = llm_model or ""
            else:
                fallback_reason = llm_err or "LLM 未返回有效题目，已降级离线确定性出题"

        if not drafts:
            drafts = self._generate_offline_drafts(
                mode=gen_mode,
                grade_num=g_num,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                mistake=mistake,
                num_questions=desired_count,
                difficulty=norm_diff,
                seed=seed,
            )

        # 双层防错后置校验：1) 严查防超纲；2) sympy 复算校验并自动修正 exact_answer
        verified_items: list[tuple[ExamQuestion, VerificationAuditEntry, str]] = []
        rejected_audits: list[VerificationAuditEntry] = []
        rejected_count = 0

        for idx, dq in enumerate(drafts, start=1):
            qid = f"q{len(verified_items) + 1}"
            violation = self._check_out_of_syllabus(dq, allowed_set)
            if violation is not None:
                rejected_count += 1
                rejected_audits.append(
                    VerificationAuditEntry(
                        question_id=f"rejected_{idx}",
                        verify_expr=dq.verify_expr or "",
                        original_answer=dq.exact_answer or "",
                        verified_answer="",
                        status="rejected_out_of_syllabus",
                        note=violation,
                    )
                )
                continue

            q_obj, audit = self._verify_and_build_question(
                draft=dq,
                question_id=qid,
                seq_no=len(verified_items) + 1,
                fallback_keys=target_keys,
                source_doc_ids=source_doc_ids,
            )
            verified_items.append((q_obj, audit, dq.common_pitfall))

        # 若 LLM 生成题目被超纲过滤太多导致为空，自动用离线合规题补齐
        if not verified_items:
            gen_source = "offline"
            gen_provider = "offline"
            gen_model = "deterministic"
            if not fallback_reason:
                fallback_reason = "LLM 出题全部触发超纲护栏，已降级离线合规题库"
            fallback_drafts = self._generate_offline_drafts(
                mode=gen_mode,
                grade_num=g_num,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                mistake=mistake,
                num_questions=desired_count,
                difficulty=norm_diff,
                seed=seed,
            )
            for dq in fallback_drafts:
                qid = f"q{len(verified_items) + 1}"
                q_obj, audit = self._verify_and_build_question(
                    draft=dq,
                    question_id=qid,
                    seq_no=len(verified_items) + 1,
                    fallback_keys=target_keys,
                    source_doc_ids=source_doc_ids,
                )
                verified_items.append((q_obj, audit, dq.common_pitfall))

        # 单元整卷优化：按中国学校考卷习惯按大题题型分组排序，并重算为干净的整数 100 分
        if gen_mode == QuestionGenMode.UNIT_EXAM and len(verified_items) >= 2:
            verified_items.sort(key=lambda it: (_SECTION_ORDER.get(it[0].question_type, 9), it[0].seq_no))
            clean_scores = _allocate_clean_100_scores([it[0] for it in verified_items])
            for idx, ((q_obj, audit, pitfall), new_score) in enumerate(zip(verified_items, clean_scores), start=1):
                new_qid = f"q{idx}"
                q_obj.question_id = new_qid
                q_obj.seq_no = idx
                q_obj.max_score = new_score
                if q_obj.question_type == K12QuestionType.WORD_PROBLEM:
                    q_obj.rubric_steps = build_default_word_problem_rubric(
                        q_obj.model_copy(update={"rubric_steps": []})
                    )
                audit.question_id = new_qid

        verified_questions: list[ExamQuestion] = []
        pitfalls: dict[str, str] = {}
        audit_entries: list[VerificationAuditEntry] = list(rejected_audits)
        for q_obj, audit, pitfall in verified_items:
            verified_questions.append(q_obj)
            audit_entries.append(audit)
            if pitfall:
                pitfalls[q_obj.question_id] = pitfall

        paper_id = f"gen_{gen_mode.value}_{uuid.uuid4().hex[:8]}"
        paper = ExamPaper(
            paper_id=paper_id,
            title=draft_title,
            student_id=student_id,
            grade=grade_label,
            subject=subject,
            questions=verified_questions,
        )

        return GeneratedPaperBundle(
            mode=gen_mode,
            paper=paper,
            student_paper_md=render_student_paper_md(paper),
            teacher_key_md=render_teacher_key_md(
                paper,
                common_pitfalls=pitfalls,
                verification_audit=audit_entries,
            ),
            common_pitfalls=pitfalls,
            verification_audit=audit_entries,
            rejected_out_of_syllabus=rejected_count,
            generation_source=gen_source,
            generation_provider=gen_provider,
            generation_model=gen_model,
            fallback_reason=fallback_reason,
        )

    # ------------------------------------------------------------------
    # 双层防错校验：防超纲 + sympy 确定性验算
    # ------------------------------------------------------------------
    @staticmethod
    def _check_out_of_syllabus(draft: _DraftQuestion, allowed_set: set[str]) -> str | None:
        # 1) 显式 knowledge_keys 必须在当前年级大纲范围内
        for k in draft.knowledge_keys:
            if k not in allowed_set:
                return f"知识点 `{k}` 超出当前学段大纲范围"

        # 2) 题干/解析关键词防超纲扫描
        combined = f"{draft.prompt}\n{draft.reference_solution}"
        for kw, req_key in _OUT_OF_SYLLABUS_KEYWORD_GUARDS:
            if req_key not in allowed_set and kw in combined:
                return f"题干包含超纲概念「{kw}」（所属知识点 `{req_key}` 不在当前学段内）"
        return None

    @staticmethod
    def _verify_and_build_question(
        *,
        draft: _DraftQuestion,
        question_id: str,
        seq_no: int,
        fallback_keys: list[str],
        source_doc_ids: list[str],
    ) -> tuple[ExamQuestion, VerificationAuditEntry]:
        final_answer = draft.exact_answer
        audit = VerificationAuditEntry(
            question_id=question_id,
            verify_expr=draft.verify_expr or "",
            original_answer=draft.exact_answer or "",
            verified_answer=draft.exact_answer or "",
            status="skipped",
        )

        # 对带有 verify_expr 的计算/填空/应用题执行 sympy 确定性复算校验
        if draft.verify_expr and draft.question_type != K12QuestionType.CHOICE:
            ev = safe_eval_math_expr(draft.verify_expr)
            if ev.ok:
                canonical = _format_verified_answer(ev.exact_str, draft.require_unit)
                if final_answer:
                    parsed_orig = parse_exact_math_value(final_answer)
                    same_val = (
                        parsed_orig is not None
                        and ev.value_fraction is not None
                        and parsed_orig.value == ev.value_fraction
                        and (not draft.require_simplified or parsed_orig.is_simplified)
                    )
                    if same_val:
                        # 若要求单位但原答案漏了单位，顺手补齐
                        if draft.require_unit and not parsed_orig.unit:
                            final_answer = canonical
                            audit.status = "auto_corrected"
                            audit.verified_answer = canonical
                            audit.note = "原答案漏单位，Python 已自动补全"
                        else:
                            audit.status = "verified_ok"
                            audit.verified_answer = final_answer
                            audit.note = "sympy 复算与标准答案完全一致"
                    else:
                        final_answer = canonical
                        audit.status = "auto_corrected"
                        audit.verified_answer = canonical
                        audit.note = f"LLM 答案 `{draft.exact_answer}` 与 sympy 复算 `{canonical}` 不符，已自动修正"
                else:
                    final_answer = canonical
                    audit.status = "auto_corrected"
                    audit.verified_answer = canonical
                    audit.note = "由 sympy 复算自动补全标准答案"
            else:
                audit.status = "skipped"
                audit.note = f"verify_expr 无法求值：{ev.error}"

        q = ExamQuestion(
            question_id=question_id,
            seq_no=seq_no,
            question_type=draft.question_type,
            prompt=draft.prompt,
            max_score=draft.max_score,
            knowledge_keys=list(draft.knowledge_keys or fallback_keys[:1]),
            source_doc_ids=list(source_doc_ids),
            exact_answer=final_answer,
            require_simplified=draft.require_simplified,
            require_unit=draft.require_unit,
            rubric_steps=list(draft.rubric_steps),
            reference_solution=draft.reference_solution,
        )
        # 应用题自动补齐 4 步采分标准，保证可直接传给 M1 K12PaperGrader
        if q.question_type == K12QuestionType.WORD_PROBLEM and not q.rubric_steps:
            q.rubric_steps = build_default_word_problem_rubric(q)
        # 自动挂载无剧透题目配图规格（严禁泄露答案）
        if not q.visual_diagram:
            q.visual_diagram = build_question_visual(q)

        return q, audit

    # ------------------------------------------------------------------
    # LLM 出题通道（ModelTier.STRONG，默认 Google Gemini 优先 -> 百炼/OpenAI 兜底）
    # ------------------------------------------------------------------
    def _generate_with_llm(
        self,
        *,
        mode: QuestionGenMode,
        grade_label: str,
        subject: str,
        allowed_keys: list[str],
        target_keys: list[str],
        difficulty: str = "standard",
        lesson: LessonItem | None,
        mistake: MistakeRecord | None,
        num_questions: int,
    ) -> tuple[_LLMPaperDraft | None, str, str, str]:
        assert self.llm is not None
        mode_desc = {
            QuestionGenMode.MICRO_QUIZ: "随堂过关微测（基础巩固，难度梯度平滑）",
            QuestionGenMode.UNIT_EXAM: "标准单元综合测试卷（适合打印成 A4 纸质卷，均衡覆盖选择、填空、计算与生活应用题）",
            QuestionGenMode.MISTAKE_VARIANT: "错题变式巩固题（必须保持同一考点，更换生活场景与数字，绝不照抄原题）",
            QuestionGenMode.DEEP_THINKING: "思维深研拓展题（聚焦说理判断、构造反例或一题多解）",
            QuestionGenMode.CALCULATION_SHEET: "每日口算与计算练习卡",
        }[mode]
        diff_desc = {
            "easy": "基础巩固（题干简明直观、计算量温和，重在建立信心）",
            "standard": "标准单元测试（贴合人教版校内期末/单元测验难度，前易后难）",
            "challenge": "综合拔高（加入易错陷阱与两步综合应用，仍严守年级大纲绝不超纲）",
        }.get(difficulty, "标准单元测试")
        context_lines = [
            f"- 学段：{grade_label} · {subject}",
            f"- 出题模式：{mode_desc}，共 {num_questions} 题",
            f"- 难度要求：{diff_desc}",
            f"- 核心考查知识点：{', '.join(target_keys)}",
            f"- 允许使用的全部大纲知识点上限（严禁超纲）：{', '.join(allowed_keys)}",
        ]
        if lesson is not None:
            context_lines.append(f"- 绑定课节：《{lesson.unit_title} · {lesson.section_title}》")
        if mistake is not None:
            orig_prompt = mistake.question_snapshot.get("prompt", "")
            context_lines.append(
                f"- 原错题信息：考点={mistake.knowledge_key}，错因={mistake.mistake_type.value}，"
                f"原题=「{orig_prompt}」，学生原错答=「{mistake.student_answer}」"
            )

        sys_prompt = (
            "你是一位严谨的中国小学数学教研员，负责命制适合直接打印作答的高质量、零错题、严守年级大纲的纸质考卷。\n"
            "强制要求：\n"
            "1. 严禁超纲：所有题目知识点与解法必须落在给定学段允许列表中；\n"
            "2. 所有计算题、数值填空题与数值应用题**必须**提供 `verify_expr`（如 `'1/7 + 3/7'` 或 `'(12 + 8) * 2'`），供 Python SymPy 确定性验算；\n"
            "3. 排版规范（适配 A4 考卷打印）：题干开头**不要**自带“1.”、“第1题”等序号；选择题选项请用清晰格式 `A. ...  B. ...  C. ...` 写在题干后半段；填空题留出 `（    ）`；涉及长度/时间/面积/重量等单位的题目必须填写 `require_unit`；\n"
            "4. 分值请使用干净整数（单元整卷尽量合计 100 分，应用题分值高于选择填空）；\n"
            "5. 只返回纯 JSON 对象：`{\"title\": \"...\", \"questions\": [...]}`，每题含 `question_type` "
            "(choice|fill_blank|calculation|word_problem|reading_writing)、`prompt`、`max_score`、`knowledge_keys`、"
            "`exact_answer`、`verify_expr`、`require_simplified`、`require_unit`、`reference_solution`、`common_pitfall`。"
        )
        max_toks = min(8192, max(3072, num_questions * 600))
        res = self.llm.complete_structured(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": "\n".join(context_lines)}],
            _LLMPaperDraft,
            tier=ModelTier.STRONG,
            max_retries=2,
            temperature=0.35,
            max_tokens=max_toks,
        )
        if res.ok and res.parsed is not None:
            return res.parsed, res.provider, res.model, ""
        return None, res.provider, res.model, res.error

    # ------------------------------------------------------------------
    # 离线 0 API 费用参数化题库模板 + 每日口算打印卡生成器（均经 SymPy 验算）
    # ------------------------------------------------------------------
    def _generate_calculation_sheet_drafts(
        self,
        *,
        grade_num: int,
        semester: str,
        allowed_keys: list[str],
        num_questions: int,
        difficulty: str = "standard",
        seed: int | None = None,
    ) -> list[_DraftQuestion]:
        """0 API 费用生成按年级大纲定制的口算/计算 A4 打印题卡（每题均经 SymPy 精确验算）。"""
        import random

        seed_val = (
            seed
            if seed is not None
            else int(hashlib.md5(f"calc:{grade_num}:{semester}:{difficulty}:{num_questions}:{uuid.uuid4().hex[:6]}".encode()).hexdigest()[:8], 16)
        )
        rng = random.Random(seed_val)
        drafts: list[_DraftQuestion] = []
        seen_exprs: set[str] = set()
        score_each = round(100.0 / max(1, num_questions), 1)
        if 100 % num_questions == 0:
            score_each = float(100 // num_questions)
        else:
            score_each = 5.0

        has_frac_add = "08_分数加减法" in allowed_keys
        has_dec = "09_小数的认识与加减" in allowed_keys
        has_mul_div = "03_乘法和除法" in allowed_keys

        def _push(prompt: str, expr: str, k_key: str, pitfall: str = "注意进退位和运算顺序。") -> bool:
            if expr in seen_exprs:
                return False
            ev = safe_eval_math_expr(expr)
            if not ev.ok or not ev.exact_str:
                return False
            seen_exprs.add(expr)
            drafts.append(
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=prompt,
                    max_score=score_each,
                    knowledge_keys=[k_key if k_key in allowed_keys else allowed_keys[0]],
                    exact_answer=ev.exact_str,
                    verify_expr=expr,
                    require_simplified=True,
                    reference_solution=f"{prompt} {ev.exact_str}",
                    common_pitfall=pitfall,
                )
            )
            return True

        attempts = 0
        while len(drafts) < num_questions and attempts < num_questions * 15:
            attempts += 1
            if grade_num == 1:
                upper = 20 if difficulty == "easy" else (50 if difficulty == "standard" else 99)
                if rng.random() < 0.55:
                    a = rng.randint(3, max(8, upper - 5))
                    b = rng.randint(2, max(4, upper - a))
                    _push(f"{a} + {b} =", f"{a} + {b}", "02_加法和减法", "个位相加满十记得向前一位进 1。")
                else:
                    a = rng.randint(8, upper)
                    b = rng.randint(2, a - 1)
                    _push(f"{a} - {b} =", f"{a} - {b}", "02_加法和减法", "不够减时记得向十位借 1 当 10。")
            elif grade_num == 2:
                pick = rng.random()
                if pick < 0.4 and has_mul_div:
                    a, b = rng.randint(2, 9), rng.randint(2, 9)
                    _push(f"{a} × {b} =", f"{a} * {b}", "03_乘法和除法", "熟背九九乘法口诀，别看串行。")
                elif pick < 0.7 and has_mul_div:
                    b = rng.randint(2, 9)
                    q = rng.randint(2, 9)
                    a = b * q
                    _push(f"{a} ÷ {b} =", f"{a} / {b}", "03_乘法和除法", "用乘法口诀倒推检验商。")
                else:
                    a = rng.randint(15, 79)
                    b = rng.randint(12, 85)
                    if rng.random() < 0.5:
                        _push(f"{a} + {b} =", f"{a} + {b}", "02_加法和减法")
                    else:
                        hi, lo = max(a, b) + 10, min(a, b)
                        _push(f"{hi} - {lo} =", f"{hi} - {lo}", "02_加法和减法")
            elif grade_num == 3:
                pick = rng.random()
                if pick < 0.35 and has_frac_add:
                    den = rng.choice([4, 5, 6, 7, 8, 9, 10, 12])
                    if rng.random() < 0.65:
                        n1 = rng.randint(1, den - 2)
                        n2 = rng.randint(1, den - n1)
                        _push(
                            f"{n1}/{den} + {n2}/{den} =",
                            f"{n1}/{den} + {n2}/{den}",
                            "08_分数加减法",
                            "同分母相加分母不变，算完能约分要化简。",
                        )
                    else:
                        n1 = rng.randint(2, den)
                        n2 = rng.randint(1, n1 - 1)
                        _push(
                            f"{n1}/{den} - {n2}/{den} =",
                            f"{n1}/{den} - {n2}/{den}",
                            "08_分数加减法",
                            "同分母相减分母不变，只把分子相减。",
                        )
                elif pick < 0.7:
                    a = rng.randint(12, 98 if difficulty == "easy" else 380)
                    b = rng.randint(3, 9)
                    _push(f"{a} × {b} =", f"{a} * {b}", "03_乘法和除法", "列竖式注意数位对齐与连续进位。")
                else:
                    a = rng.randint(120, 650)
                    b = rng.randint(45, 340)
                    if rng.random() < 0.5:
                        _push(f"{a} + {b} =", f"{a} + {b}", "02_加法和减法")
                    else:
                        hi, lo = max(a, b) + 50, min(a, b)
                        _push(f"{hi} - {lo} =", f"{hi} - {lo}", "02_加法和减法")
            elif grade_num == 4:
                pick = rng.random()
                if pick < 0.35 and has_dec:
                    a = rng.randint(11, 95)
                    b = rng.randint(11, 85)
                    if rng.random() < 0.6:
                        _push(f"{a/10:.1f} + {b/10:.1f} =", f"{a}/10 + {b}/10", "09_小数的认识与加减", "小数加减法务必小数点对齐。")
                    else:
                        hi, lo = max(a, b) + 12, min(a, b)
                        _push(f"{hi/10:.1f} - {lo/10:.1f} =", f"{hi}/10 - {lo}/10", "09_小数的认识与加减", "小数点对齐，末尾不够减补 0。")
                elif pick < 0.7:
                    a = rng.randint(12, 48)
                    b = rng.randint(11, 35)
                    _push(f"{a} × {b} =", f"{a} * {b}", "03_乘法和除法", "两位数乘法注意第二层积末尾对齐十位。")
                else:
                    a = rng.randint(15, 60)
                    b = rng.randint(3, 9)
                    c = rng.randint(10, 50)
                    _push(f"{a} + {b} × {c} =", f"{a} + {b} * {c}", "04_四则混合运算与运算律", "先算乘除、后算加减。")
            else:
                # 5~6 年级：异分母分数加减、分数/小数乘除与四则混合
                pick = rng.random()
                if pick < 0.45 and has_frac_add:
                    d1, d2 = rng.choice([(2, 3), (3, 4), (2, 5), (3, 5), (4, 6), (3, 8), (4, 5)])
                    n1 = rng.randint(1, d1 - 1)
                    n2 = rng.randint(1, d2 - 1)
                    _push(
                        f"{n1}/{d1} + {n2}/{d2} =",
                        f"{n1}/{d1} + {n2}/{d2}",
                        "08_分数加减法",
                        "异分母先通分再相加，最终化成最简分数。",
                    )
                elif pick < 0.75:
                    a = rng.randint(12, 65)
                    b = rng.randint(2, 9)
                    c = rng.randint(10, 45)
                    _push(f"({a} + {c}) × {b} =", f"({a} + {c}) * {b}", "04_四则混合运算与运算律", "先算括号里面再乘。")
                else:
                    b = rng.randint(3, 12)
                    q = rng.randint(12, 48)
                    a = b * q
                    _push(f"{a} ÷ {b} =", f"{a} / {b}", "03_乘法和除法")

        return drafts

    def _generate_offline_drafts(
        self,
        *,
        mode: QuestionGenMode,
        grade_num: int = 3,
        target_keys: list[str],
        allowed_keys: list[str],
        mistake: MistakeRecord | None,
        num_questions: int,
        difficulty: str = "standard",
        seed: int | None,
    ) -> list[_DraftQuestion]:
        # 生成确定性偏移量，避免错题变式与原题撞数字
        seed_val = seed if seed is not None else int(
            hashlib.md5(f"{mode.value}:{','.join(target_keys)}:{mistake.mistake_id if mistake else ''}".encode()).hexdigest()[:6],
            16,
        )
        orig_prompt = (mistake.question_snapshot.get("prompt", "") if mistake else "") or ""

        pool: list[_DraftQuestion] = []
        seen_prompts: set[str] = set()

        def _extend_unique(items: list[_DraftQuestion]) -> None:
            for it in items:
                if it.prompt not in seen_prompts:
                    seen_prompts.add(it.prompt)
                    pool.append(it)

        for idx, k in enumerate(target_keys):
            _extend_unique(self._templates_for_topic(k, mode=mode, variant_idx=seed_val + idx, orig_prompt=orig_prompt))

        # 若目标知识点题池不足，从允许大纲里补充相邻基础题
        if len(pool) < num_questions:
            for extra_k in reversed(allowed_keys):
                if extra_k not in target_keys:
                    _extend_unique(
                        self._templates_for_topic(extra_k, mode=mode, variant_idx=seed_val + len(pool), orig_prompt=orig_prompt)
                    )
                if len(pool) >= num_questions:
                    break

        # 若仍不足（例如家长勾选了 8~12 题整卷），轮换 variant_idx 并补入本学段口算计算题
        for rot in (1, 2):
            if len(pool) >= num_questions:
                break
            for idx, k in enumerate(target_keys):
                _extend_unique(
                    self._templates_for_topic(k, mode=mode, variant_idx=seed_val + idx + rot, orig_prompt=orig_prompt)
                )
                if len(pool) >= num_questions:
                    break

        if len(pool) < num_questions:
            extra_calc = self._generate_calculation_sheet_drafts(
                grade_num=grade_num,
                semester="上册",
                allowed_keys=allowed_keys,
                num_questions=num_questions - len(pool) + 2,
                difficulty=difficulty,
                seed=(seed_val + 97),
            )
            _extend_unique(extra_calc)

        return pool[:num_questions]

    @staticmethod
    def _templates_for_topic(
        knowledge_key: str,
        *,
        mode: QuestionGenMode,
        variant_idx: int,
        orig_prompt: str,
    ) -> list[_DraftQuestion]:
        v = variant_idx % 3
        if knowledge_key == "07_分数的意义与大小":
            den = [5, 6, 8][v]
            part = [2, 5, 3][v]
            items = [
                _DraftQuestion(
                    question_type=K12QuestionType.CHOICE,
                    prompt=f"把一根彩带**平均**剪成 {den} 段，每段是这根彩带的（ ）。 A. 1/{den - 1}  B. 1/{den}  C. {den}/1",
                    max_score=10,
                    knowledge_keys=[knowledge_key],
                    exact_answer="B",
                    reference_solution=f"平均分成 {den} 段，每段占总长的 1/{den}，选 B。",
                    common_pitfall="忽略“平均分”或分子分母写反。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"把一块巧克力平均分成 {den} 小块，乐乐吃了其中的 {part} 小块，他吃了这块巧克力的（ ）。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{part}/{den}",
                    verify_expr=f"{part}/{den}",
                    require_simplified=True,
                    reference_solution=f"平均分成 {den} 份取 {part} 份，写作 {part}/{den}。",
                    common_pitfall="分子分母位置写反。",
                ),
            ]
            if mode == QuestionGenMode.DEEP_THINKING:
                items.insert(
                    0,
                    _DraftQuestion(
                        question_type=K12QuestionType.READING_WRITING,
                        prompt="小明说：“我的 1/2 块披萨一定和你的 1/2 块披萨一样大。”这句话对吗？请举一个反例说明理由。",
                        max_score=20,
                        knowledge_keys=[knowledge_key],
                        reference_solution="不对。前提是两张披萨原本大小相同（单位“1”相同）；如果一张是 6 寸、一张是 12 寸，12 寸的 1/2 更大。",
                        common_pitfall="忽略比较分数大小时必须保证整体（单位“1”）相同。",
                    ),
                )
            return items

        if knowledge_key == "08_分数加减法":
            # 避开与原题完全相同的数字组合
            pairs = [(2, 1, 7), (1, 3, 10), (2, 4, 9)]
            n1, n2, den = pairs[v]
            if f"{n1}/{den}" in orig_prompt and f"{n2}/{den}" in orig_prompt:
                n1, n2, den = pairs[(v + 1) % 3]
            c1, c2, cden = [(1, 2, 6), (1, 3, 8), (2, 4, 8)][v]
            items = [
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=f"计算：{n1}/{den} + {n2}/{den} =",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{n1 + n2}/{den}",
                    verify_expr=f"{n1}/{den} + {n2}/{den}",
                    require_simplified=True,
                    reference_solution=f"同分母分数相加，分母 {den} 不变，分子相加得 {n1 + n2}/{den}（能约分则化成最简分数）。",
                    common_pitfall="把分母也相加（如误算为分母 2 倍）。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=f"计算并化简为最简分数：{c1}/{cden} + {c2}/{cden} =",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{c1 + c2}/{cden}",
                    verify_expr=f"{c1}/{cden} + {c2}/{cden}",
                    require_simplified=True,
                    reference_solution=f"{c1}/{cden} + {c2}/{cden} = {c1 + c2}/{cden}，再把分子和分母同时除以相同的数化简成最简分数。",
                    common_pitfall="算完未约分为最简分数。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"一块菜地，上午浇了全地的 {n1}/{den}，下午又浇了全地的 {n2}/{den}，全天一共浇了这块菜地的几分之几？",
                    max_score=20,
                    knowledge_keys=[knowledge_key, "26_应用题常见数量关系"],
                    exact_answer=f"{n1 + n2}/{den}",
                    verify_expr=f"{n1}/{den} + {n2}/{den}",
                    require_simplified=True,
                    reference_solution=f"{n1}/{den} + {n2}/{den} = {n1 + n2}/{den}\n答：全天一共浇了这块菜地的 {n1 + n2}/{den}。",
                    common_pitfall="应用题漏写算式或漏写“答”句。",
                ),
            ]
            return items

        if knowledge_key == "18_平面图形与周长":
            length, width = [(8, 5), (9, 4), (12, 6)][v]
            side = [12, 14, 9][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"一个长方形画框长 {length} 厘米、宽 {width} 厘米，它的周长是（ ）。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{(length + width) * 2}厘米",
                    verify_expr=f"({length} + {width}) * 2",
                    require_unit="厘米",
                    reference_solution=f"({length} + {width}) × 2 = {(length + width) * 2}（厘米）。",
                    common_pitfall="忘记乘 2 只算了半圈，或漏写单位“厘米”。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"一块正方形桌布的边长是 {side} 厘米，妈妈要给桌布四周缝一圈蕾丝边，至少需要多长的蕾丝边？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{side * 4}厘米",
                    verify_expr=f"{side} * 4",
                    require_unit="厘米",
                    reference_solution=f"{side} × 4 = {side * 4}（厘米）\n答：至少需要 {side * 4} 厘米蕾丝边。",
                    common_pitfall="把正方形周长算成边长×边长，或漏写单位与答句。",
                ),
            ]

        if knowledge_key == "16_时间与时刻":
            mins = [25, 35, 45][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"一节课 40 分钟，课间休息 {mins} 分钟，两段时间合起来一共是（ ）。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{40 + mins}分钟",
                    verify_expr=f"40 + {mins}",
                    require_unit="分钟",
                    reference_solution=f"40 + {mins} = {40 + mins}（分钟）。",
                    common_pitfall="漏写时间单位“分钟”。",
                )
            ]

        # 通用数值算术兜底模板（适配其余知识点）
        a, b = [(18, 7), (24, 9), (32, 8)][v]
        return [
            _DraftQuestion(
                question_type=K12QuestionType.CALCULATION,
                prompt=f"请仔细计算：{a} + {b} =",
                max_score=15,
                knowledge_keys=[knowledge_key],
                exact_answer=str(a + b),
                verify_expr=f"{a} + {b}",
                reference_solution=f"{a} + {b} = {a + b}。",
                common_pitfall="进位或抄数粗心。",
            )
        ]

    @staticmethod
    def _default_title(
        mode: QuestionGenMode,
        grade_label: str,
        lesson: LessonItem | None,
        target_keys: list[str],
    ) -> str:
        mode_cn = {
            QuestionGenMode.MICRO_QUIZ: "随堂过关微测",
            QuestionGenMode.UNIT_EXAM: "单元综合测试卷",
            QuestionGenMode.MISTAKE_VARIANT: "错题同考点变式巩固卷",
            QuestionGenMode.DEEP_THINKING: "思维深研拓展挑战",
            QuestionGenMode.CALCULATION_SHEET: "每日口算与计算练习卡",
        }[mode]
        if mode == QuestionGenMode.CALCULATION_SHEET:
            return f"{grade_label}·{mode_cn}"
        if lesson is not None:
            return f"{grade_label}·{lesson.unit_title}（{lesson.section_title}）{mode_cn}"
        topic_hint = re.sub(r"^\d+_", "", target_keys[0]) if target_keys else "数学"
        return f"{grade_label}·{topic_hint}{mode_cn}"


def build_paper_from_mistakes(
    mistakes: list[MistakeRecord],
    *,
    student_id: str,
    title: str = "",
    subject: str | None = None,
    grade: str | None = None,
) -> GeneratedPaperBundle:
    """将用户收藏的错题清单直接组装为可打印/可重做的标准考卷（0 API 费用，保留原题配图与标答）。"""
    if not mistakes:
        raise ValueError("请先收藏至少 1 道错题后再生成收藏错题卷")

    questions: list[ExamQuestion] = []
    pitfalls: dict[str, str] = {}
    inferred_subject = (subject or "").strip()
    inferred_grade = (grade or "").strip()

    for idx, mk in enumerate(mistakes, start=1):
        snap = mk.question_snapshot or {}
        if not inferred_subject and snap.get("subject"):
            inferred_subject = str(snap["subject"])
        if not inferred_grade and snap.get("grade"):
            inferred_grade = str(snap["grade"])
        raw_qt = str(snap.get("question_type") or K12QuestionType.CALCULATION.value)
        try:
            qt = K12QuestionType(raw_qt)
        except ValueError:
            qt = K12QuestionType.CALCULATION
        k_keys = list(snap.get("knowledge_keys") or ([mk.knowledge_key] if mk.knowledge_key else []))
        if not inferred_subject:
            if any(k.startswith("en_") for k in k_keys) or qt in (
                K12QuestionType.LISTENING_CHOICE,
                K12QuestionType.DICTATION,
                K12QuestionType.SENTENCE_ORDER,
            ):
                inferred_subject = "英语"
        raw_rubric = snap.get("rubric_steps") or []
        rubric_steps: list[RubricStep] = []
        for rs in raw_rubric:
            if isinstance(rs, dict):
                try:
                    rubric_steps.append(RubricStep.model_validate(rs))
                except Exception:
                    pass
        qid = f"fav_q{idx}"
        q_obj = ExamQuestion(
            question_id=qid,
            seq_no=idx,
            question_type=qt,
            prompt=str(snap.get("prompt") or f"错题复习（{mk.knowledge_key}）"),
            max_score=float(snap.get("max_score") or 10.0),
            knowledge_keys=k_keys,
            source_doc_ids=list(snap.get("evidence_doc_ids") or []),
            exact_answer=snap.get("exact_answer"),
            require_simplified=bool(snap.get("require_simplified", True)),
            require_unit=snap.get("require_unit"),
            rubric_steps=rubric_steps,
            reference_solution=str(snap.get("reference_solution") or snap.get("rewrite_demo") or ""),
            audio_script=snap.get("audio_script"),
            audio_voice=str(snap.get("audio_voice") or "teacher_bilingual"),
            audio_rate=float(snap.get("audio_rate") or 1.0),
            audio_repeat=int(snap.get("audio_repeat") or 2),
            accepted_answers=list(snap.get("accepted_answers") or []),
            visual_diagram=dict(snap.get("visual_diagram") or {}),
        )
        if not q_obj.visual_diagram and (inferred_subject or "数学") != "英语":
            q_obj.visual_diagram = build_question_visual(q_obj)
        if q_obj.question_type == K12QuestionType.WORD_PROBLEM and not q_obj.rubric_steps:
            q_obj.rubric_steps = build_default_word_problem_rubric(q_obj)
        questions.append(q_obj)
        if mk.pitfall_note:
            pitfalls[qid] = mk.pitfall_note
        elif snap.get("kid_friendly_feedback"):
            pitfalls[qid] = f"上次错答 `{mk.student_answer or '空'}`：{str(snap['kid_friendly_feedback'])[:80]}"

    final_subject = inferred_subject or "数学"
    final_grade = inferred_grade or "小学三年级上册"
    final_title = title.strip() or f"{final_grade}·{final_subject}收藏错题精选重做卷（共 {len(questions)} 题）"

    paper = ExamPaper(
        paper_id=f"fav_mistakes_{uuid.uuid4().hex[:8]}",
        title=final_title,
        student_id=student_id,
        grade=final_grade,
        subject=final_subject,
        questions=questions,
    )
    return GeneratedPaperBundle(
        mode=QuestionGenMode.MISTAKE_VARIANT,
        paper=paper,
        student_paper_md=render_student_paper_md(paper),
        teacher_key_md=render_teacher_key_md(paper, common_pitfalls=pitfalls),
        common_pitfalls=pitfalls,
        verification_audit=[],
        rejected_out_of_syllabus=0,
        generation_source="mistakes_bookmark",
        generation_provider="bookmark",
        generation_model="favorites_original",
    )


def _grade_cn(g_num: int) -> str:
    return {1: "一年级", 2: "二年级", 3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}.get(g_num, "三年级")
