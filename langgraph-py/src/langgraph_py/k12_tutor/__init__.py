"""`k12_tutor` — 中小学智能学习辅导、整卷批改、错题闭环、学习方案与 LangGraph 编排系统（M1 ~ M4 完整导出）。"""

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    ENGLISH_CONCEPT_CARDS,
    ENGLISH_CONCEPTS_KB_ID,
    ENGLISH_TEXTBOOK_KB_ID,
    PEP_UNIT_MAPPINGS,
    PRIMARY_ENGLISH_EDGES,
    PRIMARY_ENGLISH_TOPICS,
    EnglishConceptCard,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
    seed_english_concepts_kb,
)
from .english_lesson_tutor import (
    EnglishLessonTeachingPack,
    EnglishLessonTutor,
    WordCard,
    build_word_skeleton,
)
from .english_question_gen import (
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
    GeneratedEnglishPaperBundle,
    render_english_student_paper_md,
    render_english_teacher_key_md,
)
from .english_verifier import (
    EnglishVerifyOutcome,
    detect_common_english_grammar_pitfalls,
    expand_english_contractions,
    format_spelling_diff,
    levenshtein_distance,
    validate_sentence_order_tokens,
    verify_english_sentence,
    verify_english_spelling,
)
from .exam_printer import (
    ExamPrintOptions,
    export_exam_printable_html,
    render_question_diagram_svg,
)
from .expander import (
    DeepDiveReport,
    ExpansionDirection,
    ExpansionReport,
    KnowledgeExpander,
)
from .auth import (
    SESSION_COOKIE_NAME,
    ExternalAuthError,
    ExternalFeServerAuthClient,
    K12AuthManager,
    K12SecurityConfig,
    hash_password,
    normalize_fe_server_user,
    verify_fe_server_jwt,
    verify_password,
)
from .kb_sync import (
    FeishuKBClient,
    download_kb_from_url,
    ensure_kb_meta_db,
    validate_kb_meta_db,
)
try:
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
except ImportError:  # 精简生产镜像未安装 langgraph 时优雅跳过
    pass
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
    FallbackK12LLM,
    LLMResponse,
    MockCallRecord,
    MockK12LLM,
    ModelTier,
    OpenAIK12LLM,
    StructuredCallResult,
    build_default_llm,
    build_exam_and_grading_llm,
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
    build_default_english_writing_rubric,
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
    build_paper_from_mistakes,
    build_question_visual,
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
from .vocab_trainer import (
    VocabDictationItem,
    VocabRecord,
    VocabReviewOutcome,
    VocabTrainer,
)


from .ask_tutor import AskTutorReply, AskTutorService, VerifiedCalculation
from .classroom_live import (
    ClassroomMessage,
    ClassroomTurnResult,
    LiveClassroomService,
    export_lesson_standalone_html,
)
from .english_speaking import (
    PEP_ROLEPLAY_SCENARIOS,
    EnglishSpeakingCoach,
    RoleplayScenario,
    RoleplayTurnReply,
    SpeakingScoreReport,
    WordPronunciationItem,
)
from .interactive_lab import (
    BUILTIN_LAB_BUILDERS,
    DEFAULT_LAB_CACHE_DIR,
    InteractiveLabArtifact,
    InteractiveLabService,
    LabValidationResult,
    validate_lab_html,
)
from .learner_memory import CATEGORY_LABELS, LearnerFact, LearnerMemoryManager
from .photo_grader import (
    CONFIDENCE_REVIEW_THRESHOLD,
    PhotoGradeOutcome,
    PhotoPaperGrader,
    PhotoRecognitionResult,
    RecognizedQuestionItem,
)

_TTS_EXPORTS = {
    "DEFAULT_AUDIO_CACHE_DIR",
    "DEFAULT_TTS_MODEL",
    "DEFAULT_COSYVOICE_MODEL",
    "DEFAULT_GEMINI_TTS_MODEL",
    "GEMINI_TTS_VOICE_PRESETS",
    "VOICE_PRESETS",
    "AudioAsset",
    "DialogueTurn",
    "DialogueAudioBundle",
    "AudioCacheStats",
    "AudioSyncReport",
    "BaseK12TTS",
    "MockK12TTS",
    "MacOSSayFallbackTTS",
    "GeminiTTSProvider",
    "DashScopeCosyVoiceTTS",
    "FallbackTTSProvider",
    "RemoteAudioCacheBackend",
    "InMemoryRemoteAudioCache",
    "FeishuDriveAudioCache",
    "K12TTSService",
    "build_default_tts",
    "is_live_tts_provider",
    "describe_tts_provider",
    "compute_audio_cache_key",
    "pcm_to_wav_bytes",
    "resolve_dashscope_api_key",
    "resolve_gemini_api_key",
    "resolve_gemini_tts_voice",
}


