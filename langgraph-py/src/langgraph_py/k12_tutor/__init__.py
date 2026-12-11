"""`k12_tutor` — 中小学智能学习辅导、整卷批改、错题闭环、学习方案与 LangGraph 编排系统（M1 ~ M4 完整导出）。"""

from .expander import (
    DeepDiveReport,
    ExpansionDirection,
    ExpansionReport,
    KnowledgeExpander,
)
from .graph import (
    DEFAULT_CHECKPOINT_DB_PATH,
    K12Intent,
    K12TutorState,
    build_graph,
    classify_intent,
    close_shared_study_stores,
    get_shared_study_store,
    graph,
    open_sqlite_graph,
)
from .knowledge_map import (
    PRIMARY_MATH_EDGES,
    PRIMARY_MATH_TOPICS,
    RENJIAO_UNIT_MAPPINGS,
    PrimaryMathKnowledgeMap,
    TopicMeta,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .lesson_tutor import (
    HintResponse,
    LessonItem,
    LessonKind,
    LessonTeachingPack,
    LessonTutor,
    MicroQuizItem,
)
from .llm import (
    BaseK12LLM,
    LLMResponse,
    MockCallRecord,
    MockK12LLM,
    ModelTier,
    OpenAIK12LLM,
    StructuredCallResult,
    build_default_llm,
    extract_json_payload,
)
from .mistake_coach import (
    MistakeCoach,
    RetryAttemptOutcome,
    RetryPromptCard,
    VariantVerifyOutcome,
)
from .math_verifier import (
    ExprEvalResult,
    MathVerifyOutcome,
    ParsedMathValue,
    detect_denominator_addition_mistake,
    normalize_unit,
    parse_compound_quantity,
    parse_exact_math_value,
    parse_pi_expression,
    parse_quotient_remainder,
    parse_ratio,
    safe_eval_math_expr,
    units_equivalent,
    verify_choice_answer,
    verify_math_answer,
)
from .paper_grader import (
    CONCEPTS_KB_ID,
    DEFAULT_K12_KB_DIR,
    TEXTBOOK_KB_ID,
    EvidenceBundle,
    K12PaperGrader,
    build_default_word_problem_rubric,
    close_shared_kb_managers,
    get_shared_kb_manager,
)
from .plan_generator import (
    StudyPlanGenerator,
    render_study_plan_md,
)
from .question_gen import (
    GeneratedPaperBundle,
    QuestionGenMode,
    QuestionGenerator,
    VerificationAuditEntry,
    render_student_paper_md,
    render_teacher_key_md,
)
from .schemas import (
    DailyTask,
    ExamGradingReport,
    ExamPaper,
    ExamQuestion,
    K12MistakeType,
    K12QuestionType,
    KnowledgeEdge,
    KnowledgeRelationType,
    MistakeRecord,
    MistakeStatus,
    QuestionGradingResult,
    RubricStep,
    StepEvaluation,
    StudentMastery,
    StudyPlan,
)
from .store import (
    DEFAULT_STUDY_DB_PATH,
    EMA_ALPHA_NEW,
    EMA_ALPHA_OLD,
    FORGETTING_CURVE_DAYS,
    K12StudyStore,
)


def __getattr__(name: str):
    """按需懒加载 web_app 导出，避免 `python -m langgraph_py.k12_tutor.web_app` 触发 runpy 重复导入警告。"""
    if name in ("create_k12_web_app", "detect_lan_ip"):
        from . import web_app

        return getattr(web_app, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    # schemas
    "K12QuestionType",
    "K12MistakeType",
    "MistakeStatus",
    "KnowledgeRelationType",
    "KnowledgeEdge",
    "RubricStep",
    "ExamQuestion",
    "ExamPaper",
    "StepEvaluation",
    "QuestionGradingResult",
    "ExamGradingReport",
    "MistakeRecord",
    "StudentMastery",
    "DailyTask",
    "StudyPlan",
    # math_verifier
    "ParsedMathValue",
    "MathVerifyOutcome",
    "ExprEvalResult",
    "normalize_unit",
    "units_equivalent",
    "parse_exact_math_value",
    "parse_quotient_remainder",
    "parse_ratio",
    "parse_compound_quantity",
    "parse_pi_expression",
    "detect_denominator_addition_mistake",
    "safe_eval_math_expr",
    "verify_choice_answer",
    "verify_math_answer",
    # llm
    "ModelTier",
    "LLMResponse",
    "StructuredCallResult",
    "BaseK12LLM",
    "OpenAIK12LLM",
    "MockK12LLM",
    "MockCallRecord",
    "extract_json_payload",
    "build_default_llm",
    # knowledge_map
    "TopicMeta",
    "PRIMARY_MATH_TOPICS",
    "PRIMARY_MATH_EDGES",
    "RENJIAO_UNIT_MAPPINGS",
    "PrimaryMathKnowledgeMap",
    "normalize_grade_semester",
    "get_default_knowledge_map",
    # store
    "DEFAULT_STUDY_DB_PATH",
    "FORGETTING_CURVE_DAYS",
    "EMA_ALPHA_NEW",
    "EMA_ALPHA_OLD",
    "K12StudyStore",
    # paper_grader
    "DEFAULT_K12_KB_DIR",
    "CONCEPTS_KB_ID",
    "TEXTBOOK_KB_ID",
    "EvidenceBundle",
    "K12PaperGrader",
    "build_default_word_problem_rubric",
    "get_shared_kb_manager",
    "close_shared_kb_managers",
    # lesson_tutor (M2)
    "LessonKind",
    "LessonItem",
    "MicroQuizItem",
    "LessonTeachingPack",
    "HintResponse",
    "LessonTutor",
    # question_gen (M2)
    "QuestionGenMode",
    "VerificationAuditEntry",
    "GeneratedPaperBundle",
    "QuestionGenerator",
    "render_student_paper_md",
    "render_teacher_key_md",
    # mistake_coach (M3)
    "RetryPromptCard",
    "RetryAttemptOutcome",
    "VariantVerifyOutcome",
    "MistakeCoach",
    # expander (M3)
    "ExpansionDirection",
    "ExpansionReport",
    "DeepDiveReport",
    "KnowledgeExpander",
    # plan_generator (M3)
    "StudyPlanGenerator",
    "render_study_plan_md",
    # graph (M4)
    "DEFAULT_CHECKPOINT_DB_PATH",
    "K12Intent",
    "K12TutorState",
    "classify_intent",
    "get_shared_study_store",
    "close_shared_study_stores",
    "build_graph",
    "open_sqlite_graph",
    "graph",
    # web_app (M5)
    "detect_lan_ip",
    "create_k12_web_app",
]
