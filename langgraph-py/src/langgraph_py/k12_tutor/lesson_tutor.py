"""k12_tutor 分节互动讲课引擎（LessonTutor）。

核心能力：
1. 课表自动生成与目录清洗（`build_syllabus`）：
   - 归一化人教版 12 册文件名空格（兼容 `义务教育教科书 · 数学...` 与 `义务教育教科书·数学...`）；
   - 按 `breadcrumbs[1]` 单元聚类 + 按 `(unit, section)` 去重合并重复 `heading` 与 4 级子卡片（`做一做`/`阅读与理解`/表格）；
   - 过滤封面、目录、前言、后记、碎片例题标题及含 `参考答案`/`教师提示` 防剧透卡片，清晰区分正课节与练习节；
   - 自动通过 `knowledge_map` 挂载 30 课 `knowledge_keys`。
2. 5 步短节奏互动课（`teach_lesson`）：
   - 读取本节聚合卡片 + 对应概念库易错点，严格按年级大纲上限防超纲；
   - 输出 5 段互动讲义（目标与引入 / 课本拆解与图示 / 小老师找茬 / 隐藏答案过关微测 / 1 句记忆口诀），并落盘 `lesson_progress`。
3. 脚手架三阶提示（`give_hint`）：
   - Level 1（方向关键词）→ Level 2（画图/极简类比）→ Level 3（分步精讲 + 追一道极简确认题），Level 1/2 严格防剧透最终答案。
"""

from __future__ import annotations

from collections import OrderedDict
from enum import Enum
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from langgraph_py.doc_chunking import KnowledgeBaseManager

