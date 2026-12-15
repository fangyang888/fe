"""k12_tutor 真题母题库、教材/概念卡只读 RAG 检索器与多格式试卷导入流水线（exemplar_bank）。

核心能力：
1. **结构化真题母题库（`ExemplarBank`，独立 SQLite `data/k12_kb_data/k12_exemplars.db`）**：
   - 与 `kb_meta.db` 物理隔离，避免 `kb_sync` 同步教材索引时误覆盖用户导入的本地真题库；
   - 每道母题保存完整命题元信息：学科、年级、学期、单元、题型、题干、标准答案、SymPy 验算式、解析、知识点标签、难度、**设坑点（`trap_type`）**、听力原文与来源页码；
   - 按 `stem_hash` 自动去重，支持多维加权检索（严守学段防超纲 + 知识点命中 + 难度匹配 + 轮换防扎堆）；
   - 支持把线上通过质检的高分生成题一键沉淀回母题库（`promote_question`），形成越用越强的数据飞轮。
2. **教材 + 概念卡只读 RAG 检索（`retrieve_math_kb_context` / `retrieve_english_kb_context`）**：
   - 零重型依赖，直接只读检索 `kb_meta.db` 中的人教版 12 册数学教材、PEP 8 册英语教材及概念易错卡；
   - 自动清洗 `{{REF:...}}` 与防剧透行，优先召回「例题 / 做一做 / 练习 / Let's talk / 易错坑」作为出题参考。
3. **多格式真题卷导入流水线（`PastPaperIngestor`）**：
   - 支持 **PDF 真题卷**（`pypdfium2` 文字层提取 + 扫描版/图形题自动渲染页图走 Gemini/Qwen 视觉多模态拆题 + 末尾「参考答案页」自动识别与按题号回填）；
   - 支持 **试卷照片/截图**（PNG/JPG/WEBP）、**Markdown / TXT**、**JSON / JSONL** 以及**整个文件夹批量导入**；
   - 每道导入题目均经过自动学科/年级识别、知识点映射对齐、数学 SymPy 确定性复算、英语连词成句词袋自检。

常用命令行：
    # 导入单份真题卷 PDF（自动从文件名推断学科/年级/学期，也可显式指定）
    uv run python -m langgraph_py.k12_tutor.exemplar_bank ingest ./exams/2025三上数学期末真题.pdf

    # 批量导入整个真题文件夹（扫描版 PDF 建议加 --parse-mode vision）
    uv run python -m langgraph_py.k12_tutor.exemplar_bank ingest ./exams --subject 数学 --grade 三年级 --semester 上册

    # 查看母题库统计与检索效果
    uv run python -m langgraph_py.k12_tutor.exemplar_bank stats
    uv run python -m langgraph_py.k12_tutor.exemplar_bank search --subject 数学 --grade 3 --semester 上册 --topic 08_分数加减法
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable
import uuid
import weakref

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_verifier import validate_sentence_order_tokens
from .knowledge_map import (
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .llm import BaseK12LLM, ModelTier, build_exam_and_grading_llm
from .math_verifier import normalize_unit, parse_exact_math_value, safe_eval_math_expr
from .paper_grader import CONCEPTS_KB_ID, DEFAULT_K12_KB_DIR, TEXTBOOK_KB_ID
from .schemas import ExamQuestion, K12QuestionType

ENGLISH_TEXTBOOK_KB_ID = "k12_primary_english_pep"
ENGLISH_CONCEPTS_KB_ID = "k12_primary_english_concepts"
DEFAULT_EXEMPLAR_DB_NAME = "k12_exemplars.db"

# 出题/题库赛道标准枚举值
TRACK_SCHOOL_SYNC = "school_sync"          # 校内同步（人教版/PEP 单元与期末）
TRACK_OLYMPIAD_MATH = "olympiad_math"      # 奥数培优（希望杯/创新杯/迎春杯/华杯赛/AMC8/思维拓展）
TRACK_OLYMPIAD_ENGLISH = "olympiad_english"  # 竞赛英语 / 剑桥 KET / 奥林匹克英语
VALID_TRACKS: tuple[str, ...] = (TRACK_SCHOOL_SYNC, TRACK_OLYMPIAD_MATH, TRACK_OLYMPIAD_ENGLISH)
DEFAULT_REGION = "全国通用"

# 常见省市/重点学区关键词 -> 规范化地区名（按优先级从细到粗匹配）
_REGION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("海淀", "北京海淀"),
    ("西城", "北京西城"),
    ("朝阳", "北京朝阳"),
    ("东城", "北京东城"),
    ("北京", "北京"),
    ("上海", "上海"),
    ("深圳", "广东深圳"),
    ("广州", "广东广州"),
    ("广东", "广东"),
    ("杭州", "浙江杭州"),
    ("宁波", "浙江宁波"),
    ("浙江", "浙江"),
    ("南京", "江苏南京"),
    ("苏州", "江苏苏州"),
    ("江苏", "江苏"),
    ("武汉", "湖北武汉"),
    ("湖北", "湖北"),
    ("成都", "四川成都"),
    ("四川", "四川"),
    ("厦门", "福建厦门"),
    ("福州", "福建福州"),
    ("漳州", "福建漳州"),
    ("福建", "福建"),
    ("山东", "山东"),
    ("天津", "天津"),
    ("重庆", "重庆"),
    ("西安", "陕西西安"),
    ("陕西", "陕西"),
    ("长沙", "湖南长沙"),
    ("湖南", "湖南"),
    ("河南", "河南"),
    ("河北", "河北"),
    ("安徽", "安徽"),
)

_OLYMPIAD_MATH_KEYWORDS: tuple[str, ...] = (
    "奥数", "奥林匹克数学", "希望杯", "新希望杯", "华杯赛", "华罗庚", "迎春杯",
    "走美", "走美杯", "创新杯", "中环杯", "小机灵", "亚太杯", "高思", "学而思",
    "举一反三", "amc8", "amc 8", "袋鼠数学", "kangaroo", "竞赛", "思维培优",
)
_OLYMPIAD_EN_KEYWORDS: tuple[str, ...] = (
    "奥林匹克英语", "奥英", "necps", "全国小学生英语竞赛", "希望之星",
    "ket", "pet", "fce", "yle", "剑桥", "cambridge", "英语竞赛",
)

_SUPPORTED_IMPORT_EXTS: frozenset[str] = frozenset(
    {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".md", ".txt", ".json", ".jsonl"}
)
_IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_GRADE_CN_MAP = {1: "一年级", 2: "二年级", 3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}
_CN_TO_GRADE = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_REF_PLACEHOLDER_RE = re.compile(r"\{\{REF:[^}]+\}\}")
_SPOILER_LINE_KEYWORDS = ("参考答案", "教师提示", "教师用书", "标准答案", "答案解析")
_LEADING_QNO_RE = re.compile(r"^\s*(?:第\s*\d+\s*题[：:.\s]*|[（(]?\d+[)）][.、\s]*|\d+[.、]\s*)")
_VISION_HINT_KEYWORDS = ("看图", "如图", "下图", "阴影", "图形", "周长", "面积", "线段图", "统计图", "连一连", "涂色", "钟面")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_stem_for_hash(prompt: str) -> str:
    """将题干归一化为去空白/去标点/小写字符串，用于重复题检测与去重。"""
    s = _LEADING_QNO_RE.sub("", (prompt or "").strip())
    s = re.sub(r"[\s`*_~()（）【】\[\]：:，,。.?？!！;；'\"“”‘’\-—_]+", "", s).lower()
    return s


def compute_stem_hash(subject: str, prompt: str) -> str:
    subj = "英语" if ("英" in (subject or "") or "english" in (subject or "").lower()) else "数学"
    norm = normalize_stem_for_hash(prompt)
    return hashlib.sha256(f"{subj}|{norm}".encode("utf-8")).hexdigest()[:24]


def strip_leading_question_number(prompt: str) -> str:
    """清理题干开头的“1.”、“第1题：”等原卷题号。"""
    cleaned = (prompt or "").strip()
    cleaned = _LEADING_QNO_RE.sub("", cleaned).strip()
    return cleaned or (prompt or "").strip()


def normalize_track(track: str | None, *, subject: str = "数学") -> str:
    """规范化出题/题库赛道值。"""
    raw = (track or "").strip().lower()
    if not raw or raw in ("all", "auto", "sync", "school", "校内", "校内同步", "同步", TRACK_SCHOOL_SYNC):
        return TRACK_SCHOOL_SYNC
    if raw in (TRACK_OLYMPIAD_MATH, "olympiad", "math_olympiad", "奥数", "奥数培优", "数学竞赛"):
        return TRACK_OLYMPIAD_MATH
    if raw in (TRACK_OLYMPIAD_ENGLISH, "ket", "pet", "奥英", "奥林匹克英语", "竞赛英语", "英语竞赛"):
        return TRACK_OLYMPIAD_ENGLISH
    return TRACK_OLYMPIAD_ENGLISH if ("英" in subject and "olympiad" in raw) else TRACK_SCHOOL_SYNC


def normalize_region(region: str | None) -> str:
    """规范化地区名称，空值或“全部”统一归为 `全国通用`。"""
    raw = (region or "").strip()
    if not raw or raw in ("全部", "不限", "all", "auto", "全国"):
        return DEFAULT_REGION
    for kw, canonical in _REGION_PATTERNS:
        if kw in raw:
            return canonical
    return raw[:24]


def infer_region_from_text(text: str) -> str:
    """从文件名或竞赛出处文本中提取省市/学区标签（未命中返回 `全国通用`）。"""
    s = (text or "").strip()
    if not s:
        return DEFAULT_REGION
    for kw, canonical in _REGION_PATTERNS:
        if kw in s:
            return canonical
    return DEFAULT_REGION


def infer_track_from_text(text: str, *, subject: str = "数学") -> str:
    """从文件名或竞赛出处文本中推断赛道（校内同步 / 奥数培优 / 竞赛英语）。"""
    low = (text or "").lower()
    if any(kw in low for kw in _OLYMPIAD_EN_KEYWORDS):
        return TRACK_OLYMPIAD_ENGLISH
    if any(kw in low for kw in _OLYMPIAD_MATH_KEYWORDS):
        return TRACK_OLYMPIAD_MATH
    return TRACK_SCHOOL_SYNC


def infer_paper_metadata_from_name(
    filename: str,
    *,
    default_subject: str | None = None,
    default_grade: str | int | None = None,
    default_semester: str | None = None,
    default_region: str | None = None,
    default_track: str | None = None,
) -> dict[str, Any]:
    """从文件名自动推断学科、年级、学期、单元、地区与赛道（显式传入参数优先级更高）。"""
    raw_name = Path(filename).name
    # 先剔除“（三年级起点）”等教材起点标注，避免误识别年级
    clean_name = re.sub(r"[（(][^）)]*起点[）)]", "", raw_name)
    low = clean_name.lower()

    # 1) 学科
    if default_subject and default_subject.strip():
        subject = "英语" if ("英" in default_subject or "english" in default_subject.lower()) else "数学"
    elif any(tok in low for tok in ("英语", "english", "pep", "unit", "ket", "pet", "necps", "奥英")):
        subject = "英语"
    else:
        subject = "数学"

    # 2) 年级与学期
    inferred_grade: int | None = None
    inferred_sem: str = ""

    # 简称如 “三上”、“五下”、“六年级下册”
    m_short = re.search(r"([一二三四五六])([上下])", clean_name)
    if m_short:
        inferred_grade = _CN_TO_GRADE[m_short.group(1)]
        inferred_sem = "上册" if m_short.group(2) == "上" else "下册"

    if inferred_grade is None:
        m_cn = re.search(r"([一二三四五六])年级", clean_name)
        if m_cn:
            inferred_grade = _CN_TO_GRADE[m_cn.group(1)]
        else:
            m_dig = re.search(r"(?:^|[^0-9])([1-6])年级|(?:grade|g)\s*([1-6])", low)
            if m_dig:
                inferred_grade = int(m_dig.group(1) or m_dig.group(2))

    if not inferred_sem:
        if any(k in clean_name for k in ("上册", "上学期", "秋季")):
            inferred_sem = "上册"
        elif any(k in clean_name for k in ("下册", "下学期", "春季")):
            inferred_sem = "下册"
        elif any(k in clean_name for k in ("全册", "全一册")):
            inferred_sem = "全一册"

    if default_grade is not None and str(default_grade).strip():
        g_num, sem_from_grade = normalize_grade_semester(default_grade, default_semester or inferred_sem or "上册")
        if default_semester and default_semester.strip():
            semester = default_semester.strip()
        elif inferred_sem:
            semester = inferred_sem
        else:
            semester = sem_from_grade
    else:
        g_num = inferred_grade or 3
        semester = (default_semester or "").strip() or inferred_sem or "上册"

    if subject == "英语" and g_num < 3:
        g_num = 3

    # 3) 单元提示
    unit_hint = ""
    m_unit_en = re.search(r"(unit\s*\d+|recycle\s*\d+)", clean_name, re.IGNORECASE)
    if m_unit_en:
        unit_hint = re.sub(r"\s+", " ", m_unit_en.group(1)).title()
    else:
        m_unit_cn = re.search(r"(第[一二三四五六七八九十0-9]+单元|期中|期末)", clean_name)
        if m_unit_cn:
            unit_hint = m_unit_cn.group(1)

    # 4) 地区与赛道
    region = (
        normalize_region(default_region)
        if default_region and default_region.strip() and default_region.strip().lower() not in ("auto", "all")
        else infer_region_from_text(clean_name)
    )
    track = (
        normalize_track(default_track, subject=subject)
        if default_track and default_track.strip() and default_track.strip().lower() not in ("auto", "all")
        else infer_track_from_text(clean_name, subject=subject)
    )

    return {
        "subject": subject,
        "grade_num": g_num,
        "semester": semester,
        "unit_hint": unit_hint,
        "region": region,
        "track": track,
    }


def _clean_kb_text(raw: str) -> str:
    cleaned = _REF_PLACEHOLDER_RE.sub("", raw or "")
    lines: list[str] = []
    for ln in cleaned.splitlines():
        s = ln.strip()
        if not s:
            continue
        if any(kw in s for kw in _SPOILER_LINE_KEYWORDS):
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _normalize_filename(name: str) -> str:
    return re.sub(r"\s+", "", (name or "").replace("·", "·")).lower()


class ExamExemplar(BaseModel):
    """结构化真题母题卡片（用于 Few-shot RAG 仿写参考与命题风格对齐）。"""

    exemplar_id: str = Field(default_factory=lambda: f"ex_{uuid.uuid4().hex[:12]}")
    subject: str = "数学"
    grade_num: int = Field(default=3, ge=1, le=6)
    semester: str = "上册"
    unit_hint: str = ""
    region: str = DEFAULT_REGION
    track: str = TRACK_SCHOOL_SYNC  # school_sync | olympiad_math | olympiad_english
    question_type: K12QuestionType = K12QuestionType.CALCULATION
    prompt: str
    exact_answer: str | None = None
    accepted_answers: list[str] = Field(default_factory=list)
    verify_expr: str | None = None
    require_unit: str | None = None
    reference_solution: str = ""
    knowledge_keys: list[str] = Field(default_factory=list)
    difficulty: str = "standard"  # easy | standard | challenge
    trap_type: str = ""           # 本题设坑点 / 高频易错原因
    audio_script: str | None = None
    source_file: str = ""
    source_page: int = 1
    source_kind: str = "past_paper_pdf"
    verified_status: str = "unverified"  # sympy_ok | sympy_corrected | token_ok | unverified
    quality_score: float = Field(default=0.9, ge=0.0, le=1.0)
    stem_hash: str = ""
    usage_count: int = 0
    created_at: str = Field(default_factory=_utc_now_iso)


class ExemplarImportReport(BaseModel):
    """单次真题文件/文件夹导入报告。"""

    import_id: str = Field(default_factory=lambda: f"imp_{uuid.uuid4().hex[:10]}")
    source_file: str
    subject: str
    grade_num: int
    semester: str
    region: str = DEFAULT_REGION
    track: str = TRACK_SCHOOL_SYNC
    parse_mode: str = "auto"
    pages_processed: int = 0
    answer_pages_merged: int = 0
    extracted_count: int = 0
    added_count: int = 0
    skipped_duplicate_count: int = 0
    verified_count: int = 0
    auto_corrected_count: int = 0
    provider: str = ""
    model: str = ""
    warnings: list[str] = Field(default_factory=list)
    exemplars: list[ExamExemplar] = Field(default_factory=list)


class KBContextBundle(BaseModel):
    """出题前检索到的三路上下文：课本例题/练习 + 概念卡易错点 + 真题母题。"""

    textbook_snippets: list[dict[str, str]] = Field(default_factory=list)
    concept_snippets: list[dict[str, str]] = Field(default_factory=list)
    exemplars: list[ExamExemplar] = Field(default_factory=list)
    references_used: list[str] = Field(default_factory=list)


class _ExtractedQuestionDraft(BaseModel):
    seq_no: int = Field(default=1, ge=1)
    question_type: K12QuestionType = K12QuestionType.CALCULATION
    prompt: str
    exact_answer: str | None = None
    accepted_answers: list[str] = Field(default_factory=list)
    verify_expr: str | None = None
    require_unit: str | None = None
    reference_solution: str = ""
    knowledge_keys: list[str] = Field(default_factory=list)
    difficulty: str = "standard"
    trap_type: str = ""
    audio_script: str | None = None
    unit_hint: str = ""


class _ExtractedPagePayload(BaseModel):
    is_answer_key_page: bool = False
    page_unit_hint: str = ""
    questions: list[_ExtractedQuestionDraft] = Field(default_factory=list)
    answer_key_map: dict[str, str] = Field(
        default_factory=dict,
        description="若本页包含参考答案，按题号字符串（如 '1', '2'）映射到标准答案",
    )


class ExemplarBank:
    """结构化真题母题库（SQLite WAL + 线程锁 + 多维加权检索 + 教材/概念卡只读 RAG）。"""

    def __init__(
        self,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        *,
        db_path: str | Path | None = None,
        math_knowledge_map: PrimaryMathKnowledgeMap | None = None,
        english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.db_path = Path(db_path) if db_path is not None else (self.kb_dir / DEFAULT_EXEMPLAR_DB_NAME)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.math_km = math_knowledge_map or get_default_knowledge_map()
        self.en_km = english_knowledge_map or get_default_english_knowledge_map()
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._finalizer = weakref.finalize(self, self._conn.close)
        self._init_db()

    def close(self) -> None:
        with self._lock:
            if self._finalizer.alive:
                self._finalizer()

    def __enter__(self) -> "ExemplarBank":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def _init_db(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA busy_timeout=30000;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS exam_exemplars (
                    exemplar_id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    grade_num INTEGER NOT NULL,
                    semester TEXT NOT NULL DEFAULT '',
                    unit_hint TEXT NOT NULL DEFAULT '',
                    region TEXT NOT NULL DEFAULT '全国通用',
                    track TEXT NOT NULL DEFAULT 'school_sync',
                    question_type TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    exact_answer TEXT,
                    accepted_answers_json TEXT NOT NULL DEFAULT '[]',
                    verify_expr TEXT,
                    require_unit TEXT,
                    reference_solution TEXT NOT NULL DEFAULT '',
                    knowledge_keys_json TEXT NOT NULL DEFAULT '[]',
                    difficulty TEXT NOT NULL DEFAULT 'standard',
                    trap_type TEXT NOT NULL DEFAULT '',
                    audio_script TEXT,
                    source_file TEXT NOT NULL DEFAULT '',
                    source_page INTEGER NOT NULL DEFAULT 1,
                    source_kind TEXT NOT NULL DEFAULT 'past_paper_pdf',
                    verified_status TEXT NOT NULL DEFAULT 'unverified',
                    quality_score REAL NOT NULL DEFAULT 0.9,
                    stem_hash TEXT NOT NULL UNIQUE,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exemplars_subj_grade
                    ON exam_exemplars (subject, grade_num, semester);
                CREATE INDEX IF NOT EXISTS idx_exemplars_source
                    ON exam_exemplars (source_file);

                CREATE TABLE IF NOT EXISTS exemplar_imports (
                    import_id TEXT PRIMARY KEY,
                    source_file TEXT NOT NULL,
                    file_sha256 TEXT NOT NULL DEFAULT '',
                    subject TEXT NOT NULL,
                    grade_num INTEGER NOT NULL,
                    semester TEXT NOT NULL DEFAULT '',
                    parse_mode TEXT NOT NULL DEFAULT 'auto',
                    pages_processed INTEGER NOT NULL DEFAULT 0,
                    extracted_count INTEGER NOT NULL DEFAULT 0,
                    added_count INTEGER NOT NULL DEFAULT 0,
                    skipped_duplicate_count INTEGER NOT NULL DEFAULT 0,
                    verified_count INTEGER NOT NULL DEFAULT 0,
                    provider TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_exemplar_imports_time
                    ON exemplar_imports (created_at DESC);
                """
            )
            # 零数据丢失增量迁移：兼容旧库补充 region / track 列
            cols = {
                str(r[1])
                for r in cur.execute("PRAGMA table_info(exam_exemplars)").fetchall()
            }
            if "region" not in cols:
                cur.execute("ALTER TABLE exam_exemplars ADD COLUMN region TEXT NOT NULL DEFAULT '全国通用'")
            if "track" not in cols:
                cur.execute("ALTER TABLE exam_exemplars ADD COLUMN track TEXT NOT NULL DEFAULT 'school_sync'")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_exemplars_track_region ON exam_exemplars (subject, track, region, grade_num)"
            )
            self._conn.commit()

    @staticmethod
    def _row_to_exemplar(row: sqlite3.Row) -> ExamExemplar:
        try:
            qt = K12QuestionType(str(row["question_type"]))
        except ValueError:
            qt = K12QuestionType.CALCULATION
        keys = set(row.keys())
        return ExamExemplar(
            exemplar_id=str(row["exemplar_id"]),
            subject=str(row["subject"]),
            grade_num=int(row["grade_num"]),
            semester=str(row["semester"] or ""),
            unit_hint=str(row["unit_hint"] or ""),
            region=str(row["region"] or DEFAULT_REGION) if "region" in keys else DEFAULT_REGION,
            track=str(row["track"] or TRACK_SCHOOL_SYNC) if "track" in keys else TRACK_SCHOOL_SYNC,
            question_type=qt,
            prompt=str(row["prompt"]),
            exact_answer=row["exact_answer"],
            accepted_answers=json.loads(row["accepted_answers_json"] or "[]"),
            verify_expr=row["verify_expr"],
            require_unit=row["require_unit"],
            reference_solution=str(row["reference_solution"] or ""),
            knowledge_keys=json.loads(row["knowledge_keys_json"] or "[]"),
            difficulty=str(row["difficulty"] or "standard"),
            trap_type=str(row["trap_type"] or ""),
            audio_script=row["audio_script"],
            source_file=str(row["source_file"] or ""),
            source_page=int(row["source_page"] or 1),
            source_kind=str(row["source_kind"] or "past_paper_pdf"),
            verified_status=str(row["verified_status"] or "unverified"),
            quality_score=float(row["quality_score"] if row["quality_score"] is not None else 0.9),
            stem_hash=str(row["stem_hash"]),
            usage_count=int(row["usage_count"] or 0),
            created_at=str(row["created_at"] or ""),
        )

    def normalize_knowledge_keys(
        self,
        subject: str,
        raw_keys: list[str] | None,
        text_for_inference: str = "",
        grade_num: int = 3,
        semester: str = "上册",
    ) -> list[str]:
        """将模型抽取的知识点规范化到项目标准知识图谱 key；缺失时按题干关键词自动推断。"""
        is_en = "英" in (subject or "") or "english" in (subject or "").lower()
        valid_topics = self.en_km.topics if is_en else self.math_km.topics
        allowed = (
            self.en_km.get_grade_allowed_keys(max(3, grade_num), semester or "上册")
            if is_en
            else self.math_km.get_grade_allowed_keys(grade_num, semester or "上册")
        )
        allowed_set = set(allowed)

        matched: list[str] = []
        for rk in raw_keys or []:
            s = (rk or "").strip()
            if not s:
                continue
            if s in valid_topics:
                if s not in matched:
                    matched.append(s)
                continue
            # 尝试按标题或前缀模糊对齐
            s_low = s.lower()
            for tk, meta in valid_topics.items():
                if s_low == meta.title.lower() or s_low in tk.lower() or meta.title.lower() in s_low:
                    if tk not in matched:
                        matched.append(tk)
                    break

        if not matched and text_for_inference:
            low_txt = text_for_inference.lower()
            scored: list[tuple[int, str]] = []
            for tk, meta in valid_topics.items():
                hits = sum(1 for kw in meta.keywords if kw and kw.lower() in low_txt)
                if hits > 0:
                    # 优先落在当前学段允许范围内的知识点
                    bonus = 2 if tk in allowed_set else 0
                    scored.append((hits * 3 + bonus, tk))
            scored.sort(key=lambda x: x[0], reverse=True)
            matched = [tk for _, tk in scored[:2]]

        if not matched:
            if is_en:
                matched = [allowed[-1] if allowed else "en_01_greetings_intro"]
            else:
                if "/" in text_for_inference or "分数" in text_for_inference:
                    matched = ["08_分数加减法"]
                elif any(w in text_for_inference for w in ("周长", "长方形", "正方形")):
                    matched = ["18_平面图形与周长"]
                elif "面积" in text_for_inference:
                    matched = ["19_平面图形面积"]
                else:
                    matched = [allowed[-1] if allowed else "02_加法和减法"]

        return matched[:3]

    def verify_exemplar(self, ex: ExamExemplar) -> ExamExemplar:
        """入库前对单道母题执行确定性校验（数学 SymPy 复算 / 英语连词成句词袋核对）。"""
        subject = "英语" if ("英" in ex.subject or "english" in ex.subject.lower()) else "数学"
        prompt = strip_leading_question_number(ex.prompt)
        diff = (ex.difficulty or "standard").strip().lower()
        if diff not in ("easy", "standard", "challenge"):
            diff = "standard"

        k_keys = self.normalize_knowledge_keys(
            subject,
            ex.knowledge_keys,
            f"{prompt}\n{ex.reference_solution}\n{ex.unit_hint}",
            grade_num=ex.grade_num,
            semester=ex.semester or "上册",
        )
        exact = (ex.exact_answer or "").strip() or None
        verify_expr = (ex.verify_expr or "").strip() or None
        verified_status = ex.verified_status or "unverified"
        quality = float(ex.quality_score)

        if subject == "数学" and verify_expr:
            ev = safe_eval_math_expr(verify_expr)
            if ev.ok and ev.exact_str:
                unit = normalize_unit(ex.require_unit)
                canonical = f"{ev.exact_str}{unit}" if unit else ev.exact_str
                if ex.question_type != K12QuestionType.CHOICE:
                    if exact:
                        parsed = parse_exact_math_value(exact)
                        if parsed is not None and ev.value_fraction is not None and parsed.value == ev.value_fraction:
                            verified_status = "sympy_ok"
                            quality = min(1.0, max(quality, 0.96))
                        else:
                            exact = canonical
                            verified_status = "sympy_corrected"
                            quality = min(1.0, max(quality, 0.92))
                    else:
                        exact = canonical
                        verified_status = "sympy_corrected"
                        quality = min(1.0, max(quality, 0.92))
                else:
                    verified_status = "sympy_ok"
                    quality = min(1.0, max(quality, 0.95))
        elif subject == "英语" and ex.question_type == K12QuestionType.SENTENCE_ORDER and exact:
            m = re.search(r"[：:]\s*([^\n]+)", prompt)
            if m and "/" in m.group(1):
                raw_bag = re.sub(r"\([?.!]\)\s*$", "", m.group(1)).strip()
                words = [w.strip() for w in raw_bag.split("/") if w.strip()]
                ok_bag, _ = validate_sentence_order_tokens(words, exact)
                if ok_bag:
                    verified_status = "token_ok"
                    quality = min(1.0, max(quality, 0.95))

        stem_hash = compute_stem_hash(subject, prompt)
        region = normalize_region(ex.region)
        track = normalize_track(ex.track, subject=subject)
        return ex.model_copy(
            update={
                "subject": subject,
                "prompt": prompt,
                "exact_answer": exact,
                "verify_expr": verify_expr,
                "knowledge_keys": k_keys,
                "difficulty": diff,
                "region": region,
                "track": track,
                "verified_status": verified_status,
                "quality_score": round(quality, 3),
                "stem_hash": stem_hash,
            }
        )

    def upsert_exemplar(self, exemplar: ExamExemplar) -> tuple[ExamExemplar, bool]:
        """写入单道母题；按 `stem_hash` 去重，若已存在则补全缺失答案并返回 `(existing, False)`。"""
        clean = self.verify_exemplar(exemplar)
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM exam_exemplars WHERE stem_hash = ? LIMIT 1",
                (clean.stem_hash,),
            ).fetchone()
            if existing is not None:
                # 若旧记录缺少答案/解析/设坑点而新记录有，顺手补齐
                old = self._row_to_exemplar(existing)
                merged_ans = old.exact_answer or clean.exact_answer
                merged_sol = old.reference_solution or clean.reference_solution
                merged_trap = old.trap_type or clean.trap_type
                merged_expr = old.verify_expr or clean.verify_expr
                if (
                    merged_ans != old.exact_answer
                    or merged_sol != old.reference_solution
                    or merged_trap != old.trap_type
                    or merged_expr != old.verify_expr
                ):
                    self._conn.execute(
                        """
                        UPDATE exam_exemplars
                        SET exact_answer = ?, reference_solution = ?, trap_type = ?, verify_expr = ?
                        WHERE exemplar_id = ?
                        """,
                        (merged_ans, merged_sol, merged_trap, merged_expr, old.exemplar_id),
                    )
                    self._conn.commit()
                    old = old.model_copy(
                        update={
                            "exact_answer": merged_ans,
                            "reference_solution": merged_sol,
                            "trap_type": merged_trap,
                            "verify_expr": merged_expr,
                        }
                    )
                return old, False

            self._conn.execute(
                """
                INSERT INTO exam_exemplars (
                    exemplar_id, subject, grade_num, semester, unit_hint, region, track,
                    question_type, prompt, exact_answer, accepted_answers_json,
                    verify_expr, require_unit, reference_solution, knowledge_keys_json,
                    difficulty, trap_type, audio_script, source_file, source_page,
                    source_kind, verified_status, quality_score, stem_hash, usage_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean.exemplar_id,
                    clean.subject,
                    clean.grade_num,
                    clean.semester,
                    clean.unit_hint,
                    clean.region,
                    clean.track,
                    clean.question_type.value,
                    clean.prompt,
                    clean.exact_answer,
                    json.dumps(clean.accepted_answers, ensure_ascii=False),
                    clean.verify_expr,
                    clean.require_unit,
                    clean.reference_solution,
                    json.dumps(clean.knowledge_keys, ensure_ascii=False),
                    clean.difficulty,
                    clean.trap_type,
                    clean.audio_script,
                    clean.source_file,
                    clean.source_page,
                    clean.source_kind,
                    clean.verified_status,
                    clean.quality_score,
                    clean.stem_hash,
                    clean.usage_count,
                    clean.created_at or _utc_now_iso(),
                ),
            )
            self._conn.commit()
            return clean, True

    def add_exemplars(self, items: list[ExamExemplar]) -> tuple[int, int, list[ExamExemplar]]:
        added = 0
        dups = 0
        saved: list[ExamExemplar] = []
        for item in items:
            ex, is_new = self.upsert_exemplar(item)
            saved.append(ex)
            if is_new:
                added += 1
            else:
                dups += 1
        return added, dups, saved

    def promote_question(
        self,
        question: ExamQuestion,
        *,
        subject: str = "数学",
        grade_num: int = 3,
        semester: str = "上册",
        difficulty: str = "standard",
        trap_type: str = "",
        source_file: str = "verified_generated_bank",
        unit_hint: str = "",
        region: str = DEFAULT_REGION,
        track: str = TRACK_SCHOOL_SYNC,
        verify_expr: str | None = None,
    ) -> tuple[ExamExemplar, bool]:
        """将通过质检的优质考题沉淀回母题库，实现数据飞轮。"""
        ex = ExamExemplar(
            subject=subject,
            grade_num=grade_num,
            semester=semester,
            unit_hint=unit_hint,
            region=normalize_region(region),
            track=normalize_track(track, subject=subject),
            question_type=question.question_type,
            prompt=question.prompt,
            exact_answer=question.exact_answer,
            accepted_answers=list(question.accepted_answers),
            verify_expr=verify_expr,
            require_unit=question.require_unit,
            reference_solution=question.reference_solution,
            knowledge_keys=list(question.knowledge_keys),
            difficulty=difficulty,
            trap_type=trap_type,
            audio_script=question.audio_script,
            source_file=source_file,
            source_page=1,
            source_kind="high_quality_generated",
            quality_score=0.88,
        )
        return self.upsert_exemplar(ex)

    def retrieve_for_generation(
        self,
        *,
        subject: str,
        grade_num: int,
        semester: str = "",
        target_keys: list[str] | None = None,
        allowed_keys: list[str] | None = None,
        difficulty: str = "standard",
        question_types: list[K12QuestionType] | None = None,
        unit_hint: str = "",
        region: str | None = None,
        track: str | None = None,
        limit: int = 5,
        exclude_prompts: list[str] | None = None,
        record_usage: bool = True,
    ) -> list[ExamExemplar]:
        """为自动出题多维检索最契合的真题母题（支持分地区 + 分赛道 + 严守防超纲 + 轮换防重复）。"""
        subj = "英语" if ("英" in (subject or "") or "english" in (subject or "").lower()) else "数学"
        allowed_set = set(allowed_keys or [])
        target_set = set(target_keys or [])
        want_types = {qt.value for qt in (question_types or [])}
        excl_hashes = {compute_stem_hash(subj, p) for p in (exclude_prompts or []) if p}
        norm_diff = (difficulty or "standard").strip().lower()
        unit_low = (unit_hint or "").strip().lower()
        want_region = normalize_region(region) if region else DEFAULT_REGION
        has_specific_region = want_region != DEFAULT_REGION
        want_track = normalize_track(track, subject=subj) if track else ""
        is_olympiad_track = want_track in (TRACK_OLYMPIAD_MATH, TRACK_OLYMPIAD_ENGLISH)

        with self._lock:
            # 优先拉取同赛道/同地区候选，避免大库截断漏掉目标赛道母题
            if want_track:
                rows = self._conn.execute(
                    """
                    SELECT * FROM exam_exemplars
                    WHERE subject = ? AND grade_num <= ?
                    ORDER BY
                        CASE WHEN track = ? THEN 0 ELSE 1 END ASC,
                        CASE WHEN region = ? THEN 0 WHEN region = '全国通用' THEN 1 ELSE 2 END ASC,
                        quality_score DESC,
                        usage_count ASC,
                        created_at DESC
                    LIMIT 500
                    """,
                    (subj, int(grade_num), want_track, want_region),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM exam_exemplars
                    WHERE subject = ? AND grade_num <= ?
                    ORDER BY
                        CASE WHEN region = ? THEN 0 WHEN region = '全国通用' THEN 1 ELSE 2 END ASC,
                        quality_score DESC,
                        usage_count ASC,
                        created_at DESC
                    LIMIT 500
                    """,
                    (subj, int(grade_num), want_region),
                ).fetchall()

        scored: list[tuple[float, ExamExemplar]] = []
        for r in rows:
            ex = self._row_to_exemplar(r)
            if ex.stem_hash in excl_hashes:
                continue
            # 防超纲硬边界：校内同步模式严查学段上限；奥数/竞赛赛道允许同年级竞赛母题
            if not is_olympiad_track and allowed_set and ex.knowledge_keys and any(k not in allowed_set for k in ex.knowledge_keys):
                continue

            score = 0.0
            overlap = len(target_set.intersection(ex.knowledge_keys)) if target_set else 0
            score += overlap * 6.0

            # 赛道权重：奥数/竞赛赛道强优先同类竞赛母题；校内同步压制奥数题防止污染常规卷
            if want_track:
                if ex.track == want_track:
                    score += 8.0
                elif want_track == TRACK_SCHOOL_SYNC and ex.track != TRACK_SCHOOL_SYNC:
                    score -= 5.0
                else:
                    score -= 3.0

            # 地区权重：精确命中地区最高，省域前缀次之，全国通用作保底
            if has_specific_region:
                if ex.region == want_region:
                    score += 6.0
                elif len(want_region) >= 2 and ex.region.startswith(want_region[:2]):
                    score += 3.5
                elif ex.region == DEFAULT_REGION:
                    score += 0.5
                else:
                    score -= 1.0

            if ex.grade_num == grade_num:
                score += 3.0
            elif ex.grade_num == grade_num - 1:
                score += 1.0

            if semester and ex.semester and ex.semester == semester:
                score += 1.6
            if unit_low and ex.unit_hint and (unit_low in ex.unit_hint.lower() or ex.unit_hint.lower() in unit_low):
                score += 3.5
            if ex.difficulty == norm_diff:
                score += 1.2
            if want_types and ex.question_type.value in want_types:
                score += 1.0
            if ex.verified_status in ("sympy_ok", "sympy_corrected", "token_ok"):
                score += 0.8
            if ex.trap_type:
                score += 0.5
            if ex.reference_solution:
                score += 0.3
            score += ex.quality_score * 1.5
            score -= min(2.0, ex.usage_count * 0.25)

            # 若调用方指定了 target_keys，至少满足：知识点命中 / 单元命中 / 赛道命中同年级 / 同年级同学期
            if target_set and overlap == 0 and not (unit_low and unit_low in (ex.unit_hint or "").lower()):
                same_track_grade = bool(is_olympiad_track and ex.track == want_track and ex.grade_num == grade_num)
                same_term = ex.grade_num == grade_num and (not semester or not ex.semester or ex.semester == semester)
                if not (same_track_grade or same_term):
                    continue
                if not same_track_grade:
                    score -= 2.0

            scored.append((score, ex))

        scored.sort(key=lambda item: item[0], reverse=True)

        # 尽量保证选出的母题覆盖不同题型，避免 5 道全是口算题
        picked: list[ExamExemplar] = []
        seen_types: dict[str, int] = {}
        overflow: list[ExamExemplar] = []
        for _, ex in scored:
            t_key = ex.question_type.value
            if seen_types.get(t_key, 0) < 2:
                picked.append(ex)
                seen_types[t_key] = seen_types.get(t_key, 0) + 1
            else:
                overflow.append(ex)
            if len(picked) >= limit:
                break

        if len(picked) < limit:
            for ex in overflow:
                picked.append(ex)
                if len(picked) >= limit:
                    break

        if record_usage and picked:
            with self._lock:
                self._conn.executemany(
                    "UPDATE exam_exemplars SET usage_count = usage_count + 1 WHERE exemplar_id = ?",
                    [(ex.exemplar_id,) for ex in picked],
                )
                self._conn.commit()

        return picked

    def list_exemplars(
        self,
        *,
        subject: str | None = None,
        grade_num: int | None = None,
        semester: str | None = None,
        knowledge_key: str | None = None,
        source_file: str | None = None,
        region: str | None = None,
        track: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExamExemplar]:
        clauses: list[str] = []
        params: list[Any] = []
        if subject:
            subj = "英语" if ("英" in subject or "english" in subject.lower()) else "数学"
            clauses.append("subject = ?")
            params.append(subj)
        if grade_num is not None:
            clauses.append("grade_num = ?")
            params.append(int(grade_num))
        if semester:
            clauses.append("semester = ?")
            params.append(semester.strip())
        if knowledge_key:
            clauses.append("knowledge_keys_json LIKE ?")
            params.append(f"%{knowledge_key.strip()}%")
        if source_file:
            clauses.append("source_file = ?")
            params.append(source_file.strip())
        if region and region.strip() and region.strip() not in ("全部", "不限", "all"):
            clauses.append("region = ?")
            params.append(normalize_region(region))
        if track and track.strip() and track.strip() not in ("全部", "不限", "all"):
            clauses.append("track = ?")
            params.append(normalize_track(track))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT * FROM exam_exemplars
                {where_sql}
                ORDER BY created_at DESC, source_page ASC
                LIMIT ? OFFSET ?
                """,
                (*params, max(1, min(500, int(limit))), max(0, int(offset))),
            ).fetchall()
        return [self._row_to_exemplar(r) for r in rows]

    def delete_exemplar(self, exemplar_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM exam_exemplars WHERE exemplar_id = ?",
                (exemplar_id.strip(),),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_by_source(self, source_file: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM exam_exemplars WHERE source_file = ?",
                (source_file.strip(),),
            )
            self._conn.execute(
                "DELETE FROM exemplar_imports WHERE source_file = ?",
                (source_file.strip(),),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def record_import(self, report: ExemplarImportReport, *, file_sha256: str = "") -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO exemplar_imports (
                    import_id, source_file, file_sha256, subject, grade_num, semester,
                    parse_mode, pages_processed, extracted_count, added_count,
                    skipped_duplicate_count, verified_count, provider, model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.import_id,
                    report.source_file,
                    file_sha256,
                    report.subject,
                    report.grade_num,
                    report.semester,
                    report.parse_mode,
                    report.pages_processed,
                    report.extracted_count,
                    report.added_count,
                    report.skipped_duplicate_count,
                    report.verified_count,
                    report.provider,
                    report.model,
                    _utc_now_iso(),
                ),
            )
            self._conn.commit()

    def has_imported_sha256(self, file_sha256: str) -> bool:
        if not file_sha256:
            return False
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM exemplar_imports WHERE file_sha256 = ? AND added_count > 0 LIMIT 1",
                (file_sha256,),
            ).fetchone()
            return row is not None

    def list_imports(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM exemplar_imports ORDER BY created_at DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            total = int(self._conn.execute("SELECT COUNT(*) FROM exam_exemplars").fetchone()[0])
            by_subject = {
                str(r[0]): int(r[1])
                for r in self._conn.execute(
                    "SELECT subject, COUNT(*) FROM exam_exemplars GROUP BY subject"
                ).fetchall()
            }
            by_grade = [
                {"subject": str(r[0]), "grade_num": int(r[1]), "semester": str(r[2] or ""), "count": int(r[3])}
                for r in self._conn.execute(
                    """
                    SELECT subject, grade_num, semester, COUNT(*)
                    FROM exam_exemplars
                    GROUP BY subject, grade_num, semester
                    ORDER BY subject, grade_num, semester
                    """
                ).fetchall()
            ]
            sources = [
                {
                    "source_file": str(r[0]),
                    "subject": str(r[1]),
                    "grade_num": int(r[2]),
                    "semester": str(r[3] or ""),
                    "count": int(r[4]),
                    "latest_at": str(r[5] or ""),
                }
                for r in self._conn.execute(
                    """
                    SELECT source_file, subject, grade_num, semester, COUNT(*), MAX(created_at)
                    FROM exam_exemplars
                    WHERE source_file != ''
                    GROUP BY source_file, subject, grade_num, semester
                    ORDER BY MAX(created_at) DESC
                    LIMIT 50
                    """
                ).fetchall()
            ]
            verified_count = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM exam_exemplars WHERE verified_status IN ('sympy_ok', 'sympy_corrected', 'token_ok')"
                ).fetchone()[0]
            )
            by_track = {
                str(r[0]): int(r[1])
                for r in self._conn.execute(
                    "SELECT track, COUNT(*) FROM exam_exemplars GROUP BY track"
                ).fetchall()
            }
            by_region = {
                str(r[0]): int(r[1])
                for r in self._conn.execute(
                    "SELECT region, COUNT(*) FROM exam_exemplars GROUP BY region ORDER BY COUNT(*) DESC LIMIT 30"
                ).fetchall()
            }
        return {
            "db_path": str(self.db_path),
            "total_exemplars": total,
            "verified_exemplars": verified_count,
            "by_subject": by_subject,
            "by_track": by_track,
            "by_region": by_region,
            "by_grade": by_grade,
            "sources": sources,
        }

    def export_jsonl(self, dest_path: str | Path, *, subject: str | None = None) -> int:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        items = self.list_exemplars(subject=subject, limit=500)
        with dest.open("w", encoding="utf-8") as f:
            for ex in items:
                f.write(ex.model_dump_json() + "\n")
        return len(items)

    def import_jsonl(self, src_path: str | Path) -> ExemplarImportReport:
        src = Path(src_path)
        raw_text = src.read_text(encoding="utf-8")
        items: list[ExamExemplar] = []
        warnings: list[str] = []
        if src.suffix.lower() == ".json":
            data = json.loads(raw_text)
            rows = data if isinstance(data, list) else data.get("exemplars") or data.get("questions") or []
            for idx, obj in enumerate(rows, start=1):
                try:
                    if isinstance(obj, dict):
                        obj = dict(obj)
                        obj.setdefault("source_file", src.name)
                        obj.setdefault("source_kind", "jsonl")
                        items.append(ExamExemplar.model_validate(obj))
                except Exception as exc:
                    warnings.append(f"第 {idx} 条 JSON 跳过：{exc}")
        else:
            for idx, line in enumerate(raw_text.splitlines(), start=1):
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        obj.setdefault("source_file", src.name)
                        obj.setdefault("source_kind", "jsonl")
                        items.append(ExamExemplar.model_validate(obj))
                except Exception as exc:
                    warnings.append(f"第 {idx} 行 JSONL 跳过：{exc}")

        added, dups, saved = self.add_exemplars(items)
        meta = infer_paper_metadata_from_name(src.name)
        verified_n = sum(1 for x in saved if x.verified_status in ("sympy_ok", "sympy_corrected", "token_ok"))
        corr_n = sum(1 for x in saved if x.verified_status == "sympy_corrected")
        report = ExemplarImportReport(
            source_file=src.name,
            subject=saved[0].subject if saved else meta["subject"],
            grade_num=saved[0].grade_num if saved else meta["grade_num"],
            semester=saved[0].semester if saved else meta["semester"],
            parse_mode="jsonl",
            pages_processed=1,
            extracted_count=len(items),
            added_count=added,
            skipped_duplicate_count=dups,
            verified_count=verified_n,
            auto_corrected_count=corr_n,
            provider="offline",
            model="jsonl",
            warnings=warnings,
            exemplars=saved[:20],
        )
        self.record_import(report, file_sha256=hashlib.sha256(src.read_bytes()).hexdigest())
        return report

    # ------------------------------------------------------------------
    # 只读教材库 + 概念易错卡 RAG 检索（供数学 & 英语出题引擎直接复用）
    # ------------------------------------------------------------------
    def retrieve_math_kb_context(
        self,
        *,
        grade_num: int,
        semester: str,
        target_keys: list[str],
        allowed_keys: list[str],
        difficulty: str = "standard",
        lesson_doc_ids: list[str] | None = None,
        unit_title: str = "",
        region: str | None = None,
        track: str | None = None,
        max_textbook_snippets: int = 4,
        max_concept_snippets: int = 3,
        max_exemplars: int = 5,
        exclude_prompts: list[str] | None = None,
        record_usage: bool = True,
    ) -> KBContextBundle:
        """为数学出题检索三路参考：人教版课本例题/练习 + 概念卡易错点 + 真题母题。"""
        textbook_snippets: list[dict[str, str]] = []
        concept_snippets: list[dict[str, str]] = []
        refs: list[str] = []

        meta_db = self.kb_dir / "kb_meta.db"
        if meta_db.is_file():
            grade_cn = _GRADE_CN_MAP.get(grade_num, "三年级")
            keywords: list[str] = []
            for k in target_keys:
                meta = self.math_km.topics.get(k)
                if meta:
                    keywords.append(meta.title)
                    keywords.extend(meta.keywords[:5])
            if unit_title:
                keywords.append(re.sub(r"^\d+[\s.、]*", "", unit_title).strip())
            keywords = [kw for kw in dict.fromkeys(keywords) if kw]

            conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
            conn.row_factory = sqlite3.Row
            try:
                # 1) 检索对应年级学期人教版课本中的例题/做一做/练习
                file_rows = conn.execute(
                    "SELECT file_id, file_name FROM kb_files WHERE kb_id = ?",
                    (TEXTBOOK_KB_ID,),
                ).fetchall()
                target_file_id = ""
                for fr in file_rows:
                    norm_fn = _normalize_filename(str(fr["file_name"] or ""))
                    if grade_cn in norm_fn and semester in norm_fn:
                        target_file_id = str(fr["file_id"])
                        break

                doc_rows: list[sqlite3.Row] = []
                if lesson_doc_ids:
                    placeholders = ",".join("?" for _ in lesson_doc_ids[:12])
                    doc_rows = conn.execute(
                        f"SELECT doc_id, doc_json FROM kb_documents WHERE doc_id IN ({placeholders})",
                        tuple(lesson_doc_ids[:12]),
                    ).fetchall()
                elif target_file_id:
                    doc_rows = conn.execute(
                        "SELECT doc_id, doc_json FROM kb_documents WHERE file_id = ?",
                        (target_file_id,),
                    ).fetchall()

                scored_tb: list[tuple[float, dict[str, str]]] = []
                for dr in doc_rows:
                    try:
                        d = json.loads(dr["doc_json"])
                    except Exception:
                        continue
                    bc = [str(x).strip() for x in (d.get("breadcrumbs") or []) if str(x).strip()]
                    path = " / ".join(bc)
                    content = _clean_kb_text(str(d.get("content") or ""))
                    if len(content) < 20:
                        continue
                    combined = f"{path}\n{content}"
                    kw_hits = sum(1 for kw in keywords if kw in combined)
                    if not lesson_doc_ids and kw_hits == 0:
                        continue
                    score = kw_hits * 4.0 + (3.0 if lesson_doc_ids else 0.0)
                    # 优先召回课本中的例题、做一做、练习题、阅读与理解
                    if any(tag in path for tag in ("做一做", "练习", "例", "阅读与理解", "想一想", "整理和复习")):
                        score += 3.5
                    if any(ch in content for ch in ("？", "?", "=", "＋", "+", "×", "÷", "/")):
                        score += 1.5
                    scored_tb.append(
                        (
                            score,
                            {
                                "doc_id": str(dr["doc_id"]),
                                "path": path,
                                "content": content[:420],
                            },
                        )
                    )
                scored_tb.sort(key=lambda x: x[0], reverse=True)
                seen_tb_paths: set[str] = set()
                for _, item in scored_tb:
                    if item["path"] in seen_tb_paths:
                        continue
                    seen_tb_paths.add(item["path"])
                    textbook_snippets.append(item)
                    refs.append(f"教材:{item['path']}")
                    if len(textbook_snippets) >= max_textbook_snippets:
                        break

                # 2) 检索 30 课概念卡中的核心规则与易错点
                c_files = conn.execute(
                    "SELECT file_id, file_name FROM kb_files WHERE kb_id = ?",
                    (CONCEPTS_KB_ID,),
                ).fetchall()
                matched_c_fids = [
                    str(cf["file_id"])
                    for cf in c_files
                    if any(str(cf["file_name"] or "").startswith(k) for k in target_keys)
                ]
                if matched_c_fids:
                    ph = ",".join("?" for _ in matched_c_fids[:6])
                    c_rows = conn.execute(
                        f"SELECT doc_id, doc_json FROM kb_documents WHERE file_id IN ({ph})",
                        tuple(matched_c_fids[:6]),
                    ).fetchall()
                    scored_c: list[tuple[float, dict[str, str]]] = []
                    for cr in c_rows:
                        try:
                            d = json.loads(cr["doc_json"])
                        except Exception:
                            continue
                        bc = [str(x).strip() for x in (d.get("breadcrumbs") or []) if str(x).strip()]
                        path = " / ".join(bc)
                        content = _clean_kb_text(str(d.get("content") or ""))
                        if len(content) < 20:
                            continue
                        score = 1.0
                        if any(tag in path or tag in content for tag in ("易错", "注意", "陷阱", "常见错误", "避坑")):
                            score += 5.0
                        if any(tag in path for tag in ("例题", "示例", "规则", "方法", "要点")):
                            score += 2.5
                        scored_c.append(
                            (
                                score,
                                {
                                    "doc_id": str(cr["doc_id"]),
                                    "path": path,
                                    "content": content[:360],
                                },
                            )
                        )
                    scored_c.sort(key=lambda x: x[0], reverse=True)
                    for _, item in scored_c[:max_concept_snippets]:
                        concept_snippets.append(item)
                        refs.append(f"概念卡:{item['path']}")
            finally:
                conn.close()

        # 3) 检索结构化真题母题库
        exemplars = self.retrieve_for_generation(
            subject="数学",
            grade_num=grade_num,
            semester=semester,
            target_keys=target_keys,
            allowed_keys=allowed_keys,
            difficulty=difficulty,
            unit_hint=unit_title,
            region=region,
            track=track,
            limit=max_exemplars,
            exclude_prompts=exclude_prompts,
            record_usage=record_usage,
        )
        for ex in exemplars:
            tag = f"{ex.region}/{ex.track}" if ex.track != TRACK_SCHOOL_SYNC or ex.region != DEFAULT_REGION else ""
            prefix = f"真题[{tag}]:" if tag else "真题:"
            refs.append(f"{prefix}{ex.source_file or ex.exemplar_id}#p{ex.source_page}")

        return KBContextBundle(
            textbook_snippets=textbook_snippets,
            concept_snippets=concept_snippets,
            exemplars=exemplars,
            references_used=list(dict.fromkeys(refs)),
        )

    def retrieve_english_kb_context(
        self,
        *,
        grade_num: int,
        semester: str,
        unit_title: str,
        target_keys: list[str],
        allowed_keys: list[str],
        difficulty: str = "standard",
        lesson_doc_ids: list[str] | None = None,
        region: str | None = None,
        track: str | None = None,
        max_textbook_snippets: int = 4,
        max_concept_snippets: int = 3,
        max_exemplars: int = 5,
        exclude_prompts: list[str] | None = None,
        record_usage: bool = True,
    ) -> KBContextBundle:
        """为英语出题检索三路参考：PEP 课本原文 + 英语概念卡语法陷阱 + 英语真题母题。"""
        textbook_snippets: list[dict[str, str]] = []
        concept_snippets: list[dict[str, str]] = []
        refs: list[str] = []

        meta_db = self.kb_dir / "kb_meta.db"
        if meta_db.is_file():
            grade_cn = _GRADE_CN_MAP.get(max(3, grade_num), "三年级")
            m_uc = re.search(r"(unit\s*\d+|recycle\s*\d+)", unit_title or "", re.IGNORECASE)
            unit_code = m_uc.group(1).lower() if m_uc else ""
            unit_words = [
                w.lower()
                for w in re.findall(r"[A-Za-z]{3,}", unit_title or "")
                if w.lower() not in ("unit", "recycle", "part", "the", "and")
            ]

            conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
            conn.row_factory = sqlite3.Row
            try:
                # 1) PEP 课本真实课文与练习切片
                doc_rows: list[sqlite3.Row] = []
                if lesson_doc_ids:
                    ph = ",".join("?" for _ in lesson_doc_ids[:10])
                    doc_rows = conn.execute(
                        f"SELECT doc_id, doc_json FROM kb_documents WHERE doc_id IN ({ph})",
                        tuple(lesson_doc_ids[:10]),
                    ).fetchall()
                else:
                    f_row = conn.execute(
                        """
                        SELECT file_id FROM kb_files
                        WHERE kb_id = ? AND file_name LIKE ? AND file_name LIKE ?
                        LIMIT 1
                        """,
                        (ENGLISH_TEXTBOOK_KB_ID, f"%{grade_cn}%", f"%{semester}%"),
                    ).fetchone()
                    if f_row:
                        doc_rows = conn.execute(
                            "SELECT doc_id, doc_json FROM kb_documents WHERE file_id = ?",
                            (str(f_row["file_id"]),),
                        ).fetchall()

                scored_tb: list[tuple[float, dict[str, str]]] = []
                for dr in doc_rows:
                    try:
                        d = json.loads(dr["doc_json"])
                    except Exception:
                        continue
                    bc = [str(x).strip() for x in (d.get("breadcrumbs") or []) if str(x).strip()]
                    path = " / ".join(bc)
                    content = _clean_kb_text(str(d.get("content") or ""))
                    if len(content) < 18:
                        continue
                    low_all = f"{path}\n{content}".lower()
                    score = 3.0 if lesson_doc_ids else 0.0
                    if unit_code and unit_code in low_all:
                        score += 5.0
                    score += sum(3.0 for w in unit_words if w in low_all)
                    if any(tag in low_all for tag in ("let's talk", "let's learn", "read and write", "let's check", "story")):
                        score += 3.0
                    if not lesson_doc_ids and score < 2.5:
                        continue
                    scored_tb.append(
                        (
                            score,
                            {
                                "doc_id": str(dr["doc_id"]),
                                "path": path,
                                "content": content[:420],
                            },
                        )
                    )
                scored_tb.sort(key=lambda x: x[0], reverse=True)
                for _, item in scored_tb[:max_textbook_snippets]:
                    textbook_snippets.append(item)
                    refs.append(f"PEP教材:{item['path']}")

                # 2) 英语概念卡核心语法规则与高频错因
                c_files = conn.execute(
                    "SELECT file_id, file_name FROM kb_files WHERE kb_id = ?",
                    (ENGLISH_CONCEPTS_KB_ID,),
                ).fetchall()
                matched_c_fids = [
                    str(cf["file_id"])
                    for cf in c_files
                    if any(str(cf["file_name"] or "").startswith(k) for k in target_keys)
                ]
                if matched_c_fids:
                    ph = ",".join("?" for _ in matched_c_fids[:6])
                    c_rows = conn.execute(
                        f"SELECT doc_id, doc_json FROM kb_documents WHERE file_id IN ({ph})",
                        tuple(matched_c_fids[:6]),
                    ).fetchall()
                    scored_c: list[tuple[float, dict[str, str]]] = []
                    for cr in c_rows:
                        try:
                            d = json.loads(cr["doc_json"])
                        except Exception:
                            continue
                        bc = [str(x).strip() for x in (d.get("breadcrumbs") or []) if str(x).strip()]
                        path = " / ".join(bc)
                        content = _clean_kb_text(str(d.get("content") or ""))
                        if len(content) < 18:
                            continue
                        score = 1.0
                        if any(tag in path or tag in content for tag in ("易错", "陷阱", "规则", "对比", "中式")):
                            score += 4.5
                        scored_c.append(
                            (
                                score,
                                {
                                    "doc_id": str(cr["doc_id"]),
                                    "path": path,
                                    "content": content[:360],
                                },
                            )
                        )
                    scored_c.sort(key=lambda x: x[0], reverse=True)
                    for _, item in scored_c[:max_concept_snippets]:
                        concept_snippets.append(item)
                        refs.append(f"英语概念卡:{item['path']}")
            finally:
                conn.close()

        # 若 kb_meta.db 无对应概念卡文本，直接从内置 ENGLISH_CONCEPT_CARD_MAP 补足语法规则与易错陷阱
        if not concept_snippets:
            for k in target_keys[:2]:
                card = ENGLISH_CONCEPT_CARD_MAP.get(k)
                if card:
                    rules_txt = "；".join(card.core_rules[:3])
                    pitfall_txt = (
                        "；".join(f"错例:{w}→正:{fx}" for w, fx in card.common_mistakes[:2])
                        if card.common_mistakes
                        else ""
                    )
                    concept_snippets.append(
                        {
                            "doc_id": k,
                            "path": f"英语概念卡 / {card.title}",
                            "content": f"{rules_txt}。{pitfall_txt}"[:360],
                        }
                    )
                    refs.append(f"英语概念卡:{card.title}")

        exemplars = self.retrieve_for_generation(
            subject="英语",
            grade_num=max(3, grade_num),
            semester=semester,
            target_keys=target_keys,
            allowed_keys=allowed_keys,
            difficulty=difficulty,
            unit_hint=unit_title,
            region=region,
            track=track,
            limit=max_exemplars,
            exclude_prompts=exclude_prompts,
            record_usage=record_usage,
        )
        for ex in exemplars:
            tag = f"{ex.region}/{ex.track}" if ex.track != TRACK_SCHOOL_SYNC or ex.region != DEFAULT_REGION else ""
            prefix = f"英语真题[{tag}]:" if tag else "英语真题:"
            refs.append(f"{prefix}{ex.source_file or ex.exemplar_id}#p{ex.source_page}")

        return KBContextBundle(
            textbook_snippets=textbook_snippets,
            concept_snippets=concept_snippets,
            exemplars=exemplars,
            references_used=list(dict.fromkeys(refs)),
        )


def _render_pdf_page_jpeg(pdf_doc: Any, page_idx: int, *, scale: float = 1.9, max_side: int = 1600) -> bytes:
    """将 pypdfium2 单页渲染为清晰 JPEG 字节（适配 Gemini / Qwen-VL 视觉拆题）。"""
    from PIL import Image

    page = pdf_doc[page_idx]
    bitmap = page.render(scale=scale)
    pil_img = bitmap.to_pil()
    if pil_img.mode != "RGB":
        pil_img = pil_img.convert("RGB")
    w, h = pil_img.size
    if max(w, h) > max_side:
        ratio = max_side / float(max(w, h))
        pil_img = pil_img.resize((max(1, int(w * ratio)), max(1, int(h * ratio))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    pil_img.save(buf, format="JPEG", quality=85, optimize=True)
    return buf.getvalue()


def _should_use_vision_for_pdf_page(page_text: str, parse_mode: str, has_llm: bool) -> bool:
    if not has_llm:
        return False
    mode = (parse_mode or "auto").strip().lower()
    if mode == "vision":
        return True
    if mode == "text":
        return len(page_text.strip()) < 20
    # auto 模式：扫描件（文字少于 140 字）或包含几何/看图/分数符号等易失真版式时自动走视觉+文字双模
    clean = page_text.strip()
    if len(clean) < 140:
        return True
    if any(kw in clean for kw in _VISION_HINT_KEYWORDS):
        return True
    # 若存在大量孤立单行数字（PDF 分数竖排拆裂常见特征）也切视觉
    short_num_lines = sum(1 for ln in clean.splitlines() if re.fullmatch(r"\s*\d{1,3}\s*", ln))
    if short_num_lines >= 6:
        return True
    return False


def _offline_parse_markdown_questions(
    text: str,
    *,
    subject: str,
    grade_num: int,
    semester: str,
    unit_hint: str,
    source_file: str,
    source_page: int = 1,
    source_kind: str = "markdown",
    region: str = DEFAULT_REGION,
    track: str = TRACK_SCHOOL_SYNC,
) -> list[ExamExemplar]:
    """0 API 费用确定性解析 Markdown / 纯文本真题（支持常见 `1. ... 答案：... 解析：...` 格式）。"""
    raw = (text or "").strip()
    if not raw:
        return []

    # 按题号切块（如 `1.`、`### 第 1 题`、`1、`）
    blocks = re.split(
        r"(?m)(?=^(?:###\s*第\s*\d+\s*题|\d+[.、]\s+|第\s*\d+\s*题[：:.\s]))",
        raw,
    )
    items: list[ExamExemplar] = []
    is_en = "英" in subject or "english" in subject.lower()

    for blk in blocks:
        chunk = blk.strip()
        if len(chunk) < 6:
            continue
        # 跳过纯标题行
        if chunk.startswith("# ") or (chunk.startswith("## ") and "\n" not in chunk):
            continue

        ans_m = re.search(r"(?:参考答案|标准答案|答案)\s*[：:]\s*([^\n]+)", chunk)
        sol_m = re.search(r"(?:参考解析|解析|详解)\s*[：:]\s*([^\n]+)", chunk)
        trap_m = re.search(r"(?:易错点|设坑点|常见错因)\s*[：:]\s*([^\n]+)", chunk)
        expr_m = re.search(r"(?:验算式|verify_expr)\s*[：:]\s*([^\n]+)", chunk)
        audio_m = re.search(r"(?:听力原文|audio_script)\s*[：:]\s*([^\n]+)", chunk)

        # 去掉答案/解析/标签行，保留干净题干
        stem_lines: list[str] = []
        for ln in chunk.splitlines():
            s = ln.strip()
            if not s or s.startswith("### "):
                continue
            if re.match(r"^(?:[-*]\s*)?(?:\*\*)?(?:参考答案|标准答案|答案|参考解析|解析|详解|易错点|设坑点|常见错因|验算式|verify_expr|听力原文|audio_script)\b", s):
                continue
            stem_lines.append(s)
        prompt = strip_leading_question_number("\n".join(stem_lines).strip())
        if len(prompt) < 4:
            continue

        # 推断题型
        if is_en:
            if audio_m or "听录音" in prompt:
                qt = K12QuestionType.DICTATION if ("拼写" in prompt or "听写" in prompt) else K12QuestionType.LISTENING_CHOICE
            elif "连词成句" in prompt or ("/" in prompt and "(" in prompt):
                qt = K12QuestionType.SENTENCE_ORDER
            elif re.search(r"\bA\.\s*.+\bB\.", prompt, re.DOTALL):
                qt = K12QuestionType.CHOICE
            elif "写话" in prompt or "阅读" in prompt:
                qt = K12QuestionType.READING_WRITING
            else:
                qt = K12QuestionType.FILL_BLANK
        else:
            if re.search(r"\bA[.、]\s*.+\bB[.、]", prompt, re.DOTALL):
                qt = K12QuestionType.CHOICE
            elif any(w in prompt for w in ("计算", "竖式", "口算")) or re.search(r"\d+\s*[+\-×÷]\s*\d+\s*=", prompt):
                qt = K12QuestionType.CALCULATION
            elif any(w in prompt for w in ("说理", "为什么", "对吗", "反例")):
                qt = K12QuestionType.READING_WRITING
            elif "（" in prompt or "(" in prompt or "___" in prompt:
                qt = K12QuestionType.FILL_BLANK
            else:
                qt = K12QuestionType.WORD_PROBLEM

        exact = ans_m.group(1).strip().strip("`") if ans_m else None
        verify_expr = expr_m.group(1).strip().strip("`") if expr_m else None
        if not verify_expr and not is_en and qt == K12QuestionType.CALCULATION:
            m_eq = re.search(r"([0-9./\s+\-×÷*()]+)\s*=", prompt)
            if m_eq:
                cand_expr = m_eq.group(1).strip().replace("×", "*").replace("÷", "/")
                if safe_eval_math_expr(cand_expr).ok:
                    verify_expr = cand_expr

        items.append(
            ExamExemplar(
                subject=subject,
                grade_num=grade_num,
                semester=semester,
                unit_hint=unit_hint,
                region=region,
                track=track,
                question_type=qt,
                prompt=prompt,
                exact_answer=exact,
                verify_expr=verify_expr,
                reference_solution=sol_m.group(1).strip() if sol_m else "",
                trap_type=trap_m.group(1).strip() if trap_m else "",
                audio_script=audio_m.group(1).strip().strip("`") if audio_m else None,
                source_file=source_file,
                source_page=source_page,
                source_kind=source_kind,
            )
        )
    return items


class PastPaperIngestor:
    """多格式真题卷（PDF / 照片 / Markdown / TXT / JSONL / 文件夹）结构化拆题与入库器。"""

    def __init__(
        self,
        bank: ExemplarBank,
        *,
        llm: BaseK12LLM | None = None,
    ) -> None:
        self.bank = bank
        self.llm = llm

    def _build_extraction_system_prompt(self, subject: str, grade_num: int, semester: str) -> str:
        is_en = subject == "英语"
        allowed = (
            self.bank.en_km.get_grade_allowed_keys(max(3, grade_num), semester or "上册")
            if is_en
            else self.bank.math_km.get_grade_allowed_keys(grade_num, semester or "上册")
        )
        allowed_str = ", ".join(allowed)
        if is_en:
            return (
                f"你是人教版 PEP 小学{grade_num}年级{semester}英语教研员，负责把真实考卷拆解为结构化母题 JSON。\n"
                "要求：\n"
                "1. 仔细识别本页所有完整试题，忽略试卷抬头、姓名学号栏、装订线和页码；\n"
                "2. 如果本页主要是【参考答案/评分标准】，请将 `is_answer_key_page` 设为 true，并把各题答案写入 `answer_key_map`（如 `{\"1\": \"A\", \"2\": \"ruler\"}`）；\n"
                "3. 题干 `prompt` 去掉开头题号（如 `1.`），选择题保留清晰选项 `A. ... B. ... C. ...`；\n"
                "4. `question_type` 仅从 `listening_choice | dictation | choice | fill_blank | sentence_order | reading_writing` 选择；\n"
                f"5. `knowledge_keys` 尽量从以下标准列表中挑选 1~2 个：[{allowed_str}]；\n"
                "6. 为每道题总结 `trap_type`（这道题考察的易错点/设坑意图，如“第三人称单数助动词 does 后动词忘回原形”），并标定 `difficulty`（easy|standard|challenge）；\n"
                "7. 只返回纯 JSON 对象：`{\"is_answer_key_page\": false, \"page_unit_hint\": \"\", \"questions\": [...], \"answer_key_map\": {}}`。"
            )
        return (
            f"你是资深中国小学{grade_num}年级{semester}数学教研员，负责把真题试卷拆解为高质量结构化母题 JSON。\n"
            "要求：\n"
            "1. 完整提取本页每道试题（包含分数、单位、图形文字条件与选择题选项），忽略试卷抬头、姓名栏、装订线；\n"
            "2. 如果本页主要是【参考答案/解析页】，请将 `is_answer_key_page` 设为 true，并把各题答案写入 `answer_key_map`（如 `{\"1\": \"5/8\", \"2\": \"B\"}`）；\n"
            "3. 题干 `prompt` 去掉开头题号（如 `1.`），选择题选项整理为 `A. ... B. ... C. ... (D. ...)`；\n"
            "4. `question_type` 仅从 `choice | fill_blank | calculation | word_problem | reading_writing` 选择；\n"
            "5. 凡是涉及数值计算的题（包括计算题、填空题、应用题及数值型选择题），务必提供可供 Python SymPy 复算的 `verify_expr`（如 `'1/8 + 3/8'` 或 `'(12 + 8) * 2'`），涉及单位时填写 `require_unit`；\n"
            f"6. `knowledge_keys` 从以下标准列表中选 1~2 个最贴切的：[{allowed_str}]；\n"
            "7. 总结 `trap_type`（命题老师设置的常见易错坑，如“忘记先统一长度单位”、“同分母分数相加把分母也加了”），并标定 `difficulty`（easy|standard|challenge）；\n"
            "8. 只返回纯 JSON 对象：`{\"is_answer_key_page\": false, \"page_unit_hint\": \"\", \"questions\": [...], \"answer_key_map\": {}}`。"
        )

    def _extract_page_with_llm(
        self,
        *,
        subject: str,
        grade_num: int,
        semester: str,
        page_no: int,
        page_text: str = "",
        image_jpeg_bytes: bytes | None = None,
    ) -> tuple[_ExtractedPagePayload | None, str, str, str]:
        assert self.llm is not None
        sys_prompt = self._build_extraction_system_prompt(subject, grade_num, semester)
        hint = f"这是真题卷第 {page_no} 页（{subject} · 小学{grade_num}年级{semester}）。请拆出结构化母题。"
        if page_text.strip():
            hint += f"\n\n【PDF 辅助文字层（可能存在排版/分数折行，若附带图片请以图片为准）】：\n{page_text.strip()[:3500]}"

        if image_jpeg_bytes:
            b64 = base64.b64encode(image_jpeg_bytes).decode("ascii")
            user_content: Any = [
                {"type": "text", "text": hint},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]
        else:
            user_content = hint

        res = self.llm.complete_structured(
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_content},
            ],
            _ExtractedPagePayload,
            tier=ModelTier.STRONG,
            max_retries=1,
            temperature=0.1,
            max_tokens=4096,
        )
        if res.ok and res.parsed is not None:
            return res.parsed, res.provider, res.model, ""
        return None, res.provider, res.model, res.error

    def _drafts_to_exemplars(
        self,
        drafts: list[_ExtractedQuestionDraft],
        *,
        subject: str,
        grade_num: int,
        semester: str,
        unit_hint: str,
        source_file: str,
        source_page: int,
        source_kind: str,
        region: str = DEFAULT_REGION,
        track: str = TRACK_SCHOOL_SYNC,
    ) -> list[tuple[int, ExamExemplar]]:
        results: list[tuple[int, ExamExemplar]] = []
        for idx, d in enumerate(drafts, start=1):
            prompt = strip_leading_question_number(d.prompt)
            if len(prompt) < 4:
                continue
            ex = ExamExemplar(
                subject=subject,
                grade_num=grade_num,
                semester=semester,
                unit_hint=d.unit_hint or unit_hint,
                region=region,
                track=track,
                question_type=d.question_type,
                prompt=prompt,
                exact_answer=d.exact_answer,
                accepted_answers=list(d.accepted_answers),
                verify_expr=d.verify_expr,
                require_unit=d.require_unit,
                reference_solution=d.reference_solution,
                knowledge_keys=list(d.knowledge_keys),
                difficulty=d.difficulty,
                trap_type=d.trap_type,
                audio_script=d.audio_script,
                source_file=source_file,
                source_page=source_page,
                source_kind=source_kind,
            )
            results.append((d.seq_no or idx, ex))
        return results

    def ingest_file(
        self,
        file_path: str | Path,
        *,
        subject: str | None = None,
        grade: str | int | None = None,
        semester: str | None = None,
        unit_hint: str = "",
        region: str | None = None,
        track: str | None = None,
        parse_mode: str = "auto",
        max_pages: int = 30,
        force: bool = False,
        on_page_progress: Callable[[int, int, str], None] | None = None,
    ) -> ExemplarImportReport:
        """导入单份真题文件（PDF / 图片 / Markdown / TXT / JSON / JSONL）。"""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"真题文件不存在：{path}")

        ext = path.suffix.lower()
        if ext not in _SUPPORTED_IMPORT_EXTS:
            raise ValueError(f"暂不支持的文件类型 `{ext}`，支持：{sorted(_SUPPORTED_IMPORT_EXTS)}")

        if ext in (".json", ".jsonl"):
            return self.bank.import_jsonl(path)

        raw_bytes = path.read_bytes()
        file_sha = hashlib.sha256(raw_bytes).hexdigest()
        meta = infer_paper_metadata_from_name(
            path.name,
            default_subject=subject,
            default_grade=grade,
            default_semester=semester,
            default_region=region,
            default_track=track,
        )
        eff_subject = meta["subject"]
        eff_grade = int(meta["grade_num"])
        eff_sem = meta["semester"]
        eff_unit = (unit_hint or "").strip() or meta["unit_hint"]
        eff_region = meta["region"]
        eff_track = meta["track"]

        if not force and self.bank.has_imported_sha256(file_sha):
            return ExemplarImportReport(
                source_file=path.name,
                subject=eff_subject,
                grade_num=eff_grade,
                semester=eff_sem,
                region=eff_region,
                track=eff_track,
                parse_mode=parse_mode,
                warnings=["该真题文件已导入过（SHA256 一致），已自动跳过；如需重新拆题请传 force=True"],
            )

        return self.ingest_bytes(
            raw_bytes,
            filename=path.name,
            subject=eff_subject,
            grade=eff_grade,
            semester=eff_sem,
            unit_hint=eff_unit,
            region=eff_region,
            track=eff_track,
            parse_mode=parse_mode,
            max_pages=max_pages,
            on_page_progress=on_page_progress,
        )

    def ingest_bytes(
        self,
        raw_bytes: bytes,
        *,
        filename: str,
        subject: str | None = None,
        grade: str | int | None = None,
        semester: str | None = None,
        unit_hint: str = "",
        region: str | None = None,
        track: str | None = None,
        parse_mode: str = "auto",
        max_pages: int = 30,
        on_page_progress: Callable[[int, int, str], None] | None = None,
    ) -> ExemplarImportReport:
        """从内存字节流导入真题（供 Web 上传接口与文件导入共用）。"""
        ext = Path(filename).suffix.lower() or ".txt"
        meta = infer_paper_metadata_from_name(
            filename,
            default_subject=subject,
            default_grade=grade,
            default_semester=semester,
            default_region=region,
            default_track=track,
        )
        eff_subject = meta["subject"]
        eff_grade = int(meta["grade_num"])
        eff_sem = meta["semester"]
        eff_unit = (unit_hint or "").strip() or meta["unit_hint"]
        eff_region = meta["region"]
        eff_track = meta["track"]
        file_sha = hashlib.sha256(raw_bytes).hexdigest()

        seq_exemplars: list[tuple[int, ExamExemplar]] = []
        answer_key_merged: dict[str, str] = {}
        pages_processed = 0
        answer_pages_merged = 0
        warnings: list[str] = []
        provider_used = "offline"
        model_used = "deterministic"

        if ext in (".json", ".jsonl"):
            text = raw_bytes.decode("utf-8", errors="replace")
            rows: list[Any] = []
            if ext == ".json":
                parsed = json.loads(text)
                rows = parsed if isinstance(parsed, list) else parsed.get("exemplars") or parsed.get("questions") or []
            else:
                for ln in text.splitlines():
                    if ln.strip():
                        rows.append(json.loads(ln))
            for idx, obj in enumerate(rows, start=1):
                if isinstance(obj, dict):
                    obj = dict(obj)
                    obj.setdefault("subject", eff_subject)
                    obj.setdefault("grade_num", eff_grade)
                    obj.setdefault("semester", eff_sem)
                    obj.setdefault("region", eff_region)
                    obj.setdefault("track", eff_track)
                    obj.setdefault("source_file", filename)
                    obj.setdefault("source_kind", "jsonl")
                    try:
                        seq_exemplars.append((idx, ExamExemplar.model_validate(obj)))
                    except Exception as exc:
                        warnings.append(f"第 {idx} 条 JSON 跳过：{exc}")
            pages_processed = 1

        elif ext in _IMAGE_EXTS:
            pages_processed = 1
            if self.llm is None:
                warnings.append("未配置视觉大模型，无法直接识别试卷图片；请配置 GEMINI_API_KEY 或 DASHSCOPE_API_KEY")
            else:
                payload, prov, mod, err = self._extract_page_with_llm(
                    subject=eff_subject,
                    grade_num=eff_grade,
                    semester=eff_sem,
                    page_no=1,
                    image_jpeg_bytes=raw_bytes,
                )
                if payload is not None:
                    provider_used, model_used = prov or "llm", mod or ""
                    seq_exemplars.extend(
                        self._drafts_to_exemplars(
                            payload.questions,
                            subject=eff_subject,
                            grade_num=eff_grade,
                            semester=eff_sem,
                            unit_hint=payload.page_unit_hint or eff_unit,
                            source_file=filename,
                            source_page=1,
                            source_kind="past_paper_image",
                        )
                    )
                    if payload.answer_key_map:
                        answer_key_merged.update(payload.answer_key_map)
                else:
                    warnings.append(f"图片拆题失败：{err}")

        elif ext == ".pdf":
            import pypdfium2 as pdfium

            pdf_doc = pdfium.PdfDocument(raw_bytes)
            try:
                total_pages = min(len(pdf_doc), max(1, int(max_pages)))
                for p_idx in range(total_pages):
                    page_no = p_idx + 1
                    pages_processed += 1
                    try:
                        page_text = pdf_doc[p_idx].get_textpage().get_text_range() or ""
                    except Exception:
                        page_text = ""

                    use_vision = _should_use_vision_for_pdf_page(page_text, parse_mode, has_llm=self.llm is not None)
                    if on_page_progress is not None:
                        on_page_progress(page_no, total_pages, "vision" if use_vision else "text")

                    if self.llm is not None:
                        img_bytes = _render_pdf_page_jpeg(pdf_doc, p_idx) if use_vision else None
                        if not img_bytes and len(page_text.strip()) < 15:
                            warnings.append(f"第 {page_no} 页无文字且未启用视觉模式，已跳过")
                            continue
                        payload, prov, mod, err = self._extract_page_with_llm(
                            subject=eff_subject,
                            grade_num=eff_grade,
                            semester=eff_sem,
                            page_no=page_no,
                            page_text=page_text,
                            image_jpeg_bytes=img_bytes,
                        )
                        if payload is None:
                            warnings.append(f"第 {page_no} 页模型拆题失败：{err}")
                            # 回退离线文本解析
                            fallback_items = _offline_parse_markdown_questions(
                                page_text,
                                subject=eff_subject,
                                grade_num=eff_grade,
                                semester=eff_sem,
                                unit_hint=eff_unit,
                                source_file=filename,
                                source_page=page_no,
                                source_kind="past_paper_pdf",
                            )
                            for f_idx, ex in enumerate(fallback_items, start=1):
                                seq_exemplars.append((len(seq_exemplars) + f_idx, ex))
                            continue

                        provider_used, model_used = prov or provider_used, mod or model_used
                        if payload.is_answer_key_page or payload.answer_key_map:
                            answer_pages_merged += 1
                            for k_no, k_ans in payload.answer_key_map.items():
                                clean_k = re.sub(r"[^\d]", "", str(k_no))
                                if clean_k and str(k_ans).strip():
                                    answer_key_merged[clean_k] = str(k_ans).strip()
                        if payload.questions:
                            seq_exemplars.extend(
                                self._drafts_to_exemplars(
                                    payload.questions,
                                    subject=eff_subject,
                                    grade_num=eff_grade,
                                    semester=eff_sem,
                                    unit_hint=payload.page_unit_hint or eff_unit,
                                    source_file=filename,
                                    source_page=page_no,
                                    source_kind="past_paper_pdf",
                                )
                            )
                    else:
                        # 离线文本模式（0 API 费用）
                        parsed_offline = _offline_parse_markdown_questions(
                            page_text,
                            subject=eff_subject,
                            grade_num=eff_grade,
                            semester=eff_sem,
                            unit_hint=eff_unit,
                            source_file=filename,
                            source_page=page_no,
                            source_kind="past_paper_pdf",
                        )
                        for f_idx, ex in enumerate(parsed_offline, start=1):
                            seq_exemplars.append((len(seq_exemplars) + f_idx, ex))
            finally:
                pdf_doc.close()

        else:
            # .md / .txt
            text = raw_bytes.decode("utf-8", errors="replace")
            pages_processed = 1
            if self.llm is not None and len(text.strip()) >= 20:
                chunks = [text[i : i + 3600] for i in range(0, len(text), 3600)]
                for c_idx, chunk in enumerate(chunks, start=1):
                    payload, prov, mod, err = self._extract_page_with_llm(
                        subject=eff_subject,
                        grade_num=eff_grade,
                        semester=eff_sem,
                        page_no=c_idx,
                        page_text=chunk,
                    )
                    if payload is not None:
                        provider_used, model_used = prov or provider_used, mod or model_used
                        if payload.answer_key_map:
                            answer_pages_merged += 1
                            for k_no, k_ans in payload.answer_key_map.items():
                                clean_k = re.sub(r"[^\d]", "", str(k_no))
                                if clean_k and str(k_ans).strip():
                                    answer_key_merged[clean_k] = str(k_ans).strip()
                        seq_exemplars.extend(
                            self._drafts_to_exemplars(
                                payload.questions,
                                subject=eff_subject,
                                grade_num=eff_grade,
                                semester=eff_sem,
                                unit_hint=payload.page_unit_hint or eff_unit,
                                source_file=filename,
                                source_page=c_idx,
                                source_kind="markdown",
                            )
                        )
                    else:
                        warnings.append(f"文本片段 {c_idx} 模型拆题失败，已切换离线解析：{err}")
                        offline_items = _offline_parse_markdown_questions(
                            chunk,
                            subject=eff_subject,
                            grade_num=eff_grade,
                            semester=eff_sem,
                            unit_hint=eff_unit,
                            source_file=filename,
                            source_page=c_idx,
                            source_kind="markdown",
                        )
                        for f_idx, ex in enumerate(offline_items, start=1):
                            seq_exemplars.append((len(seq_exemplars) + f_idx, ex))
            else:
                offline_items = _offline_parse_markdown_questions(
                    text,
                    subject=eff_subject,
                    grade_num=eff_grade,
                    semester=eff_sem,
                    unit_hint=eff_unit,
                    source_file=filename,
                    source_page=1,
                    source_kind="markdown",
                )
                for f_idx, ex in enumerate(offline_items, start=1):
                    seq_exemplars.append((f_idx, ex))

        # 若末尾提取到了参考答案页，按题号回填缺失答案，并统一补齐本次导入的地区/赛道标签
        final_items: list[ExamExemplar] = []
        for idx, (seq_no, ex) in enumerate(seq_exemplars, start=1):
            updates: dict[str, Any] = {}
            if not ex.exact_answer and answer_key_merged:
                ans_hit = answer_key_merged.get(str(seq_no)) or answer_key_merged.get(str(idx))
                if ans_hit:
                    updates["exact_answer"] = ans_hit
            if ex.region == DEFAULT_REGION and eff_region != DEFAULT_REGION:
                updates["region"] = eff_region
            if ex.track == TRACK_SCHOOL_SYNC and eff_track != TRACK_SCHOOL_SYNC:
                updates["track"] = eff_track
            if updates:
                ex = ex.model_copy(update=updates)
            final_items.append(ex)

        added, dups, saved = self.bank.add_exemplars(final_items)
        verified_n = sum(1 for x in saved if x.verified_status in ("sympy_ok", "sympy_corrected", "token_ok"))
        corr_n = sum(1 for x in saved if x.verified_status == "sympy_corrected")

        report = ExemplarImportReport(
            source_file=filename,
            subject=eff_subject,
            grade_num=eff_grade,
            semester=eff_sem,
            region=eff_region,
            track=eff_track,
            parse_mode=parse_mode,
            pages_processed=pages_processed,
            answer_pages_merged=answer_pages_merged,
            extracted_count=len(final_items),
            added_count=added,
            skipped_duplicate_count=dups,
            verified_count=verified_n,
            auto_corrected_count=corr_n,
            provider=provider_used,
            model=model_used,
            warnings=warnings,
            exemplars=saved[:30],
        )
        self.bank.record_import(report, file_sha256=file_sha)
        return report

    def ingest_directory(
        self,
        dir_path: str | Path,
        *,
        subject: str | None = None,
        grade: str | int | None = None,
        semester: str | None = None,
        region: str | None = None,
        track: str | None = None,
        parse_mode: str = "auto",
        max_pages: int = 30,
        force: bool = False,
        on_file_done: Callable[[Path, ExemplarImportReport, int, int], None] | None = None,
    ) -> list[ExemplarImportReport]:
        """递归扫描整个真题文件夹并批量拆题入库。"""
        root = Path(dir_path)
        if not root.is_dir():
            raise NotADirectoryError(f"目录不存在：{root}")
        files = sorted(
            p
            for p in root.rglob("*")
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in _SUPPORTED_IMPORT_EXTS
        )
        reports: list[ExemplarImportReport] = []
        for idx, fp in enumerate(files, start=1):
            rep = self.ingest_file(
                fp,
                subject=subject,
                grade=grade,
                semester=semester,
                region=region,
                track=track,
                parse_mode=parse_mode,
                max_pages=max_pages,
                force=force,
            )
            reports.append(rep)
            if on_file_done is not None:
                on_file_done(fp, rep, idx, len(files))
        return reports


def main() -> None:
    parser = argparse.ArgumentParser(description="k12_tutor 真题母题库管理与多格式试卷拆题入库 CLI")
    parser.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR), help="知识库目录（默认 data/k12_kb_data）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("ingest", help="导入单份真题文件（PDF/图片/MD/JSONL）或整个真题文件夹")
    p_ing.add_argument("target", help="真题 PDF/图片/MD 文件路径或目录路径")
    p_ing.add_argument("--subject", default=None, help="学科：数学 | 英语（不传则自动从文件名推断）")
    p_ing.add_argument("--grade", default=None, help="年级：如 三年级 / 3（不传则自动推断）")
    p_ing.add_argument("--semester", default=None, help="学期：上册 | 下册（不传则自动推断）")
    p_ing.add_argument("--unit", default="", help="可选单元提示，如 Unit 1 / 第8单元")
    p_ing.add_argument("--region", default=None, help="地区标签：如 北京海淀 / 上海 / 浙江 / 全国通用（默认自动识别）")
    p_ing.add_argument(
        "--track",
        default=None,
        help="赛道标签：school_sync（校内同步）| olympiad_math（奥数培优）| olympiad_english（竞赛英语/KET）",
    )
    p_ing.add_argument(
        "--parse-mode",
        default="auto",
        choices=("auto", "vision", "text"),
        help="PDF 解析模式：auto（默认智能混合）| vision（全页视觉识图，扫描卷推荐）| text（仅文字层）",
    )
    p_ing.add_argument("--max-pages", type=int, default=30, help="单份 PDF 最多解析页数（默认 30）")
    p_ing.add_argument("--force", action="store_true", help="忽略 SHA256 去重强制重新拆题")
    p_ing.add_argument("--offline", action="store_true", help="离线 0 费用模式（仅解析文字层/Markdown/JSONL）")

    sub.add_parser("stats", help="查看真题母题库统计概览")

    p_ls = sub.add_parser("list", help="列出已入库母题")
    p_ls.add_argument("--subject", default=None)
    p_ls.add_argument("--grade", type=int, default=None)
    p_ls.add_argument("--semester", default=None)
    p_ls.add_argument("--topic", default=None)
    p_ls.add_argument("--region", default=None)
    p_ls.add_argument("--track", default=None)
    p_ls.add_argument("--limit", type=int, default=20)

    p_s = sub.add_parser("search", help="模拟出题前 RAG 检索母题效果")
    p_s.add_argument("--subject", default="数学")
    p_s.add_argument("--grade", type=int, default=3)
    p_s.add_argument("--semester", default="上册")
    p_s.add_argument("--topic", action="append", default=[])
    p_s.add_argument("--region", default=None)
    p_s.add_argument("--track", default=None)
    p_s.add_argument("--difficulty", default="standard")
    p_s.add_argument("--limit", type=int, default=5)

    p_exp = sub.add_parser("export", help="将母题库导出为 JSONL 备份文件")
    p_exp.add_argument("output", help="输出 .jsonl 路径")
    p_exp.add_argument("--subject", default=None)

    p_del = sub.add_parser("delete", help="按母题 ID 或来源文件名删除")
    p_del.add_argument("--id", dest="exemplar_id", default="")
    p_del.add_argument("--source", dest="source_file", default="")

    args = parser.parse_args()
    load_dotenv(override=False)

    with ExemplarBank(kb_dir=args.kb_dir) as bank:
        if args.cmd == "stats":
            print(json.dumps(bank.get_stats(), ensure_ascii=False, indent=2))
            return

        if args.cmd == "list":
            items = bank.list_exemplars(
                subject=args.subject,
                grade_num=args.grade,
                semester=args.semester,
                knowledge_key=args.topic,
                region=args.region,
                track=args.track,
                limit=args.limit,
            )
            print(json.dumps([x.model_dump(mode="json") for x in items], ensure_ascii=False, indent=2))
            return

        if args.cmd == "search":
            km = bank.en_km if "英" in args.subject else bank.math_km
            allowed = km.get_grade_allowed_keys(args.grade, args.semester)
            hits = bank.retrieve_for_generation(
                subject=args.subject,
                grade_num=args.grade,
                semester=args.semester,
                target_keys=args.topic or None,
                allowed_keys=allowed,
                difficulty=args.difficulty,
                region=args.region,
                track=args.track,
                limit=args.limit,
                record_usage=False,
            )
            print(json.dumps([x.model_dump(mode="json") for x in hits], ensure_ascii=False, indent=2))
            return

        if args.cmd == "export":
            n = bank.export_jsonl(args.output, subject=args.subject)
            print(f"已导出 {n} 道母题到 {args.output}")
            return

        if args.cmd == "delete":
            if args.exemplar_id:
                ok = bank.delete_exemplar(args.exemplar_id)
                print(f"删除 {args.exemplar_id}: {'成功' if ok else '未找到'}")
            elif args.source_file:
                n = bank.delete_by_source(args.source_file)
                print(f"按来源文件 `{args.source_file}` 删除 {n} 道母题")
            else:
                raise SystemExit("请指定 --id 或 --source")
            return

        if args.cmd == "ingest":
            llm = None if args.offline else build_exam_and_grading_llm(allow_none=True)
            ingestor = PastPaperIngestor(bank, llm=llm)
            target = Path(args.target)
            if target.is_dir():
                def _on_file(fp: Path, rep: ExemplarImportReport, idx: int, total: int) -> None:
                    print(
                        f"[{idx:02d}/{total:02d}] {fp.name} -> 拆出 {rep.extracted_count} 题 | "
                        f"新增 {rep.added_count} | 重复跳过 {rep.skipped_duplicate_count} | "
                        f"验算通过 {rep.verified_count} ({rep.provider}/{rep.model})",
                        flush=True,
                    )

                reports = ingestor.ingest_directory(
                    target,
                    subject=args.subject,
                    grade=args.grade,
                    semester=args.semester,
                    region=args.region,
                    track=args.track,
                    parse_mode=args.parse_mode,
                    max_pages=args.max_pages,
                    force=args.force,
                    on_file_done=_on_file,
                )
                print(
                    f"\n批量导入完成：共处理 {len(reports)} 份文件，"
                    f"累计新增 {sum(r.added_count for r in reports)} 道真题母题。"
                )
            else:
                def _on_page(p_no: int, total: int, mode_str: str) -> None:
                    print(f"  正在拆解第 {p_no}/{total} 页（模式：{mode_str}）...", flush=True)

                rep = ingestor.ingest_file(
                    target,
                    subject=args.subject,
                    grade=args.grade,
                    semester=args.semester,
                    unit_hint=args.unit,
                    region=args.region,
                    track=args.track,
                    parse_mode=args.parse_mode,
                    max_pages=args.max_pages,
                    force=args.force,
                    on_page_progress=_on_page,
                )
                summary = rep.model_dump(mode="json", exclude={"exemplars"})
                print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