def __getattr__(name: str):
    """按需懒加载 web_app 与 tts 导出，避免 `python -m ...` 触发 runpy 重复导入警告。"""
    if name in ("create_k12_web_app", "detect_lan_ip"):
        from . import web_app

        return getattr(web_app, name)
    if name in _TTS_EXPORTS:
        from . import tts

        return getattr(tts, name)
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
    "FallbackK12LLM",
    "MockK12LLM",
    "MockCallRecord",
    "extract_json_payload",
    "build_default_llm",
    "build_exam_and_grading_llm",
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
    "build_default_english_writing_rubric",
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
    "build_paper_from_mistakes",
    "build_question_visual",
    "render_student_paper_md",
    "render_teacher_key_md",
    # exam_printer (A4 printable exam HTML)
    "ExamPrintOptions",
    "export_exam_printable_html",
    "render_question_diagram_svg",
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
    # english_knowledge_map (E1)
    "ENGLISH_CONCEPTS_KB_ID",
    "ENGLISH_TEXTBOOK_KB_ID",
    "ENGLISH_CONCEPT_CARDS",
    "ENGLISH_CONCEPT_CARD_MAP",
    "PRIMARY_ENGLISH_TOPICS",
    "PRIMARY_ENGLISH_EDGES",
    "PEP_UNIT_MAPPINGS",
    "EnglishConceptCard",
    "PrimaryEnglishKnowledgeMap",
    "get_default_english_knowledge_map",
    "seed_english_concepts_kb",
    # english_verifier (E2)
    "EnglishVerifyOutcome",
    "levenshtein_distance",
    "expand_english_contractions",
    "format_spelling_diff",
    "detect_common_english_grammar_pitfalls",
    "verify_english_spelling",
    "verify_english_sentence",
    "validate_sentence_order_tokens",
    # english_lesson_tutor & english_question_gen (E3)
    "WordCard",
    "EnglishLessonTeachingPack",
    "EnglishLessonTutor",
    "build_word_skeleton",
    "EnglishQuestionGenMode",
    "GeneratedEnglishPaperBundle",
    "EnglishQuestionGenerator",
    "render_english_student_paper_md",
    "render_english_teacher_key_md",
    # vocab_trainer (E4)
    "VocabRecord",
    "VocabDictationItem",
    "VocabReviewOutcome",
    "VocabTrainer",
    # tts (E1 / 优化 1)
    "DEFAULT_AUDIO_CACHE_DIR",
    "DEFAULT_TTS_MODEL",
    "DEFAULT_COSYVOICE_MODEL",
    "DEFAULT_GEMINI_TTS_MODEL",
    "GEMINI_TTS_VOICE_PRESETS",
    "VOICE_PRESETS",
    "AudioAsset",
    "DialogueTurn",
    "DialogueAudioBundle",
    "AudioCacheStats",
    "AudioSyncReport",
    "BaseK12TTS",
    "MockK12TTS",
    "MacOSSayFallbackTTS",
    "GeminiTTSProvider",
    "DashScopeCosyVoiceTTS",
    "FallbackTTSProvider",
    "RemoteAudioCacheBackend",
    "InMemoryRemoteAudioCache",
    "FeishuDriveAudioCache",
    "K12TTSService",
    "build_default_tts",
    "is_live_tts_provider",
    "describe_tts_provider",
    "compute_audio_cache_key",
    "pcm_to_wav_bytes",
    "resolve_dashscope_api_key",
    "resolve_gemini_api_key",
    "resolve_gemini_tts_voice",
    # Tier 1 & Tier 2 extensions
    "CATEGORY_LABELS",
    "LearnerFact",
    "LearnerMemoryManager",
    "CONFIDENCE_REVIEW_THRESHOLD",
    "RecognizedQuestionItem",
    "PhotoRecognitionResult",
    "PhotoGradeOutcome",
    "PhotoPaperGrader",
    "VerifiedCalculation",
    "AskTutorReply",
    "AskTutorService",
    "DEFAULT_LAB_CACHE_DIR",
    "BUILTIN_LAB_BUILDERS",
    "LabValidationResult",
    "InteractiveLabArtifact",
    "InteractiveLabService",
    "validate_lab_html",
    "WordPronunciationItem",
    "SpeakingScoreReport",
    "RoleplayScenario",
    "RoleplayTurnReply",
    "PEP_ROLEPLAY_SCENARIOS",
    "EnglishSpeakingCoach",
    "ClassroomMessage",
    "ClassroomTurnResult",
    "LiveClassroomService",
    "export_lesson_standalone_html",
    # Production auth & security
    "SESSION_COOKIE_NAME",
    "ExternalAuthError",
    "ExternalFeServerAuthClient",
    "K12SecurityConfig",
    "K12AuthManager",
    "hash_password",
    "verify_password",
    "normalize_fe_server_user",
    "verify_fe_server_jwt",
    # Remote KB sync (Feishu Drive & Alibaba Cloud OSS)
    "FeishuKBClient",
    "download_kb_from_url",
    "ensure_kb_meta_db",
    "validate_kb_meta_db",
]
