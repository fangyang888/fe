"""`k12_tutor` 统一交互 LangGraph 状态机（M4：支持 LangGraph Studio 调试与 SQLite 隔天断点续学）。

核心架构：
- `K12TutorState` 统一承载 `messages`、`student_id`、`grade`、`semester`、`intent`、`active_lesson`、
  `active_paper`、`active_mistake`、`active_variant`、`hint_level`、`latest_report`、`study_plan`；
- 顶层 `intent_router` 分发 5 大能力分支：
  1. `grade_paper`（改试卷 / 自动出卷 -> `interrupt()` 等交卷 -> 确定性+Rubric 改卷落盘）
  2. `teach_lesson`（一节一节讲课 -> 5 步微课 -> `interrupt()` 等过关微测或三阶提示）
  3. `expand_or_deep_dive`（三维拓展 / 4 维深入研究）
  4. `mistake_coach`（三步消错：Step 1 `interrupt()` 等原题重做 -> Step 2 提炼口诀 -> Step 3 `interrupt()` 等变式验证）
  5. `study_plan`（前置拓扑补弱 + 7/14 天个性化方案 + 家长抽查话术）
- **Checkpointer 工厂模式（兼容 Studio 与本地持久化）**：
  - `langgraph.json` 注册的模块级 `graph = build_graph(checkpointer=None)` **不传自定义 checkpointer**（由 LangGraph Studio 平台托管）；
  - 本地 Python / Web 进程使用 `open_sqlite_graph(...)` 显式注入 `SqliteSaver`，支持跨天、跨进程断点续学！
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import threading
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt
from pydantic import BaseModel

from .english_knowledge_map import PrimaryEnglishKnowledgeMap, get_default_english_knowledge_map
from .english_lesson_tutor import EnglishLessonTutor
from .english_question_gen import (
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
    render_english_student_paper_md,
)
from .english_verifier import verify_english_sentence, verify_english_spelling
from .expander import ExpansionDirection, KnowledgeExpander
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .lesson_tutor import LessonItem, LessonTutor
from .llm import BaseK12LLM, ModelTier, build_default_llm, build_exam_and_grading_llm
from .math_verifier import verify_choice_answer, verify_math_answer
from .mistake_coach import MistakeCoach
from .paper_grader import DEFAULT_K12_KB_DIR, K12PaperGrader
from .plan_generator import StudyPlanGenerator, render_study_plan_md
from .question_gen import QuestionGenMode, QuestionGenerator, render_student_paper_md
from .schemas import ExamPaper, ExamQuestion, K12QuestionType, MistakeRecord
from .store import DEFAULT_STUDY_DB_PATH, K12StudyStore

DEFAULT_CHECKPOINT_DB_PATH = Path("data/k12_checkpoints.db")

K12Intent = Literal[
    "grade_paper",
    "teach_lesson",
    "expand_or_deep_dive",
    "mistake_coach",
    "study_plan",
]

# 单实例学习档案管家池与线程锁（防 SQLite 并发写冲突）
_STORE_POOL_LOCK = threading.RLock()
_STORE_INSTANCES: dict[str, K12StudyStore] = {}


def get_shared_study_store(db_path: str | Path = DEFAULT_STUDY_DB_PATH) -> K12StudyStore:
    """按数据库路径获取进程内单实例 `K12StudyStore`（内部自带 WAL + RLock）。"""
    key = str(Path(db_path).resolve())
    with _STORE_POOL_LOCK:
        if key not in _STORE_INSTANCES:
            _STORE_INSTANCES[key] = K12StudyStore(key)
        return _STORE_INSTANCES[key]


def close_shared_study_stores() -> None:
    """关闭并清理全局单实例 `K12StudyStore` 缓存。"""
    with _STORE_POOL_LOCK:
        for st in _STORE_INSTANCES.values():
            try:
                st.close()
            except Exception:
                pass
        _STORE_INSTANCES.clear()


class K12TutorState(TypedDict, total=False):
    """K12 统一交互图状态（全部字段均为 JSON/msgpack 可序列化，100% 兼容 SQLite Checkpointer）。"""

    messages: Annotated[list[AnyMessage], add_messages]
    student_id: str
    subject: str
    grade: str
    semester: str
    intent: str
    user_query: str
    active_lesson: dict[str, Any] | None
    active_paper: dict[str, Any] | None
    active_mistake: dict[str, Any] | None
    active_variant: dict[str, Any] | None
    hint_level: int
    retry_attempts: int
    latest_report: dict[str, Any] | None
    study_plan: dict[str, Any] | None
    last_output_md: str


class _LLMIntentPayload(BaseModel):
    intent: K12Intent


def _extract_user_query(state: K12TutorState) -> str:
    explicit = (state.get("user_query") or "").strip()
    if explicit:
        return explicit
    for msg in reversed(state.get("messages") or []):
        if isinstance(msg, HumanMessage):
            content = msg.content
            if isinstance(content, str) and content.strip():
                return content.strip()
        elif isinstance(msg, dict) and msg.get("role") in ("user", "human"):
            c = str(msg.get("content") or "").strip()
            if c:
                return c
    return ""


def detect_subject(query: str, explicit_subject: str | None = None) -> str:
    """识别用户请求归属学科（`数学` 或 `英语`），默认保持 `数学` 兼容所有历史会话。"""
    exp = (explicit_subject or "").strip()
    if exp:
        return "英语" if ("英语" in exp or "english" in exp.lower()) else "数学"
    low = (query or "").strip().lower()
    en_markers = ("英语", "english", "pep", "听写", "听力", "单词", "自然拼读", "连词成句", "unit ", "there be", "一般过去时", "en_")
    if any(m in low for m in en_markers):
        return "英语"
    return "数学"


def classify_intent(
    query: str,
    *,
    explicit_intent: str | None = None,
    has_active_paper: bool = False,
    llm: BaseK12LLM | None = None,
) -> K12Intent:
    """将用户输入精准路由到 5 大分支（优先确定性关键词规则，模糊时可选 FAST 档 LLM 辅助）。"""
    valid: set[str] = {
        "grade_paper",
        "teach_lesson",
        "expand_or_deep_dive",
        "mistake_coach",
        "study_plan",
    }
    if explicit_intent in valid:
        return explicit_intent  # type: ignore[return-value]

    q = (query or "").strip()
    if has_active_paper and not q:
        return "grade_paper"

    # 1) 高确定性中文关键词路由（0 延迟、0 API 费用）
    if any(k in q for k in ("改试卷", "改卷", "批改", "交卷", "出卷", "测试卷", "单元测试", "随堂测", "听写", "听力卷", "听力测")):
        return "grade_paper"
    if any(k in q for k in ("错题", "消错", "订正", "攻坚", "复测")):
        return "mistake_coach"
    if any(k in q for k in ("学习方案", "学习计划", "计划表", "7天", "14天", "规划", "补弱方案")):
        return "study_plan"
    if any(k in q for k in ("拓展", "深研", "深入研究", "底层原理", "为什么这样算", "一题多解", "反例", "易混对比", "拔高")):
        return "expand_or_deep_dive"
    if any(k in q for k in ("讲课", "上课", "微课", "课表", "一节一节", "教我", "讲一下", "学第")):
        return "teach_lesson"

    # 2) 模糊意图时，若配置了 LLM 则走 FAST 档路由
    if llm is not None and q:
        res = llm.complete_structured(
            [
                {
                    "role": "system",
                    "content": (
                        "你是 K12 辅导系统意图路由器。请从以下 5 个值中选出最匹配的一项并只输出 JSON "
                        "`{\"intent\": \"...\"}`：grade_paper（改卷/出卷）、teach_lesson（分节讲课）、"
                        "expand_or_deep_dive（知识点拓展与深入研究）、mistake_coach（错题攻坚消错）、"
                        "study_plan（生成学习方案）。"
                    ),
                },
                {"role": "user", "content": q},
            ],
            _LLMIntentPayload,
            tier=ModelTier.FAST,
            max_retries=1,
            temperature=0.0,
        )
        if res.ok and res.parsed is not None:
            return res.parsed.intent

    return "grade_paper" if has_active_paper else "teach_lesson"


def _parse_submitted_answers(raw_submission: Any, paper: ExamPaper) -> dict[str, str]:
    """兼容 dict、JSON 字符串、`q1: B, q2: 1/2` 或按题号顺序换行/逗号分隔的多种交卷格式。"""
    if isinstance(raw_submission, dict):
        return {str(k): str(v) for k, v in raw_submission.items()}

    text = str(raw_submission or "").strip()
    if not text:
        return {}

    # 尝试解析 JSON dict
    if text.startswith("{"):
        import json

        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return {str(k): str(v) for k, v in obj.items()}
        except Exception:
            pass

    # 尝试解析 `q1: B` / `1: 1/2` 键值对
    kv_matches = re.findall(r"(?:q|Q|第)?(\d+)\s*[:：=]\s*([^\n,;；，]+)", text)
    if kv_matches:
        q_by_seq = {q.seq_no: q.question_id for q in paper.questions}
        mapped: dict[str, str] = {}
        for num_s, val in kv_matches:
            seq = int(num_s)
            qid = q_by_seq.get(seq, f"q{seq}")
            mapped[qid] = val.strip()
        return mapped

    # 回落：按换行或分号依次映射到各题
    parts = [p.strip() for p in re.split(r"[\r\n;；]+", text) if p.strip()]
    ordered_qs = sorted(paper.questions, key=lambda x: x.seq_no)
    return {q.question_id: parts[idx] for idx, q in enumerate(ordered_qs) if idx < len(parts)}


def _extract_topic_hint(query: str, km: Any) -> str:
    """从自然语言提问中尽量定位一个具体的数学/英语知识点 key（大小写不敏感，未命中则返回原问题）。"""
    q = (query or "").strip()
    q_low = q.lower()
    for k in km.topics:
        if k.lower() in q_low:
            return k
    best_key: str | None = None
    best_score: tuple[int, int] = (0, 0)
    for k, meta in km.topics.items():
        if meta.title.lower() in q_low:
            return k
        matched = [len(kw) for kw in meta.keywords if kw.lower() in q_low]
        if matched:
            sc = (max(matched), sum(matched))
            if sc > best_score:
                best_score = sc
                best_key = k
    return best_key or q or "08_分数加减法"


def build_graph(
    *,
    checkpointer: Any = None,
    kb_dir: str | Path = DEFAULT_K12_KB_DIR,
    study_db_path: str | Path = DEFAULT_STUDY_DB_PATH,
    store: K12StudyStore | None = None,
    llm: BaseK12LLM | None = None,
    auto_load_env_llm: bool = False,
    use_vector_kb: bool = False,
    knowledge_map: PrimaryMathKnowledgeMap | None = None,
) -> Any:
    """构建并编译 `k12_tutor` 统一交互 LangGraph 状态机。

    参数说明：
        checkpointer:
            - 注册到 `langgraph.json` 供 `langgraph dev`（Studio）加载时必须保持 `None`（由平台托管）；
            - 本地 Python / Web 断点续学时传入 `SqliteSaver` 或 `InMemorySaver`。
        store: 可显式注入测试用 `K12StudyStore`；未传时通过线程安全单实例池复用 `study_db_path`。
        llm: 可注入 `OpenAIK12LLM` 或 `MockK12LLM`；未传且 `auto_load_env_llm=True` 时尝试读取 `.env`。
    """
    km = knowledge_map or get_default_knowledge_map()
    ekm: PrimaryEnglishKnowledgeMap = get_default_english_knowledge_map()
    resolved_llm = llm if llm is not None else (build_default_llm(allow_none=True) if auto_load_env_llm else None)
    resolved_exam_llm = (
        llm if llm is not None else (build_exam_and_grading_llm(allow_none=True) if auto_load_env_llm else None)
    )
    resolved_kb_dir = Path(kb_dir)

    def _get_store() -> K12StudyStore:
        return store if store is not None else get_shared_study_store(study_db_path)

    def _make_tutor() -> LessonTutor:
        return LessonTutor(kb_dir=resolved_kb_dir, llm=resolved_llm, store=_get_store(), knowledge_map=km)

    def _make_en_tutor() -> EnglishLessonTutor:
        return EnglishLessonTutor(kb_dir=resolved_kb_dir, llm=resolved_llm, store=_get_store(), knowledge_map=ekm)

    def _make_qgen() -> QuestionGenerator:
        return QuestionGenerator(
            llm=resolved_exam_llm,
            knowledge_map=km,
            kb_dir=resolved_kb_dir,
            store=_get_store(),
        )

    def _make_en_qgen() -> EnglishQuestionGenerator:
        return EnglishQuestionGenerator(
            llm=resolved_exam_llm,
            lesson_tutor=_make_en_tutor(),
            knowledge_map=ekm,
            kb_dir=resolved_kb_dir,
            store=_get_store(),
        )

    def _make_grader() -> K12PaperGrader:
        return K12PaperGrader(
            kb_dir=resolved_kb_dir,
            llm=resolved_exam_llm,
            store=_get_store(),
            knowledge_map=km,
            english_knowledge_map=ekm,
            use_vector_kb=use_vector_kb,
        )

    def _make_coach() -> MistakeCoach:
        return MistakeCoach(
            store=_get_store(),
            kb_dir=resolved_kb_dir,
            llm=resolved_llm,
            tutor=_make_tutor(),
            question_gen=_make_qgen(),
            grader=_make_grader(),
            knowledge_map=km,
            english_knowledge_map=ekm,
            english_tutor=_make_en_tutor(),
            english_question_gen=_make_en_qgen(),
        )

    def _make_expander() -> KnowledgeExpander:
        return KnowledgeExpander(kb_dir=resolved_kb_dir, llm=resolved_llm, knowledge_map=km, english_knowledge_map=ekm)

    def _make_planner() -> StudyPlanGenerator:
        return StudyPlanGenerator(store=_get_store(), llm=resolved_llm, knowledge_map=km, english_knowledge_map=ekm)

    # ------------------------------------------------------------------
    # Node 0：顶层意图与学科路由（intent_router）
    # ------------------------------------------------------------------
    def intent_router(state: K12TutorState) -> dict[str, Any]:
        query = _extract_user_query(state)
        student_id = state.get("student_id") or "default_student"
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        subject = detect_subject(query, state.get("subject"))
        intent = classify_intent(
            query,
            explicit_intent=state.get("intent"),
            has_active_paper=bool(state.get("active_paper")),
            llm=resolved_llm,
        )
        return {
            "student_id": student_id,
            "subject": subject,
            "grade": grade,
            "semester": semester,
            "user_query": query,
            "intent": intent,
        }

    def route_after_intent(state: K12TutorState) -> str:
        intent = state.get("intent") or "teach_lesson"
        return {
            "grade_paper": "prepare_paper",
            "teach_lesson": "deliver_lesson",
            "expand_or_deep_dive": "run_expand_or_deep_dive",
            "mistake_coach": "pick_mistake_and_retry",
            "study_plan": "generate_study_plan",
        }.get(intent, "deliver_lesson")

    # ------------------------------------------------------------------
    # Branch 1：改试卷（prepare_paper -> [interrupt] await_paper_answers -> execute_grading）
    # ------------------------------------------------------------------
    def prepare_paper(state: K12TutorState) -> dict[str, Any]:
        student_id = state.get("student_id") or "default_student"
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        query = state.get("user_query") or ""

        if state.get("active_paper"):
            paper = ExamPaper.model_validate(state["active_paper"])
            return {"active_paper": paper.model_dump(mode="json")}

        if state.get("subject") == "英语":
            en_mode = (
                EnglishQuestionGenMode.VOCAB_DICTATION
                if "听写" in query
                else (EnglishQuestionGenMode.LISTENING_QUIZ if "听力" in query else EnglishQuestionGenMode.UNIT_EXAM)
            )
            u_m = re.search(r"unit\s*\d+", query, re.IGNORECASE)
            en_bundle = _make_en_qgen().generate_paper(
                mode=en_mode,
                student_id=student_id,
                grade=grade,
                semester=semester,
                unit_hint=u_m.group(0) if u_m else "Unit 1",
                count=4 if en_mode == EnglishQuestionGenMode.VOCAB_DICTATION else None,
            )
            return {
                "active_paper": en_bundle.paper.model_dump(mode="json"),
                "last_output_md": en_bundle.student_markdown,
                "messages": [AIMessage(content=en_bundle.student_markdown)],
            }

        topic_key = _extract_topic_hint(query, km)
        target_keys = [topic_key] if topic_key in km.topics else None
        bundle = _make_qgen().generate(
            mode=QuestionGenMode.MICRO_QUIZ,
            grade=grade,
            semester=semester,
            student_id=student_id,
            knowledge_keys=target_keys,
            num_questions=3,
        )
        return {
            "active_paper": bundle.paper.model_dump(mode="json"),
            "last_output_md": bundle.student_paper_md,
            "messages": [AIMessage(content=bundle.student_paper_md)],
        }

    def route_after_prepare_paper(state: K12TutorState) -> str:
        paper_dict = state.get("active_paper") or {}
        if paper_dict.get("student_answers"):
            return "execute_grading"
        return "await_paper_answers"

    def await_paper_answers(state: K12TutorState) -> dict[str, Any]:
        paper = ExamPaper.model_validate(state["active_paper"])
        student_md = (
            render_english_student_paper_md(paper)
            if paper.subject == "英语"
            else render_student_paper_md(paper)
        )
        submitted = interrupt(
            {
                "type": "submit_paper_answers",
                "paper_id": paper.paper_id,
                "title": paper.title,
                "student_paper_md": student_md,
                "question_ids": [q.question_id for q in paper.questions],
                "instruction": "请提交各题答案（支持 dict 如 {'q1': 'B'}，或按题号 `1: B` 文本）。",
            }
        )
        answers = _parse_submitted_answers(submitted, paper)
        paper.student_answers = answers
        return {"active_paper": paper.model_dump(mode="json")}

    def execute_grading(state: K12TutorState) -> dict[str, Any]:
        paper = ExamPaper.model_validate(state["active_paper"])
        report = _make_grader().grade_paper(paper, auto_save=True)
        md = report.to_markdown()
        return {
            "latest_report": report.model_dump(mode="json"),
            "active_paper": None,
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    # ------------------------------------------------------------------
    # Branch 2：一节一节讲课（deliver_lesson -> [interrupt] await_lesson_check）
    # ------------------------------------------------------------------
    def deliver_lesson(state: K12TutorState) -> dict[str, Any]:
        student_id = state.get("student_id") or "default_student"
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        query = state.get("user_query") or ""

        if state.get("subject") == "英语":
            en_tutor = _make_en_tutor()
            syllabus = en_tutor.build_syllabus(grade, semester, include_exercises=True)
            u_m = re.search(r"unit\s*\d+", query, re.IGNORECASE)
            target = (
                next((it for it in syllabus if u_m and u_m.group(0).lower() in it.unit_title.lower()), syllabus[0])
                if syllabus
                else None
            )
            en_pack = en_tutor.teach_lesson(
                student_id=student_id,
                lesson_or_id=target or "en_g3_s1_u01_s01",
                grade=grade,
                semester=semester,
            )
            md = en_pack.to_markdown(show_answers=False)
            lesson_payload = en_pack.lesson.model_dump(mode="json")
            lesson_payload["micro_quiz"] = [
                {
                    "question": q.prompt,
                    "answer": q.exact_answer or "",
                    "explanation": q.reference_solution,
                    "knowledge_key": (q.knowledge_keys or [""])[0],
                    "question_type": q.question_type.value,
                }
                for q in en_pack.step5_micro_quiz
            ]
            lesson_payload["memory_chant"] = en_pack.memory_chant
            return {
                "active_lesson": lesson_payload,
                "hint_level": 0,
                "last_output_md": md,
                "messages": [AIMessage(content=md)],
            }

        tutor = _make_tutor()
        active_lesson_dict = state.get("active_lesson")
        target_lesson: LessonItem | None = None
        if active_lesson_dict and "lesson_id" in active_lesson_dict and "unit_title" in active_lesson_dict:
            target_lesson = LessonItem.model_validate(active_lesson_dict)
        else:
            syllabus = tutor.build_syllabus(grade, semester, include_exercises=False)
            # 若用户点名单元/小节关键词，精准匹配对应课节
            for item in syllabus:
                if query and (item.section_title in query or item.unit_title in query):
                    target_lesson = item
                    break
            if target_lesson is None and query:
                topic_key = _extract_topic_hint(query, km)
                for item in syllabus:
                    if topic_key in item.knowledge_keys:
                        target_lesson = item
                        break
            if target_lesson is None and syllabus:
                target_lesson = syllabus[0]

        pack = tutor.teach_lesson(student_id, lesson=target_lesson, grade=grade, semester=semester)
        md = pack.to_markdown(show_answers=False)
        lesson_payload = pack.lesson.model_dump(mode="json")
        lesson_payload["micro_quiz"] = [m.model_dump(mode="json") for m in pack.step4_micro_quiz]
        lesson_payload["memory_chant"] = pack.step5_memory_chant

        return {
            "active_lesson": lesson_payload,
            "hint_level": 0,
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    def await_lesson_check(state: K12TutorState) -> dict[str, Any]:
        lesson_data = state.get("active_lesson") or {}
        micro_quiz = lesson_data.get("micro_quiz") or []
        cur_hint = int(state.get("hint_level") or 0)
        grade = state.get("grade") or "小学三年级"
        student_id = state.get("student_id") or "default_student"

        first_q = micro_quiz[0] if micro_quiz else {}
        q_text = str(first_q.get("question") or "请用一句话复述本节核心要点")
        exp_ans = str(first_q.get("answer") or "")
        k_key = str(first_q.get("knowledge_key") or (lesson_data.get("knowledge_keys") or [""])[0])

        reply = interrupt(
            {
                "type": "lesson_micro_quiz_or_hint",
                "lesson_id": lesson_data.get("lesson_id", ""),
                "section_title": lesson_data.get("section_title", ""),
                "question": q_text,
                "hint_level": cur_hint,
                "instruction": "请回答过关微测；卡壳时回复 '提示' 获取脚手架引导，回复 '结束' 退出本节。",
            }
        )
        ans_text = str(reply or "").strip()

        if any(tok in ans_text for tok in ("结束", "退出", "跳过", "先学到这")):
            chant = lesson_data.get("memory_chant", "")
            done_md = f"好的，本节学习进度已保存，随时回来断点续学！记住口诀：**{chant}**"
            return {
                "last_output_md": done_md,
                "messages": [AIMessage(content=done_md)],
                "hint_level": -1,  # 标记结束
            }

        if any(tok in ans_text.lower() for tok in ("提示", "hint", "不会")):
            next_lv = min(3, cur_hint + 1)
            if state.get("subject") == "英语" or k_key.startswith("en_"):
                raw_qt = str(first_q.get("question_type") or K12QuestionType.DICTATION.value)
                try:
                    qt_enum = K12QuestionType(raw_qt)
                except ValueError:
                    qt_enum = K12QuestionType.DICTATION
                hint = _make_en_tutor().give_hint(
                    question_prompt=q_text,
                    expected_answer=exp_ans,
                    student_attempt="",
                    hint_level=next_lv,
                    question_type=qt_enum,
                    knowledge_key=k_key,
                )
            else:
                hint = _make_tutor().give_hint(
                    question=q_text,
                    student_attempt="",
                    hint_level=next_lv,
                    grade=grade,
                    expected_answer=exp_ans or None,
                    knowledge_key=k_key or None,
                )
            hint_md = f"### {hint.hint_title}\n{hint.hint_content}"
            if hint.follow_up_check:
                hint_md += f"\n\n👉 {hint.follow_up_check}"
            return {
                "hint_level": next_lv,
                "last_output_md": hint_md,
                "messages": [AIMessage(content=hint_md)],
            }

        # 校验学生微测答案并更新 lesson_progress
        if exp_ans and len(exp_ans) <= 30:
            if exp_ans.upper() in ("A", "B", "C", "D", "对", "错"):
                outcome: Any = verify_choice_answer(ans_text, exp_ans, 10.0)
            elif state.get("subject") == "英语" or k_key.startswith("en_"):
                outcome = (
                    verify_english_sentence(ans_text, exp_ans, max_score=10.0)
                    if len(exp_ans.split()) >= 3
                    else verify_english_spelling(ans_text, exp_ans, max_score=10.0)
                )
            else:
                outcome = verify_math_answer(q_text, ans_text, exp_ans, 10.0)
            passed = outcome.is_full_score
            fb = outcome.feedback
            score = outcome.awarded_score
        else:
            passed = bool(ans_text)
            fb = "回答得很棒，抓住了本节核心要点！"
            score = 10.0 if passed else 0.0

        _get_store().upsert_lesson_progress(
            student_id=student_id,
            lesson_id=str(lesson_data.get("lesson_id") or "lesson_unknown"),
            grade=str(lesson_data.get("grade") or grade),
            semester=str(lesson_data.get("semester") or state.get("semester") or "上册"),
            status="completed" if passed else "in_progress",
            step_index=5 if passed else 4,
            last_score=score,
        )
        badge = "🎉 过关微测通过！" if passed else "💪 还差一点点，我们再看一眼解析："
        explain = first_q.get("explanation", "")
        result_md = f"{badge}\n- **你的作答**：`{ans_text}`\n- **点评**：{fb}"
        if not passed and explain:
            result_md += f"\n- **小提示**：{explain}"
        return {
            "hint_level": -1,
            "last_output_md": result_md,
            "messages": [AIMessage(content=result_md)],
        }

    def route_after_lesson_check(state: K12TutorState) -> str:
        # hint_level == -1 表示已作答或退出；> 0 表示刚给了提示，继续等待作答
        if int(state.get("hint_level") or -1) > 0:
            return "await_lesson_check"
        return END

    # ------------------------------------------------------------------
    # Branch 3：知识点拓展与深研（run_expand_or_deep_dive）
    # ------------------------------------------------------------------
    def run_expand_or_deep_dive(state: K12TutorState) -> dict[str, Any]:
        query = state.get("user_query") or ""
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        subject = state.get("subject") or "数学"
        expander = _make_expander()

        topic = _extract_topic_hint(query, ekm if subject == "英语" else km)
        if any(k in query for k in ("深研", "深入研究", "底层原理", "为什么", "一题多解", "反例")):
            rep = expander.deep_dive(topic, grade=grade, semester=semester, subject=subject)
        else:
            direction = ExpansionDirection.ALL
            if "前置" in query or "补基" in query:
                direction = ExpansionDirection.PREREQ
            elif "对比" in query or "易混" in query:
                direction = ExpansionDirection.CONTRAST
            elif "拔高" in query:
                direction = ExpansionDirection.EXTENSION
            rep = expander.expand(topic, direction=direction, grade=grade, semester=semester, subject=subject)

        md = rep.to_markdown()
        return {
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    # ------------------------------------------------------------------
    # Branch 4：错题攻坚三步消错（pick_mistake_and_retry -> [interrupt] await_mistake_retry -> [interrupt] await_variant_verify）
    # ------------------------------------------------------------------
    def pick_mistake_and_retry(state: K12TutorState) -> dict[str, Any]:
        student_id = state.get("student_id") or "default_student"
        grade = state.get("grade") or "小学三年级"
        coach = _make_coach()

        mk: MistakeRecord | None = None
        if state.get("active_mistake"):
            mk = MistakeRecord.model_validate(state["active_mistake"])
        else:
            due = coach.pick_due_mistakes(student_id, limit=1)
            if due:
                mk = due[0]

        if mk is None:
            empty_md = "🎉 太棒啦！你的错题本目前没有待攻克的到期错题，可以去学新课或做一份单元测试卷！"
            return {
                "active_mistake": None,
                "active_variant": None,
                "last_output_md": empty_md,
                "messages": [AIMessage(content=empty_md)],
            }

        card = coach.start_retry(mk, hint_level=1, grade=grade)
        refreshed = next((m for m in _get_store().list_mistakes(student_id) if m.mistake_id == mk.mistake_id), mk)
        md = card.to_markdown()
        return {
            "active_mistake": refreshed.model_dump(mode="json"),
            "active_variant": None,
            "hint_level": 1,
            "retry_attempts": 0,
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    def route_after_pick_mistake(state: K12TutorState) -> str:
        return "await_mistake_retry" if state.get("active_mistake") else END

    def await_mistake_retry(state: K12TutorState) -> dict[str, Any]:
        mk = MistakeRecord.model_validate(state["active_mistake"])
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        cur_hint = int(state.get("hint_level") or 1)
        attempts = int(state.get("retry_attempts") or 0)

        retry_ans = interrupt(
            {
                "type": "mistake_retry",
                "mistake_id": mk.mistake_id,
                "knowledge_key": mk.knowledge_key,
                "prompt": mk.question_snapshot.get("prompt", ""),
                "hint_level": cur_hint,
                "instruction": "请先不看原解析重做原题；回复 '跳过' 暂存进度退出。",
            }
        )
        ans_text = str(retry_ans or "").strip()
        if any(tok in ans_text for tok in ("跳过", "退出", "结束")):
            msg = "已为你保存本次错题攻坚进度，下次回来可以继续重做！"
            return {
                "active_mistake": None,
                "active_variant": None,
                "last_output_md": msg,
                "messages": [AIMessage(content=msg)],
            }

        coach = _make_coach()
        out = coach.submit_retry(mk, ans_text, current_hint_level=cur_hint, grade=grade)

        if out.passed:
            # Step 2 完成（已落盘避坑口诀） -> Step 3 自动生成变式题
            variant_q = coach.generate_variant(out.mistake, grade=grade, semester=semester)
            md = (
                f"### ✨ Step 2 · 原题攻克成功！\n"
                f"- **专属避坑口诀（已入错题本）**：> {out.pitfall_note}\n\n"
                f"### 🧩 Step 3 · 同考点换场景变式验证\n"
                f"{variant_q.prompt}"
            )
            return {
                "active_mistake": out.mistake.model_dump(mode="json"),
                "active_variant": variant_q.model_dump(mode="json"),
                "hint_level": cur_hint,
                "last_output_md": md,
                "messages": [AIMessage(content=md)],
            }

        # 仍做错：升级提示 + 推荐前置基础
        next_lv = out.next_hint.hint_level if out.next_hint else min(3, cur_hint + 1)
        hint_block = (
            f"- **{out.next_hint.hint_title}**：{out.next_hint.hint_content}"
            if out.next_hint
            else ""
        )
        md = (
            f"### 💡 再试一次吧！\n"
            f"- **点评**：{out.grading.kid_friendly_feedback}\n"
            f"- **前置基础提醒**：{out.prereq_advice}\n"
            f"{hint_block}"
        )
        return {
            "active_mistake": out.mistake.model_dump(mode="json"),
            "active_variant": None,
            "hint_level": next_lv,
            "retry_attempts": attempts + 1,
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    def route_after_mistake_retry(state: K12TutorState) -> str:
        if state.get("active_variant"):
            return "await_variant_verify"
        if not state.get("active_mistake"):
            return END
        # 最多循环 3 次提示重试，防止无限死循环
        if int(state.get("retry_attempts") or 0) >= 3:
            return END
        return "await_mistake_retry"

    def await_variant_verify(state: K12TutorState) -> dict[str, Any]:
        mk = MistakeRecord.model_validate(state["active_mistake"])
        variant = ExamQuestion.model_validate(state["active_variant"])
        grade = state.get("grade") or "小学三年级"

        var_ans = interrupt(
            {
                "type": "mistake_variant_verify",
                "mistake_id": mk.mistake_id,
                "pitfall_note": mk.pitfall_note,
                "variant_prompt": variant.prompt,
                "instruction": "请作答这道同考点变式题以彻底通关（回复 '跳过' 暂存进度）。",
            }
        )
        ans_text = str(var_ans or "").strip()
        if any(tok in ans_text for tok in ("跳过", "退出", "结束")):
            msg = "已保留你的避坑口诀与 `VERIFYING` 进度，明天再来做变式验证即可！"
            return {
                "active_variant": None,
                "last_output_md": msg,
                "messages": [AIMessage(content=msg)],
            }

        outcome = _make_coach().verify_variant(mk, variant, ans_text, grade=grade)
        return {
            "active_mistake": outcome.mistake.model_dump(mode="json"),
            "active_variant": None,
            "last_output_md": outcome.summary_markdown,
            "messages": [AIMessage(content=outcome.summary_markdown)],
        }

    # ------------------------------------------------------------------
    # Branch 5：生成个性化学习方案（generate_study_plan）
    # ------------------------------------------------------------------
    def generate_study_plan(state: K12TutorState) -> dict[str, Any]:
        student_id = state.get("student_id") or "default_student"
        grade = state.get("grade") or "小学三年级"
        semester = state.get("semester") or "上册"
        query = state.get("user_query") or ""

        horizon_days = 14 if ("14" in query or "两周" in query) else 7
        m_min = re.search(r"(\d+)\s*分钟", query)
        daily_minutes = int(m_min.group(1)) if m_min else 25

        subject = state.get("subject") or "数学"
        plan = _make_planner().generate_plan(
            student_id,
            horizon_days=horizon_days,
            daily_minutes=daily_minutes,
            grade=grade,
            semester=semester,
            subject=subject,
            auto_save=True,
        )
        md = render_study_plan_md(plan, knowledge_map=km, english_knowledge_map=ekm)
        return {
            "study_plan": plan.model_dump(mode="json"),
            "last_output_md": md,
            "messages": [AIMessage(content=md)],
        }

    # ------------------------------------------------------------------
    # 装配 StateGraph
    # ------------------------------------------------------------------
    builder = StateGraph(K12TutorState)

    builder.add_node("intent_router", intent_router)
    builder.add_node("prepare_paper", prepare_paper)
    builder.add_node("await_paper_answers", await_paper_answers)
    builder.add_node("execute_grading", execute_grading)
    builder.add_node("deliver_lesson", deliver_lesson)
    builder.add_node("await_lesson_check", await_lesson_check)
    builder.add_node("run_expand_or_deep_dive", run_expand_or_deep_dive)
    builder.add_node("pick_mistake_and_retry", pick_mistake_and_retry)
    builder.add_node("await_mistake_retry", await_mistake_retry)
    builder.add_node("await_variant_verify", await_variant_verify)
    builder.add_node("generate_study_plan", generate_study_plan)

    builder.add_edge(START, "intent_router")
    builder.add_conditional_edges(
        "intent_router",
        route_after_intent,
        {
            "prepare_paper": "prepare_paper",
            "deliver_lesson": "deliver_lesson",
            "run_expand_or_deep_dive": "run_expand_or_deep_dive",
            "pick_mistake_and_retry": "pick_mistake_and_retry",
            "generate_study_plan": "generate_study_plan",
        },
    )

    # Branch 1
    builder.add_conditional_edges(
        "prepare_paper",
        route_after_prepare_paper,
        {"await_paper_answers": "await_paper_answers", "execute_grading": "execute_grading"},
    )
    builder.add_edge("await_paper_answers", "execute_grading")
    builder.add_edge("execute_grading", END)

    # Branch 2
    builder.add_edge("deliver_lesson", "await_lesson_check")
    builder.add_conditional_edges(
        "await_lesson_check",
        route_after_lesson_check,
        {"await_lesson_check": "await_lesson_check", END: END},
    )

    # Branch 3
    builder.add_edge("run_expand_or_deep_dive", END)

    # Branch 4
    builder.add_conditional_edges(
        "pick_mistake_and_retry",
        route_after_pick_mistake,
        {"await_mistake_retry": "await_mistake_retry", END: END},
    )
    builder.add_conditional_edges(
        "await_mistake_retry",
        route_after_mistake_retry,
        {
            "await_variant_verify": "await_variant_verify",
            "await_mistake_retry": "await_mistake_retry",
            END: END,
        },
    )
    builder.add_edge("await_variant_verify", END)

    # Branch 5
    builder.add_edge("generate_study_plan", END)

    return builder.compile(checkpointer=checkpointer)


@contextmanager
def open_sqlite_graph(
    checkpoint_db_path: str | Path = DEFAULT_CHECKPOINT_DB_PATH,
    **build_kwargs: Any,
) -> Iterator[Any]:
    """本地 Python / Web 持久化入口：自动挂载 `SqliteSaver`（WAL 模式）实现隔天/跨进程断点续学。"""
    from langgraph.checkpoint.sqlite import SqliteSaver

    cp_path = Path(checkpoint_db_path)
    cp_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cp_path), timeout=30.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        yield build_graph(checkpointer=saver, **build_kwargs)
    finally:
        conn.close()


# 注册到根目录 `langgraph.json` 供 LangGraph Studio (`langgraph dev`) 加载的默认入口：
# 严格不传自定义 checkpointer（由 LangGraph API / Studio 平台自动托管）。
graph = build_graph(checkpointer=None, auto_load_env_llm=False)
