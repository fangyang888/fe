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
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any
import uuid

from pydantic import BaseModel, Field

from .exemplar_bank import (
    DEFAULT_REGION,
    TRACK_OLYMPIAD_MATH,
    TRACK_SCHOOL_SYNC,
    ExemplarBank,
    KBContextBundle,
    compute_stem_hash,
    normalize_region,
    normalize_track,
    strip_leading_question_number,
)
from .knowledge_map import (
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .learner_memory import LearnerMemoryManager
from .lesson_tutor import LessonItem
from .llm import BaseK12LLM, MockK12LLM, ModelTier
from .math_verifier import normalize_unit, parse_exact_math_value, safe_eval_math_expr
from .paper_grader import DEFAULT_K12_KB_DIR, build_default_word_problem_rubric
from .schemas import (
    ExamPaper,
    ExamQuestion,
    K12QuestionType,
    MistakeRecord,
    RubricStep,
)

if TYPE_CHECKING:
    from .store import K12StudyStore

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


class BlueprintSlot(BaseModel):
    """命题蓝图（双向细目表）单题规格。"""

    slot_no: int = Field(ge=1)
    question_type: K12QuestionType
    knowledge_key: str
    difficulty: str = "standard"
    cognitive_level: str = "理解应用"
    suggested_trap: str = ""


class _CriticIssue(BaseModel):
    seq_no: int = Field(ge=1)
    severity: str = "warning"  # fatal | warning
    reason: str = ""
    replacement: _DraftQuestion | None = None


class _CriticReviewPayload(BaseModel):
    passed: bool = True
    summary: str = ""
    issues: list[_CriticIssue] = Field(default_factory=list)


# 各知识点常见小学生设坑指南（供命题蓝图强制选择题干扰项与易错题设计）
_TOPIC_TRAP_GUIDES: dict[str, str] = {
    "02_加法和减法": "连续进位漏加 1、连续退位（含中间有 0）少借 1、数位未对齐",
    "03_乘法和除法": "有余数除法余数≥除数、乘法中间或末尾 0 漏写、倍的认识多/少 1 倍混淆",
    "04_四则运算顺序与运算律": "先算加减后算乘除、去括号忘变号、乘法分配律漏乘第二项",
    "05_近似数与估算": "四舍五入看错数位、估算往大估与往小估场景混淆",
    "06_因数倍数与质数": "误把 1 当质数或把 2 当合数、最大公因数与最小公倍数求反",
    "07_分数的意义与大小": "忽略“平均分”前提、分子分母写反、同分子分数误以为分母越大分数越大",
    "08_分数加减法": "同分母相加把分母也加起来、异分母未通分直接加减、算完忘记约分成最简分数",
    "09_分数乘除法": "分数除法忘乘倒数、约分时分子与分子约分、单位“1”找错",
    "10_小数的意义与运算": "小数加减末位对齐而非小数点对齐、小数乘法点错小数点位数",
    "11_百分数与折扣": "“八折”误当减 80%、百分数错带单位、涨价再降价误以为回到原价",
    "12_比与比例": "“化简比”与“求比值”混淆、比例尺图上/实际单位未统一",
    "13_用字母表示数与方程": "移项忘变号、解方程漏写“解”、2a 与 a² 混淆",
    "15_量与单位换算": "相邻进率记错（如 1 千米=1000 米 vs 1 米=100 厘米）、未先统一单位直接计算",
    "16_时间与时刻": "把 60 进制当成 100 进制计算、“时刻”与“经过时间”混淆",
    "18_平面图形与周长": "长方形周长忘乘 2 只算半圈、靠墙围篱笆多算一条边、漏写长度单位",
    "19_平面图形面积": "周长与面积公式混淆、三角形/梯形面积忘除以 2、漏写“平方”单位",
    "20_圆的周长与面积": "把直径当半径代公式、半圆周长忘加直径",
    "21_立体图形与表面积": "无盖鱼缸/通风管多算了底面、漏乘 2",
    "22_体积与容积": "圆锥体积忘乘 1/3、升/毫升与立方厘米换算错",
    "24_数据统计与平均数": "总和除以错误份数、漏掉数据中为 0 的项",
    "26_应用题常见数量关系": "两步应用题只算完第一步就作答、逆向“比谁多/少”加减做反",
    "27_搭配与间隔问题": "植树问题两端栽/只栽一端/封闭图形棵数与间隔数混淆",
}


def build_math_exam_blueprint(
    *,
    mode: QuestionGenMode,
    grade_num: int,
    difficulty: str,
    target_keys: list[str],
    allowed_keys: list[str],
    num_questions: int,
    mistake: MistakeRecord | None = None,
) -> list[BlueprintSlot]:
    """根据出题模式、难度档与目标知识点生成确定性命题蓝图（双向细目表）。"""
    keys_cycle = list(target_keys) or list(allowed_keys[-2:]) or ["02_加法和减法"]
    n = max(1, int(num_questions))
    slots: list[BlueprintSlot] = []

    # 1) 规划题型序列
    qtypes: list[K12QuestionType] = []
    if mode == QuestionGenMode.UNIT_EXAM:
        # 典型校内单元卷结构：选择 → 填空 → 计算 → 应用（大卷追加 1 道说理/综合拓展）
        n_choice = max(1, round(n * 0.25))
        n_fill = max(1, round(n * 0.25))
        n_calc = max(1, round(n * 0.20))
        n_think = 1 if (n >= 8 or (difficulty == "challenge" and n >= 5)) else 0
        n_word = max(1, n - n_choice - n_fill - n_calc - n_think)
        while n_choice + n_fill + n_calc + n_word + n_think > n:
            if n_calc > 1:
                n_calc -= 1
            elif n_fill > 1:
                n_fill -= 1
            elif n_choice > 1:
                n_choice -= 1
            elif n_think > 0:
                n_think -= 1
            else:
                n_word = max(1, n_word - 1)
        qtypes = (
            [K12QuestionType.CHOICE] * n_choice
            + [K12QuestionType.FILL_BLANK] * n_fill
            + [K12QuestionType.CALCULATION] * n_calc
            + [K12QuestionType.WORD_PROBLEM] * n_word
            + [K12QuestionType.READING_WRITING] * n_think
        )[:n]
    elif mode == QuestionGenMode.MICRO_QUIZ:
        pattern = [
            K12QuestionType.CHOICE,
            K12QuestionType.CALCULATION,
            K12QuestionType.WORD_PROBLEM,
            K12QuestionType.FILL_BLANK,
        ]
        qtypes = [pattern[i % len(pattern)] for i in range(n)]
    elif mode == QuestionGenMode.MISTAKE_VARIANT:
        orig_qt = None
        if mistake and mistake.question_snapshot:
            try:
                orig_qt = K12QuestionType(str(mistake.question_snapshot.get("question_type") or ""))
            except ValueError:
                orig_qt = None
        first_qt = orig_qt or K12QuestionType.CALCULATION
        pattern = [first_qt, K12QuestionType.WORD_PROBLEM, K12QuestionType.CHOICE, K12QuestionType.FILL_BLANK]
        qtypes = [pattern[i % len(pattern)] for i in range(n)]
    elif mode == QuestionGenMode.DEEP_THINKING:
        pattern = [K12QuestionType.READING_WRITING, K12QuestionType.WORD_PROBLEM]
        qtypes = [pattern[i % len(pattern)] for i in range(n)]
    else:
        qtypes = [K12QuestionType.CALCULATION] * n

    # 2) 规划难度梯度（前易后难）与认知层次
    cog_by_type = {
        K12QuestionType.CHOICE: "易错概念辨析",
        K12QuestionType.FILL_BLANK: "概念理解与换算",
        K12QuestionType.CALCULATION: "运算规则与规范化简",
        K12QuestionType.WORD_PROBLEM: "生活情境数量关系建模",
        K12QuestionType.READING_WRITING: "说理判断 / 构造反例 / 一题多解",
    }

    for idx, qt in enumerate(qtypes, start=1):
        ratio = idx / float(n)
        if difficulty == "easy":
            slot_diff = "easy" if ratio <= 0.75 else "standard"
        elif difficulty == "challenge":
            slot_diff = "standard" if ratio <= 0.45 else "challenge"
        else:
            # standard：前 50% 基础，中 35% 标准易错，后 15% 拔高
            slot_diff = "easy" if ratio <= 0.5 else ("standard" if ratio <= 0.85 else "challenge")
        if mode == QuestionGenMode.DEEP_THINKING:
            slot_diff = "challenge"

        k_key = keys_cycle[(idx - 1) % len(keys_cycle)]
        trap = _TOPIC_TRAP_GUIDES.get(k_key, "审题漏条件、计算粗心或漏写单位")
        slots.append(
            BlueprintSlot(
                slot_no=idx,
                question_type=qt,
                knowledge_key=k_key,
                difficulty=slot_diff,
                cognitive_level=cog_by_type.get(qt, "理解应用"),
                suggested_trap=trap,
            )
        )
    return slots


def format_blueprint_summary(slots: list[BlueprintSlot]) -> str:
    if not slots:
        return ""
    type_cn = {
        K12QuestionType.CHOICE: "选择",
        K12QuestionType.FILL_BLANK: "填空",
        K12QuestionType.CALCULATION: "计算",
        K12QuestionType.WORD_PROBLEM: "应用",
        K12QuestionType.READING_WRITING: "说理拓展",
    }
    counts: dict[str, int] = {}
    diff_counts: dict[str, int] = {"easy": 0, "standard": 0, "challenge": 0}
    for s in slots:
        lbl = type_cn.get(s.question_type, s.question_type.value)
        counts[lbl] = counts.get(lbl, 0) + 1
        diff_counts[s.difficulty] = diff_counts.get(s.difficulty, 0) + 1
    t_str = " + ".join(f"{k}{v}题" for k, v in counts.items())
    d_str = f"基础{diff_counts['easy']}/标准{diff_counts['standard']}/拔高{diff_counts['challenge']}"
    return f"{t_str}（梯度：{d_str}）"


def _parse_choice_options(prompt: str) -> dict[str, str]:
    """从选择题题干中提取 `A. ... B. ... C. ... (D. ...)` 选项映射。"""
    text = prompt or ""
    matches = list(re.finditer(r"(?:^|[\s\n（(])([A-F])\s*[.、:：)）]\s*", text))
    if len(matches) < 2:
        return {}
    opts: dict[str, str] = {}
    for i, m in enumerate(matches):
        letter = m.group(1).upper()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        val = text[start:end].strip().rstrip("。；;,，")
        if val and letter not in opts:
            opts[letter] = val
    return opts


def _eval_choice_option_fraction(opt_text: str) -> Any:
    """尝试把选择题选项文本解析为精确 Fraction（先走 parse_exact_math_value，再走 sympy 算式）。"""
    parsed = parse_exact_math_value(opt_text)
    if parsed is not None:
        return parsed.value
    cleaned = re.sub(r"[（(][^）)]*[）)]$", "", (opt_text or "").strip()).strip()
    ev = safe_eval_math_expr(cleaned)
    if ev.ok and ev.value_fraction is not None:
        return ev.value_fraction
    return None


def _sync_reference_solution_on_correction(
    reference_solution: str,
    *,
    original_answer: str,
    verified_answer: str,
    verify_expr: str,
) -> str:
    """当 SymPy 自动修正标准答案时，同步更新/注释参考解析，避免答案与解析自相矛盾。"""
    sol = (reference_solution or "").strip()
    if not verified_answer:
        return sol
    if not sol:
        return f"按算式 {verify_expr} 计算，精确结果应为 {verified_answer}。"

    orig_clean = (original_answer or "").strip()
    updated = sol
    if orig_clean and orig_clean != verified_answer and orig_clean in updated:
        # 仅当原错误答案不是短单字符（避免误替换题干里的普通数字“1”、“2”）时直接替换
        if len(orig_clean) >= 2:
            updated = updated.replace(orig_clean, verified_answer)

    if verified_answer not in updated:
        updated = f"{updated}\n【Python 确定性验算校正】`{verify_expr}` = `{verified_answer}`（以此精确结果为准）。"
    return updated


class VerificationAuditEntry(BaseModel):
    """单道生成题目的防超纲与 Python 确定性验算审计记录。"""

    question_id: str
    verify_expr: str = ""
    original_answer: str = ""
    verified_answer: str = ""
    status: str  # verified_ok | auto_corrected | skipped | rejected_out_of_syllabus | rejected_invalid_choice | rejected_commonsense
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
    exemplars_used: list[dict[str, Any]] = Field(default_factory=list, description="本次出题检索参考的真题母题摘要")
    kb_references_used: list[str] = Field(default_factory=list, description="本次出题参考的教材/概念卡/真题出处")
    blueprint_summary: str = Field(default="", description="本次命题蓝图（双向细目表）摘要")
    critic_notes: list[str] = Field(default_factory=list, description="审题闭环与缺口补题质检日志")
    region: str = Field(default=DEFAULT_REGION, description="目标地区风格标签")
    track: str = Field(default=TRACK_SCHOOL_SYNC, description="出题赛道：school_sync | olympiad_math")
    personalized_checklist: list[str] = Field(default_factory=list, description="结合学生 L2 长期画像生成的交卷前专属自查清单")
    applied_memory_facts: list[str] = Field(default_factory=list, description="本次出题已注入的 L2 学习画像摘要")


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

    # 9) 思维说理/应用题/通用数学无剧透提示图
    if question.question_type == K12QuestionType.READING_WRITING:
        return {
            "kind": "q_thinking_badge",
            "label": "动脑想一想 · 举例说理由",
        }
    if question.question_type == K12QuestionType.WORD_PROBLEM:
        return {
            "kind": "q_thinking_badge",
            "label": "审题画条件 · 规范列式写单位",
        }
    if "15_量与单位换算" in keys:
        return {
            "kind": "q_thinking_badge",
            "label": "单位换算 · 记清相邻进率",
        }
    if question.question_type in (K12QuestionType.FILL_BLANK, K12QuestionType.CHOICE, K12QuestionType.CALCULATION):
        return {
            "kind": "q_thinking_badge",
            "label": "细心审题 · 算完记得验算",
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
    """中小学三路 RAG（课本例题+概念易错卡+真题母题）+ 命题蓝图 + 防超纲 + SymPy 确定性验算与审题闭环出题引擎。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        kb_dir: str | Path | None = DEFAULT_K12_KB_DIR,
        exemplar_bank: ExemplarBank | None = None,
        store: "K12StudyStore | None" = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.llm = llm
        self.knowledge_map = knowledge_map or get_default_knowledge_map()
        self.kb_dir = Path(kb_dir) if kb_dir is not None else None
        self.exemplar_bank = exemplar_bank
        self.store = store
        self.memory = memory or (LearnerMemoryManager(store, llm=llm) if store is not None else None)

    def _retrieve_rag_context(
        self,
        *,
        grade_num: int,
        semester: str,
        target_keys: list[str],
        allowed_keys: list[str],
        difficulty: str,
        lesson: LessonItem | None,
        recent_prompts: list[str],
        region: str = DEFAULT_REGION,
        track: str = TRACK_SCHOOL_SYNC,
    ) -> KBContextBundle:
        """检索三路参考：课本例题/做一做 + 概念卡易错点 + 真题母题（支持按地区与赛道加权，零重型依赖）。"""
        lesson_doc_ids = list(lesson.doc_ids[:8]) if lesson and lesson.doc_ids else None
        unit_title = lesson.unit_title if lesson else ""

        if self.exemplar_bank is not None:
            return self.exemplar_bank.retrieve_math_kb_context(
                grade_num=grade_num,
                semester=semester,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                difficulty=difficulty,
                lesson_doc_ids=lesson_doc_ids,
                unit_title=unit_title,
                region=region,
                track=track,
                exclude_prompts=recent_prompts,
            )

        if self.kb_dir is not None and (
            (self.kb_dir / "kb_meta.db").is_file() or (self.kb_dir / "k12_exemplars.db").is_file()
        ):
            with ExemplarBank(kb_dir=self.kb_dir, math_knowledge_map=self.knowledge_map) as tmp_bank:
                return tmp_bank.retrieve_math_kb_context(
                    grade_num=grade_num,
                    semester=semester,
                    target_keys=target_keys,
                    allowed_keys=allowed_keys,
                    difficulty=difficulty,
                    lesson_doc_ids=lesson_doc_ids,
                    unit_title=unit_title,
                    region=region,
                    track=track,
                    exclude_prompts=recent_prompts,
                )
        return KBContextBundle()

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
        region: str | None = None,
        track: str | None = None,
        fill_rejected_gaps: bool | None = None,
        enable_critic: bool | None = None,
    ) -> GeneratedPaperBundle:
        """按模式、地区风格与赛道结合教材/真题母题 RAG + 命题蓝图生成双份试卷（防超纲 + SymPy 验算 + 审题闭环）。"""
        gen_mode = QuestionGenMode(mode)
        if lesson is not None:
            grade = lesson.grade
            semester = lesson.semester
            subject = lesson.subject

        eff_region = normalize_region(region)
        eff_track = normalize_track(track, subject=subject)
        is_olympiad = eff_track == TRACK_OLYMPIAD_MATH

        g_num, sem = normalize_grade_semester(grade, semester)
        grade_label = f"小学{_grade_cn(g_num)}{sem}"
        allowed_keys = list(self.knowledge_map.get_grade_allowed_keys(g_num, sem))
        # 奥数培优赛道：适度开放小学思维拓展专题（找规律/搭配间隔/常见应用题数量关系），同时仍拦截高年级方程/圆/负数等硬超纲
        if is_olympiad:
            for extra_k in ("14_规律与数列", "26_应用题常见数量关系", "27_搭配与间隔问题"):
                if extra_k not in allowed_keys:
                    allowed_keys.append(extra_k)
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

        # 1) 读取历史已做题（用于去重）+ L2 长期画像 + 命题蓝图 + 三路 RAG（课本例题 + 概念卡 + 真题母题）
        recent_prompts: list[str] = []
        if self.store is not None and student_id:
            try:
                recent_prompts = self.store.list_recent_question_prompts(student_id, subject=subject, limit=18)
            except Exception:
                recent_prompts = []

        memory_block = ""
        personalized_checklist: list[str] = []
        applied_memory_facts: list[str] = []
        if self.memory is not None and student_id:
            try:
                memory_block = self.memory.build_memory_prompt_block(student_id, max_items=6)
                hints = self.memory.get_personalization_hints(student_id)
                personalized_checklist = list(hints.get("pre_submit_checklist") or [])
                applied_memory_facts = [
                    f.fact_value for f in (hints.get("active_facts") or [])
                ][:5]
            except Exception:
                memory_block = ""

        blueprint = (
            []
            if gen_mode == QuestionGenMode.CALCULATION_SHEET
            else build_math_exam_blueprint(
                mode=gen_mode,
                grade_num=g_num,
                difficulty=norm_diff,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                num_questions=desired_count,
                mistake=mistake,
            )
        )
        blueprint_summary = format_blueprint_summary(blueprint)

        rag_ctx = (
            KBContextBundle()
            if gen_mode == QuestionGenMode.CALCULATION_SHEET
            else self._retrieve_rag_context(
                grade_num=g_num,
                semester=sem,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                difficulty=norm_diff,
                lesson=lesson,
                recent_prompts=recent_prompts,
                region=eff_region,
                track=eff_track,
            )
        )
        if not source_doc_ids and rag_ctx.textbook_snippets:
            source_doc_ids = [s["doc_id"] for s in rag_ctx.textbook_snippets[:3] if s.get("doc_id")]

        default_t = self._default_title(gen_mode, grade_label, lesson, target_keys)
        draft_title: str = title or default_t
        drafts: list[_DraftQuestion] = []
        gen_source = "offline"
        gen_provider = "offline"
        gen_model = "deterministic"
        fallback_reason = ""
        critic_notes: list[str] = []

        # 口算/计算打印卡永远走 0 API 费用纯确定性出题 + SymPy 验算
        is_real_llm = self.llm is not None and not isinstance(self.llm, MockK12LLM)
        # 真实 LLM 出 4 题以上常规卷时多生成 1 道冗余题，单次调用即可消化偶发拦截，免去二次串行补题等待
        request_count = (
            desired_count + 1
            if (
                is_real_llm
                and fill_rejected_gaps is None
                and gen_mode in (QuestionGenMode.UNIT_EXAM, QuestionGenMode.MICRO_QUIZ)
                and 4 <= desired_count <= 12
            )
            else desired_count
        )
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
                num_questions=request_count,
                blueprint=blueprint,
                rag_ctx=rag_ctx,
                recent_prompts=recent_prompts,
                region=eff_region,
                track=eff_track,
                memory_block=memory_block,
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

        # 2) 三层确定性质检：防超纲 + 选择题选项唯一性 & SymPy 验算 + 离散常识检验 + 历史去重
        verified_items: list[tuple[ExamQuestion, VerificationAuditEntry, str]] = []
        rejected_audits: list[VerificationAuditEntry] = []
        rejected_reasons: list[str] = []
        rejected_oos_count = 0
        seen_hashes: set[str] = set()

        def _ingest_drafts(candidate_drafts: list[_DraftQuestion], *, check_dup: bool = True) -> None:
            nonlocal rejected_oos_count
            for idx, dq in enumerate(candidate_drafts, start=1):
                dq_clean = dq.model_copy(update={"prompt": strip_leading_question_number(dq.prompt)})
                h = compute_stem_hash(subject, dq_clean.prompt)
                if check_dup and h in seen_hashes:
                    continue
                violation = self._check_out_of_syllabus(dq_clean, allowed_set)
                if violation is not None:
                    rejected_oos_count += 1
                    rejected_reasons.append(violation)
                    rejected_audits.append(
                        VerificationAuditEntry(
                            question_id=f"rejected_{len(rejected_audits) + 1}",
                            verify_expr=dq_clean.verify_expr or "",
                            original_answer=dq_clean.exact_answer or "",
                            verified_answer="",
                            status="rejected_out_of_syllabus",
                            note=violation,
                        )
                    )
                    continue

                qid = f"q{len(verified_items) + 1}"
                q_obj, audit = self._verify_and_build_question(
                    draft=dq_clean,
                    question_id=qid,
                    seq_no=len(verified_items) + 1,
                    fallback_keys=target_keys,
                    source_doc_ids=source_doc_ids,
                )
                if q_obj is None:
                    rejected_reasons.append(audit.note)
                    rejected_audits.append(audit)
                    continue

                seen_hashes.add(h)
                verified_items.append((q_obj, audit, dq_clean.common_pitfall))

        _ingest_drafts(drafts, check_dup=True)
        # 若因冗余多生成超出目标题量，优先保留前 desired_count 道合规题
        if len(verified_items) > desired_count:
            verified_items = verified_items[:desired_count]
            for idx, (q_obj, audit, _pf) in enumerate(verified_items, start=1):
                q_obj.question_id = f"q{idx}"
                q_obj.seq_no = idx
                audit.question_id = f"q{idx}"

        # 3) 缺口补题策略：
        #    - 显式传入 fill_rejected_gaps=True 时始终走 LLM 定向补题；
        #    - 默认高速模式下：仅当缺口较大（>2 题）才触发二次 LLM 补题，1~2 题小缺口 0ms 用 SymPy 合规离线题补满，避免多等 10s+。
        gap = desired_count - len(verified_items)
        should_llm_fill_gaps = (
            fill_rejected_gaps
            if fill_rejected_gaps is not None
            else (is_real_llm and gap > 2)
        )
        if (
            should_llm_fill_gaps
            and self.llm is not None
            and gen_source == "llm"
            and gen_mode != QuestionGenMode.CALCULATION_SHEET
            and 0 < len(verified_items) < desired_count
        ):
            existing_prompts = [it[0].prompt for it in verified_items]
            gap_drafts = self._fill_gap_questions_with_llm(
                mode=gen_mode,
                grade_label=grade_label,
                subject=subject,
                allowed_keys=allowed_keys,
                target_keys=target_keys,
                difficulty=norm_diff,
                gap_count=gap,
                existing_prompts=existing_prompts,
                rejected_reasons=rejected_reasons,
                blueprint=blueprint[len(verified_items) : len(verified_items) + gap],
            )
            if gap_drafts:
                before_n = len(verified_items)
                _ingest_drafts(gap_drafts, check_dup=True)
                added_n = len(verified_items) - before_n
                if added_n > 0:
                    critic_notes.append(f"质检拦截导致缺口 {gap} 题，已定向补全 {added_n} 道合规题")

        # 1~2 题小缺口（未显式关闭补题且非 Mock 单测）：0ms 用 SymPy 合规离线模板补齐，确保题量完整且不拖慢响应
        if (
            is_real_llm
            and fill_rejected_gaps is None
            and gen_source == "llm"
            and 0 < len(verified_items) < desired_count
        ):
            small_gap = desired_count - len(verified_items)
            pad_drafts = self._generate_offline_drafts(
                mode=gen_mode,
                grade_num=g_num,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                mistake=mistake,
                num_questions=small_gap + 2,
                difficulty=norm_diff,
                seed=seed,
            )
            before_n = len(verified_items)
            _ingest_drafts(pad_drafts, check_dup=True)
            if len(verified_items) > desired_count:
                verified_items = verified_items[:desired_count]
            if len(verified_items) > before_n:
                critic_notes.append(f"质检拦截缺口 {small_gap} 题，已 0ms 补齐 {len(verified_items) - before_n} 道 SymPy 合规题")

        # 4) 独立 Critic 审题：已具备 SymPy 精确验算 + 选择题唯一性 + 防超纲 + 离散常识 4 道确定性护栏，
        #    默认关闭额外 LLM 审题以将出卷速度提升 2~5 倍；可通过 enable_critic=True 或 K12_EXAM_ENABLE_CRITIC=true 按需开启。
        env_critic = (os.getenv("K12_EXAM_ENABLE_CRITIC") or "false").strip().lower() in ("1", "true", "yes")
        do_critic = (
            enable_critic
            if enable_critic is not None
            else (env_critic and is_real_llm and gen_mode in (QuestionGenMode.UNIT_EXAM, QuestionGenMode.DEEP_THINKING))
        )
        if do_critic and self.llm is not None and gen_source == "llm" and len(verified_items) >= 2:
            critic_log = self._critic_review_and_repair(
                verified_items=verified_items,
                grade_label=grade_label,
                allowed_keys=allowed_keys,
                allowed_set=allowed_set,
                target_keys=target_keys,
                source_doc_ids=source_doc_ids,
            )
            critic_notes.extend(critic_log)

        # 若 LLM 生成题目被超纲/质检过滤太多导致为空，自动用离线合规题补齐
        if not verified_items:
            gen_source = "offline"
            gen_provider = "offline"
            gen_model = "deterministic"
            if not fallback_reason:
                fallback_reason = "LLM 出题全部触发超纲或质检护栏，已降级离线合规题库"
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
            _ingest_drafts(fallback_drafts, check_dup=False)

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

        if not title:
            if is_olympiad and "奥数" not in draft_title:
                draft_title = f"【奥数培优】{draft_title}"
            if eff_region != DEFAULT_REGION and eff_region not in draft_title:
                draft_title = f"【{eff_region}】{draft_title}"

        paper_id = f"gen_{gen_mode.value}_{uuid.uuid4().hex[:8]}"
        paper = ExamPaper(
            paper_id=paper_id,
            title=draft_title,
            student_id=student_id,
            grade=grade_label,
            subject=subject,
            questions=verified_questions,
        )

        exemplars_summary = [
            {
                "exemplar_id": ex.exemplar_id,
                "source_file": ex.source_file,
                "source_page": ex.source_page,
                "question_type": ex.question_type.value,
                "knowledge_keys": ex.knowledge_keys,
                "trap_type": ex.trap_type,
                "region": ex.region,
                "track": ex.track,
                "prompt_preview": ex.prompt[:68],
            }
            for ex in rag_ctx.exemplars
        ]

        student_md = render_student_paper_md(paper)
        if personalized_checklist:
            chk_lines = "\n".join(f"- [ ] {c}" for c in personalized_checklist)
            student_md = f"{student_md}\n\n---\n\n> **⚠️ 交卷前专属自查清单（结合你的近期易错画像）**：\n{chk_lines}"

        return GeneratedPaperBundle(
            mode=gen_mode,
            paper=paper,
            student_paper_md=student_md,
            teacher_key_md=render_teacher_key_md(
                paper,
                common_pitfalls=pitfalls,
                verification_audit=audit_entries,
            ),
            common_pitfalls=pitfalls,
            verification_audit=audit_entries,
            rejected_out_of_syllabus=rejected_oos_count,
            generation_source=gen_source,
            generation_provider=gen_provider,
            generation_model=gen_model,
            fallback_reason=fallback_reason,
            exemplars_used=exemplars_summary,
            kb_references_used=list(rag_ctx.references_used),
            blueprint_summary=blueprint_summary,
            critic_notes=critic_notes,
            region=eff_region,
            track=eff_track,
            personalized_checklist=personalized_checklist,
            applied_memory_facts=applied_memory_facts,
        )

    # ------------------------------------------------------------------
    # 三层确定性防错校验：防超纲 + 选择题唯一性核验 + sympy 复算 + 解析同步 + 常识检验
    # ------------------------------------------------------------------
    @staticmethod
    def _check_out_of_syllabus(draft: _DraftQuestion, allowed_set: set[str]) -> str | None:
        for k in draft.knowledge_keys:
            if k not in allowed_set:
                return f"知识点 `{k}` 超出当前学段大纲范围"

        combined = f"{draft.prompt}\n{draft.reference_solution}"
        for kw, req_key in _OUT_OF_SYLLABUS_KEYWORD_GUARDS:
            if req_key not in allowed_set and kw in combined:
                return f"题干包含超纲概念「{kw}」（所属知识点 `{req_key}` 不在当前学段内）"
        return None

    @staticmethod
    def _check_discrete_commonsense(draft: _DraftQuestion, verified_frac: Any) -> str | None:
        """检查离散整数计数应用题是否得出荒谬的负数或非整数答案（如 3.5 个人、-2 辆车）。"""
        if draft.question_type != K12QuestionType.WORD_PROBLEM or verified_frac is None:
            return None
        prompt = draft.prompt or ""
        if verified_frac < 0 and "负数" not in prompt and "零下" not in prompt and "温度" not in prompt:
            return f"生活应用题算得负数结果 `{verified_frac}`，不符合小学应用题常识"
        # 若明确询问“几分之几 / 占比 / 百分数 / 平均数”，允许分数或小数
        if any(w in prompt for w in ("几分之几", "占", "百分", "平均", "倍", "米", "厘米", "分米", "千米", "千克", "克", "小时", "分钟", "升", "元")):
            return None
        discrete_ask = re.search(r"(?:多少|几)\s*(?:辆|人|名|只|棵|张|把|间|排|组|位)", prompt)
        if discrete_ask and getattr(verified_frac, "denominator", 1) != 1:
            return f"离散人数/物件计数题算得非整数 `{verified_frac}`，疑似题干数字不匹配"
        return None

    @staticmethod
    def _verify_and_build_question(
        *,
        draft: _DraftQuestion,
        question_id: str,
        seq_no: int,
        fallback_keys: list[str],
        source_doc_ids: list[str],
    ) -> tuple[ExamQuestion | None, VerificationAuditEntry]:
        final_answer = draft.exact_answer
        final_solution = draft.reference_solution
        audit = VerificationAuditEntry(
            question_id=question_id,
            verify_expr=draft.verify_expr or "",
            original_answer=draft.exact_answer or "",
            verified_answer=draft.exact_answer or "",
            status="skipped",
        )

        # A) 选择题确定性校验：检查选项不重复 + 若提供 verify_expr 则用 SymPy 核对唯一匹配选项
        if draft.question_type == K12QuestionType.CHOICE:
            opts = _parse_choice_options(draft.prompt)
            if opts:
                norm_vals = [re.sub(r"\s+", "", v).lower() for v in opts.values()]
                if len(set(norm_vals)) < len(norm_vals):
                    audit.status = "rejected_invalid_choice"
                    audit.note = "选择题存在完全重复的选项，已自动拦截"
                    return None, audit

                if draft.verify_expr:
                    ev = safe_eval_math_expr(draft.verify_expr)
                    if ev.ok and ev.value_fraction is not None:
                        matched_letters: list[str] = []
                        parseable_count = 0
                        for letter, opt_txt in opts.items():
                            opt_frac = _eval_choice_option_fraction(opt_txt)
                            if opt_frac is not None:
                                parseable_count += 1
                                if opt_frac == ev.value_fraction:
                                    matched_letters.append(letter)
                        if len(matched_letters) > 1:
                            audit.status = "rejected_invalid_choice"
                            audit.note = f"选择题选项 {matched_letters} 均等价于 `{ev.exact_str}`，存在多解废题，已拦截"
                            return None, audit
                        if len(matched_letters) == 1:
                            correct_letter = matched_letters[0]
                            orig_letter = re.search(r"[A-F]", (final_answer or "").upper())
                            orig_l = orig_letter.group(0) if orig_letter else ""
                            if orig_l == correct_letter:
                                audit.status = "verified_ok"
                                audit.verified_answer = correct_letter
                                audit.note = f"选择题经 sympy 核验唯一命中选项 {correct_letter}（={ev.exact_str}）"
                            else:
                                final_answer = correct_letter
                                audit.status = "auto_corrected"
                                audit.verified_answer = correct_letter
                                audit.note = (
                                    f"选择题原标答 `{draft.exact_answer}` 有误，sympy 复算 `{ev.exact_str}` "
                                    f"唯一命中选项 {correct_letter}，已自动修正"
                                )
                                final_solution = _sync_reference_solution_on_correction(
                                    final_solution,
                                    original_answer=draft.exact_answer or "",
                                    verified_answer=f"{correct_letter}（{ev.exact_str}）",
                                    verify_expr=draft.verify_expr,
                                )
                        elif parseable_count >= 2:
                            audit.status = "rejected_invalid_choice"
                            audit.note = f"选择题所有选项均不含 sympy 正确解 `{ev.exact_str}`，已自动拦截"
                            return None, audit

                if final_answer:
                    m_l = re.search(r"[A-F]", final_answer.upper())
                    if m_l and m_l.group(0) in opts:
                        final_answer = m_l.group(0)
                    elif m_l and m_l.group(0) not in opts:
                        audit.status = "rejected_invalid_choice"
                        audit.note = f"选择题标答 `{final_answer}` 不在选项集合 {sorted(opts.keys())} 中，已拦截"
                        return None, audit

        # B) 非选择题（计算/填空/应用题）：SymPy 确定性复算 + 离散常识检查 + 解析同步修正
        elif draft.verify_expr:
            ev = safe_eval_math_expr(draft.verify_expr)
            if ev.ok:
                cs_err = QuestionGenerator._check_discrete_commonsense(draft, ev.value_fraction)
                if cs_err is not None:
                    audit.status = "rejected_commonsense"
                    audit.verified_answer = ev.exact_str
                    audit.note = cs_err
                    return None, audit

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
                        if draft.require_unit and not parsed_orig.unit:
                            final_answer = canonical
                            audit.status = "auto_corrected"
                            audit.verified_answer = canonical
                            audit.note = "原答案漏单位，Python 已自动补全"
                            final_solution = _sync_reference_solution_on_correction(
                                final_solution,
                                original_answer=draft.exact_answer or "",
                                verified_answer=canonical,
                                verify_expr=draft.verify_expr,
                            )
                        else:
                            audit.status = "verified_ok"
                            audit.verified_answer = final_answer
                            audit.note = "sympy 复算与标准答案完全一致"
                    else:
                        final_answer = canonical
                        audit.status = "auto_corrected"
                        audit.verified_answer = canonical
                        audit.note = f"LLM 答案 `{draft.exact_answer}` 与 sympy 复算 `{canonical}` 不符，已自动修正"
                        final_solution = _sync_reference_solution_on_correction(
                            final_solution,
                            original_answer=draft.exact_answer or "",
                            verified_answer=canonical,
                            verify_expr=draft.verify_expr,
                        )
                else:
                    final_answer = canonical
                    audit.status = "auto_corrected"
                    audit.verified_answer = canonical
                    audit.note = "由 sympy 复算自动补全标准答案"
                    final_solution = _sync_reference_solution_on_correction(
                        final_solution,
                        original_answer="",
                        verified_answer=canonical,
                        verify_expr=draft.verify_expr,
                    )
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
            reference_solution=final_solution,
        )
        if q.question_type == K12QuestionType.WORD_PROBLEM and not q.rubric_steps:
            q.rubric_steps = build_default_word_problem_rubric(q)
        if not q.visual_diagram:
            q.visual_diagram = build_question_visual(q)

        return q, audit

    # ------------------------------------------------------------------
    # LLM 出题通道（三路 RAG + 命题蓝图 + 缺口定向补题 + Critic 审题闭环）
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
        blueprint: list[BlueprintSlot] | None = None,
        rag_ctx: KBContextBundle | None = None,
        recent_prompts: list[str] | None = None,
        region: str = DEFAULT_REGION,
        track: str = TRACK_SCHOOL_SYNC,
        memory_block: str = "",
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
        track_desc = (
            "小学奥数培优/杯赛思维训练（希望杯/创新杯/迎春杯/AMC8 风格：注重巧算、逻辑推理、和差倍、鸡兔同笼、植树间隔、找规律或数形结合，用小学算术巧妙思想解题）"
            if track == TRACK_OLYMPIAD_MATH
            else "校内同步测验（紧贴人教版课本单元与期末考纲）"
        )
        context_lines = [
            f"- 学段：{grade_label} · {subject}",
            f"- 赛道定位：{track_desc}",
            f"- 地区考风偏好：{region}",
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

        # 注入命题蓝图（双向细目表）
        if blueprint:
            context_lines.append("\n【命题蓝图（请严格按以下双向细目表逐题命制）】：")
            for sl in blueprint:
                context_lines.append(
                    f"  第 {sl.slot_no} 题 | 题型={sl.question_type.value} | 知识点={sl.knowledge_key} "
                    f"| 难度={sl.difficulty} | 认知层次={sl.cognitive_level} | 建议设坑点={sl.suggested_trap}"
                )

        # 注入三路 RAG：教材例题 + 概念卡易错点 + 真题母题 Few-shot
        if rag_ctx is not None:
            if rag_ctx.textbook_snippets:
                context_lines.append("\n【人教版课本例题与练习参考（贴合教材术语与难度边界）】：")
                for tb in rag_ctx.textbook_snippets[:3]:
                    context_lines.append(f"  - [{tb['path']}] {tb['content'][:240]}")
            if rag_ctx.concept_snippets:
                context_lines.append("\n【本考点核心规则与小学生常见易错坑（优先融入设坑与干扰项）】：")
                for cs in rag_ctx.concept_snippets[:3]:
                    context_lines.append(f"  - [{cs['path']}] {cs['content'][:220]}")
            if rag_ctx.exemplars:
                context_lines.append(
                    "\n【历年真题母题 Few-shot 仿写参考（请学习题风、生活场景、难度与设坑思路做原创变式，严禁照抄原题与原数字）】：",
                )
                for idx_ex, ex in enumerate(rag_ctx.exemplars[:5], start=1):
                    trap_part = f" | 设坑点：{ex.trap_type}" if ex.trap_type else ""
                    ans_part = f" | 参考答案：{ex.exact_answer}" if ex.exact_answer else ""
                    context_lines.append(
                        f"  样题{idx_ex}（{ex.question_type.value} · {ex.difficulty} · {ex.region}/{ex.track}{trap_part}）：{ex.prompt[:220]}{ans_part}"
                    )

        # 注入近期已做历史题清单防撞题
        if recent_prompts:
            context_lines.append("\n【该生近期已做过的题目（严禁雷同或仅改名字照搬）】：")
            for rp in recent_prompts[:8]:
                context_lines.append(f"  - {rp[:90]}")

        # 注入 L2 长期学习画像（兴趣场景优先 + 易错习惯定向设坑）
        if memory_block:
            context_lines.append(
                "\n"
                + memory_block
                + "\n（请在不超纲前提下，将应用题场景自然贴合学生兴趣偏好，并针对其高频易错习惯在 1~2 题中设计恰当的检验关卡）"
            )

        sys_prompt = (
            "你是一位经验丰富的中国小学数学命题教研员，负责命制适合直接打印作答、贴合校内真实考情、零错题且严守年级大纲的高质量考卷。\n"
            "强制要求：\n"
            "1. 严禁超纲：所有题目知识点与解法必须落在给定学段允许列表中；\n"
            "2. 所有计算题、数值填空题、数值应用题**以及数值型选择题**都必须提供 `verify_expr`（如 `'1/7 + 3/7'` 或 `'(12 + 8) * 2'`），供 Python SymPy 确定性验算；\n"
            "3. 选择题干扰项规范：选项格式为 `A. ...  B. ...  C. ...`（或 4 项），确保有且仅有 1 个正确答案，且每个错误选项都对应一种真实小学生易错思路（如分母相加、漏乘 2、单位未换算），严禁凑无意义假数；\n"
            "4. 排版规范（适配 A4 考卷打印）：题干开头**不要**自带“1.”、“第1题”等序号；填空题留出 `（    ）`；涉及长度/时间/面积/重量等单位的题目必须填写 `require_unit`；\n"
            "5. 生活应用题数字必须符合生活常识（如人数、车辆数必须能整除得正整数，不出现 3.5 个人）；分值用干净整数（单元整卷尽量合计 100 分，应用题分值高于选择填空）；\n"
            "6. **输出精炼紧凑**：每题 `reference_solution` 限制在 1~2 句（≤45 字），`common_pitfall` 限制在 1 句（≤25 字），提升出卷速度；\n"
            "7. 只返回纯 JSON 对象：`{\"title\": \"...\", \"questions\": [...]}`，每题含 `question_type` "
            "(choice|fill_blank|calculation|word_problem|reading_writing)、`prompt`、`max_score`、`knowledge_keys`、"
            "`exact_answer`、`verify_expr`、`require_simplified`、`require_unit`、`reference_solution`、`common_pitfall`。"
        )
        max_toks = min(6144, max(2400, num_questions * 480))
        # 出卷后有 SymPy 精确验算 + 选择题唯一性 + 防超纲确定性护栏兜底，默认采用 FAST 高速档（~3~6s）；
        # 仅奥数培优与思维深研提高 reasoning_effort="medium"，也可通过 K12_EXAM_MODEL_TIER=strong 切强模型。
        use_strong_tier = (os.getenv("K12_EXAM_MODEL_TIER") or "fast").strip().lower() == "strong"
        gen_tier = ModelTier.STRONG if use_strong_tier else ModelTier.FAST
        env_effort = (os.getenv("K12_EXAM_REASONING_EFFORT") or "").strip()
        if env_effort:
            effort: str | None = env_effort
        elif mode == QuestionGenMode.DEEP_THINKING or track == TRACK_OLYMPIAD_MATH:
            effort = "medium"
        else:
            effort = "low"
        res = self.llm.complete_structured(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": "\n".join(context_lines)}],
            _LLMPaperDraft,
            tier=gen_tier,
            max_retries=1,
            temperature=0.35,
            max_tokens=max_toks,
            reasoning_effort=effort,
        )
        if res.ok and res.parsed is not None:
            return res.parsed, res.provider, res.model, ""
        return None, res.provider, res.model, res.error

    def _fill_gap_questions_with_llm(
        self,
        *,
        mode: QuestionGenMode,
        grade_label: str,
        subject: str,
        allowed_keys: list[str],
        target_keys: list[str],
        difficulty: str,
        gap_count: int,
        existing_prompts: list[str],
        rejected_reasons: list[str],
        blueprint: list[BlueprintSlot],
    ) -> list[_DraftQuestion]:
        """当部分题目因超纲或校验被拦截时，仅针对缺失题量做 1 轮定向补题。"""
        assert self.llm is not None
        bp_lines = [
            f"  补题 {idx}：题型={s.question_type.value}，知识点={s.knowledge_key}，难度={s.difficulty}，建议设坑={s.suggested_trap}"
            for idx, s in enumerate(blueprint, start=1)
        ]
        user_msg = (
            f"学段：{grade_label} · {subject} | 模式：{mode.value} | 难度：{difficulty}\n"
            f"请补充命制 **{gap_count}** 道高质量合规新题。\n"
            f"核心知识点：{', '.join(target_keys)}\n"
            f"大纲上限（严禁超纲）：{', '.join(allowed_keys)}\n"
            f"此前题目被质检拦截的原因（请务必规避）：{'; '.join(rejected_reasons[:4])}\n"
            f"本卷已有题干（严禁重复）：\n"
            + "\n".join(f"- {p[:100]}" for p in existing_prompts[:10])
            + ("\n建议补题规格：\n" + "\n".join(bp_lines) if bp_lines else "")
        )
        sys_prompt = (
            "你是小学数学命题教研员，请只返回纯 JSON：`{\"title\": \"补题\", \"questions\": [...]}`，"
            "确保不超纲、数值题附带可由 SymPy 求值的 `verify_expr`、选择题有且仅有 1 个正确选项。"
        )
        res = self.llm.complete_structured(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
            _LLMPaperDraft,
            tier=ModelTier.FAST,
            max_retries=0,
            temperature=0.3,
            max_tokens=min(3072, max(1200, gap_count * 500)),
            reasoning_effort="low",
        )
        if res.ok and res.parsed is not None and res.parsed.questions:
            return list(res.parsed.questions[: gap_count + 1])
        return []

    def _critic_review_and_repair(
        self,
        *,
        verified_items: list[tuple[ExamQuestion, VerificationAuditEntry, str]],
        grade_label: str,
        allowed_keys: list[str],
        allowed_set: set[str],
        target_keys: list[str],
        source_doc_ids: list[str],
    ) -> list[str]:
        """独立审题员（Critic）审查整卷：检查题意歧义、条件缺失、弱干扰项或隐性超纲，仅替换致命缺陷题。"""
        assert self.llm is not None
        notes: list[str] = []
        paper_lines = []
        for idx, (q, _, _) in enumerate(verified_items, start=1):
            paper_lines.append(
                f"第 {idx} 题 [{q.question_type.value} | {','.join(q.knowledge_keys)}]："
                f"{q.prompt} | 标答={q.exact_answer} | 解析={q.reference_solution[:120]}"
            )
        sys_prompt = (
            f"你是严格的{grade_label}数学试卷审题专家。请快速独立核对以下试卷的每一道题，重点排查：\n"
            "1. 题干条件是否缺失、歧义或自相矛盾；\n"
            "2. 答案与解析是否存在逻辑错误、隐性超纲或违背生活常识；\n"
            "3. 选择题是否存在多个正确选项或干扰项过于敷衍。\n"
            "只有发现**确实影响作答的致命问题（severity='fatal'）**时，才在该题给出可直接替换的合格新题 `replacement`（附 `verify_expr`）；\n"
            "如果全卷没有致命问题，返回 `{\"passed\": true, \"summary\": \"全卷通过审题核查\", \"issues\": []}`。只返回纯 JSON。"
        )
        user_msg = (
            f"允许大纲：{', '.join(allowed_keys)}\n待审试卷：\n" + "\n".join(paper_lines)
        )
        res = self.llm.complete_structured(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
            _CriticReviewPayload,
            tier=ModelTier.FAST,
            max_retries=0,
            temperature=0.1,
            max_tokens=2048,
            reasoning_effort="low",
        )
        if not res.ok or res.parsed is None:
            return notes

        review = res.parsed
        if review.summary:
            notes.append(f"审题总结：{review.summary}")
        for issue in review.issues:
            pos = issue.seq_no - 1
            if not (0 <= pos < len(verified_items)):
                continue
            if issue.severity.strip().lower() == "fatal" and issue.replacement is not None:
                rep = issue.replacement.model_copy(
                    update={"prompt": strip_leading_question_number(issue.replacement.prompt)}
                )
                if self._check_out_of_syllabus(rep, allowed_set) is not None:
                    notes.append(f"第 {issue.seq_no} 题审题替换题超纲，保留原题")
                    continue
                old_q = verified_items[pos][0]
                new_q, new_audit = self._verify_and_build_question(
                    draft=rep,
                    question_id=old_q.question_id,
                    seq_no=old_q.seq_no,
                    fallback_keys=target_keys,
                    source_doc_ids=source_doc_ids,
                )
                if new_q is not None:
                    new_audit.note = f"[审题替换] {issue.reason} -> {new_audit.note}"
                    verified_items[pos] = (new_q, new_audit, rep.common_pitfall)
                    notes.append(f"第 {issue.seq_no} 题发现问题（{issue.reason}），已由审题闭环替换为新题")
            elif issue.reason:
                notes.append(f"第 {issue.seq_no} 题审题提醒：{issue.reason}")
        return notes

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

        if knowledge_key == "03_乘法和除法":
            a, b = [(24, 6), (36, 4), (48, 8)][v]
            m1, m2 = [(14, 6), (23, 4), (18, 5)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=f"列竖式计算：{m1} × {m2} =",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=str(m1 * m2),
                    verify_expr=f"{m1} * {m2}",
                    reference_solution=f"{m1} × {m2} = {m1 * m2}。",
                    common_pitfall="个位相乘满十忘向前一位进位。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"美术社团有 {a} 支彩笔，平均分给 {b} 名同学，每名同学能分到多少支彩笔？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{a // b}支",
                    verify_expr=f"{a} / {b}",
                    require_unit="支",
                    reference_solution=f"{a} ÷ {b} = {a // b}（支）\n答：每名同学能分到 {a // b} 支彩笔。",
                    common_pitfall="平均分误用乘法，或漏写单位与答句。",
                ),
            ]

        if knowledge_key == "04_四则运算顺序与运算律":
            a, b, c = [(25, 4, 18), (12, 5, 36), (15, 6, 20)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.CHOICE,
                    prompt=f"计算 {c} + {a} × {b} 时，正确的计算结果是（ ）。 A. {(c + a) * b}  B. {c + a * b}  C. {a * b - c}",
                    max_score=10,
                    knowledge_keys=[knowledge_key],
                    exact_answer="B",
                    verify_expr=f"{c} + {a} * {b}",
                    reference_solution=f"混合运算先算乘法再算加法：{a} × {b} = {a * b}，{c} + {a * b} = {c + a * b}，选 B。",
                    common_pitfall="忘记“先乘除、后加减”，从左到右直接算成了加法。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=f"脱式计算：({c} + {a}) × {b} =",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=str((c + a) * b),
                    verify_expr=f"({c} + {a}) * {b}",
                    reference_solution=f"先算括号里 {c} + {a} = {c + a}，再算 {c + a} × {b} = {(c + a) * b}。",
                    common_pitfall="漏算括号，先乘后加导致结果错误。",
                ),
            ]

        if knowledge_key == "10_小数的意义与运算":
            a10, b10 = [(36, 25), (48, 17), (54, 28)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.CALCULATION,
                    prompt=f"计算：{a10 / 10:.1f} + {b10 / 10:.1f} =",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{(a10 + b10) / 10:g}",
                    verify_expr=f"{a10}/10 + {b10}/10",
                    reference_solution=f"小数点对齐相加得 {(a10 + b10) / 10:g}。",
                    common_pitfall="小数点未对齐或满十忘向整数部分进位。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"一本笔记本 {a10 / 10:.1f} 元，一支钢笔比笔记本贵 {b10 / 10:.1f} 元，买这支钢笔需要多少元？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{(a10 + b10) / 10:g}元",
                    verify_expr=f"{a10}/10 + {b10}/10",
                    require_unit="元",
                    reference_solution=f"{a10 / 10:.1f} + {b10 / 10:.1f} = {(a10 + b10) / 10:g}（元）\n答：买这支钢笔需要 {(a10 + b10) / 10:g} 元。",
                    common_pitfall="审题看成求两件总价，或漏写单位“元”。",
                ),
            ]

        if knowledge_key == "15_量与单位换算":
            m_val, cm_val = [(2, 35), (3, 40), (4, 15)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"{m_val} 米 {cm_val} 厘米 = （    ）厘米。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{m_val * 100 + cm_val}厘米",
                    verify_expr=f"{m_val} * 100 + {cm_val}",
                    require_unit="厘米",
                    reference_solution=f"1 米 = 100 厘米，{m_val} 米 = {m_val * 100} 厘米，加上 {cm_val} 厘米共 {m_val * 100 + cm_val} 厘米。",
                    common_pitfall="把 1 米 = 100 厘米误记成 1 米 = 10 厘米。",
                )
            ]

        if knowledge_key == "19_平面图形面积":
            l_val, w_val = [(12, 8), (15, 6), (14, 9)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.CHOICE,
                    prompt=f"一块长方形菜地长 {l_val} 米、宽 {w_val} 米，这块菜地的面积是（ ）。 A. {(l_val + w_val) * 2}平方米  B. {l_val * w_val}平方米  C. {l_val + w_val}平方米",
                    max_score=10,
                    knowledge_keys=[knowledge_key],
                    exact_answer="B",
                    verify_expr=f"{l_val} * {w_val}",
                    reference_solution=f"长方形面积 = 长 × 宽 = {l_val} × {w_val} = {l_val * w_val}（平方米），选 B。",
                    common_pitfall="把面积公式错算成周长公式 (长+宽)×2。",
                ),
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"教室前面有一块长方形黑板，长 {l_val} 分米、宽 {w_val} 分米，这块黑板的面积是多少平方分米？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{l_val * w_val}平方分米",
                    verify_expr=f"{l_val} * {w_val}",
                    require_unit="平方分米",
                    reference_solution=f"{l_val} × {w_val} = {l_val * w_val}（平方分米）\n答：黑板面积是 {l_val * w_val} 平方分米。",
                    common_pitfall="漏写“平方”二字写成长度单位分米。",
                ),
            ]

        if knowledge_key == "11_百分数与折扣":
            price, disc = [(200, 8), (150, 8), (300, 7)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"一件运动服原价 {price} 元，商场周年庆打 {disc} 折出售，现价是多少元？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{price * disc // 10}元",
                    verify_expr=f"{price} * {disc} / 10",
                    require_unit="元",
                    reference_solution=f"{disc} 折即原价的 {disc * 10}%：{price} × {disc * 10}% = {price * disc // 10}（元）。",
                    common_pitfall="把打八折误算成减去 80%。",
                )
            ]

        if knowledge_key == "13_用字母表示数与方程":
            k_val, b_val, x_ans = [(3, 5, 4), (4, 6, 5), (2, 9, 7)][v]
            rhs = k_val * x_ans + b_val
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"方程 {k_val}x + {b_val} = {rhs} 的解是 x = （    ）。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=str(x_ans),
                    verify_expr=f"({rhs} - {b_val}) / {k_val}",
                    reference_solution=f"两边同时减 {b_val} 得 {k_val}x = {rhs - b_val}，再除以 {k_val} 得 x = {x_ans}。",
                    common_pitfall="移项时忘记变号（把减写成加）。",
                )
            ]

        if knowledge_key == "20_圆的周长与面积":
            r_val = [3, 4, 5][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"一个圆形花坛的半径是 {r_val} 米，它的面积是（    ）平方米。（结果保留 π）",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{r_val * r_val}π平方米",
                    verify_expr=f"{r_val} * {r_val} * pi",
                    require_unit="平方米",
                    reference_solution=f"S = πr² = π × {r_val}² = {r_val * r_val}π（平方米）。",
                    common_pitfall="把 r² 错算成 2r。",
                )
            ]

        if knowledge_key == "24_数据统计与平均数":
            nums = [(86, 92, 95), (78, 84, 90), (88, 90, 95)][v]
            avg = sum(nums) // 3
            if sum(nums) % 3 != 0:
                nums = (85, 91, 94)
                avg = 90
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt=f"小宇三次数学小测成绩分别是 {nums[0]} 分、{nums[1]} 分和 {nums[2]} 分，他这三次测验的平均分是（    ）分。",
                    max_score=15,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{avg}分",
                    verify_expr=f"({nums[0]} + {nums[1]} + {nums[2]}) / 3",
                    require_unit="分",
                    reference_solution=f"({nums[0]} + {nums[1]} + {nums[2]}) ÷ 3 = {avg}（分）。",
                    common_pitfall="算出总分后忘记除以次数 3。",
                )
            ]

        if knowledge_key == "26_应用题常见数量关系":
            speed, hours = [(60, 3), (75, 4), (55, 4)][v]
            return [
                _DraftQuestion(
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt=f"一辆大巴车每小时行驶 {speed} 千米，照这样的速度行驶 {hours} 小时，一共行驶了多少千米？",
                    max_score=20,
                    knowledge_keys=[knowledge_key],
                    exact_answer=f"{speed * hours}千米",
                    verify_expr=f"{speed} * {hours}",
                    require_unit="千米",
                    reference_solution=f"路程 = 速度 × 时间 = {speed} × {hours} = {speed * hours}（千米）\n答：一共行驶了 {speed * hours} 千米。",
                    common_pitfall="路程、速度、时间关系式用反。",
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