from .knowledge_map import (
    RENJIAO_UNIT_MAPPINGS,
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .llm import BaseK12LLM, MockK12LLM, ModelTier
from .math_verifier import detect_denominator_addition_mistake, parse_exact_math_value
from .paper_grader import CONCEPTS_KB_ID, DEFAULT_K12_KB_DIR, TEXTBOOK_KB_ID
from .store import K12StudyStore

_GRADE_CN = {1: "一年级", 2: "二年级", 3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}
_REF_PLACEHOLDER_RE = re.compile(r"\{\{REF:[^}]+\}\}")
_UNIT_HEADING_RE = re.compile(r"^\d+[\s.、]+.+")
_CHINESE_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")

# 封面/前言/目录/后记及防剧透黑名单关键词
_FRONT_MATTER_KEYWORDS = (
    "目录",
    "目 录",
    "亲爱的同学",
    "后记",
    "后 记",
    "义务教育教科书",
    "编者的话",
    "封面",
    "版权",
    "本册导引",
)
_SPOILER_KEYWORDS = ("参考答案", "教师提示", "教师用书", "标准答案", "答案解析")
_NOISE_SECTION_PREFIXES = (
    "看图写出",
    "看图计算",
    "看图列式",
    "完成下表",
    "读一遍",
    "做一遍",
    "填一填",
    "算一算",
    "比一比",
    "（1）",
    "（2）",
    "(1)",
    "(2)",
)
_SUBCARD_SECTION_TITLES = frozenset(
    {
        "阅读与理解",
        "分析与解答",
        "分析与画图",
        "回顾与反思",
        "知道了什么",
        "怎样解答",
        "解答正确吗",
        "解答合理吗",
        "解决什么问题",
        "应该怎样做",
        "成功了吗",
        "怎样拼呢",
        "拼得对吗",
        "要做什么",
        "怎样搭呢",
        "谁搭得高",
        "可能是什么",
        "猜得对不对",
        "学习表现",
        "方案一",
        "方案二",
        "活动1",
        "活动2",
        "数学游戏",
        "阅读资料",
        "做一做",
    }
)
_SPEAKER_BUBBLE_RE = re.compile(r"^小[\u4e00-\u9fff]{1,2}(?:这样[想算说做表示]|拼的|的解法)")
_UNIT_VALUE_FRAGMENT_RE = re.compile(
    r"^\d+(?:\.\d+)?\s*(?:元|角|分|厘米|分米|米|千米|毫米|克|千克|吨|平方)"
)
_EXERCISE_SECTION_RE = re.compile(r"^(?:练习[一二三四五六七八九十百0-9]+|整理和复习|总复习|做一做|复习)")
_ENRICHMENT_SECTION_RE = re.compile(r"^(?:你知道吗|数学广角|生活中的数学|成长小档案)")

# 人教版小学数学 1~6 年级上下册官方单元骨架：
# 结构：(canonical_unit_title, unit_title_markers, fallback_first_section_markers)
# - unit_title_markers：命中后切换至该单元并写入 `__unit_intro__`（用于修复扁平化/目录嵌套/跨单元嵌套 PDF 切分）；
# - fallback_first_section_markers：当 PDF 缺失单元封面标题时，用该单元首个正课小节标题触发切换并同时保留为正课小节。
_RENJIAO_TERM_UNITS: dict[tuple[int, str], list[tuple[str, tuple[str, ...], tuple[str, ...]]]] = {
    (1, "上册"): [
        ("1 准备课", ("准备课",), ()),
        ("2 位置", ("位置",), ()),
        ("3 5以内数的认识和加减法", ("5以内数的认识和加减法",), ()),
        ("4 认识图形（一）", ("认识图形(一)", "认识图形"), ()),
        ("5 6~10的认识和加减法", ("6~10的认识和加减法", "6-10的认识和加减法"), ()),
        ("6 11~20各数的认识", ("11~20各数的认识", "11-20各数的认识"), ()),
        ("7 认识钟表", ("认识钟表",), ()),
        ("8 20以内的进位加法", ("20以内的进位加法",), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (1, "下册"): [
        ("1 认识图形（二）", ("认识图形(二)", "认识图形"), ()),
        ("2 20以内的退位减法", ("20以内的退位减法",), ()),
        ("3 分类与整理", ("分类与整理",), ()),
        ("4 100以内数的认识", ("100以内数的认识",), ()),
        ("5 认识人民币", ("认识人民币",), ("简单的计算",)),
        ("6 100以内的加法和减法（一）", ("100以内的加法和减法(一)", "100以内的加法和减法"), ()),
        ("7 找规律", ("找规律",), ()),
        ("8 总复习", ("总复习",), ()),
    ],
    (2, "上册"): [
        ("1 长度单位", ("长度单位",), ()),
        ("2 100以内的加法和减法（二）", ("100以内的加法和减法(二)", "100以内的加法和减法"), ()),
        ("3 角的初步认识", ("角的初步认识",), ()),
        ("4 表内乘法（一）", ("表内乘法(一)",), ()),
        ("5 观察物体（一）", ("观察物体(一)", "观察物体"), ()),
        ("6 表内乘法（二）", ("表内乘法(二)",), ()),
        ("7 认识时间", ("认识时间",), ()),
        ("8 数学广角-搭配（一）", ("数学广角-搭配(一)", "搭配(一)"), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (2, "下册"): [
        ("1 数据收集和整理", ("数据收集和整理", "数据收集整理"), ()),
        ("2 表内除法（一）", ("表内除法(一)",), ()),
        ("3 图形的运动（一）", ("图形的运动(一)", "图形的运动"), ()),
        ("4 表内除法（二）", ("表内除法(二)",), ()),
        ("5 混合运算", ("混合运算",), ()),
        ("6 有余数的除法", ("有余数的除法",), ()),
        ("7 万以内数的认识", ("万以内数的认识",), ()),
        ("8 克和千克", ("克和千克",), ()),
        ("9 数学广角-推理", ("数学广角-推理", "推理"), ()),
        ("10 总复习", ("总复习",), ()),
    ],
    (3, "上册"): [
        ("1 时、分、秒", ("时、分、秒",), ()),
        ("2 万以内的加法和减法（一）", ("万以内的加法和减法(一)",), ()),
        ("3 测量", ("测量",), ()),
        ("4 万以内的加法和减法（二）", ("万以内的加法和减法(二)",), ()),
        ("5 倍的认识", ("倍的认识",), ()),
        ("6 多位数乘一位数", ("多位数乘一位数",), ()),
        ("7 长方形和正方形", ("长方形和正方形",), ()),
        ("8 分数的初步认识", ("分数的初步认识",), ()),
        ("9 数学广角-集合", ("数学广角-集合", "集合"), ()),
        ("10 总复习", ("总复习",), ()),
    ],
    (3, "下册"): [
        ("1 位置与方向（一）", ("位置与方向(一)", "位置与方向"), ()),
        ("2 除数是一位数的除法", ("除数是一位数的除法",), ()),
        ("3 复式统计表", ("复式统计表",), ()),
        ("4 两位数乘两位数", ("两位数乘两位数",), ()),
        ("5 面积", ("面积",), ()),
        ("6 年、月、日", ("年、月、日",), ()),
        ("7 小数的初步认识", ("小数的初步认识",), ()),
        ("8 数学广角-搭配（二）", ("数学广角-搭配(二)", "搭配(二)"), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (4, "上册"): [
        ("1 大数的认识", ("大数的认识",), ("亿以内数的认识",)),
        ("2 公顷和平方千米", ("公顷和平方千米",), ()),
        ("3 角的度量", ("角的度量",), ()),
        ("4 三位数乘两位数", ("三位数乘两位数",), ()),
        ("5 平行四边形和梯形", ("平行四边形和梯形",), ()),
        ("6 除数是两位数的除法", ("除数是两位数的除法",), ()),
        ("7 条形统计图", ("条形统计图",), ()),
        ("8 数学广角-优化", ("数学广角-优化", "优化"), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (4, "下册"): [
        ("1 四则运算", ("四则运算",), ("加、减法的意义和各部分间的关系",)),
        ("2 观察物体（二）", ("观察物体(二)", "观察物体"), ()),
        ("3 运算律", ("运算律",), ()),
        ("4 小数的意义和性质", ("小数的意义和性质",), ()),
        ("5 三角形", ("三角形",), ("三角形的特性",)),
        ("6 小数的加法和减法", ("小数的加法和减法",), ()),
        ("7 图形的运动（二）", ("图形的运动(二)",), ("轴对称",)),
        ("8 平均数与条形统计图", ("平均数与条形统计图",), ("平均数",)),
        ("9 数学广角-鸡兔同笼", ("数学广角-鸡兔同笼", "鸡兔同笼"), ()),
        ("10 总复习", ("总复习",), ()),
    ],
    (5, "上册"): [
        ("1 小数乘法", ("小数乘法",), ()),
        ("2 位置", ("位置",), ()),
        ("3 小数除法", ("小数除法",), ()),
        ("4 可能性", ("可能性",), ()),
        ("5 简易方程", ("简易方程",), ()),
        ("6 多边形的面积", ("多边形的面积",), ()),
        ("7 数学广角-植树问题", ("数学广角-植树问题", "植树问题"), ()),
        ("8 总复习", ("总复习",), ()),
    ],
    (5, "下册"): [
        ("1 观察物体（三）", ("观察物体(三)",), ()),
        ("2 因数和倍数", ("因数和倍数",), ()),
        ("3 长方体和正方体", ("长方体和正方体",), ()),
        ("4 分数的意义和性质", ("分数的意义和性质",), ()),
        ("5 图形的运动（三）", ("图形的运动(三)",), ()),
        ("6 分数的加法和减法", ("分数的加法和减法",), ()),
        ("7 折线统计图", ("折线统计图",), ()),
        ("8 数学广角-找次品", ("数学广角-找次品", "找次品"), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (6, "上册"): [
        ("1 分数乘法", ("分数乘法",), ()),
        ("2 位置与方向（二）", ("位置与方向(二)",), ()),
        ("3 分数除法", ("分数除法",), ()),
        ("4 比", ("比", "这叫作比的基本性质"), ("比的意义", "比的基本性质")),
        ("5 圆", ("圆",), ("圆的认识",)),
        ("6 百分数（一）", ("百分数(一)",), ()),
        ("7 扇形统计图", ("扇形统计图",), ()),
        ("8 数学广角-数与形", ("数学广角-数与形", "数与形"), ()),
        ("9 总复习", ("总复习",), ()),
    ],
    (6, "下册"): [
        ("1 负数", ("负数",), ()),
        ("2 百分数（二）", ("百分数(二)",), ()),
        ("3 圆柱与圆锥", ("圆柱与圆锥",), ()),
        ("4 比例", ("比例",), ()),
        ("5 数学广角-鸽巢问题", ("数学广角-鸽巢问题", "鸽巢问题"), ()),
        ("6 整理和复习", ("整理和复习",), ("数的认识", "数与代数")),
    ],
}

# 针对 30 课核心知识点的离线精选口诀与易错提醒（无 API 时也能保证高质量教学）
_OFFLINE_CHANTS: dict[str, str] = {
    "07_分数的意义与大小": "平均分是前提，分母表示分几份，分子表示取几份；同分母看分子，同分子分母越小反而越大！",
    "08_分数加减法": "同分母分数相加减，分母不变只算分子；最后别忘看一看，能约分的一定化成最简分数！",
    "16_时间与时刻": "时刻是钟面上的点，时间是走过的一段；经过时间等于结束减开始，不够减就借 1 时当 60 分！",
    "18_平面图形与周长": "周长就是绕图形外边走一圈：长方形 (长+宽)×2，正方形 边长×4，写完数值别忘带长度单位！",
    "19_平面图形面积": "周长看边框，面积看里面；长方形 长×宽，正方形 边长×边长，面积单位一定带“平方”！",
    "03_乘法和除法": "乘法想口诀，除法想平均分；有余数的除法记铁律：余数一定要比除数小！",
    "10_小数的意义与运算": "小数加减小数点对齐，小数乘法先按整数算再点小数点！",
    "13_用字母表示数与方程": "解方程先写“解”字，等号对齐；等式两边同加同减同乘同除，求出未知数再代入检验！",
    "20_圆的周长与面积": "圆周长 C=2πr 或 πd，圆面积 S=πr²；看清题目给的是半径还是直径再代公式！",
}

_OFFLINE_PITFALLS: dict[str, tuple[str, str]] = {
    "07_分数的意义与大小": (
        "把一块饼随便切成 4 块（大小不一样），小迷糊说其中 1 块就是 1/4。",
        "错在忘了“平均分”三个字！只有每一份大小完全相等，1 份才是 1/4。",
    ),
    "08_分数加减法": (
        "计算 1/8 + 3/8 时，小迷糊把分子分母一起加，写成了 4/16。",
        "错在把分母也相加了！分母 8 表示每一份的大小，合起来时每份大小不变，应得 4/8 = 1/2。",
    ),
    "18_平面图形与周长": (
        "长 6 厘米、宽 4 厘米的长方形，小迷糊只算了 6 + 4 = 10 厘米。",
        "错在只算了一条长和一条宽（半圈），长方形有两条长和两条宽，记得 ×2 得 20 厘米！",
    ),
    "16_时间与时刻": (
        "上午 8:40 开始上课，经过 40 分钟，小迷糊直接算 40+40=80，写成 8:80。",
        "错在忘了时间是 60 进制！满 60 分要向“时”进 1，8:80 应写作 9:20。",
    ),
}


class LessonKind(str, Enum):
    """课表小节类型（区分正课、练习与趣味拓展）。"""

    LECTURE = "lecture"          # 正课节
    EXERCISE = "exercise"        # 练习/复习节
    ENRICHMENT = "enrichment"    # 趣味拓展（如“你知道吗？”）


class LessonItem(BaseModel):
    """清洗与聚合后的单个可讲授课节。"""

    lesson_id: str
    grade: str
    semester: str
    subject: str = "数学"
    unit_index: int = Field(ge=1)
    unit_title: str
    section_index: int = Field(ge=1)
    section_title: str
    lesson_kind: LessonKind = LessonKind.LECTURE
    doc_ids: list[str] = Field(default_factory=list)
    knowledge_keys: list[str] = Field(default_factory=list)
    source_file: str = ""
    breadcrumbs_path: str = ""


class MicroQuizItem(BaseModel):
    """互动讲课第 4 步的过关微测题（学生视图默认隐藏答案）。"""

    question: str
    answer: str
    explanation: str = ""
    knowledge_key: str = ""


class CorePointCard(BaseModel):
    """课本核心拆解的单张知识点小卡片（避免大段文字堆砌）。"""

    title: str
    summary: str
    example: str = ""


class LessonTeachingPack(BaseModel):
    """5 步短节奏互动课讲义结构（支持结构化小卡片、可视化图示 spec 与真实课本原页）。"""

    lesson: LessonItem
    student_id: str
    step1_goal_and_hook: str
    step2_core_breakdown: str
    step3_spot_the_mistake: str
    step4_micro_quiz: list[MicroQuizItem] = Field(default_factory=list)
    step5_memory_chant: str
    allowed_knowledge_keys: list[str] = Field(default_factory=list)
    evidence_paths: list[str] = Field(default_factory=list)
    # 富媒体可视化增强字段（完全向后兼容）
    core_points: list[CorePointCard] = Field(default_factory=list)
    mistake_case: str = ""
    mistake_fix: str = ""
    visual_diagram: dict[str, Any] = Field(default_factory=dict)
    source_file_id: str = ""
    textbook_pages: list[int] = Field(default_factory=list)

    def to_markdown(self, *, show_answers: bool = False) -> str:
        """导出 5 步互动课 Markdown 讲义（默认隐藏微测答案，防剧透）。"""
        k_tags = "、".join(f"`{k}`" for k in self.lesson.knowledge_keys) or "综合"
        lines = [
            f"# 📘 互动微课：{self.lesson.unit_title} · {self.lesson.section_title}",
            "",
            f"> **学段**：{self.lesson.grade}{self.lesson.semester} · {self.lesson.subject} ｜ "
            f"**课节 ID**：`{self.lesson.lesson_id}` ｜ **关联知识点**：{k_tags}",
            "",
            "## ① 今日小目标与生活引入",
            self.step1_goal_and_hook,
            "",
            "## ② 课本核心拆解（带图示与出处）",
            self.step2_core_breakdown,
            "",
            "## ③ 小老师找茬（避坑必看）",
            self.step3_spot_the_mistake,
            "",
            "## ④ 过关微测（试一试）",
        ]
        for idx, q in enumerate(self.step4_micro_quiz, start=1):
            lines.append(f"{idx}. {q.question}")
            if show_answers:
                lines.append(f"   - **参考答案**：`{q.answer}`（{q.explanation}）")
        if not show_answers and self.step4_micro_quiz:
            lines.append("\n> 💡 *答案已隐藏：请先自己动笔作答；卡壳时可以要 Level 1 / 2 / 3 脚手架提示！*")

        lines.extend(
            [
                "",
                "## ⑤ 1 句记忆口诀",
                f"> 🎯 **{self.step5_memory_chant}**",
            ]
        )
        if self.evidence_paths:
            lines.append(f"\n**📖 本节教材与概念出处**：{'；'.join(self.evidence_paths[:4])}")
        return "\n".join(lines)


class HintResponse(BaseModel):
    """脚手架三阶提示输出（Level 1/2 严禁直接泄题给答案）。"""

    hint_level: int = Field(ge=1, le=3)
    hint_title: str
    hint_content: str
    follow_up_check: str = ""
    reveals_final_answer: bool = False


class _LLMLessonPayload(BaseModel):
    step1_goal_and_hook: str
    step2_core_breakdown: str
    core_points: list[CorePointCard] = Field(default_factory=list)
    step3_spot_the_mistake: str
    mistake_case: str = ""
    mistake_fix: str = ""
    step4_micro_quiz: list[MicroQuizItem] = Field(default_factory=list)
    step5_memory_chant: str
    visual_diagram: dict[str, Any] = Field(default_factory=dict)


class _LLMHintPayload(BaseModel):
    hint_title: str
    hint_content: str
    follow_up_check: str = ""


def _normalize_filename(name: str) -> str:
    """归一化课本文件名：去掉 `·` 两侧及多余空格，兼容上册/下册命名差异。"""
    return re.sub(r"\s+", "", (name or "").replace("·", "·")).lower()


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    t = text or ""
    return any(kw in t for kw in keywords)


def _clean_doc_text(raw: str) -> str:
    """清理 `{{REF:...}}` 占位符并过滤含防剧透关键词的行。"""
    cleaned = _REF_PLACEHOLDER_RE.sub("", raw or "")
    kept_lines: list[str] = []
    for line in cleaned.splitlines():
        s = line.strip()
        if not s:
            continue
        if _contains_any(s, _SPOILER_KEYWORDS):
            continue
        kept_lines.append(s)
    return "\n".join(kept_lines).strip()


def _norm_unit_key(title: str) -> str:
    """将单元/小节标题归一化为便于匹配人教版单元骨架的键。"""
    s = (title or "").strip()
    s = re.sub(r"^\d+[\s.、]+", "", s)
    s = s.replace("（", "(").replace("）", ")").replace("—", "-").replace("--", "-")
    s = re.sub(r"\s+", "", s)
    return s.rstrip("。！？?!:：")


def _is_toc_heading(title: str) -> bool:
    return re.sub(r"\s+", "", title or "") == "目录"


def _is_cover_or_back_matter(title: str) -> bool:
    ns = re.sub(r"\s+", "", title or "")
    if not ns:
        return True
    if ns in ("数学", "后记", "亲爱的同学：", "亲爱的同学", "编者的话", "本册导引"):
        return True
    if any(k in ns for k in ("义务教育教科书", "附页", "版权", "封面")):
        return True
    return bool(re.match(r"^[一二三四五六]年级[上下]册$", ns))


def _is_valid_unit_title(title: str) -> bool:
    t = (title or "").strip()
    if not t or _contains_any(t, _FRONT_MATTER_KEYWORDS) or _contains_any(t, _SPOILER_KEYWORDS):
        return False
    if not _CHINESE_CHAR_RE.search(t):
        return False
    # 人教版单元标题以数字编号开头（如 `8 分数的初步认识`、`1 时、分、秒`），过滤纯例题句/长句
    if not _UNIT_HEADING_RE.match(t):
        return False
    if any(p in t for p in ("？", "?", "。", "完成下表", "元", "厘米")):
        return False
    return len(t) <= 28


def _classify_section(title: str) -> LessonKind | None:
    """判断小节标题是正课、练习还是碎片噪音（返回 None 表示应归并到上一节或过滤）。"""
    t = (title or "").strip()
    if not t:
        return None
    if _contains_any(t, _FRONT_MATTER_KEYWORDS) or _contains_any(t, _SPOILER_KEYWORDS):
        return None
    if not _CHINESE_CHAR_RE.search(t):
        return None
    if _ENRICHMENT_SECTION_RE.match(t):
        return LessonKind.ENRICHMENT
    if any(t.startswith(p) for p in _NOISE_SECTION_PREFIXES):
        return None
    if t.startswith("◎") or t.endswith(("：", ":")):
        return None
    # 过滤带句子/问句/等式/填空占位符的 OCR 例题与习题碎片
    if any(ch in t for ch in ("。", "？", "?", "=", "（ ）", "()", "____")):
        return None
    if _SPEAKER_BUBBLE_RE.match(t):
        return None
    ns = re.sub(r"\s+", "", t).rstrip("。！？?!:：")
    if ns in _SUBCARD_SECTION_TITLES:
        return None
    if re.match(r"^(?:附页|第?\d+\s*页|（\d+）|\(\d+\))", t):
        return None
    if _UNIT_VALUE_FRAGMENT_RE.match(t):
        return None
    if re.match(r"^\d+\s+.*(?:看图|计算|填空|涂色|连一连|完成|摆一摆|猜数|按要求|按规律|先填|先说|小马|整理)", t):
        return None
    if _EXERCISE_SECTION_RE.match(t):
        return LessonKind.EXERCISE
    if len(t) > 26:
        return None
    return LessonKind.LECTURE


def _build_visual_diagram_spec(lesson: LessonItem, textbook_text: str = "") -> dict[str, Any]:
    """根据当前课节知识点与教材文本，自动生成前端可直接渲染的高清矢量 SVG 图解规格。"""
    keys = set(lesson.knowledge_keys)
    title_all = f"{lesson.unit_title} {lesson.section_title}"

    # 1) 分数（切饼 + 分数条双图）
    if "08_分数加减法" in keys or "简单计算" in title_all:
        return {
            "kind": "fraction_add",
            "title": "分西瓜图示：同分母分数相加",
            "denominator": 8,
            "part_a": 1,
            "part_b": 3,
            "label_a": "哥哥吃 1/8",
            "label_b": "弟弟吃 3/8",
            "caption": "每一份大小（分母 8）不变，只把份数（1+3=4）合起来 → 4/8 = 1/2",
        }
    if "07_分数的意义与大小" in keys or "分数" in title_all or "几分之" in title_all:
        den = 2 if "一半" in textbook_text else 4
        filled = 1 if "几分之一" in title_all else 2
        return {
            "kind": "fraction_pie",
            "title": f"平均分图示：认识 {filled}/{den}",
            "denominator": den,
            "filled": filled,
            "caption": f"平均分成 {den} 等份（分母={den}），涂色其中 {filled} 份（分子={filled}）→ 写作 {filled}/{den}",
        }

    # 2) 万以内加减法（竖式数位进位板）
    if "02_加法和减法" in keys or "加" in title_all or "减" in title_all:
        # 尽量抓取课本里出现的三位数/两位数加法算式
        m = re.search(r"(\d{2,3})\s*[+＋]\s*(\d{2,3})", textbook_text)
        a, b = (int(m.group(1)), int(m.group(2))) if m else (380, 550)
        return {
            "kind": "place_value_add",
            "title": f"数位对齐竖式演示：{a} + {b} = {a + b}",
            "a": a,
            "b": b,
            "op": "+",
            "result": a + b,
            "caption": "相同数位对齐，从个位算起；哪一位相加满 10，就向前一位进 1！",
        }

    # 3) 测量 / 单位换算（高仿真毫米/厘米直尺图）
    if "15_量与单位换算" in keys or any(k in title_all for k in ("测量", "毫米", "厘米", "分米", "千米")):
        return {
            "kind": "ruler",
            "title": "直尺放大镜：1 厘米 = 10 毫米",
            "max_cm": 5,
            "highlight_mm": 26,
            "label": "铅笔长 2 厘米 6 毫米 = 26 毫米",
            "caption": "直尺上每 1 大格是 1 厘米，里面细分成 10 个小格，每 1 小格就是 1 毫米！",
        }

    # 4) 时间与时刻（钟面 + 经过时间扇形）
    if "16_时间与时刻" in keys or any(k in title_all for k in ("时、分、秒", "时间", "钟表")):
        return {
            "kind": "clock",
            "title": "钟面图解：1 时 = 60 分，1 分 = 60 秒",
            "start_hour": 8,
            "start_min": 15,
            "duration_min": 25,
            "caption": "8:15 开始，经过 25 分钟 → 8:40 结束（分针走 5 大格 = 25 小格）",
        }

    # 5) 平面图形与周长 / 面积（带标注彩色几何图）
    if "18_平面图形与周长" in keys or "19_平面图形面积" in keys or any(k in title_all for k in ("长方形", "正方形", "周长", "面积")):
        is_area = "19_平面图形面积" in keys and "18_平面图形与周长" not in keys
        return {
            "kind": "geometry_rect",
            "title": "面积网格图解：长 × 宽" if is_area else "周长绕圈图解：(长 + 宽) × 2",
            "length": 6,
            "width": 4,
            "unit": "厘米",
            "show_grid": is_area,
            "caption": (
                "每排摆 6 个 1 平方厘米小正方形，摆 4 排 → 6 × 4 = 24 平方厘米"
                if is_area
                else "沿着外边框走一整圈：长 6 + 宽 4 + 长 6 + 宽 4 = (6 + 4) × 2 = 20 厘米"
            ),
        }

    # 6) 倍的认识 / 乘除法（彩色线段图）
    if "03_乘法和除法" in keys or "倍" in title_all or "乘" in title_all or "除" in title_all:
        return {
            "kind": "tape_model",
            "title": "彩色线段图：看懂“几倍”与平均分",
            "base_label": "红花（1 份）",
            "base_val": 4,
            "multiplier": 3,
            "multi_label": "黄花（3 倍）",
            "caption": "把 1 份画成 1 小段，3 倍就是画 3 段同样长的线段 → 4 × 3 = 12 朵！",
        }

    # 7) 通用 3 步思维导图
    return {
        "kind": "concept_flow",
        "title": f"三步攻克《{lesson.section_title}》",
        "steps": [
            {"icon": "👀", "label": "① 圈条件", "desc": "标出关键数字与单位"},
            {"icon": "✏️", "label": "② 巧列式", "desc": "画图理清数量关系"},
            {"icon": "✅", "label": "③ 细验算", "desc": "核对约分、单位与答句"},
        ],
        "caption": "记住三步解题法，每一道基础题都能稳稳拿满分！",
    }


def _split_mistake_text(raw: str) -> tuple[str, str]:
    """从整段找茬文本中尽量拆分出 (错例现场, 纠错揭秘)。"""
    text = (raw or "").strip()
    if not text:
        return "", ""
    m_fix = re.split(r"(?:纠错(?:揭秘|解析|秘诀)?|正确(?:做法|示范|解法)|怎么改|名师点拨)\s*[:：]", text, maxsplit=1)
    if len(m_fix) == 2:
        case_part = re.sub(r"^[-*\s]*(?:\*\*)?(?:错例(?:现场)?|小迷糊(?:错例)?|常见错例)(?:\*\*)?\s*[:：]?\s*", "", m_fix[0]).strip()
        fix_part = m_fix[1].strip()
        return case_part, fix_part
    return text, ""


def _parse_core_points_fallback(step2_text: str, lesson: LessonItem) -> list[CorePointCard]:
    """当 LLM 未显式返回 core_points 时，自动把 `1. xxx 2. xxx` 拆分成清爽卡片列表。"""
    text = (step2_text or "").strip()
    if not text:
        return []
    # 尝试按 `1.` / `2.` / `3.` 或 `①` / `②` 切分
    chunks = re.split(r"(?:^|\n|\s+)(?=(?:\d+[.、]|[①②③④])\s*[^0-9])", text)
    cards: list[CorePointCard] = []
    for ch in chunks:
        s = ch.strip()
        if len(s) < 6:
            continue
        m = re.match(r"^(?:\d+[.、]|[①②③④])\s*\*{0,2}([^：:\n]{2,18})\*{0,2}\s*[:：]\s*(.+)$", s, re.S)
        if m:
            cards.append(CorePointCard(title=m.group(1).strip(), summary=m.group(2).strip()))
        elif len(cards) < 3:
            cards.append(CorePointCard(title=f"核心要点 {len(cards) + 1}", summary=s))
    return cards[:4] if len(cards) >= 2 else []


class LessonTutor:
    """中小学一节一节互动讲课与三阶脚手架提示引擎。"""

    def __init__(
        self,
        *,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        kb_manager: KnowledgeBaseManager | None = None,
        llm: BaseK12LLM | None = None,
        store: K12StudyStore | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.kb_manager = kb_manager
        self.llm = llm
        self.store = store
        self.knowledge_map = knowledge_map or get_default_knowledge_map()
        self._cache_lock = threading.RLock()
        self._syllabus_cache: dict[tuple[int, str, str, bool, float], list[LessonItem]] = {}
        self._pack_cache: OrderedDict[str, LessonTeachingPack] = OrderedDict()
        self._pack_cache_max = 128
        self._prefetching_keys: set[str] = set()

    def _meta_db_mtime(self) -> float:
        meta_db = self.kb_dir / "kb_meta.db"
        try:
            return meta_db.stat().st_mtime if meta_db.exists() else 0.0
        except OSError:
            return 0.0

    def _lesson_cache_key(self, lesson: LessonItem) -> tuple[str, str]:
        gen_mode = "llm_v2" if self.llm is not None else "offline_v2"
        key = f"math|{lesson.lesson_id}|{gen_mode}|{len(lesson.doc_ids)}"
        return key, gen_mode

    def _can_use_pack_cache(self) -> bool:
        return not isinstance(self.llm, MockK12LLM)

    def _get_cached_pack(self, cache_key: str) -> LessonTeachingPack | None:
        with self._cache_lock:
            hit = self._pack_cache.get(cache_key)
            if hit is not None:
                self._pack_cache.move_to_end(cache_key)
                return hit
        if self.store is not None:
            raw = self.store.get_cached_lesson_pack(cache_key)
            if raw is not None:
                try:
                    loaded = LessonTeachingPack.model_validate(raw)
                    with self._cache_lock:
                        self._pack_cache[cache_key] = loaded
                        self._pack_cache.move_to_end(cache_key)
                        while len(self._pack_cache) > self._pack_cache_max:
                            self._pack_cache.popitem(last=False)
                    return loaded
                except Exception:
                    return None
        return None

    def _put_cached_pack(self, cache_key: str, gen_mode: str, pack: LessonTeachingPack) -> None:
        with self._cache_lock:
            self._pack_cache[cache_key] = pack
            self._pack_cache.move_to_end(cache_key)
            while len(self._pack_cache) > self._pack_cache_max:
                self._pack_cache.popitem(last=False)
        if self.store is not None:
            try:
                self.store.save_cached_lesson_pack(
                    cache_key,
                    lesson_id=pack.lesson.lesson_id,
                    subject=pack.lesson.subject,
                    grade=pack.lesson.grade,
                    semester=pack.lesson.semester,
                    generator_mode=gen_mode,
                    pack_payload=pack.model_dump(mode="json"),
                )
            except Exception:
                pass

    def is_lesson_cached(self, lesson: LessonItem) -> bool:
        if not self._can_use_pack_cache():
            return False
        cache_key, _ = self._lesson_cache_key(lesson)
        with self._cache_lock:
            if cache_key in self._pack_cache:
                return True
        if self.store is not None:
            return self.store.get_cached_lesson_pack(cache_key) is not None
        return False

    # ------------------------------------------------------------------
    # 1. 课表自动生成与目录清洗（build_syllabus）
    # ------------------------------------------------------------------
    def build_syllabus(
        self,
        grade: str | int,
        semester: str = "上册",
        subject: str = "数学",
        *,
        include_exercises: bool = True,
        unit_filter: str | None = None,
    ) -> list[LessonItem]:
        """按年级与学期从 `k12_primary_math_renjiao` 生成干净、去重、带知识点锚点的课表（带内存缓存）。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        grade_cn = _GRADE_CN[g_num]
        cache_key = (g_num, sem, subject, bool(include_exercises), self._meta_db_mtime())

        with self._cache_lock:
            cached = self._syllabus_cache.get(cache_key)

        if cached is None:
            target_token = _normalize_filename(f"{subject}{grade_cn}{sem}")
            lessons: list[LessonItem] = []

            meta_db = self.kb_dir / "kb_meta.db"
            if meta_db.exists():
                lessons = self._build_syllabus_from_meta_db(
                    meta_db=meta_db,
                    g_num=g_num,
                    grade_cn=grade_cn,
                    sem=sem,
                    subject=subject,
                    target_token=target_token,
                    include_exercises=include_exercises,
                    unit_filter=None,
                )

            # 兜底：若某分册 PDF（如低年级纯扫描版）未切出编号单元，用人教版大纲映射 + 概念卡生成课表
            if not lessons:
                lessons = self._build_fallback_syllabus(
                    g_num=g_num,
                    grade_cn=grade_cn,
                    sem=sem,
                    subject=subject,
                    unit_filter=None,
                )

            with self._cache_lock:
                self._syllabus_cache[cache_key] = lessons
            cached = lessons

        if unit_filter:
            return [item for item in cached if unit_filter in item.unit_title]
        return list(cached)

    def _build_syllabus_from_meta_db(
        self,
        *,
        meta_db: Path,
        g_num: int,
        grade_cn: str,
        sem: str,
        subject: str,
        target_token: str,
        include_exercises: bool,
        unit_filter: str | None,
    ) -> list[LessonItem]:
        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            files = conn.execute(
                "SELECT file_id, file_name FROM kb_files WHERE kb_id = ?",
                (TEXTBOOK_KB_ID,),
            ).fetchall()
            matched_file = None
            for f in files:
                if target_token in _normalize_filename(f["file_name"]):
                    matched_file = f
                    break
            if matched_file is None:
                return []

            rows = conn.execute(
                """
                SELECT doc_id, node_type, doc_json
                FROM kb_documents
                WHERE file_id = ?
                ORDER BY rowid ASC
                """,
                (matched_file["file_id"],),
            ).fetchall()

            # 优先使用人教版学期单元骨架做单调顺序切分，兼容：
            # 1) 扁平 2 级目录（如 四年级下册 全部小节平铺在 bc[1]）；
            # 2) 目录嵌套型（如 1~2 年级、3 下 U1、4 上 U1 被挂在 `目 录` 下）；
            # 3) 跨单元嵌套型（如 4 上 U4/U6~U9、6 上 U4~U9、6 下 U5~U6 被挂在上一单元 bc[2] 下）。
            term_spec = _RENJIAO_TERM_UNITS.get((g_num, sem)) if subject == "数学" else None
            units_order: OrderedDict[str, OrderedDict[str, dict[str, Any]]] = OrderedDict()

            def _add_unit_intro(u_bucket: OrderedDict[str, dict[str, Any]], doc_id: str, path: str, text: str) -> None:
                entry = u_bucket.setdefault(
                    "__unit_intro__",
                    {"kind": LessonKind.LECTURE, "doc_ids": [], "path": path, "has_content": False},
                )
                if doc_id not in entry["doc_ids"]:
                    entry["doc_ids"].append(doc_id)
                if _clean_doc_text(text):
                    entry["has_content"] = True

            def _add_section_doc(
                u_bucket: OrderedDict[str, dict[str, Any]],
                sec_title: str,
                doc_id: str,
                path: str,
                text: str,
            ) -> None:
                kind = _classify_section(sec_title)
                if kind is None:
                    # 碎片标题 / 子卡片（做一做、阅读与理解等）若含正文，归并到本单元上一节而不是污染课表
                    if u_bucket and text.strip():
                        last_key = next(reversed(u_bucket))
                        if doc_id not in u_bucket[last_key]["doc_ids"]:
                            u_bucket[last_key]["doc_ids"].append(doc_id)
                        if last_key == "__unit_intro__" and _clean_doc_text(text):
                            u_bucket[last_key]["has_content"] = True
                    return

                if not include_exercises and kind == LessonKind.EXERCISE:
                    return

                entry = u_bucket.setdefault(
                    sec_title,
                    {"kind": kind, "doc_ids": [], "path": path},
                )
                if doc_id not in entry["doc_ids"]:
                    entry["doc_ids"].append(doc_id)

            if term_spec:
                cur_unit_idx = -1

                def _ensure_unit(idx: int) -> OrderedDict[str, dict[str, Any]]:
                    return units_order.setdefault(term_spec[idx][0], OrderedDict())

                def _match_next_unit(heading: str, *, allow_explicit_jump: bool = False) -> tuple[int, bool] | None:
                    nh = _norm_unit_key(heading)
                    if not nh:
                        return None
                    nxt = cur_unit_idx + 1
                    if nxt < len(term_spec):
                        _, unit_ms, sec_ms = term_spec[nxt]
                        if nh in unit_ms:
                            return (nxt, False)
                        if nh in sec_ms:
                            return (nxt, True)
                    if allow_explicit_jump:
                        # 仅当标题携带明确单元序号（如 partial DB 中的 `8 分数的初步认识`）时允许跨单元跳跃
                        m_num = re.match(r"^(\d+)\s+(.+)$", (heading or "").strip())
                        if m_num:
                            explicit_num = int(m_num.group(1))
                            for idx in range(max(0, cur_unit_idx + 1), len(term_spec)):
                                u_title, unit_ms, _ = term_spec[idx]
                                if u_title.startswith(f"{explicit_num} ") and nh in unit_ms:
                                    return (idx, False)
                    return None

                def _is_cur_unit_banner(heading: str) -> bool:
                    if cur_unit_idx < 0:
                        return False
                    return _norm_unit_key(heading) in term_spec[cur_unit_idx][1]

                for r in rows:
                    doc = json.loads(r["doc_json"])
                    bc: list[str] = [str(x).strip() for x in (doc.get("breadcrumbs") or []) if str(x).strip()]
                    content = str(doc.get("content") or "")
                    if len(bc) < 2:
                        continue
                    if _is_cover_or_back_matter(bc[1]):
                        continue
                    if _contains_any(" ".join(bc), _SPOILER_KEYWORDS):
                        continue

                    doc_id = r["doc_id"]
                    path = " / ".join(bc[:3])

                    # 情况 A：挂在 `目 录` 下的正文（1~2 年级全书、3 下第 1 单元、4 上第 1 单元）
                    if _is_toc_heading(bc[1]):
                        if len(bc) == 2:
                            continue
                        h = bc[2]
                        matched = _match_next_unit(h)
                        if matched is not None:
                            cur_unit_idx, is_sec = matched
                            ub = _ensure_unit(cur_unit_idx)
                            if is_sec:
                                _add_section_doc(ub, h, doc_id, path, content)
                            else:
                                _add_unit_intro(ub, doc_id, path, content)
                            continue
                        if cur_unit_idx < 0:
                            # 过滤目录页跨列残留卡片（含“总复习/整理和复习”及页码）与页眉例句碎片
                            clean_c = _clean_doc_text(content)
                            if any(k in clean_c for k in ("总复习", "整理和复习")) and re.search(r"\b\d{2}\b", clean_c):
                                continue
                            if _SPEAKER_BUBBLE_RE.match(h):
                                continue
                            # 如 3 下第 1 单元未出现显式单元标题，直接归入第 1 单元导学课
                            cur_unit_idx = 0
                            ub = _ensure_unit(cur_unit_idx)
                            _add_unit_intro(ub, doc_id, path, content)
                            continue
                        ub = _ensure_unit(cur_unit_idx)
                        if _is_cur_unit_banner(h) and not any(k != "__unit_intro__" for k in ub):
                            _add_unit_intro(ub, doc_id, path, content)
                        else:
                            _add_section_doc(ub, h, doc_id, path, content)
                        continue

                    # 情况 B：bc[1] 命中下一单元边界
                    m1 = _match_next_unit(bc[1], allow_explicit_jump=True)
                    if m1 is not None:
                        cur_unit_idx, is_sec = m1
                        ub = _ensure_unit(cur_unit_idx)
                        if len(bc) >= 3:
                            m2 = _match_next_unit(bc[2])
                            if m2 is not None:
                                cur_unit_idx, is_sec2 = m2
                                ub = _ensure_unit(cur_unit_idx)
                                if is_sec2:
                                    _add_section_doc(ub, bc[2], doc_id, path, content)
                                else:
                                    _add_unit_intro(ub, doc_id, path, content)
                            else:
                                _add_section_doc(ub, bc[2], doc_id, path, content)
                        else:
                            if is_sec:
                                _add_section_doc(ub, bc[1], doc_id, path, content)
                            else:
                                _add_unit_intro(ub, doc_id, path, content)
                        continue

                    if cur_unit_idx < 0:
                        continue

                    # 情况 C：扁平 2 级目录（如四年级下册）
                    if len(bc) == 2:
                        ub = _ensure_unit(cur_unit_idx)
                        if _is_cur_unit_banner(bc[1]):
                            # 若该单元首节已先出现（如四年级下册“轴对称”后紧跟单元横幅“图形的运动（二）”），并入当前节避免丢正文
                            non_intro_keys = [k for k in ub if k != "__unit_intro__"]
                            if non_intro_keys:
                                last_sec = non_intro_keys[-1]
                                if doc_id not in ub[last_sec]["doc_ids"]:
                                    ub[last_sec]["doc_ids"].append(doc_id)
                            else:
                                _add_unit_intro(ub, doc_id, path, content)
                        else:
                            _add_section_doc(ub, bc[1], doc_id, path, content)
                        continue

                    # 情况 D：3/4 级目录（bc[1] 为当前单元，bc[2] 可能是本单元小节，也可能是被吞并的下一单元）
                    m2 = _match_next_unit(bc[2])
                    if m2 is not None:
                        cur_unit_idx, is_sec2 = m2
                        ub = _ensure_unit(cur_unit_idx)
                        if is_sec2:
                            _add_section_doc(ub, bc[2], doc_id, path, content)
                        else:
                            _add_unit_intro(ub, doc_id, path, content)
                    else:
                        ub = _ensure_unit(cur_unit_idx)
                        if not _is_cur_unit_banner(bc[1]) and _is_cur_unit_banner(bc[2]):
                            # 被上一单元吞并的单元后续子卡片（如 `('3 分数除法', '6 百分数（一）', '做一做')`）归入本单元开篇正课
                            _add_unit_intro(ub, doc_id, path, content)
                        else:
                            _add_section_doc(ub, bc[2], doc_id, path, content)
            else:
                # 通用兜底路径（非人教版数学或自定义知识库）：按编号 bc[1] 单元聚类
                for r in rows:
                    doc = json.loads(r["doc_json"])
                    bc = [str(x).strip() for x in (doc.get("breadcrumbs") or []) if str(x).strip()]
                    content = str(doc.get("content") or "")
                    if len(bc) < 2:
                        continue
                    unit_title = bc[1]
                    if not _is_valid_unit_title(unit_title):
                        continue
                    if _contains_any(" ".join(bc), _SPOILER_KEYWORDS):
                        continue
                    unit_bucket = units_order.setdefault(unit_title, OrderedDict())
                    if len(bc) == 2:
                        _add_unit_intro(unit_bucket, r["doc_id"], " / ".join(bc), content)
                        continue
                    _add_section_doc(unit_bucket, bc[2], r["doc_id"], " / ".join(bc[:3]), content)

            sem_code = "up" if sem == "上册" else "dn"
            lessons: list[LessonItem] = []
            for u_idx, (unit_title, sec_map) in enumerate(units_order.items(), start=1):
                if unit_filter and unit_filter not in unit_title:
                    continue
                unit_intro = sec_map.pop("__unit_intro__", None)
                k_keys = self.knowledge_map.map_unit_to_knowledge_keys(g_num, sem, unit_title)

                # 当整单元没有子节、或没有正课子节、或首节不是正课且单元导学含实质正文时，保留单元开篇正课
                ordered_secs: list[tuple[str, dict[str, Any]]] = []
                if unit_intro is not None:
                    has_lecture = any(v["kind"] == LessonKind.LECTURE for v in sec_map.values())
                    first_kind = next(iter(sec_map.values()))["kind"] if sec_map else None
                    should_keep_intro = (
                        not sec_map
                        or (unit_intro.get("has_content") and (not has_lecture or first_kind != LessonKind.LECTURE))
                    )
                    if should_keep_intro:
                        clean_ut = re.sub(r"^\d+[\s.、]*", "", unit_title) or unit_title
                        ordered_secs.append((clean_ut, unit_intro))
                ordered_secs.extend(sec_map.items())

                for s_idx, (sec_title, info) in enumerate(ordered_secs, start=1):
                    lessons.append(
                        LessonItem(
                            lesson_id=f"g{g_num}_{sem_code}_u{u_idx:02d}_s{s_idx:02d}",
                            grade=f"小学{grade_cn}",
                            semester=sem,
                            subject=subject,
                            unit_index=u_idx,
                            unit_title=unit_title,
                            section_index=s_idx,
                            section_title=sec_title,
                            lesson_kind=info["kind"],
                            doc_ids=list(dict.fromkeys(info["doc_ids"])),
                            knowledge_keys=k_keys,
                            source_file=matched_file["file_name"],
                            breadcrumbs_path=info["path"],
                        )
                    )
            return lessons
        finally:
            conn.close()

    def _build_fallback_syllabus(
        self,
        *,
        g_num: int,
        grade_cn: str,
        sem: str,
        subject: str,
        unit_filter: str | None,
    ) -> list[LessonItem]:
        sem_code = "up" if sem == "上册" else "dn"
        term_units = [
            (kw, keys) for m_g, m_s, kw, keys in RENJIAO_UNIT_MAPPINGS if m_g == g_num and m_s == sem
        ]
        lessons: list[LessonItem] = []
        for idx, (kw, keys) in enumerate(term_units, start=1):
            unit_title = f"{idx} {kw}"
            if unit_filter and unit_filter not in unit_title:
                continue
            lessons.append(
                LessonItem(
                    lesson_id=f"g{g_num}_{sem_code}_u{idx:02d}_s01",
                    grade=f"小学{grade_cn}",
                    semester=sem,
                    subject=subject,
                    unit_index=idx,
                    unit_title=unit_title,
                    section_index=1,
                    section_title=kw,
                    lesson_kind=LessonKind.LECTURE,
                    doc_ids=[],
                    knowledge_keys=list(keys),
                    source_file=f"人教版{subject}{grade_cn}{sem}（概念卡大纲映射）",
                    breadcrumbs_path=f"{subject}·{grade_cn}{sem} / {unit_title}",
                )
            )
        return lessons

    # ------------------------------------------------------------------
    # 2. 5 步短节奏互动讲课（teach_lesson）
    # ------------------------------------------------------------------
    def _load_lesson_materials(self, lesson: LessonItem) -> tuple[str, str, list[str], str]:
        """从 `kb_meta.db` 读取本节聚合教材原文 + 对应概念卡易错点 + 所属课本 `file_id`。"""
        meta_db = self.kb_dir / "kb_meta.db"
        if not meta_db.exists():
            return "", "", ([lesson.breadcrumbs_path] if lesson.breadcrumbs_path else []), ""

        textbook_blocks: list[str] = []
        concept_blocks: list[str] = []
        paths: list[str] = []
        source_file_id = ""

        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            # 1) 读取本节聚合的所有课本 doc_id
            for did in lesson.doc_ids[:8]:
                row = cur.execute(
                    "SELECT file_id, doc_json FROM kb_documents WHERE doc_id = ? LIMIT 1",
                    (did,),
                ).fetchone()
                if not row:
                    continue
                if not source_file_id:
                    source_file_id = str(row["file_id"] or "")
                d = json.loads(row["doc_json"])
                bc = d.get("breadcrumbs") or []
                path = " / ".join(bc) if bc else did
                cleaned = _clean_doc_text(str(d.get("content") or ""))
                if path and path not in paths:
                    paths.append(path)
                if cleaned:
                    textbook_blocks.append(f"【课本：{path}】\n{cleaned[:600]}")

            # 2) 读取对应概念卡库（易错点与核心定义）
            for k in lesson.knowledge_keys[:2]:
                f_row = cur.execute(
                    "SELECT file_id, file_name FROM kb_files WHERE kb_id = ? AND file_name LIKE ? LIMIT 1",
                    (CONCEPTS_KB_ID, f"{k}%"),
                ).fetchone()
                if not f_row:
                    continue
                chunks = cur.execute(
                    "SELECT breadcrumbs_json, content FROM kb_chunks WHERE file_id = ? ORDER BY chunk_index ASC LIMIT 2",
                    (f_row["file_id"],),
                ).fetchall()
                for c in chunks:
                    bc = json.loads(c["breadcrumbs_json"] or "[]")
                    c_path = " / ".join(bc) if bc else f_row["file_name"]
                    if c_path not in paths:
                        paths.append(c_path)
                    cleaned = _clean_doc_text(str(c["content"] or ""))
                    if cleaned:
                        concept_blocks.append(f"【概念卡：{c_path}】\n{cleaned[:500]}")
        finally:
            conn.close()

        return "\n\n".join(textbook_blocks), "\n\n".join(concept_blocks), paths, source_file_id

    def teach_lesson(
        self,
        student_id: str,
        lesson_id: str | None = None,
        *,
        lesson: LessonItem | None = None,
        grade: str | int = "三年级",
        semester: str = "上册",
        subject: str = "数学",
        force_refresh: bool = False,
        record_progress: bool = True,
    ) -> LessonTeachingPack:
        """按指定课节生成 5 步短节奏互动课（带内存 + SQLite 持久化二级缓存，严防超纲并落盘进度）。"""
        target_lesson = lesson
        if target_lesson is None:
            syllabus = self.build_syllabus(grade=grade, semester=semester, subject=subject)
            if lesson_id:
                target_lesson = next((item for item in syllabus if item.lesson_id == lesson_id), None)
                if target_lesson is None:
                    raise ValueError(f"未在 {grade}{semester} 课表中找到 lesson_id={lesson_id!r}")
            elif syllabus:
                target_lesson = next((i for i in syllabus if i.lesson_kind == LessonKind.LECTURE), syllabus[0])
            else:
                raise ValueError(f"{grade}{semester} 课表为空，无法开课")

        use_cache = self._can_use_pack_cache()
        cache_key, gen_mode = self._lesson_cache_key(target_lesson)
        if use_cache and not force_refresh:
            cached_pack = self._get_cached_pack(cache_key)
            if cached_pack is not None:
                pack = cached_pack.model_copy(update={"student_id": student_id})
                if record_progress and self.store is not None:
                    self.store.upsert_lesson_progress(
                        student_id=student_id,
                        lesson_id=target_lesson.lesson_id,
                        grade=target_lesson.grade,
                        semester=target_lesson.semester,
                        status="in_progress",
                        step_index=1,
                    )
                return pack

        allowed_keys = self.knowledge_map.get_grade_allowed_keys(target_lesson.grade, target_lesson.semester)
        textbook_text, concept_text, evidence_paths, source_file_id = self._load_lesson_materials(target_lesson)

        pack: LessonTeachingPack | None = None
        generated_by_llm = False
        if self.llm is not None:
            pack = self._teach_with_llm(
                student_id=student_id,
                lesson=target_lesson,
                allowed_keys=allowed_keys,
                textbook_text=textbook_text,
                concept_text=concept_text,
                evidence_paths=evidence_paths,
                source_file_id=source_file_id,
            )
            generated_by_llm = pack is not None

        if pack is None:
            pack = self._teach_offline(
                student_id=student_id,
                lesson=target_lesson,
                allowed_keys=allowed_keys,
                textbook_text=textbook_text,
                concept_text=concept_text,
                evidence_paths=evidence_paths,
                source_file_id=source_file_id,
            )

        # 仅在命中对应生成模式时落盘持久化缓存（避免 LLM 临时降级离线结果污染 llm 缓存键）
        if use_cache and (self.llm is None or generated_by_llm):
            self._put_cached_pack(cache_key, gen_mode, pack)

        if record_progress and self.store is not None:
            self.store.upsert_lesson_progress(
                student_id=student_id,
                lesson_id=target_lesson.lesson_id,
                grade=target_lesson.grade,
                semester=target_lesson.semester,
                status="in_progress",
                step_index=1,
            )

        return pack

    def prefetch_lesson_background(
        self,
        lesson: LessonItem,
        *,
        student_id: str = "prefetch",
    ) -> bool:
        """后台静默预热指定课节缓存（不写学生进度、自动去重，让下一节秒开）。"""
        if self.llm is None or not self._can_use_pack_cache():
            return False
        cache_key, _ = self._lesson_cache_key(lesson)
        if self.is_lesson_cached(lesson):
            return False
        with self._cache_lock:
            if cache_key in self._prefetching_keys:
                return False
            self._prefetching_keys.add(cache_key)

        def _worker() -> None:
            try:
                self.teach_lesson(
                    student_id=student_id,
                    lesson=lesson,
                    force_refresh=False,
                    record_progress=False,
                )
            except Exception:
                pass
            finally:
                with self._cache_lock:
                    self._prefetching_keys.discard(cache_key)

        threading.Thread(
            target=_worker,
            daemon=True,
            name=f"k12_prefetch_{lesson.lesson_id}",
        ).start()
        return True

    def _teach_with_llm(
        self,
        *,
        student_id: str,
        lesson: LessonItem,
        allowed_keys: list[str],
        textbook_text: str,
        concept_text: str,
        evidence_paths: list[str],
        source_file_id: str = "",
    ) -> LessonTeachingPack | None:
        assert self.llm is not None
        allowed_desc = "、".join(allowed_keys)
        system_prompt = (
            f"你是风趣温暖、擅长用生活故事给小学生讲课的数学名师，正在讲授{lesson.grade}{lesson.semester}"
            f"《{lesson.unit_title} · {lesson.section_title}》。\n"
            "严格规则：\n"
            f"1. **严禁超纲**：只能使用以下允许知识点：[{allowed_desc}]；\n"
            "2. **精炼生动、杜绝长篇大论**：多用短句与 Emoji，每张要点卡 `summary`≤45 字、`example`≤35 字，总字数紧凑清晰；\n"
            "3. 输出纯 JSON，字段：\n"
            "   - `step1_goal_and_hook`（2 句生活引入 + 今日目标）\n"
            "   - `step2_core_breakdown`（2~3 条简短 Markdown 要点）\n"
            "   - `core_points`（2~3 个对象，每项 `{\"title\": \"...\", \"summary\": \"...\", \"example\": \"...\"}`）\n"
            "   - `step3_spot_the_mistake`（简明错例+纠错）\n"
            "   - `mistake_case`（小迷糊错例原文，≤45字）\n"
            "   - `mistake_fix`（一针见血纠错法，≤55字）\n"
            "   - `step4_micro_quiz`（2 题，每题含 `question`, `answer`, `explanation`, `knowledge_key`）\n"
            "   - `step5_memory_chant`（1 句押韵记忆口诀，≤32字）"
        )
        user_prompt = (
            f"【本节教材原文】\n{(textbook_text or '（见知识点大纲）')[:1200]}\n\n"
            f"【对应概念卡与易错点】\n{(concept_text or '（无）')[:800]}"
        )
        # 分节微课采用 FAST 高速档 + low 推理深度：首开仅 ~2~4s（相较 STRONG 20s+ 提速 5~8 倍），
        # 生成后自动落盘 SQLite 缓存，后续点击 0ms 秒开。
        res = self.llm.complete_structured(
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            _LLMLessonPayload,
            tier=ModelTier.FAST,
            max_retries=1,
            temperature=0.3,
            max_tokens=1800,
            reasoning_effort="low",
        )
        if not res.ok or res.parsed is None:
            return None

        p = res.parsed
        core_points = p.core_points or _parse_core_points_fallback(p.step2_core_breakdown, lesson)
        m_case, m_fix = (p.mistake_case, p.mistake_fix) if (p.mistake_case and p.mistake_fix) else _split_mistake_text(p.step3_spot_the_mistake)
        visual = p.visual_diagram if (isinstance(p.visual_diagram, dict) and p.visual_diagram.get("kind")) else _build_visual_diagram_spec(lesson, textbook_text)

        return LessonTeachingPack(
            lesson=lesson,
            student_id=student_id,
            step1_goal_and_hook=p.step1_goal_and_hook,
            step2_core_breakdown=p.step2_core_breakdown,
            step3_spot_the_mistake=p.step3_spot_the_mistake,
            step4_micro_quiz=p.step4_micro_quiz[:2],
            step5_memory_chant=p.step5_memory_chant,
            allowed_knowledge_keys=allowed_keys,
            evidence_paths=evidence_paths,
            core_points=core_points,
            mistake_case=m_case,
            mistake_fix=m_fix,
            visual_diagram=visual,
            source_file_id=source_file_id,
        )

    def _teach_offline(
        self,
        *,
        student_id: str,
        lesson: LessonItem,
        allowed_keys: list[str],
        textbook_text: str,
        concept_text: str,
        evidence_paths: list[str],
        source_file_id: str = "",
    ) -> LessonTeachingPack:
        primary_key = lesson.knowledge_keys[0] if lesson.knowledge_keys else ""
        topic_meta = self.knowledge_map.get_topic(primary_key)
        topic_name = topic_meta.title if topic_meta else lesson.section_title

        # Step 1：生动生活引入
        step1 = (
            f"🎯 **今日闯关目标**：吃透《{lesson.unit_title} · {lesson.section_title}》的核心规则，稳稳拿下过关微测！\n\n"
            f"🎈 **生活小剧场**：分月饼、量文具盒、看电影算座位、看钟表算下课时间……今天要学的「{lesson.section_title}」就藏在每天的生活里，一起来当一回数学小侦探吧！"
        )

        # Step 2：结构化小卡片 + 教材核心拆解
        tb_excerpt = textbook_text.strip()[:300] if textbook_text.strip() else concept_text.strip()[:300]
        visual = _build_visual_diagram_spec(lesson, textbook_text)

        if "几分之一" in lesson.section_title or primary_key == "07_分数的意义与大小":
            core_points = [
                CorePointCard(title="核心前提：必须平均分", summary="把一个整体分成大小完全相等的几份，才能用分数表示。", example="1 个月饼平均分成 4 份，每份都是 1/4"),
                CorePointCard(title="读法与写法：先分母后分子", summary="横线叫分数线，下面分母表示总份数，上面分子表示取出的份数。", example="平均分成 5 份取 2 份 → 写作 2/5，读作五分之二"),
                CorePointCard(title="大小巧比较", summary="同一个整体，平均分的份数越多，每一份反而越小！", example="同样一块蛋糕：1/3 块 > 1/6 块"),
            ]
        elif primary_key == "08_分数加减法":
            core_points = [
                CorePointCard(title="同分母加法秘诀", summary="每一份大小（分母）不变，只把取出的份数（分子）相加。", example="1/8 + 3/8 = (1+3)/8 = 4/8 = 1/2"),
                CorePointCard(title="1 减分数先变形", summary="把整数 1 改写成和减数分母相同的分数，再相减。", example="1 - 3/7 = 7/7 - 3/7 = 4/7"),
                CorePointCard(title="最后必查约分", summary="算完看看分子分母能不能同时除以相同的数，化成最简分数！", example="3/6 分子分母同除以 3 → 1/2"),
            ]
        elif primary_key == "18_平面图形与周长":
            core_points = [
                CorePointCard(title="周长 = 绕外边走一圈", summary="封闭图形外边缘一整圈线段的总长度就是周长。", example="蚂蚁沿着画框边爬一整圈回到起点"),
                CorePointCard(title="长方形周长公式", summary="有 2 条长和 2 条宽，先算一条长加一条宽，再乘 2。", example="长 6cm、宽 4cm → (6 + 4) × 2 = 20 厘米"),
                CorePointCard(title="正方形周长公式", summary="4 条边一样长，直接用边长 × 4，别忘带长度单位！", example="边长 15cm → 15 × 4 = 60 厘米"),
            ]
        elif primary_key == "02_加法和减法":
            core_points = [
                CorePointCard(title="口算巧拆分", summary="把两位数拆成整十数和个位数，先加整十再加个位。", example="54 + 28 → 54 + 20 = 74，74 + 8 = 82"),
                CorePointCard(title="笔算竖式铁律", summary="相同数位对齐，从个位算起；满 10 进 1，不够减向前一位借 1 当 10。", example="380 + 550 = 930（十位 8+5=13，向百位进 1）"),
                CorePointCard(title="估算判断够不够", summary="把数估成接近的整十或整百数，快速判断座位/钱数够不够！", example="223 ≈ 220，234 ≈ 230，220 + 230 = 450 > 445"),
            ]
        else:
            core_points = [
                CorePointCard(title=f"核心概念：{lesson.section_title}", summary=f"紧扣课本定义与{lesson.grade}{lesson.semester}大纲，先看懂图例再动笔。", example=tb_excerpt[:90] or f"围绕「{topic_name}」规范列式"),
                CorePointCard(title="规范作答三步走", summary="一圈已知条件与单位，二列规范算式并验算，三补全单位与“答”句。", example="写完先倒推验算一遍，消灭粗心丢分！"),
            ]

        step2 = "\n".join(f"- **{cp.title}**：{cp.summary}（例：`{cp.example}`）" for cp in core_points)
        if tb_excerpt:
            step2 += f"\n\n> 📖 **课本原句摘录**：{tb_excerpt[:220]}..."

        # Step 3：小老师找茬
        pitfall_case, pitfall_fix = _OFFLINE_PITFALLS.get(
            primary_key,
            (
                f"做「{lesson.section_title}」练习时，小迷糊经常漏看题目条件，或者算出结果忘了写单位和化简。",
                "检查三步法：一圈已知条件、二验算结果、三查单位与书写规范！",
            ),
        )
        step3 = f"- **错例现场**：{pitfall_case}\n- **纠错揭秘**：{pitfall_fix}"

        # Step 4：1~2 道过关微测
        if "几分之一" in lesson.section_title or primary_key == "07_分数的意义与大小":
            micro_quiz = [
                MicroQuizItem(
                    question="把一张长方形纸**平均**折成 5 份，涂色其中 1 份，涂色部分是这张纸的几分之几？",
                    answer="1/5",
                    explanation="平均分成 5 份（分母为 5），取其中 1 份（分子为 1），写作 1/5。",
                    knowledge_key="07_分数的意义与大小",
                ),
                MicroQuizItem(
                    question="比一比：同样大小的蛋糕，1/3 块和 1/6 块，哪一块更大？",
                    answer="1/3",
                    explanation="同一个蛋糕平均分的份数越少，每一份越大，所以 1/3 > 1/6。",
                    knowledge_key="07_分数的意义与大小",
                ),
            ]
        elif primary_key == "08_分数加减法":
            micro_quiz = [
                MicroQuizItem(
                    question="计算：2/7 + 3/7 = （ ）",
                    answer="5/7",
                    explanation="同分母分数相加，分母 7 不变，分子 2+3=5，结果是 5/7。",
                    knowledge_key="08_分数加减法",
                ),
                MicroQuizItem(
                    question="计算并化简：1/6 + 2/6 = （ ）",
                    answer="1/2",
                    explanation="1/6 + 2/6 = 3/6，分子分母同除以 3 约分为 1/2。",
                    knowledge_key="08_分数加减法",
                ),
            ]
        elif primary_key == "18_平面图形与周长":
            micro_quiz = [
                MicroQuizItem(
                    question="一个正方形边长是 7 厘米，它的周长是多少厘米？",
                    answer="28厘米",
                    explanation="正方形周长 = 边长 × 4 = 7 × 4 = 28（厘米）。",
                    knowledge_key="18_平面图形与周长",
                )
            ]
        else:
            micro_quiz = [
                MicroQuizItem(
                    question=f"请结合本节《{lesson.section_title}》，用一句话说出今天最关键的解题规则或公式。",
                    answer=f"掌握{lesson.section_title}的核心概念并注意审题与单位规范",
                    explanation="能够自己复述核心规则，说明已经真正理解本节重点。",
                    knowledge_key=primary_key or "综合",
                )
            ]

        # Step 5：1 句记忆口诀
        step5 = _OFFLINE_CHANTS.get(
            primary_key,
            f"学习「{lesson.section_title}」不慌张：先圈条件理关系，算完记得查单位！",
        )

        return LessonTeachingPack(
            lesson=lesson,
            student_id=student_id,
            step1_goal_and_hook=step1,
            step2_core_breakdown=step2,
            step3_spot_the_mistake=step3,
            step4_micro_quiz=micro_quiz,
            step5_memory_chant=step5,
            allowed_knowledge_keys=allowed_keys,
            evidence_paths=evidence_paths or [lesson.breadcrumbs_path],
            core_points=core_points,
            mistake_case=pitfall_case,
            mistake_fix=pitfall_fix,
            visual_diagram=visual,
            source_file_id=source_file_id,
        )

    # ------------------------------------------------------------------
    # 3. 脚手架三阶提示（give_hint：Level 1 -> Level 2 -> Level 3）
    # ------------------------------------------------------------------
    def give_hint(
        self,
        question: str,
        student_attempt: str = "",
        *,
        hint_level: int = 1,
        grade: str = "小学三年级",
        expected_answer: str | None = None,
        knowledge_key: str | None = None,
    ) -> HintResponse:
        """提供三阶苏格拉底脚手架提示（Level 1/2 绝不直接吐答案）。"""
        level = max(1, min(3, int(hint_level)))

        if self.llm is not None:
            tier = ModelTier.FAST if level <= 2 else ModelTier.STRONG
            level_rules = {
                1: "Level 1（方向关键词提示）：只点出题眼关键词和思考方向，**绝对禁止**给出最终数字/选项答案或完整算式。",
                2: "Level 2（画图/极简生活类比提示）：用画图思路或生活中的小例子帮孩子看清数量关系，依然**严禁**直接说出最终答案。",
                3: "Level 3（分步精讲 + 极简确认题）：温柔拆解完整步骤，并在 `follow_up_check` 追问一道换数字的极简确认题检验真懂。",
            }[level]
            sys_prompt = (
                f"你是{grade}数学苏格拉底辅导老师。{level_rules}\n"
                "只输出纯 JSON，字段：`hint_title`, `hint_content`, `follow_up_check`。"
            )
            usr_prompt = (
                f"【题目】{question}\n"
                f"【学生当前尝试】{student_attempt or '（尚未动笔）'}\n"
                f"【关联知识点】{knowledge_key or '小学数学'}"
            )
            res = self.llm.complete_structured(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                _LLMHintPayload,
                tier=tier,
                max_retries=1,
                temperature=0.25,
            )
            if res.ok and res.parsed is not None:
                content = res.parsed.hint_content
                # 双重防剧透保护：Level 1/2 若 LLM 意外吐出标准答案，进行脱敏替换
                if level <= 2 and expected_answer and expected_answer.strip():
                    ans_tok = expected_answer.strip()
                    if len(ans_tok) >= 2 and ans_tok in content:
                        content = content.replace(ans_tok, "【待你自己算出】")
                return HintResponse(
                    hint_level=level,
                    hint_title=res.parsed.hint_title,
                    hint_content=content,
                    follow_up_check=res.parsed.follow_up_check if level == 3 else "",
                    reveals_final_answer=(level == 3),
                )

        return self._give_hint_offline(
            question=question,
            student_attempt=student_attempt,
            level=level,
            expected_answer=expected_answer,
            knowledge_key=knowledge_key,
        )

    @staticmethod
    def _give_hint_offline(
        *,
        question: str,
        student_attempt: str,
        level: int,
        expected_answer: str | None,
        knowledge_key: str | None,
    ) -> HintResponse:
        # 先排查学生是否有典型错因（如分母相加、未约分）
        stu_parsed = parse_exact_math_value(student_attempt) if student_attempt.strip() else None
        den_err = detect_denominator_addition_mistake(question, stu_parsed) if stu_parsed else None

        if level == 1:
            if den_err:
                body = "先别急着把两个分数的下面（分母）也加起来哦！想想：同一个西瓜平均分成相同份数，每一份的大小变了吗？"
            elif "周长" in question or knowledge_key == "18_平面图形与周长":
                body = "抓紧关键词「周长」：它指的是图形外面**一整圈**的总长度。看看图形有几条边，以及最后要带什么单位？"
            elif "/" in question or "分数" in question or knowledge_key in ("07_分数的意义与大小", "08_分数加减法"):
                body = "先找两个关键词：**平均分**和**分母相同吗**？同分母分数相加减时，想一想分母和分子分别该怎么处理。"
            else:
                body = "先圈出题目里的**已知数字**和**最终问题**，想一想它们之间是合起来、比多少，还是平均分？"
            return HintResponse(
                hint_level=1,
                hint_title="💡 一阶提示 · 找准方向关键词",
                hint_content=body,
                reveals_final_answer=False,
            )

        if level == 2:
            if "/" in question or "分数" in question or knowledge_key in ("07_分数的意义与大小", "08_分数加减法"):
                body = (
                    "我们画一条纸带想象一下：把纸带平均分成相同的小格，每一小格就是一个分数单位。\n"
                    "就像「1 个苹果 + 3 个苹果 = 4 个苹果」一样，只数一共有几个小格，小格本身的大小（分母）不改变！算完记得看看能不能约分哦。"
                )
            elif "周长" in question or knowledge_key == "18_平面图形与周长":
                body = (
                    "想象一只小蚂蚁沿着图形边缘爬一整圈回到起点：\n"
                    "- 长方形要爬 2 条长 + 2 条宽，也就是先把一条长和一条宽加起来，再乘 2；\n"
                    "- 正方形 4 条边一样长，直接用边长 × 4。最后别忘写上单位！"
                )
            else:
                body = (
                    "试着用小线段或实物画个草图：把题目里的条件一段一段标在纸上，"
                    "先算出中间量，再一步一步推出题目问的最终结果。"
                )
            return HintResponse(
                hint_level=2,
                hint_title="🎨 二阶提示 · 画图与生活类比",
                hint_content=body,
                reveals_final_answer=False,
            )

        # Level 3：分步精讲 + 追一道极简确认题
        ans_line = f"最终规范结果为 `{expected_answer}`。" if expected_answer else "按以上步骤即可算出最终结果。"
        if den_err:
            explain = f"Step 1：看清分母相同，每一份大小不变；\nStep 2：只把分子相加减，分母照抄；\nStep 3：检查能否约分。{ans_line}"
            follow_up = "小确认：按同样的方法，你能立刻说出 `1/5 + 2/5` 等于几分之几吗？"
        elif "周长" in question or knowledge_key == "18_平面图形与周长":
            explain = f"Step 1：确定图形类型与各边长度；\nStep 2：套用周长公式算出绕一圈的总长；\nStep 3：补齐长度单位并写“答”。{ans_line}"
            follow_up = "小确认：如果一个正方形边长是 5 厘米，它的周长是多少厘米？"
        else:
            explain = f"Step 1：提取已知条件与所求问题；\nStep 2：列出对应算式并仔细验算；\nStep 3：核对约分、单位与完整答句。{ans_line}"
            follow_up = "小确认：你能用自己的话复述一遍这道题最关键的第一步怎么列式吗？"

        return HintResponse(
            hint_level=3,
            hint_title="🧭 三阶精讲 · 分步拆解 + 确认微题",
            hint_content=explain,
            follow_up_check=follow_up,
            reveals_final_answer=True,
        )
