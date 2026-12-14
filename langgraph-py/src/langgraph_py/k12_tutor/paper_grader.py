"""k12_tutor 整卷批改与学情诊断引擎（K12PaperGrader）。

核心架构：
1. 单实例 + 线程锁复用 `KnowledgeBaseManager(storage_dir="data/k12_kb_data")`（同时支持 0 API 费用的 SQLite 元数据离线查证）；
2. 按题型智能分流判分：
   - `CHOICE` -> `verify_choice_answer`（100% 确定性）
   - `CALCULATION` / `FILL_BLANK` -> `verify_math_answer`（`Fraction` + 约分/单位/带余数/比值/方程/分母相加识别）
   - `WORD_PROBLEM` / `READING_WRITING` -> 双库查证 + LLM `strong` 档按 4 步采分法（`P1 列式 / P2 计算 / P3 单位 / P4 作答`）
     结构化判分，**并由 Python 强制钳制单步分数与汇总总分**（绝不信任 LLM 心算总分）；结构化输出失败时降级标 `needs_human_review=True`；
3. 自动给所有非满分题挂载真实 `evidence_doc_ids` 与 `evidence_paths`（双库回看教材出处）；
4. 产出学生鼓励版 + 家长诊断版 `ExamGradingReport`，可选自动落盘 `K12StudyStore`（写错题本 + EMA 掌握度）。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from langgraph_py.doc_chunking import KnowledgeBaseManager

from .english_knowledge_map import (
    ENGLISH_CONCEPTS_KB_ID,
    ENGLISH_TEXTBOOK_KB_ID,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_verifier import (
    detect_common_english_grammar_pitfalls,
    extract_word_tokens,
    normalize_quotes_and_spaces,
    verify_english_sentence,
    verify_english_spelling,
)
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map, normalize_grade_semester
from .llm import BaseK12LLM, ModelTier
from .math_verifier import normalize_unit, units_equivalent, verify_choice_answer, verify_math_answer
from .schemas import (
    ExamGradingReport,
    ExamPaper,
    ExamQuestion,
    K12MistakeType,
    K12QuestionType,
    QuestionGradingResult,
    RubricStep,
    StepEvaluation,
)
from .store import K12StudyStore

DEFAULT_K12_KB_DIR = Path("data/k12_kb_data")
CONCEPTS_KB_ID = "k12_primary_math_concepts"
TEXTBOOK_KB_ID = "k12_primary_math_renjiao"

# 单实例 KB 管理器池与线程锁（防 Milvus Lite 文件锁并发冲突）
_KB_POOL_LOCK = threading.RLock()
_KB_INSTANCES: dict[str, KnowledgeBaseManager] = {}
_KB_LOCKS: dict[str, threading.RLock] = {}


def get_shared_kb_manager(
    storage_dir: str | Path = DEFAULT_K12_KB_DIR,
) -> tuple[KnowledgeBaseManager, threading.RLock]:
    """按存储目录获取全局单实例 `KnowledgeBaseManager` 及其专属线程锁。"""
    key = str(Path(storage_dir).resolve())
    with _KB_POOL_LOCK:
        if key not in _KB_INSTANCES:
            from langgraph_py.doc_chunking import KnowledgeBaseManager

            _KB_INSTANCES[key] = KnowledgeBaseManager(storage_dir=key)
            _KB_LOCKS[key] = threading.RLock()
        return _KB_INSTANCES[key], _KB_LOCKS[key]


def close_shared_kb_managers() -> None:
    """释放所有单实例 `KnowledgeBaseManager` 连接（通常在进程退出或测试清理时调用）。"""
    with _KB_POOL_LOCK:
        for mgr in _KB_INSTANCES.values():
            try:
                mgr.close()
            except Exception:
                pass
        _KB_INSTANCES.clear()
        _KB_LOCKS.clear()


@dataclass
class EvidenceBundle:
    """教材与概念卡查证结果。"""

    doc_ids: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    context_text: str = ""


class _LLMStepScore(BaseModel):
    step_id: str
    awarded_score: float = Field(ge=0)
    status: str = Field(default="partial", description="full | partial | missing | incorrect")
    student_quote: str = ""
    comment: str = ""


class _LLMRubricGradingPayload(BaseModel):
    """LLM 返回的应用题/主观题结构化分步判分载荷（总分一律由 Python 二次钳制与汇总）。"""

    step_evaluations: list[_LLMStepScore] = Field(default_factory=list)
    mistake_types: list[str] = Field(default_factory=list)
    kid_friendly_feedback: str = ""
    rewrite_demo: str = ""


class _LLMMathAssistPayload(BaseModel):
    """当学生计算/填空作答含大段文字过程导致确定性解析器无法直出结果时，由 LLM 提取最终答案并辅助判分。"""

    extracted_answer: str = Field(default="", description="从学生自由文本中提取出的最终答案（如 '1/2' 或 '20厘米'）")
    awarded_score: float = Field(default=0.0, ge=0.0)
    is_full_score: bool = False
    mistake_types: list[str] = Field(default_factory=list)
    kid_friendly_feedback: str = ""
    rewrite_demo: str = ""


_MISTAKE_LABEL_CN: dict[str, str] = {
    K12MistakeType.CONCEPT_GAP.value: "概念/公式理解偏差",
    K12MistakeType.PREREQUISITE_WEAK.value: "前置基础薄弱",
    K12MistakeType.CARELESS_CALCULATION.value: "计算粗心/抄错数",
    K12MistakeType.MISREAD_CONDITION.value: "审题漏条件/看错单位",
    K12MistakeType.STRATEGY_STUCK.value: "思路卡壳/未作答",
    K12MistakeType.FORMAT_INCOMPLETE.value: "书写规范扣分（约分/单位/作答）",
}

_GRADE_CN = {1: "一年级", 2: "二年级", 3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}
_FORMULA_HINT_RE = re.compile(r"\d+\s*[+\-×÷*/]\s*\d+")


_MISTAKE_LABEL_CN_EN_SUBJECT: dict[str, str] = {
    K12MistakeType.CONCEPT_GAP.value: "词汇/语法规则掌握不牢",
    K12MistakeType.PREREQUISITE_WEAK.value: "前置拼读/基础薄弱",
    K12MistakeType.CARELESS_CALCULATION.value: "近形拼写笔误/漏字母",
    K12MistakeType.MISREAD_CONDITION.value: "听漏关键词/审题偏差",
    K12MistakeType.STRATEGY_STUCK.value: "思路卡壳/未作答",
    K12MistakeType.FORMAT_INCOMPLETE.value: "书写规范扣分（大小写/标点）",
}


def build_default_english_writing_rubric(question: ExamQuestion) -> list[RubricStep]:
    """小学英语阅读理解简答/看图写话/小作文 4 步采分 Rubric（E1~E4）。"""
    if question.rubric_steps:
        return list(question.rubric_steps)

    total = question.max_score
    e1 = round(total * 0.4, 2)
    e2 = round(total * 0.25, 2)
    e3 = round(total * 0.25, 2)
    e4 = round(max(0.01, total - e1 - e2 - e3), 2)
    return [
        RubricStep(step_id="E1_CONTENT", description="切题与关键信息完整", max_score=e1, rule_hint="准确回应题目问题、关键信息完整得满分"),
        RubricStep(step_id="E2_VOCAB", description="词汇选用与拼写准确", max_score=e2, rule_hint="核心词拼写准确得满分，个别小拼写笔误给部分分"),
        RubricStep(step_id="E3_GRAMMAR", description="句型语序与基础语法正确", max_score=e3, rule_hint="主谓搭配、冠词、单复数或时态正确得满分"),
        RubricStep(step_id="E4_FORMAT", description="大小写与句尾标点规范", max_score=e4, rule_hint="句首及专有名词大写、句尾有正确标点得满分"),
    ]


def build_default_word_problem_rubric(question: ExamQuestion) -> list[RubricStep]:
    """若应用题未显式配置分步采分标准，自动生成 K12 经典 4 步采分 Rubric（P1~P4）。"""
    if question.rubric_steps:
        return list(question.rubric_steps)

    total = question.max_score
    p1 = round(total * 0.4, 2)
    p2 = round(total * 0.35, 2)
    p3 = round(total * 0.15, 2)
    p4 = round(max(0.01, total - p1 - p2 - p3), 2)
    unit_hint = f"写出正确单位“{question.require_unit}”" if question.require_unit else "必要单位书写完整准确"
    return [
        RubricStep(step_id="P1_FORMULA", description="列式正确（数量关系清晰）", max_score=p1, rule_hint="算式符合题意得满分；思路部分对给部分分"),
        RubricStep(step_id="P2_CALC", description="计算过程与最终数值准确", max_score=p2, rule_hint="数值准确得满分；未约分给部分分；算错得 0 分"),
        RubricStep(step_id="P3_UNIT", description="单位规范完整", max_score=p3, rule_hint=unit_hint),
        RubricStep(step_id="P4_ANSWER", description="规范写“答”回应问题", max_score=p4, rule_hint="包含完整答句得满分，漏写“答”扣本步分"),
    ]


class K12PaperGrader:
    """中小学整卷智能批改与学情诊断服务。"""

    def __init__(
        self,
        *,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        kb_manager: KnowledgeBaseManager | None = None,
        llm: BaseK12LLM | None = None,
        store: K12StudyStore | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
        use_vector_kb: bool = False,
        search_mode: str = "hybrid",
    ) -> None:
        """初始化整卷批改器。

        参数说明：
            kb_dir: 教材与概念双库目录，默认 `data/k12_kb_data/`。
            kb_manager: 可显式注入已有的 `KnowledgeBaseManager` 实例；若为 None 且 `use_vector_kb=True`，
                        则通过单实例池 + 线程锁按需懒加载。
            llm: 统一 LLM 适配层（可传 `OpenAIK12LLM` 或 `MockK12LLM`；为 None 时走离线启发式兜底）。
            store: 可选 `K12StudyStore`，传入后可在 `grade_paper(..., auto_save=True)` 自动入错题本与更新掌握度。
            use_vector_kb: True 时优先走 `KnowledgeBaseManager` 混合检索；False 时走零 API 费用的 `kb_meta.db`
                           只读直查（零 Milvus 锁、适合离线单测与快速本地批改）。
        """
        self.kb_dir = Path(kb_dir)
        self._injected_kb = kb_manager
        self._kb_lock = threading.RLock()
        self.llm = llm
        self.store = store
        self.knowledge_map = knowledge_map or get_default_knowledge_map()
        self.english_knowledge_map = english_knowledge_map or get_default_english_knowledge_map()
        self.use_vector_kb = use_vector_kb
        self.search_mode = search_mode

    @staticmethod
    def _is_english_context(question: ExamQuestion | None = None, subject: str = "数学") -> bool:
        subj = (subject or "").strip().lower()
        if "英语" in subj or "english" in subj:
            return True
        if question is not None:
            if question.question_type in (
                K12QuestionType.LISTENING_CHOICE,
                K12QuestionType.DICTATION,
                K12QuestionType.SENTENCE_ORDER,
            ):
                return True
            if any(k.startswith("en_") for k in question.knowledge_keys):
                return True
        return False

    def _get_topic_title(self, key: str, *, is_english: bool = False) -> str:
        if is_english or key.startswith("en_"):
            t = self.english_knowledge_map.get_topic(key)
            if t:
                return t.title
        t = self.knowledge_map.get_topic(key)
        return t.title if t else key

    # ------------------------------------------------------------------
    # 1. 双库证据检索（优先 KnowledgeBaseManager 单实例，自动兼容离线 SQLite 直查）
    # ------------------------------------------------------------------
    def _retrieve_evidence(
        self,
        question: ExamQuestion,
        grade: str,
        *,
        subject: str = "数学",
        top_k: int = 3,
    ) -> EvidenceBundle:
        is_en = self._is_english_context(question, subject)
        active_km = self.english_knowledge_map if is_en else self.knowledge_map
        concepts_kb = ENGLISH_CONCEPTS_KB_ID if is_en else CONCEPTS_KB_ID
        textbook_kb = ENGLISH_TEXTBOOK_KB_ID if is_en else TEXTBOOK_KB_ID

        query_parts = [question.prompt]
        for k in question.knowledge_keys:
            topic = active_km.get_topic(k)
            query_parts.append(topic.title if topic else k)
        query = " ".join(p for p in query_parts if p).strip()

        # 路径 A：使用显式注入或全局单实例 KnowledgeBaseManager
        if self._injected_kb is not None or self.use_vector_kb:
            try:
                if self._injected_kb is not None:
                    mgr, lock = self._injected_kb, self._kb_lock
                else:
                    mgr, lock = get_shared_kb_manager(self.kb_dir)
                with lock:
                    res = mgr.search(
                        kb_id=None,
                        kb_ids=[concepts_kb, textbook_kb],
                        query=query,
                        top_k=top_k,
                        search_mode=self.search_mode,
                        expand_parent=True,
                        expand_children=False,
                        max_context_tokens=1500,
                    )
                doc_ids: list[str] = []
                paths: list[str] = []
                for h in res.hits:
                    if h.doc_id and h.doc_id not in doc_ids:
                        doc_ids.append(h.doc_id)
                    path = " / ".join(h.breadcrumbs) if h.breadcrumbs else h.doc_id
                    if path and path not in paths:
                        paths.append(path)
                if doc_ids or paths:
                    return EvidenceBundle(
                        doc_ids=doc_ids[:top_k],
                        paths=paths[:top_k],
                        context_text=res.assembled_context.strip(),
                    )
            except Exception:
                # 检索器/Embedding 不可用时无缝降级到只读 SQLite 元数据查证
                pass

        # 路径 B：零 API 费用、零 Milvus 锁的 `kb_meta.db` 只读直查
        return self._lookup_offline_meta_evidence(
            question=question,
            grade=grade,
            subject=subject,
            top_k=top_k,
        )

    def _lookup_offline_meta_evidence(
        self,
        question: ExamQuestion,
        grade: str,
        *,
        subject: str = "数学",
        top_k: int = 3,
    ) -> EvidenceBundle:
        meta_db = self.kb_dir / "kb_meta.db"
        if not meta_db.exists():
            return EvidenceBundle()

        is_en = self._is_english_context(question, subject)
        active_km = self.english_knowledge_map if is_en else self.knowledge_map
        concepts_kb = ENGLISH_CONCEPTS_KB_ID if is_en else CONCEPTS_KB_ID
        textbook_kb = ENGLISH_TEXTBOOK_KB_ID if is_en else TEXTBOOK_KB_ID

        doc_ids: list[str] = []
        paths: list[str] = []
        snippets: list[str] = []

        g_num, _ = normalize_grade_semester(grade)
        grade_cn = _GRADE_CN.get(g_num, "三年级")

        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()

            # 1) 显式挂了 source_doc_ids 时优先直查
            for sid in question.source_doc_ids:
                row = cur.execute(
                    "SELECT doc_id, doc_json FROM kb_documents WHERE doc_id = ? LIMIT 1",
                    (sid,),
                ).fetchone()
                if row:
                    d = json.loads(row["doc_json"])
                    path = " / ".join(d.get("breadcrumbs") or []) or sid
                    if sid not in doc_ids:
                        doc_ids.append(sid)
                    if path not in paths:
                        paths.append(path)
                    body = (d.get("content") or "").strip()
                    if body:
                        snippets.append(f"【{path}】\n{body[:400]}")

            # 2) 按 knowledge_keys 精准命中概念卡库
            for k in question.knowledge_keys:
                f_row = cur.execute(
                    """
                    SELECT file_id, file_name FROM kb_files
                    WHERE kb_id = ? AND file_name LIKE ?
                    LIMIT 1
                    """,
                    (concepts_kb, f"{k}%"),
                ).fetchone()
                if f_row:
                    c_rows = cur.execute(
                        """
                        SELECT doc_id, breadcrumbs_json, content FROM kb_chunks
                        WHERE file_id = ?
                        ORDER BY chunk_index ASC
                        LIMIT 2
                        """,
                        (f_row["file_id"],),
                    ).fetchall()
                    for cr in c_rows:
                        bc = json.loads(cr["breadcrumbs_json"] or "[]")
                        path = " / ".join(bc) if bc else f_row["file_name"]
                        if cr["doc_id"] not in doc_ids:
                            doc_ids.append(cr["doc_id"])
                        if path not in paths:
                            paths.append(path)
                        snippets.append(f"【概念卡：{path}】\n{(cr['content'] or '')[:450]}")

            # 3) 按年级 + 知识点关键词匹配教材库
            search_terms: list[str] = []
            for k in question.knowledge_keys:
                meta = active_km.get_topic(k)
                if meta:
                    search_terms.extend(meta.keywords[:4])
                else:
                    clean_k = re.sub(r"^(?:en_)?\d+_", "", k)
                    if clean_k:
                        search_terms.append(clean_k)

            if search_terms:
                tb_files = cur.execute(
                    """
                    SELECT file_id FROM kb_files
                    WHERE kb_id = ? AND file_name LIKE ?
                    """,
                    (textbook_kb, f"%{grade_cn}%"),
                ).fetchall()
                tb_file_ids = [r["file_id"] for r in tb_files]
                for term in search_terms:
                    if len(paths) >= top_k + 2:
                        break
                    if tb_file_ids:
                        placeholders = ",".join("?" for _ in tb_file_ids)
                        rows = cur.execute(
                            f"""
                            SELECT doc_id, breadcrumbs_json, content FROM kb_chunks
                            WHERE kb_id = ? AND file_id IN ({placeholders})
                              AND (breadcrumbs_json LIKE ? OR content LIKE ?)
                            LIMIT 2
                            """,
                            [textbook_kb, *tb_file_ids, f"%{term}%", f"%{term}%"],
                        ).fetchall()
                    else:
                        rows = cur.execute(
                            """
                            SELECT doc_id, breadcrumbs_json, content FROM kb_chunks
                            WHERE kb_id = ? AND (breadcrumbs_json LIKE ? OR content LIKE ?)
                            LIMIT 2
                            """,
                            (textbook_kb, f"%{term}%", f"%{term}%"),
                        ).fetchall()
                    for r in rows:
                        bc = json.loads(r["breadcrumbs_json"] or "[]")
                        path = " / ".join(bc) if bc else r["doc_id"]
                        if r["doc_id"] not in doc_ids:
                            doc_ids.append(r["doc_id"])
                        if path not in paths:
                            paths.append(path)
                        snippets.append(f"【教材：{path}】\n{(r['content'] or '')[:350]}")
                        break
        finally:
            conn.close()

        return EvidenceBundle(
            doc_ids=doc_ids[:top_k],
            paths=paths[:top_k],
            context_text="\n\n".join(snippets[:top_k]),
        )

    # ------------------------------------------------------------------
    # 2. 单题判分分流（数学/英语确定性验算 vs 4 步 Rubric 混合判分）
    # ------------------------------------------------------------------
    def grade_question(
        self,
        question: ExamQuestion,
        student_answer: str,
        *,
        grade: str = "小学三年级",
        subject: str = "数学",
    ) -> QuestionGradingResult:
        """批改单道题目：按学科与题型分流至确定性验算或双库查证 + 4 步采分 Rubric + Python 钳制汇总。"""
        ans = (student_answer or "").strip()
        is_en = self._is_english_context(question, subject)

        if is_en:
            if question.question_type in (K12QuestionType.CHOICE, K12QuestionType.LISTENING_CHOICE):
                return self._grade_choice(question, ans, grade=grade, subject="英语")
            if question.question_type in (K12QuestionType.DICTATION, K12QuestionType.FILL_BLANK):
                return self._grade_english_spelling(question, ans, grade=grade)
            if question.question_type == K12QuestionType.SENTENCE_ORDER:
                return self._grade_english_sentence(question, ans, grade=grade)
            return self._grade_english_rubric_question(question, ans, grade=grade)

        if question.question_type == K12QuestionType.CHOICE:
            return self._grade_choice(question, ans, grade=grade, subject=subject)

        if question.question_type in (K12QuestionType.CALCULATION, K12QuestionType.FILL_BLANK):
            return self._grade_deterministic_math(question, ans, grade=grade)

        return self._grade_rubric_question(question, ans, grade=grade)

    def _grade_choice(
        self,
        question: ExamQuestion,
        ans: str,
        *,
        grade: str,
        subject: str = "数学",
    ) -> QuestionGradingResult:
        outcome = verify_choice_answer(
            student_answer=ans,
            expected_answer=question.exact_answer or "",
            max_score=question.max_score,
        )
        evidence = EvidenceBundle() if outcome.is_full_score else self._retrieve_evidence(
            question, grade, subject=subject
        )
        feedback = outcome.feedback
        rewrite = "" if outcome.is_full_score else (question.reference_solution or f"正确答案：{question.exact_answer}")
        if not outcome.is_full_score and question.audio_script:
            feedback = f"{feedback} 建议点击 0.75x 慢速再听一遍录音，抓住关键英文词哦！"
            transcript_note = f"🎧 听力原文：{question.audio_script}"
            rewrite = f"{transcript_note}\n{rewrite}" if rewrite else transcript_note

        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=ans,
            awarded_score=outcome.awarded_score,
            max_score=question.max_score,
            is_full_score=outcome.is_full_score,
            grading_method="deterministic",
            needs_human_review=False,
            mistake_types=outcome.mistake_types,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=evidence.doc_ids,
            evidence_paths=evidence.paths,
            kid_friendly_feedback=feedback,
            rewrite_demo=rewrite,
        )

    def _grade_english_spelling(
        self,
        question: ExamQuestion,
        ans: str,
        *,
        grade: str,
    ) -> QuestionGradingResult:
        outcome = verify_english_spelling(
            student_answer=ans,
            expected_answer=question.exact_answer or "",
            max_score=question.max_score,
            accepted_answers=question.accepted_answers,
        )
        evidence = EvidenceBundle() if outcome.is_full_score else self._retrieve_evidence(
            question, grade, subject="英语"
        )
        rewrite = ""
        if not outcome.is_full_score:
            parts: list[str] = []
            if question.audio_script:
                parts.append(f"🎧 听写原文：{question.audio_script}")
            parts.append(question.reference_solution or f"规范拼写：{question.exact_answer}")
            rewrite = "\n".join(p for p in parts if p)
        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=ans,
            awarded_score=outcome.awarded_score,
            max_score=question.max_score,
            is_full_score=outcome.is_full_score,
            grading_method="deterministic",
            needs_human_review=False,
            mistake_types=outcome.mistake_types,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=evidence.doc_ids,
            evidence_paths=evidence.paths,
            kid_friendly_feedback=outcome.feedback,
            rewrite_demo=rewrite,
        )

    def _grade_english_sentence(
        self,
        question: ExamQuestion,
        ans: str,
        *,
        grade: str,
    ) -> QuestionGradingResult:
        outcome = verify_english_sentence(
            student_answer=ans,
            expected_answer=question.exact_answer or "",
            max_score=question.max_score,
            accepted_answers=question.accepted_answers,
        )
        evidence = EvidenceBundle() if outcome.is_full_score else self._retrieve_evidence(
            question, grade, subject="英语"
        )
        rewrite = "" if outcome.is_full_score else (question.reference_solution or f"规范句型：{question.exact_answer}")
        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=ans,
            awarded_score=outcome.awarded_score,
            max_score=question.max_score,
            is_full_score=outcome.is_full_score,
            grading_method="deterministic",
            needs_human_review=False,
            mistake_types=outcome.mistake_types,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=evidence.doc_ids,
            evidence_paths=evidence.paths,
            kid_friendly_feedback=outcome.feedback,
            rewrite_demo=rewrite,
        )

    def _grade_english_rubric_question(
        self,
        question: ExamQuestion,
        ans: str,
        *,
        grade: str,
    ) -> QuestionGradingResult:
        """批改小学英语阅读简答 / 看图写话 / 小作文（4 步英语 Rubric + LLM 或离线确定性评分 + Python 钳制汇总）。"""
        rubric_steps = build_default_english_writing_rubric(question)
        evidence = self._retrieve_evidence(question, grade, subject="英语")

        if not ans:
            zero_steps = [
                StepEvaluation(
                    step_id=s.step_id,
                    description=s.description,
                    max_score=s.max_score,
                    awarded_score=0.0,
                    status="missing",
                    student_quote="",
                    comment="未作答",
                )
                for s in rubric_steps
            ]
            return QuestionGradingResult(
                question_id=question.question_id,
                seq_no=question.seq_no,
                question_type=question.question_type,
                prompt=question.prompt,
                student_answer="",
                awarded_score=0.0,
                max_score=question.max_score,
                is_full_score=False,
                grading_method="deterministic",
                needs_human_review=False,
                step_evaluations=zero_steps,
                mistake_types=[K12MistakeType.STRATEGY_STUCK],
                knowledge_keys=list(question.knowledge_keys),
                evidence_doc_ids=evidence.doc_ids,
                evidence_paths=evidence.paths,
                kid_friendly_feedback="这道英语读写题还没有作答哦！试着用本单元学过的核心句型写 1~2 句简单完整的英文吧。",
                rewrite_demo=question.reference_solution or (f"参考范文：{question.exact_answer}" if question.exact_answer else ""),
            )

        # 若配有标准句型答案，先跑英语确定性句子锚点
        sent_anchor = (
            verify_english_sentence(
                student_answer=ans,
                expected_answer=question.exact_answer,
                max_score=question.max_score,
                accepted_answers=question.accepted_answers,
            )
            if question.exact_answer
            else None
        )

        if self.llm is not None:
            rubric_lines = "\n".join(
                f"- {s.step_id}（满分 {s.max_score:g} 分）：{s.description} | 判定规则：{s.rule_hint}"
                for s in rubric_steps
            )
            mistake_enum_vals = ", ".join(m.value for m in K12MistakeType)
            pitfalls = detect_common_english_grammar_pitfalls(ans, question.exact_answer or "")
            pitfall_block = f"\n【Python 确定性语法预检提示】\n- " + "\n- ".join(pitfalls) if pitfalls else ""
            messages = [
                {
                    "role": "system",
                    "content": (
                        f"你是一位温和、专业、熟悉中国{grade}人教版 PEP 小学英语教学大纲的英语老师，按 4 步 Rubric 批改英语阅读简答/写话。\n"
                        "严格要求：\n"
                        "1. 逐个采分点（step_id）打分，并引用学生英文原话 `student_quote`；\n"
                        "2. 鼓励合理等价表达（如缩写与完整形式等价）；\n"
                        "3. 仅返回纯 JSON 对象，字段：`step_evaluations`、`mistake_types`"
                        f"（从 [{mistake_enum_vals}] 中选择，满分时为空数组）、`kid_friendly_feedback`、`rewrite_demo`。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"【题目】\n{question.prompt}\n\n"
                        f"【参考答案/范文】\n{question.reference_solution or question.exact_answer or '无'}\n\n"
                        f"【学生作答】\n{ans}\n\n"
                        f"【分步采分标准】\n{rubric_lines}{pitfall_block}\n\n"
                        f"【PEP 教材与英语概念卡依据】\n{evidence.context_text or '无'}"
                    ),
                },
            ]
            call_res = self.llm.complete_structured(
                messages,
                _LLMRubricGradingPayload,
                tier=ModelTier.STRONG,
                max_retries=2,
                temperature=0.1,
            )
            if call_res.ok and call_res.parsed is not None:
                return self._finalize_llm_rubric_result(
                    question=question,
                    student_answer=ans,
                    rubric_steps=rubric_steps,
                    payload=call_res.parsed,
                    evidence=evidence,
                    grading_method="hybrid_rubric" if sent_anchor is not None else "llm_rubric",
                    grading_provider=call_res.provider,
                    grading_model=call_res.model,
                )
            return self._grade_english_rubric_offline(
                question=question,
                student_answer=ans,
                rubric_steps=rubric_steps,
                evidence=evidence,
                sent_anchor=sent_anchor,
                needs_human_review=True,
                fallback_reason=call_res.error,
            )

        return self._grade_english_rubric_offline(
            question=question,
            student_answer=ans,
            rubric_steps=rubric_steps,
            evidence=evidence,
            sent_anchor=sent_anchor,
            needs_human_review=sent_anchor is None,
        )

    def _grade_english_rubric_offline(
        self,
        *,
        question: ExamQuestion,
        student_answer: str,
        rubric_steps: list[RubricStep],
        evidence: EvidenceBundle,
        sent_anchor: Any | None,
        needs_human_review: bool,
        fallback_reason: str = "",
    ) -> QuestionGradingResult:
        """离线 0 API 费用英语读写 Rubric 启发式判分。"""
        norm = normalize_quotes_and_spaces(student_answer)
        pitfalls = detect_common_english_grammar_pitfalls(norm, question.exact_answer or "")
        s_toks = extract_word_tokens(norm)
        ref_toks = extract_word_tokens(question.exact_answer or question.reference_solution or "")
        overlap_ratio = (
            len(set(s_toks) & set(ref_toks)) / max(1, len(set(ref_toks)))
            if ref_toks
            else (1.0 if len(s_toks) >= 3 else 0.5)
        )
        exact_ok = bool(sent_anchor and sent_anchor.is_full_score)
        has_cap = bool(norm) and norm[0].isupper()
        has_punct = bool(norm) and norm[-1] in ".?!"

        mistakes: list[K12MistakeType] = []
        step_evals: list[StepEvaluation] = []
        for r_step in rubric_steps:
            sid = r_step.step_id.upper()
            if "CONTENT" in sid:
                if exact_ok or overlap_ratio >= 0.7:
                    sc, st, cmt = r_step.max_score, "full", "切题且核心信息表达完整"
                elif overlap_ratio >= 0.35:
                    sc, st, cmt = round(r_step.max_score * 0.6, 2), "partial", "答出部分关键信息，可补充更完整"
                    mistakes.append(K12MistakeType.MISREAD_CONDITION)
                else:
                    sc, st, cmt = 0.0, "incorrect", "核心信息偏离题目要求"
                    mistakes.append(K12MistakeType.CONCEPT_GAP)
            elif "VOCAB" in sid:
                if exact_ok or overlap_ratio >= 0.65:
                    sc, st, cmt = r_step.max_score, "full", "核心英文词汇选用恰当"
                elif len(s_toks) >= 2:
                    sc, st, cmt = round(r_step.max_score * 0.6, 2), "partial", "使用了部分英文词汇，注意核心词拼写"
                    mistakes.append(K12MistakeType.CARELESS_CALCULATION)
                else:
                    sc, st, cmt = 0.0, "incorrect", "有效英文词汇不足"
                    mistakes.append(K12MistakeType.CONCEPT_GAP)
            elif "GRAMMAR" in sid:
                if exact_ok or (not pitfalls and len(s_toks) >= 2):
                    sc, st, cmt = r_step.max_score, "full", "基础语法与语序通顺"
                else:
                    sc = round(r_step.max_score * (0.5 if len(pitfalls) == 1 else 0.0), 2)
                    st = "partial" if sc > 0 else "incorrect"
                    cmt = pitfalls[0] if pitfalls else "句型语法待订正"
                    mistakes.append(K12MistakeType.CONCEPT_GAP)
            elif "FORMAT" in sid:
                if has_cap and has_punct:
                    sc, st, cmt = r_step.max_score, "full", "首字母大写与句尾标点规范"
                else:
                    issues = []
                    if not has_cap:
                        issues.append("句首漏大写")
                    if not has_punct:
                        issues.append("句尾漏标点")
                    sc, st, cmt = 0.0, "missing", "、".join(issues)
                    mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
            else:
                sc = r_step.max_score if exact_ok else round(r_step.max_score * overlap_ratio, 2)
                st = "full" if exact_ok else "partial"
                cmt = "通过校验" if exact_ok else "待结合范文复核"

            step_evals.append(
                StepEvaluation(
                    step_id=r_step.step_id,
                    description=r_step.description,
                    max_score=r_step.max_score,
                    awarded_score=round(max(0.0, min(r_step.max_score, sc)), 2),
                    status=st,
                    student_quote=student_answer[:80],
                    comment=cmt,
                )
            )

        total_awarded = round(min(question.max_score, sum(s.awarded_score for s in step_evals)), 2)
        is_full = abs(total_awarded - question.max_score) < 1e-6 and not needs_human_review
        dedup_mistakes = list(dict.fromkeys(mistakes))
        if is_full:
            feedback = "英语表达切题自然，词汇、语法和大小写标点都很规范，太棒了！"
        else:
            missed = [s.comment for s in step_evals if s.awarded_score < s.max_score]
            feedback = "；".join(missed) + "。"
            if needs_human_review:
                feedback += "（开放式英语读写题已标记人工复核，建议老师或家长结合范文再确认一次）"
            if fallback_reason:
                feedback = f"{feedback} [降级原因：{fallback_reason[:80]}]"

        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=student_answer,
            awarded_score=question.max_score if is_full else total_awarded,
            max_score=question.max_score,
            is_full_score=is_full,
            grading_method="hybrid_rubric",
            needs_human_review=needs_human_review,
            step_evaluations=step_evals,
            mistake_types=[] if is_full else dedup_mistakes,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=[] if is_full else evidence.doc_ids,
            evidence_paths=[] if is_full else evidence.paths,
            kid_friendly_feedback=feedback,
            rewrite_demo="" if is_full else (question.reference_solution or f"参考表达：{question.exact_answer or ''}"),
        )

    def _grade_deterministic_math(self, question: ExamQuestion, ans: str, *, grade: str) -> QuestionGradingResult:
        outcome = verify_math_answer(
            prompt=question.prompt,
            student_answer=ans,
            expected_answer=question.exact_answer or "",
            max_score=question.max_score,
            require_simplified=question.require_simplified,
            require_unit=question.require_unit,
        )
        # 当学生写了文字步骤/自由表达导致确定性解析器无法直接提取数值时，优先走谷歌模型（失败自动兜底）提取并复核
        if not outcome.parsed_ok and bool(ans) and self.llm is not None and question.exact_answer:
            assisted = self._grade_unparsed_math_with_llm(question, ans, grade=grade)
            if assisted is not None:
                return assisted

        evidence = EvidenceBundle() if outcome.is_full_score else self._retrieve_evidence(question, grade)
        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=ans,
            awarded_score=outcome.awarded_score,
            max_score=question.max_score,
            is_full_score=outcome.is_full_score,
            grading_method="deterministic",
            needs_human_review=not outcome.parsed_ok and bool(ans),
            mistake_types=outcome.mistake_types,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=evidence.doc_ids,
            evidence_paths=evidence.paths,
            kid_friendly_feedback=outcome.feedback,
            rewrite_demo="" if outcome.is_full_score else (question.reference_solution or f"规范答案：{question.exact_answer}"),
        )

    def _grade_unparsed_math_with_llm(
        self,
        question: ExamQuestion,
        ans: str,
        *,
        grade: str,
    ) -> QuestionGradingResult | None:
        """对带文字过程/手写 OCR 噪声的计算与填空题：先用 LLM 提取最终结论，再用 Python 确定性引擎复验。"""
        assert self.llm is not None
        mistake_enum_vals = ", ".join(m.value for m in K12MistakeType)
        messages = [
            {
                "role": "system",
                "content": (
                    f"你是严谨温和的中国{grade}数学老师。学生的计算/填空作答包含了文字步骤或手写识别噪声，"
                    "请你从中提取学生给出的最终答案 `extracted_answer`（例如 '1/2' 或 '20厘米'，切勿替学生改对！），"
                    "并对照标准答案给出评分和鼓励式点评。\n"
                    "只返回纯 JSON：`extracted_answer`, `awarded_score`, `is_full_score`, "
                    f"`mistake_types`（从 [{mistake_enum_vals}] 选择，满分时为空数组）, `kid_friendly_feedback`, `rewrite_demo`。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"【题目（满分 {question.max_score:g} 分）】{question.prompt}\n"
                    f"【Python 验算标准答案】{question.exact_answer}\n"
                    f"【单位要求】{question.require_unit or '无'}\n"
                    f"【学生原始作答】{ans}"
                ),
            },
        ]
        call_res = self.llm.complete_structured(
            messages,
            _LLMMathAssistPayload,
            tier=ModelTier.STRONG,
            max_retries=1,
            temperature=0.0,
            max_tokens=1024,
        )
        if not call_res.ok or call_res.parsed is None:
            return None

        payload = call_res.parsed
        extracted = (payload.extracted_answer or "").strip()

        # 若 LLM 成功抽出干净的最终答案，立刻回喂给 Python 确定性验算器二次核实（杜绝 LLM 误判数学值）
        if extracted:
            recheck = verify_math_answer(
                prompt=question.prompt,
                student_answer=extracted,
                expected_answer=question.exact_answer or "",
                max_score=question.max_score,
                require_simplified=question.require_simplified,
                require_unit=question.require_unit,
            )
            if recheck.parsed_ok:
                evidence = EvidenceBundle() if recheck.is_full_score else self._retrieve_evidence(question, grade)
                fb = payload.kid_friendly_feedback.strip() or recheck.feedback
                if not recheck.is_full_score and recheck.feedback not in fb:
                    fb = f"{recheck.feedback}（{fb}）" if fb else recheck.feedback
                return QuestionGradingResult(
                    question_id=question.question_id,
                    seq_no=question.seq_no,
                    question_type=question.question_type,
                    prompt=question.prompt,
                    student_answer=ans,
                    awarded_score=recheck.awarded_score,
                    max_score=question.max_score,
                    is_full_score=recheck.is_full_score,
                    grading_method="llm_assisted",
                    grading_provider=call_res.provider,
                    grading_model=call_res.model,
                    needs_human_review=False,
                    mistake_types=recheck.mistake_types,
                    knowledge_keys=list(question.knowledge_keys),
                    evidence_doc_ids=evidence.doc_ids,
                    evidence_paths=evidence.paths,
                    kid_friendly_feedback=fb,
                    rewrite_demo=(
                        ""
                        if recheck.is_full_score
                        else (payload.rewrite_demo or question.reference_solution or f"规范答案：{question.exact_answer}")
                    ),
                )

        # 回落：Python 强制钳制 LLM 给出的分数
        clamped = round(max(0.0, min(question.max_score, float(payload.awarded_score))), 2)
        is_full = abs(clamped - question.max_score) < 1e-6 and bool(payload.is_full_score)
        valid_mt = {m.value: m for m in K12MistakeType}
        parsed_mt = [valid_mt[m] for m in payload.mistake_types if m in valid_mt]
        if not is_full and not parsed_mt:
            parsed_mt = [K12MistakeType.CARELESS_CALCULATION]
        evidence = EvidenceBundle() if is_full else self._retrieve_evidence(question, grade)
        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=ans,
            awarded_score=question.max_score if is_full else clamped,
            max_score=question.max_score,
            is_full_score=is_full,
            grading_method="llm_assisted",
            grading_provider=call_res.provider,
            grading_model=call_res.model,
            needs_human_review=False,
            mistake_types=[] if is_full else parsed_mt,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=evidence.doc_ids,
            evidence_paths=evidence.paths,
            kid_friendly_feedback=payload.kid_friendly_feedback or ("答案正确，非常棒！" if is_full else "请对照标准答案复核计算过程。"),
            rewrite_demo="" if is_full else (payload.rewrite_demo or question.reference_solution or f"规范答案：{question.exact_answer}"),
        )

    def _grade_rubric_question(self, question: ExamQuestion, ans: str, *, grade: str) -> QuestionGradingResult:
        rubric_steps = build_default_word_problem_rubric(question)
        evidence = self._retrieve_evidence(question, grade)

        # 空白未作答直接确定性判 0，不浪费 LLM 调用
        if not ans:
            zero_steps = [
                StepEvaluation(
                    step_id=s.step_id,
                    description=s.description,
                    max_score=s.max_score,
                    awarded_score=0.0,
                    status="missing",
                    student_quote="",
                    comment="未作答",
                )
                for s in rubric_steps
            ]
            return QuestionGradingResult(
                question_id=question.question_id,
                seq_no=question.seq_no,
                question_type=question.question_type,
                prompt=question.prompt,
                student_answer="",
                awarded_score=0.0,
                max_score=question.max_score,
                is_full_score=False,
                grading_method="deterministic",
                needs_human_review=False,
                step_evaluations=zero_steps,
                mistake_types=[K12MistakeType.STRATEGY_STUCK],
                knowledge_keys=list(question.knowledge_keys),
                evidence_doc_ids=evidence.doc_ids,
                evidence_paths=evidence.paths,
                kid_friendly_feedback="这道应用题还没有动笔哦！先圈出题目里的已知条件和问题，试着列出第一步算式吧。",
                rewrite_demo=question.reference_solution or (f"参考答案：{question.exact_answer}" if question.exact_answer else ""),
            )

        # 确定性数值锚点（帮助 LLM 避免算术幻觉，也供离线降级使用）
        det_anchor = None
        if question.exact_answer:
            det_anchor = verify_math_answer(
                prompt=question.prompt,
                student_answer=ans,
                expected_answer=question.exact_answer,
                max_score=question.max_score,
                require_simplified=question.require_simplified,
                require_unit=question.require_unit,
            )

        # 若配置了 LLM，走 strong 档结构化 4 步采分判分 + Python 钳制汇总
        if self.llm is not None:
            messages = self._build_rubric_messages(
                question=question,
                student_answer=ans,
                grade=grade,
                rubric_steps=rubric_steps,
                evidence=evidence,
                det_anchor=det_anchor,
            )
            call_res = self.llm.complete_structured(
                messages,
                _LLMRubricGradingPayload,
                tier=ModelTier.STRONG,
                max_retries=2,
                temperature=0.1,
            )
            if call_res.ok and call_res.parsed is not None:
                return self._finalize_llm_rubric_result(
                    question=question,
                    student_answer=ans,
                    rubric_steps=rubric_steps,
                    payload=call_res.parsed,
                    evidence=evidence,
                    grading_method="hybrid_rubric" if det_anchor is not None else "llm_rubric",
                    grading_provider=call_res.provider,
                    grading_model=call_res.model,
                )

            # 降级兜底：LLM 重试后仍失败，绝不静默判 0 分，改为离线启发式暂估 + needs_human_review=True
            fallback = self._grade_word_problem_offline(
                question=question,
                student_answer=ans,
                rubric_steps=rubric_steps,
                evidence=evidence,
                det_anchor=det_anchor,
                needs_human_review=True,
                fallback_reason=call_res.error,
            )
            return fallback

        # 离线无 LLM 模式：用确定性 4 步混合启发式完成批改
        return self._grade_word_problem_offline(
            question=question,
            student_answer=ans,
            rubric_steps=rubric_steps,
            evidence=evidence,
            det_anchor=det_anchor,
            needs_human_review=det_anchor is None,
        )

    @staticmethod
    def _build_rubric_messages(
        *,
        question: ExamQuestion,
        student_answer: str,
        grade: str,
        rubric_steps: list[RubricStep],
        evidence: EvidenceBundle,
        det_anchor: Any | None,
    ) -> list[dict[str, str]]:
        rubric_lines = "\n".join(
            f"- {s.step_id}（满分 {s.max_score:g} 分）：{s.description} | 判定规则：{s.rule_hint}"
            for s in rubric_steps
        )
        anchor_text = ""
        if det_anchor is not None:
            anchor_text = (
                f"\n【Python 确定性验算锚点（供核对最终结果与单位）】\n"
                f"- 是否与标准答案完全一致：{det_anchor.is_full_score}\n"
                f"- 验算说明：{det_anchor.feedback}\n"
            )
        mistake_enum_vals = ", ".join(m.value for m in K12MistakeType)
        system_prompt = (
            f"你是一位温和、严谨且熟悉中国{grade}教学大纲的小学数学老师，负责按分步采分标准（Rubric）批改应用题/主观题。\n"
            "严格要求：\n"
            "1. 必须逐个采分点（step_id）打分，每个采分点引用学生原话 `student_quote` 防止幻觉；\n"
            "2. 承认一题多解：只要学生列式逻辑等价正确，即使与参考解析解法不同也应给足列式分；\n"
            "3. 只需返回纯 JSON 对象，字段：`step_evaluations`（列表，每项含 `step_id`, `awarded_score`, `status`[full|partial|missing|incorrect], `student_quote`, `comment`）、"
            f"`mistake_types`（从 [{mistake_enum_vals}] 中选择，满分时为空数组）、`kid_friendly_feedback`（鼓励式点评）、`rewrite_demo`（非满分时的规范高分示范）。"
        )
        user_prompt = (
            f"【题目（满分 {question.max_score:g} 分）】\n{question.prompt}\n\n"
            f"【标准参考解析】\n{question.reference_solution or question.exact_answer or '无'}\n\n"
            f"【分步采分标准】\n{rubric_lines}\n"
            f"{anchor_text}\n"
            f"【教材与概念库参考资料】\n{evidence.context_text or '（暂无）'}\n\n"
            f"【学生作答原文】\n{student_answer}"
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def _finalize_llm_rubric_result(
        *,
        question: ExamQuestion,
        student_answer: str,
        rubric_steps: list[RubricStep],
        payload: _LLMRubricGradingPayload,
        evidence: EvidenceBundle,
        grading_method: str,
        grading_provider: str = "",
        grading_model: str = "",
    ) -> QuestionGradingResult:
        """Python 强制钳制每个采分点得分并重新汇总总分（绝不信任 LLM 心算）。"""
        raw_by_id = {s.step_id: s for s in payload.step_evaluations}
        clamped_steps: list[StepEvaluation] = []
        valid_statuses = {"full", "partial", "missing", "incorrect"}

        for r_step in rubric_steps:
            raw = raw_by_id.get(r_step.step_id)
            if raw is None:
                clamped_steps.append(
                    StepEvaluation(
                        step_id=r_step.step_id,
                        description=r_step.description,
                        max_score=r_step.max_score,
                        awarded_score=0.0,
                        status="missing",
                        student_quote="",
                        comment="未检测到该采分点评分",
                    )
                )
                continue

            clamped = round(max(0.0, min(r_step.max_score, float(raw.awarded_score))), 2)
            status = raw.status if raw.status in valid_statuses else (
                "full" if abs(clamped - r_step.max_score) < 1e-6 else ("partial" if clamped > 0 else "incorrect")
            )
            clamped_steps.append(
                StepEvaluation(
                    step_id=r_step.step_id,
                    description=r_step.description,
                    max_score=r_step.max_score,
                    awarded_score=clamped,
                    status=status,
                    student_quote=raw.student_quote,
                    comment=raw.comment,
                )
            )

        # Python 汇总总分并钳制到 [0, question.max_score]
        total_awarded = round(min(question.max_score, sum(s.awarded_score for s in clamped_steps)), 2)
        is_full = abs(total_awarded - question.max_score) < 1e-6

        valid_mistake_vals = {m.value: m for m in K12MistakeType}
        parsed_mistakes: list[K12MistakeType] = []
        if not is_full:
            for mt in payload.mistake_types:
                if mt in valid_mistake_vals and valid_mistake_vals[mt] not in parsed_mistakes:
                    parsed_mistakes.append(valid_mistake_vals[mt])
            if not parsed_mistakes:
                # 若 LLM 未给错因标签，按失分采分点自动推断
                missed_ids = {s.step_id for s in clamped_steps if s.awarded_score < s.max_score}
                if missed_ids and missed_ids.issubset({"P3_UNIT", "P4_ANSWER"}):
                    parsed_mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
                elif "P1_FORMULA" in missed_ids:
                    parsed_mistakes.append(K12MistakeType.CONCEPT_GAP)
                else:
                    parsed_mistakes.append(K12MistakeType.CARELESS_CALCULATION)

        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=student_answer,
            awarded_score=question.max_score if is_full else total_awarded,
            max_score=question.max_score,
            is_full_score=is_full,
            grading_method=grading_method,
            grading_provider=grading_provider,
            grading_model=grading_model,
            needs_human_review=False,
            step_evaluations=clamped_steps,
            mistake_types=[] if is_full else parsed_mistakes,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=[] if is_full else evidence.doc_ids,
            evidence_paths=[] if is_full else evidence.paths,
            kid_friendly_feedback=payload.kid_friendly_feedback or ("解答完整规范，非常棒！" if is_full else "思路不错，请对照分步点评再完善一下细节！"),
            rewrite_demo="" if is_full else (payload.rewrite_demo or question.reference_solution),
        )

    @staticmethod
    def _grade_word_problem_offline(
        *,
        question: ExamQuestion,
        student_answer: str,
        rubric_steps: list[RubricStep],
        evidence: EvidenceBundle,
        det_anchor: Any | None,
        needs_human_review: bool,
        fallback_reason: str = "",
    ) -> QuestionGradingResult:
        """离线/降级 4 步混合采分器：结合确定性验算锚点、算式识别、单位与“答”句检查。"""
        has_formula = bool(_FORMULA_HINT_RE.search(student_answer))
        has_answer_sentence = "答" in student_answer

        # 判断最终数值是否正确（即使漏单位/未约分也先区分出来）
        calc_exact_ok = bool(det_anchor and det_anchor.is_full_score)
        calc_value_only_ok = calc_exact_ok or bool(
            det_anchor
            and det_anchor.awarded_score > 0
            and K12MistakeType.FORMAT_INCOMPLETE in det_anchor.mistake_types
        )

        # 检查单位是否出现在作答中
        expected_unit = normalize_unit(question.require_unit)
        has_expected_unit = True
        if expected_unit:
            # 既检查整段文本是否含期望单位（或其等价时间单位“分”），也结合 det_anchor
            has_expected_unit = (
                expected_unit in student_answer
                or (expected_unit == "分钟" and "分" in student_answer)
                or (question.require_unit is not None and question.require_unit in student_answer)
                or calc_exact_ok
            )
            if det_anchor and not det_anchor.is_full_score and "漏写了单位" in det_anchor.feedback:
                has_expected_unit = False

        step_evals: list[StepEvaluation] = []
        mistakes: list[K12MistakeType] = []

        for r_step in rubric_steps:
            sid = r_step.step_id.upper()
            if "FORMULA" in sid or sid.startswith("P1"):
                if has_formula and calc_value_only_ok:
                    sc, st, cmt = r_step.max_score, "full", "列式清晰正确"
                elif has_formula:
                    sc, st, cmt = round(r_step.max_score * 0.5, 2), "partial", "已写出算式，但需核对数量关系或数据"
                    if K12MistakeType.CONCEPT_GAP not in mistakes:
                        mistakes.append(K12MistakeType.CONCEPT_GAP)
                elif calc_value_only_ok:
                    sc, st, cmt = round(r_step.max_score * 0.5, 2), "partial", "结果正确，但建议补全完整算式步骤"
                    if K12MistakeType.FORMAT_INCOMPLETE not in mistakes:
                        mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
                else:
                    sc, st, cmt = 0.0, "missing", "未检测到有效列式"
                    if K12MistakeType.CONCEPT_GAP not in mistakes:
                        mistakes.append(K12MistakeType.CONCEPT_GAP)
            elif "CALC" in sid or sid.startswith("P2"):
                if calc_exact_ok or (calc_value_only_ok and has_expected_unit):
                    sc, st, cmt = r_step.max_score, "full", "计算结果准确"
                elif calc_value_only_ok:
                    sc, st, cmt = round(r_step.max_score * 0.8, 2), "partial", "数值等价，注意化简/规范表达"
                    if K12MistakeType.FORMAT_INCOMPLETE not in mistakes:
                        mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
                else:
                    sc, st, cmt = 0.0, "incorrect", (det_anchor.feedback if det_anchor else "结果与参考答案不一致")
                    if det_anchor and det_anchor.mistake_types:
                        for mt in det_anchor.mistake_types:
                            if mt not in mistakes:
                                mistakes.append(mt)
                    elif K12MistakeType.CARELESS_CALCULATION not in mistakes:
                        mistakes.append(K12MistakeType.CARELESS_CALCULATION)
            elif "UNIT" in sid or sid.startswith("P3"):
                if has_expected_unit:
                    sc, st, cmt = r_step.max_score, "full", "单位书写规范"
                else:
                    sc, st, cmt = 0.0, "missing", f"漏写或写错单位（应为“{expected_unit}”）"
                    if K12MistakeType.FORMAT_INCOMPLETE not in mistakes:
                        mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
            elif "ANSWER" in sid or sid.startswith("P4"):
                if has_answer_sentence:
                    sc, st, cmt = r_step.max_score, "full", "有完整“答”句"
                else:
                    sc, st, cmt = 0.0, "missing", "漏写了“答：……”完整作答句"
                    if K12MistakeType.FORMAT_INCOMPLETE not in mistakes:
                        mistakes.append(K12MistakeType.FORMAT_INCOMPLETE)
            else:
                sc = r_step.max_score if calc_exact_ok else 0.0
                st = "full" if calc_exact_ok else "incorrect"
                cmt = "通过校验" if calc_exact_ok else "待进一步复核"

            step_evals.append(
                StepEvaluation(
                    step_id=r_step.step_id,
                    description=r_step.description,
                    max_score=r_step.max_score,
                    awarded_score=round(max(0.0, min(r_step.max_score, sc)), 2),
                    status=st,
                    student_quote=student_answer[:60],
                    comment=cmt,
                )
            )

        total_awarded = round(min(question.max_score, sum(s.awarded_score for s in step_evals)), 2)
        is_full = abs(total_awarded - question.max_score) < 1e-6 and not needs_human_review

        if is_full:
            feedback = "列式、计算、单位和作答都非常完整规范，太棒了！"
        else:
            missed_notes = [s.comment for s in step_evals if s.awarded_score < s.max_score]
            feedback = "；".join(missed_notes) + "。"
            if needs_human_review:
                feedback += "（本题已触发人工复核标记，建议老师或家长结合过程再确认一步）"
            if fallback_reason:
                feedback = f"{feedback} [降级原因：{fallback_reason[:80]}]"

        return QuestionGradingResult(
            question_id=question.question_id,
            seq_no=question.seq_no,
            question_type=question.question_type,
            prompt=question.prompt,
            student_answer=student_answer,
            awarded_score=question.max_score if is_full else total_awarded,
            max_score=question.max_score,
            is_full_score=is_full,
            grading_method="hybrid_rubric",
            needs_human_review=needs_human_review,
            step_evaluations=step_evals,
            mistake_types=[] if is_full else mistakes,
            knowledge_keys=list(question.knowledge_keys),
            evidence_doc_ids=[] if is_full else evidence.doc_ids,
            evidence_paths=[] if is_full else evidence.paths,
            kid_friendly_feedback=feedback,
            rewrite_demo="" if is_full else (question.reference_solution or f"规范答案：{question.exact_answer or ''}"),
        )

    # ------------------------------------------------------------------
    # 3. 整卷批改与双版诊断报告生成
    # ------------------------------------------------------------------
    def grade_paper(
        self,
        paper: ExamPaper,
        *,
        auto_save: bool = True,
    ) -> ExamGradingReport:
        """批改整份试卷，汇总分数、拓扑排序薄弱点、生成学生/家长双版报告，并可选落盘学习档案。"""
        results: list[QuestionGradingResult] = []
        for q in sorted(paper.questions, key=lambda item: item.seq_no):
            ans = paper.student_answers.get(q.question_id, "")
            results.append(self.grade_question(q, ans, grade=paper.grade, subject=paper.subject))

        # Python 精确汇总整卷总分与得分率
        total_score = round(sum(r.awarded_score for r in results), 2)
        max_score = round(sum(r.max_score for r in results), 2)
        accuracy_rate = round(total_score / max_score, 4) if max_score > 0 else 0.0

        # 统计错因分布与各知识点失分率
        mistake_counter: Counter[str] = Counter()
        topic_earned: dict[str, float] = {}
        topic_max: dict[str, float] = {}

        for r in results:
            for mt in r.mistake_types:
                mistake_counter[mt.value] += 1
            for k in r.knowledge_keys:
                topic_earned[k] = topic_earned.get(k, 0.0) + r.awarded_score
                topic_max[k] = topic_max.get(k, 0.0) + r.max_score

        weak_keys = [
            k for k, m_sc in topic_max.items() if m_sc > 0 and (topic_earned.get(k, 0.0) / m_sc) < 1.0 - 1e-6
        ]
        is_en_paper = self._is_english_context(None, paper.subject) or any(k.startswith("en_") for k in weak_keys)
        active_km = self.english_knowledge_map if is_en_paper else self.knowledge_map
        weak_ranking = active_km.topological_weakness_order(weak_keys)

        full_count = sum(1 for r in results if r.is_full_score)
        non_full_count = len(results) - full_count
        review_count = sum(1 for r in results if r.needs_human_review)

        summary_student, summary_parent = self._compose_dual_summaries(
            paper=paper,
            total_score=total_score,
            max_score=max_score,
            accuracy_rate=accuracy_rate,
            full_count=full_count,
            total_count=len(results),
            weak_ranking=weak_ranking,
            mistake_dist=dict(mistake_counter),
            review_count=review_count,
        )

        llm_providers = [r.grading_provider for r in results if r.grading_provider]
        llm_models = [r.grading_model for r in results if r.grading_model]
        report_provider = llm_providers[0] if llm_providers else ("deterministic" if results else "")
        report_model = llm_models[0] if llm_models else ""

        report = ExamGradingReport(
            paper_id=paper.paper_id,
            title=paper.title,
            student_id=paper.student_id,
            grade=paper.grade,
            subject=paper.subject,
            total_score=total_score,
            max_score=max_score,
            accuracy_rate=accuracy_rate,
            question_results=results,
            weak_knowledge_ranking=weak_ranking,
            mistake_type_distribution=dict(mistake_counter),
            auto_recorded_mistakes=non_full_count,
            summary_for_student=summary_student,
            summary_for_parent=summary_parent,
            grading_provider=report_provider,
            grading_model=report_model,
        )

        if auto_save and self.store is not None:
            self.store.save_grading_report(report, paper)

        return report

    def _compose_dual_summaries(
        self,
        *,
        paper: ExamPaper,
        total_score: float,
        max_score: float,
        accuracy_rate: float,
        full_count: int,
        total_count: int,
        weak_ranking: list[str],
        mistake_dist: dict[str, int],
        review_count: int,
    ) -> tuple[str, str]:
        pct = round(accuracy_rate * 100, 1)

        # 学生鼓励版
        if accuracy_rate >= 0.9:
            praise = f"太棒啦！这份《{paper.title}》拿到了 {total_score:g}/{max_score:g} 分（{pct}%），一共拿下了 {full_count}/{total_count} 道满分题！"
        elif accuracy_rate >= 0.7:
            praise = f"做得很有进步！你在《{paper.title}》中拿到了 {total_score:g}/{max_score:g} 分（{pct}%），其中 {full_count} 道题拿到满分，基础很扎实！"
        else:
            praise = f"认真完成整套《{paper.title}》就已经很值得表扬！本次得分 {total_score:g}/{max_score:g} 分（{pct}%），我们已经精准找到了最容易提分的小关卡！"

        is_en = self._is_english_context(None, paper.subject)
        label_map = _MISTAKE_LABEL_CN_EN_SUBJECT if is_en else _MISTAKE_LABEL_CN

        if weak_ranking:
            first_name = self._get_topic_title(weak_ranking[0], is_english=is_en)
            student_action = f"接下来只要先集中攻克「{first_name}」这几个小错题，下次分数一定会明显往上跳！"
        else:
            student_action = "全部知识点都稳稳过关，可以挑战一下思维拓展题啦！"
        summary_student = f"{praise}{student_action}"

        # 家长/老师诊断版
        parent_parts = [
            f"本次《{paper.title}》实得 **{total_score:g} / {max_score:g} 分**（得分率 {pct}%），满分 {full_count} 题、需订正 {total_count - full_count} 题。"
        ]
        if mistake_dist:
            top_m = sorted(mistake_dist.items(), key=lambda x: x[1], reverse=True)
            top_desc = "、".join(f"{label_map.get(k, k)}（{v}次）" for k, v in top_m[:3])
            parent_parts.append(f"主要失分类型集中在：{top_desc}。")
        if weak_ranking:
            ordered_names = [self._get_topic_title(k, is_english=is_en) for k in weak_ranking]
            parent_parts.append(f"按前置知识依赖排序，建议补弱顺序为：**{' → '.join(ordered_names)}**。")
        if K12MistakeType.FORMAT_INCOMPLETE.value in mistake_dist:
            if is_en:
                parent_parts.append("家庭陪练建议：交卷前做 1 分钟“句首大写 + 专有名词大写 + 句尾标点”三查清单，可立刻挽回规范失分。")
            else:
                parent_parts.append("家庭陪练建议：交卷前做 1 分钟“约分 + 单位 + 答句”三查清单，可立刻挽回规范失分。")
        if review_count > 0:
            parent_parts.append(f"注意：有 {review_count} 道主观/特殊题触发了 `needs_human_review`，请家长或老师抽查确认。")

        return summary_student, "".join(parent_parts)
