"""k12_tutor 小学英语（人教版 PEP）自动出卷与确定性质检引擎（EnglishQuestionGenerator）。

核心能力：
1. 4 种英语出题模式（`EnglishQuestionGenMode`）：
   - `vocab_dictation`（单元核心词听写 5~10 词，自动生成播两遍音频脚本）
   - `listening_quiz`（纯听力专项：听音选词、听问句选答语、听短对话）
   - `unit_exam`（标准单元综合卷：听力 40% + 听写 20% + 选择/连词成句 25% + 读写 15%）
   - `mistake_variant`（针对英语错题生成同考点、换词汇/换情境的变式题）
2. 三层确定性防错与防剧透机制：
   - **防超纲硬护栏**：基于 `english_knowledge_map.get_grade_allowed_keys(grade, semester)` 拦截跨年级语法/时态；
   - **连词成句词袋自检**：调用 `english_verifier.validate_sentence_order_tokens` 校验打乱词袋与标答分词集合严格一致，不一致自动确定性重建词袋并记入审计日志；
   - **听力防空脚本 & 学生卷严防剧透**：确保听力/听写题 `audio_script` 非空，同时 `render_english_student_paper_md` 严格屏蔽 `audio_script` 原文与答案，只展示播放提示；
3. 可选无缝衔接 `K12TTSService`：出卷时一键为所有听力/听写题生成或命中 L1/L2 音频缓存，并可直接传给 `K12PaperGrader` 整卷自动批改。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from enum import Enum
import hashlib
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any
import uuid

from pydantic import BaseModel, Field

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_lesson_tutor import EnglishLessonTutor, WordCard
from .english_verifier import strip_sentence_punctuation, validate_sentence_order_tokens
from .exemplar_bank import (
    DEFAULT_REGION,
    TRACK_OLYMPIAD_ENGLISH,
    TRACK_SCHOOL_SYNC,
    ExemplarBank,
    KBContextBundle,
    compute_stem_hash,
    normalize_region,
    normalize_track,
    strip_leading_question_number,
)
from .knowledge_map import normalize_grade_semester
from .learner_memory import LearnerMemoryManager
from .lesson_tutor import LessonItem
from .llm import BaseK12LLM, MockK12LLM, ModelTier
from .paper_grader import DEFAULT_K12_KB_DIR, build_default_english_writing_rubric
from .question_gen import VerificationAuditEntry, _parse_choice_options
from .schemas import ExamPaper, ExamQuestion, K12QuestionType, MistakeRecord
from .tts import AudioAsset, K12TTSService

if TYPE_CHECKING:
    from .store import K12StudyStore

# 高年级专属英语超纲敏感关键词守卫（低年级严禁夹带）
_EN_OUT_OF_SYLLABUS_GUARDS: tuple[tuple[str, str], ...] = (
    ("last weekend", "en_24_past_simple"),
    ("yesterday", "en_24_past_simple"),
    ("where did you", "en_24_past_simple"),
    ("taller than", "en_23_comparatives"),
    ("heavier than", "en_23_comparatives"),
    ("bigger than", "en_23_comparatives"),
    ("be going to", "en_20_future_be_going_to"),
    ("there is a", "en_16_there_be_sentence"),
    ("there are", "en_16_there_be_sentence"),
)


class EnglishQuestionGenMode(str, Enum):
    """英语出卷模式。"""

    VOCAB_DICTATION = "vocab_dictation"  # 单词/词组听写小测
    LISTENING_QUIZ = "listening_quiz"    # 纯听力专项
    UNIT_EXAM = "unit_exam"              # 单元综合卷（听力+听写+句型+读写）
    MISTAKE_VARIANT = "mistake_variant"  # 英语错题同考点变式


class EnglishBlueprintSlot(BaseModel):
    """英语命题蓝图（双向细目表）单题规格。"""

    slot_no: int = Field(ge=1)
    question_type: K12QuestionType
    knowledge_key: str
    difficulty: str = "standard"
    score_hint: int = 15
    focus_point: str = ""


def build_english_exam_blueprint(
    *,
    mode: EnglishQuestionGenMode,
    difficulty: str,
    target_keys: list[str],
    count: int | None = None,
) -> list[EnglishBlueprintSlot]:
    """按 PEP 小学英语考试题型权重生成确定性命题蓝图。"""
    keys_cycle = list(target_keys) or ["en_01_greetings_intro"]
    slots: list[EnglishBlueprintSlot] = []

    if mode == EnglishQuestionGenMode.VOCAB_DICTATION:
        n = max(3, min(10, count or 5))
        sc = max(10, 100 // n)
        for i in range(1, n + 1):
            k = keys_cycle[(i - 1) % len(keys_cycle)]
            slots.append(
                EnglishBlueprintSlot(
                    slot_no=i,
                    question_type=K12QuestionType.DICTATION,
                    knowledge_key=k,
                    difficulty=difficulty,
                    score_hint=sc,
                    focus_point="自然拼读听音拼写（覆盖核心词汇）",
                )
            )
        return slots

    if mode == EnglishQuestionGenMode.LISTENING_QUIZ:
        n = max(3, min(8, count or 4))
        pattern = [
            (K12QuestionType.LISTENING_CHOICE, "听音辨词（近音/同类词干扰）"),
            (K12QuestionType.LISTENING_CHOICE, "听问句选答语（交际功能匹配）"),
            (K12QuestionType.LISTENING_CHOICE, "听短对话抓关键信息"),
            (K12QuestionType.DICTATION, "听录音拼写核心词"),
        ]
        sc = max(10, 100 // n)
        for i in range(1, n + 1):
            qt, fp = pattern[(i - 1) % len(pattern)]
            slots.append(
                EnglishBlueprintSlot(
                    slot_no=i,
                    question_type=qt,
                    knowledge_key=keys_cycle[(i - 1) % len(keys_cycle)],
                    difficulty=difficulty,
                    score_hint=sc,
                    focus_point=fp,
                )
            )
        return slots

    if mode == EnglishQuestionGenMode.MISTAKE_VARIANT:
        n = max(2, min(6, count or 2))
        pattern = [
            (K12QuestionType.CHOICE, "同考点易错语法辨析（干扰项对应常见中式错因）"),
            (K12QuestionType.SENTENCE_ORDER, "同考点核心句型语序与标点巩固"),
            (K12QuestionType.DICTATION, "同单元易错词拼写听写"),
        ]
        for i in range(1, n + 1):
            qt, fp = pattern[(i - 1) % len(pattern)]
            slots.append(
                EnglishBlueprintSlot(
                    slot_no=i,
                    question_type=qt,
                    knowledge_key=keys_cycle[(i - 1) % len(keys_cycle)],
                    difficulty=difficulty,
                    score_hint=max(15, 100 // n),
                    focus_point=fp,
                )
            )
        return slots

    # UNIT_EXAM：听力选择 + 单词听写 + 情景单选 + 连词成句 + 情景读写
    n = max(4, min(12, count or 6))
    base_plan: list[tuple[K12QuestionType, int, str]] = [
        (K12QuestionType.LISTENING_CHOICE, 20, "听录音辨认核心单词/词组（干扰项取同单元同类词）"),
        (K12QuestionType.LISTENING_CHOICE, 20, "听问句或短对话选恰当应答"),
        (K12QuestionType.DICTATION, 20, "听音拼写单元核心词（含自然拼读规律）"),
        (K12QuestionType.CHOICE, 10, "情景交际/语法单项选择（干扰项对应真实易错语法陷阱）"),
        (K12QuestionType.SENTENCE_ORDER, 15, "核心句型连词成句（严格词袋一致 + 大小写标点）"),
        (K12QuestionType.READING_WRITING, 15, "结合本单元情境短文阅读判断或 1~2 句仿写"),
    ]
    extra_cycle: list[tuple[K12QuestionType, int, str]] = [
        (K12QuestionType.CHOICE, 10, "词汇归类/语法辨析单选"),
        (K12QuestionType.FILL_BLANK, 10, "语境选词或语法填空"),
        (K12QuestionType.SENTENCE_ORDER, 10, "核心问答句连词成句"),
    ]
    plan = base_plan[:n] if n <= len(base_plan) else base_plan + [extra_cycle[i % len(extra_cycle)] for i in range(n - len(base_plan))]
    for i, (qt, sc, fp) in enumerate(plan, start=1):
        k = keys_cycle[(i - 1) % len(keys_cycle)]
        card = ENGLISH_CONCEPT_CARD_MAP.get(k)
        trap_txt = ""
        if card and card.common_mistakes:
            wrong_ex, fix_ex = card.common_mistakes[0]
            trap_txt = f"{wrong_ex} -> {fix_ex}"[:55]
        trap_suffix = f"；设坑提示：{trap_txt}" if trap_txt else ""
        slots.append(
            EnglishBlueprintSlot(
                slot_no=i,
                question_type=qt,
                knowledge_key=k,
                difficulty="easy" if i <= 2 else ("challenge" if i == len(plan) else difficulty),
                score_hint=sc,
                focus_point=f"{fp}{trap_suffix}",
            )
        )
    return slots


def format_english_blueprint_summary(slots: list[EnglishBlueprintSlot]) -> str:
    if not slots:
        return ""
    lbls = {
        K12QuestionType.LISTENING_CHOICE: "听力选择",
        K12QuestionType.DICTATION: "听音拼写",
        K12QuestionType.CHOICE: "情景单选",
        K12QuestionType.FILL_BLANK: "词汇填空",
        K12QuestionType.SENTENCE_ORDER: "连词成句",
        K12QuestionType.READING_WRITING: "阅读写话",
    }
    counts: dict[str, int] = {}
    for s in slots:
        name = lbls.get(s.question_type, s.question_type.value)
        counts[name] = counts.get(name, 0) + 1
    return " + ".join(f"{k}{v}题" for k, v in counts.items())


class GeneratedEnglishPaperBundle(BaseModel):
    """英语自动出卷完整交付包（含学生防剧透卷、教师解析卷、质检审计与可选音频绑定）。"""

    mode: EnglishQuestionGenMode
    paper: ExamPaper
    student_markdown: str
    teacher_markdown: str
    allowed_knowledge_keys: list[str] = Field(default_factory=list)
    audits: list[VerificationAuditEntry] = Field(default_factory=list)
    rejected_count: int = 0
    audio_assets: dict[str, AudioAsset] = Field(default_factory=dict)
    generation_source: str = Field(default="offline", description="llm | offline")
    generation_provider: str = Field(default="", description="实际出卷引擎提供商，如 gemini / qwen / openai / offline")
    generation_model: str = Field(default="", description="实际出卷模型名称")
    fallback_reason: str = Field(default="", description="若降级为离线出卷，记录降级原因")
    exemplars_used: list[dict[str, Any]] = Field(default_factory=list, description="本次出题检索参考的英语真题母题摘要")
    kb_references_used: list[str] = Field(default_factory=list, description="本次出题参考的 PEP 教材/概念卡/真题出处")
    blueprint_summary: str = Field(default="", description="本次英语命题蓝图摘要")
    critic_notes: list[str] = Field(default_factory=list, description="质检与缺口补题记录")
    region: str = Field(default=DEFAULT_REGION, description="目标地区考风标签")
    track: str = Field(default=TRACK_SCHOOL_SYNC, description="出题赛道：school_sync | olympiad_english")
    personalized_checklist: list[str] = Field(default_factory=list, description="结合学生 L2 长期画像生成的英语交卷前自查清单")
    applied_memory_facts: list[str] = Field(default_factory=list, description="本次英语出题已注入的 L2 学习画像摘要")


class _DraftEnglishQuestion(BaseModel):
    question_type: K12QuestionType
    prompt: str
    max_score: float = Field(gt=0)
    knowledge_keys: list[str] = Field(default_factory=list)
    exact_answer: str | None = None
    accepted_answers: list[str] = Field(default_factory=list)
    audio_script: str | None = None
    audio_voice: str = "teacher_bilingual"
    audio_repeat: int = 2
    reference_solution: str = ""


class _LLMEnglishPaperDraft(BaseModel):
    title: str
    questions: list[_DraftEnglishQuestion] = Field(default_factory=list)


def _deterministic_scramble(sentence: str) -> tuple[list[str], str]:
    """将标准英文句确定性打乱为连词成句词袋（保证与原句顺序不同且词袋 100% 一致）。"""
    clean = strip_sentence_punctuation(sentence)
    words = [w for w in clean.split() if w]
    if len(words) <= 1:
        return words, " / ".join(words)
    # 按哈希值确定性排序，避免非确定性随机波动，若碰巧与原顺序相同则循环移位 1 位
    scrambled = sorted(words, key=lambda w: hashlib.md5(f"{sentence}|{w.lower()}".encode()).hexdigest())
    if [w.lower() for w in scrambled] == [w.lower() for w in words]:
        scrambled = scrambled[1:] + scrambled[:1]
    punct = sentence.strip()[-1] if sentence.strip() and sentence.strip()[-1] in ".?!" else "."
    return scrambled, f"{' / '.join(scrambled)} ({punct})"


def render_english_student_paper_md(paper: ExamPaper) -> str:
    """渲染干净零剧透的学生英语试卷 Markdown（严格隐藏 `audio_script` 原文与标准答案）。"""
    lines = [
        f"# 🔤 {paper.title}",
        "",
        f"> **年级**：{paper.grade} ｜ **学科**：{paper.subject} ｜ **满分**：{sum(q.max_score for q in paper.questions):g} 分",
        "",
    ]
    type_labels = {
        K12QuestionType.LISTENING_CHOICE: "听力选择",
        K12QuestionType.DICTATION: "听音拼写",
        K12QuestionType.CHOICE: "单项选择",
        K12QuestionType.FILL_BLANK: "词汇填空",
        K12QuestionType.SENTENCE_ORDER: "连词成句",
        K12QuestionType.READING_WRITING: "阅读与写话",
    }
    for q in sorted(paper.questions, key=lambda item: item.seq_no):
        label = type_labels.get(q.question_type, q.question_type.value)
        lines.append(f"### 第 {q.seq_no} 题（{label} · {q.max_score:g} 分）")
        if q.audio_script:
            limit_note = f"（限播 {q.audio_play_limit} 遍）" if q.audio_play_limit else f"（录音共读 {q.audio_repeat} 遍）"
            lines.append(f"🎧 **[音频播放器占位]** 请点击播放录音作答 {limit_note}")
        lines.append(q.prompt)
        lines.append("")
        lines.append("作答：________________________________________")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_english_teacher_key_md(paper: ExamPaper) -> str:
    """渲染教师/家长解析卷（包含完整听力原文、标准答案与解析）。"""
    lines = [
        f"# 🔑 {paper.title}（教师解析与听力原文卷）",
        "",
    ]
    for q in sorted(paper.questions, key=lambda item: item.seq_no):
        lines.append(f"### 第 {q.seq_no} 题（{q.max_score:g} 分）")
        if q.audio_script:
            lines.append(f"- **🎧 听力原文**：`{q.audio_script}`（音色：`{q.audio_voice}`，语速：{q.audio_rate}x）")
        lines.append(f"- **标准答案**：`{q.exact_answer or '见参考范文'}`")
        if q.accepted_answers:
            lines.append(f"- **等价答案**：{', '.join(f'`{a}`' for a in q.accepted_answers)}")
        if q.reference_solution:
            lines.append(f"- **参考解析**：{q.reference_solution}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


class EnglishQuestionGenerator:
    """人教版 PEP 小学英语三路 RAG（PEP 全 8 册教材 + 英语概念卡 + 真题母题）+ 命题蓝图 + 确定性质检引擎。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        tts: K12TTSService | None = None,
        lesson_tutor: EnglishLessonTutor | None = None,
        knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
        kb_dir: str | Path | None = DEFAULT_K12_KB_DIR,
        exemplar_bank: ExemplarBank | None = None,
        store: "K12StudyStore | None" = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.llm = llm
        self.tts = tts
        self.knowledge_map = knowledge_map or get_default_english_knowledge_map()
        self.kb_dir = Path(kb_dir) if kb_dir is not None else None
        self.exemplar_bank = exemplar_bank
        self.store = store
        self.memory = memory or (LearnerMemoryManager(store, llm=llm) if store is not None else None)
        self.lesson_tutor = lesson_tutor or EnglishLessonTutor(
            kb_dir=self.kb_dir or DEFAULT_K12_KB_DIR,
            knowledge_map=self.knowledge_map,
            tts=tts,
        )

    def _retrieve_rag_context(
        self,
        *,
        grade_num: int,
        semester: str,
        unit_title: str,
        target_keys: list[str],
        allowed_keys: list[str],
        difficulty: str,
        lesson_doc_ids: list[str] | None,
        recent_prompts: list[str],
        region: str = DEFAULT_REGION,
        track: str = TRACK_SCHOOL_SYNC,
    ) -> KBContextBundle:
        if self.exemplar_bank is not None:
            return self.exemplar_bank.retrieve_english_kb_context(
                grade_num=grade_num,
                semester=semester,
                unit_title=unit_title,
                target_keys=target_keys,
                allowed_keys=allowed_keys,
                difficulty=difficulty,
                lesson_doc_ids=lesson_doc_ids,
                region=region,
                track=track,
                exclude_prompts=recent_prompts,
            )
        if self.kb_dir is not None and (
            (self.kb_dir / "kb_meta.db").is_file() or (self.kb_dir / "k12_exemplars.db").is_file()
        ):
            with ExemplarBank(kb_dir=self.kb_dir, english_knowledge_map=self.knowledge_map) as tmp_bank:
                return tmp_bank.retrieve_english_kb_context(
                    grade_num=grade_num,
                    semester=semester,
                    unit_title=unit_title,
                    target_keys=target_keys,
                    allowed_keys=allowed_keys,
                    difficulty=difficulty,
                    lesson_doc_ids=lesson_doc_ids,
                    region=region,
                    track=track,
                    exclude_prompts=recent_prompts,
                )
        return KBContextBundle()

    def _is_draft_out_of_syllabus(
        self,
        draft: _DraftEnglishQuestion,
        allowed_set: set[str],
    ) -> tuple[bool, str]:
        for k in draft.knowledge_keys:
            if k.startswith("en_") and k not in allowed_set:
                return True, f"知识点 `{k}` 超出当前年级大纲"
        combined = f"{draft.prompt} {draft.audio_script or ''} {draft.exact_answer or ''}".lower()
        for kw, req_key in _EN_OUT_OF_SYLLABUS_GUARDS:
            if kw in combined and req_key not in allowed_set:
                return True, f"题干/脚本含超纲表达 `{kw}`（归属 `{req_key}`）"
        return False, ""

    def _audit_and_build_question(
        self,
        draft: _DraftEnglishQuestion,
        seq_no: int,
        allowed_set: set[str],
        fallback_keys: list[str],
    ) -> tuple[ExamQuestion | None, VerificationAuditEntry]:
        qid = f"en_q{seq_no}"
        oos, oos_reason = self._is_draft_out_of_syllabus(draft, allowed_set)
        if oos:
            return None, VerificationAuditEntry(
                question_id=qid,
                status="rejected_out_of_syllabus",
                note=oos_reason,
            )

        k_keys = [k for k in draft.knowledge_keys if k in allowed_set] or list(fallback_keys)
        prompt = strip_leading_question_number(draft.prompt.strip())
        audio_script = (draft.audio_script or "").strip() or None
        exact = (draft.exact_answer or "").strip() or None
        status = "passed"
        note = "通过英语大纲与确定性质检"

        # 0) 选择题/听力选择题选项完整性与去重核验
        if draft.question_type in (K12QuestionType.CHOICE, K12QuestionType.LISTENING_CHOICE):
            opts = _parse_choice_options(prompt)
            if opts:
                norm_vals = [re.sub(r"\s+", " ", v).strip().lower() for v in opts.values()]
                if len(set(norm_vals)) < len(norm_vals):
                    return None, VerificationAuditEntry(
                        question_id=qid,
                        status="rejected_invalid_choice",
                        note="英语选择题存在重复选项，已自动拦截",
                    )
                if exact:
                    m_l = re.search(r"[A-F]", exact.upper())
                    if m_l:
                        if m_l.group(0) not in opts:
                            return None, VerificationAuditEntry(
                                question_id=qid,
                                status="rejected_invalid_choice",
                                note=f"英语选择题标答 `{exact}` 不在选项 {sorted(opts.keys())} 内，已拦截",
                            )
                        exact = m_l.group(0)

        # 1) 听力/听写题防空脚本兜底
        if draft.question_type in (K12QuestionType.LISTENING_CHOICE, K12QuestionType.DICTATION):
            if not audio_script:
                audio_script = exact or prompt
                status = "auto_corrected"
                note = "听力/听写题缺少 audio_script，已自动补全播报脚本"

        # 2) 连词成句词袋严格核对（不一致时自动确定性重建打乱词袋）
        if draft.question_type == K12QuestionType.SENTENCE_ORDER and exact:
            # 尝试提取题干中 `w1 / w2 / w3` 词袋
            m = re.search(r"[：:]\s*([^\n]+)", prompt)
            extracted_words: list[str] = []
            if m and "/" in m.group(1):
                raw_bag = re.sub(r"\([?.!]\)\s*$", "", m.group(1)).strip()
                extracted_words = [w.strip() for w in raw_bag.split("/") if w.strip()]
            ok_bag, bag_msg = validate_sentence_order_tokens(extracted_words, exact) if extracted_words else (False, "题干未提供规范词袋")
            if not ok_bag:
                _, rebuilt_bag = _deterministic_scramble(exact)
                prompt = f"连词成句：{rebuilt_bag}"
                status = "auto_corrected"
                note = f"连词成句词袋自检修正（原问题：{bag_msg}）"

        rubric = (
            build_default_english_writing_rubric(
                ExamQuestion(
                    question_id=qid,
                    seq_no=seq_no,
                    question_type=draft.question_type,
                    prompt=prompt,
                    max_score=draft.max_score,
                )
            )
            if draft.question_type == K12QuestionType.READING_WRITING
            else []
        )

        q = ExamQuestion(
            question_id=qid,
            seq_no=seq_no,
            question_type=draft.question_type,
            prompt=prompt,
            max_score=draft.max_score,
            knowledge_keys=k_keys,
            exact_answer=exact,
            accepted_answers=list(draft.accepted_answers),
            audio_script=audio_script,
            audio_voice=draft.audio_voice or "teacher_bilingual",
            audio_repeat=draft.audio_repeat,
            rubric_steps=rubric,
            reference_solution=draft.reference_solution,
        )
        return q, VerificationAuditEntry(
            question_id=qid,
            status=status,
            original_answer=draft.exact_answer or "",
            verified_answer=exact or "",
            note=note,
        )

    def _build_offline_drafts(
        self,
        *,
        mode: EnglishQuestionGenMode,
        grade_num: int,
        semester: str,
        lesson: LessonItem,
        words: list[WordCard],
        dialogue_lines: list[tuple[str, str]],
        target_mistake: MistakeRecord | None = None,
        count: int | None = None,
    ) -> tuple[str, list[_DraftEnglishQuestion]]:
        k_keys = list(lesson.knowledge_keys) or ["en_01_greetings_intro"]
        primary_k = k_keys[0]
        card = ENGLISH_CONCEPT_CARD_MAP.get(primary_k)
        drafts: list[_DraftEnglishQuestion] = []

        if mode == EnglishQuestionGenMode.VOCAB_DICTATION:
            target_n = max(3, min(10, count or len(words) or 5))
            picked = (words * 2)[:target_n]
            score_each = round(100.0 / len(picked), 2)
            for idx, wc in enumerate(picked, start=1):
                drafts.append(
                    _DraftEnglishQuestion(
                        question_type=K12QuestionType.DICTATION,
                        prompt=f"听录音，写出第 {idx} 个单词（提示：{wc.meaning_cn}）。",
                        max_score=score_each,
                        knowledge_keys=[wc.knowledge_key or primary_k],
                        exact_answer=wc.word,
                        audio_script=wc.word,
                        audio_voice="teacher_bilingual",
                        audio_repeat=2,
                        reference_solution=f"单词：{wc.word}（{wc.phonetic} {wc.meaning_cn}，拼读：{wc.phonics_split or wc.word}）。",
                    )
                )
            return f"PEP {lesson.grade}{semester}·{lesson.unit_title} 单词听写小测", drafts

        if mode == EnglishQuestionGenMode.LISTENING_QUIZ:
            w0 = words[0]
            w1 = words[1] if len(words) > 1 else w0
            w2 = words[2] if len(words) > 2 else w0
            d0_spk, d0_txt = dialogue_lines[0] if dialogue_lines else ("Sarah", "Hello! I'm Sarah.")
            d1_spk, d1_txt = dialogue_lines[1] if len(dialogue_lines) > 1 else ("Mike", "Hi! My name's Mike.")

            drafts = [
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.LISTENING_CHOICE,
                    prompt=f"听录音，选出你听到的单词：\nA. {w0.word}  B. {w1.word}  C. {w2.word}",
                    max_score=25,
                    knowledge_keys=[w0.knowledge_key or primary_k],
                    exact_answer="A",
                    audio_script=w0.word,
                    audio_voice="teacher_bilingual",
                    reference_solution=f"录音读的是 {w0.word}（{w0.meaning_cn}），选 A。",
                ),
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.LISTENING_CHOICE,
                    prompt=f"听录音，选出你听到的单词的中文意思：\nA. {w2.meaning_cn}  B. {w1.meaning_cn}  C. {w0.meaning_cn}",
                    max_score=25,
                    knowledge_keys=[w1.knowledge_key or primary_k],
                    exact_answer="B",
                    audio_script=w1.word,
                    audio_voice="narrator_us",
                    reference_solution=f"录音读的是 {w1.word}，意为“{w1.meaning_cn}”，选 B。",
                ),
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.LISTENING_CHOICE,
                    prompt=f"听录音，选出你听到的完整句子：\nA. {d1_txt}\nB. {d0_txt}\nC. See you next week!",
                    max_score=25,
                    knowledge_keys=k_keys,
                    exact_answer="B",
                    audio_script=d0_txt,
                    audio_voice="kid_girl" if "sarah" in d0_spk.lower() else "kid_boy",
                    reference_solution=f"录音原文为 \"{d0_txt}\"，选 B。",
                ),
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.DICTATION,
                    prompt=f"听录音，拼写出你听到的单词（中文意思：{w2.meaning_cn}）。",
                    max_score=25,
                    knowledge_keys=[w2.knowledge_key or primary_k],
                    exact_answer=w2.word,
                    audio_script=w2.word,
                    audio_voice="teacher_bilingual",
                    reference_solution=f"正确拼写：{w2.word}（{w2.meaning_cn}）。",
                ),
            ]
            return f"PEP {lesson.grade}{semester}·{lesson.unit_title} 英语听力专项测", drafts

        if mode == EnglishQuestionGenMode.MISTAKE_VARIANT:
            target_key = (target_mistake.knowledge_key if target_mistake else "") or primary_k
            m_card = ENGLISH_CONCEPT_CARD_MAP.get(target_key) or card
            ex_sent = m_card.example_sentences[-1] if (m_card and m_card.example_sentences) else "Hello! I'm Mike."
            _, bag_txt = _deterministic_scramble(ex_sent)
            w_var = words[-1] if words else WordCard(word="apple", meaning_cn="苹果", phonics_split="ap-ple")
            drafts = [
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.DICTATION,
                    prompt=f"【变式听写】听录音，拼写出同考点词汇（中文提示：{w_var.meaning_cn}）。",
                    max_score=50,
                    knowledge_keys=[target_key],
                    exact_answer=w_var.word,
                    audio_script=w_var.word,
                    audio_voice="teacher_bilingual",
                    reference_solution=f"正确拼写：{w_var.word}（{w_var.meaning_cn}）。",
                ),
                _DraftEnglishQuestion(
                    question_type=K12QuestionType.SENTENCE_ORDER,
                    prompt=f"【变式连词成句】连词成句：{bag_txt}",
                    max_score=50,
                    knowledge_keys=[target_key],
                    exact_answer=ex_sent,
                    reference_solution=f"规范语序与标点：{ex_sent}",
                ),
            ]
            return f"PEP 英语错题同考点变式通关卷（{m_card.title if m_card else target_key}）", drafts

        # 默认 UNIT_EXAM：听力 40% + 听写 20% + 选择/连词成句 25% + 读写 15% = 100 分
        w0 = words[0]
        w1 = words[1] if len(words) > 1 else w0
        w2 = words[2] if len(words) > 2 else w0
        d0_txt = dialogue_lines[0][1] if dialogue_lines else "Hello! I'm Sarah."
        d1_txt = dialogue_lines[1][1] if len(dialogue_lines) > 1 else "Hi! My name's Mike."
        order_sent = (
            card.example_sentences[0]
            if (card and card.example_sentences)
            else (w0.example_sentence or "Hello! I'm Sarah.")
        )
        _, bag_txt = _deterministic_scramble(order_sent)
        write_ref = (
            card.example_sentences[-1]
            if (card and card.example_sentences)
            else f"{d0_txt} {w0.example_sentence}"
        )

        drafts = [
            _DraftEnglishQuestion(
                question_type=K12QuestionType.LISTENING_CHOICE,
                prompt=f"听录音，选出你听到的核心单词：\nA. {w0.word}  B. {w1.word}  C. {w2.word}",
                max_score=20,
                knowledge_keys=[w0.knowledge_key or primary_k],
                exact_answer="A",
                audio_script=w0.word,
                audio_voice="teacher_bilingual",
                reference_solution=f"录音为 {w0.word}（{w0.meaning_cn}），选 A。",
            ),
            _DraftEnglishQuestion(
                question_type=K12QuestionType.LISTENING_CHOICE,
                prompt=f"听录音，选出与录音内容一致的句子：\nA. {d1_txt}\nB. {d0_txt}\nC. Good night!",
                max_score=20,
                knowledge_keys=k_keys,
                exact_answer="B",
                audio_script=d0_txt,
                audio_voice="kid_girl",
                reference_solution=f"录音原文是 \"{d0_txt}\"，选 B。",
            ),
            _DraftEnglishQuestion(
                question_type=K12QuestionType.DICTATION,
                prompt=f"听录音，准确拼写出单词（中文意思：{w1.meaning_cn}）。",
                max_score=20,
                knowledge_keys=[w1.knowledge_key or primary_k],
                exact_answer=w1.word,
                audio_script=w1.word,
                audio_voice="teacher_bilingual",
                reference_solution=f"规范拼写：{w1.word}（拼读：{w1.phonics_split or w1.word}）。",
            ),
            _DraftEnglishQuestion(
                question_type=K12QuestionType.CHOICE,
                prompt=(
                    f"情景单项选择：以下表达中，与中文“{w0.example_cn or w0.meaning_cn}”最匹配的是（ ）。\n"
                    f"A. {w0.example_sentence or w0.word}\n"
                    f"B. {w2.example_sentence or w2.word}\n"
                    f"C. Goodbye!"
                ),
                max_score=10,
                knowledge_keys=[w0.knowledge_key or primary_k],
                exact_answer="A",
                reference_solution=f"\"{w0.example_sentence or w0.word}\" 对应“{w0.example_cn or w0.meaning_cn}”，选 A。",
            ),
            _DraftEnglishQuestion(
                question_type=K12QuestionType.SENTENCE_ORDER,
                prompt=f"连词成句：{bag_txt}",
                max_score=15,
                knowledge_keys=k_keys,
                exact_answer=order_sent,
                reference_solution=f"规范语序与标点：{order_sent}",
            ),
            _DraftEnglishQuestion(
                question_type=K12QuestionType.READING_WRITING,
                prompt=(
                    f"看情景写话：结合本单元「{lesson.unit_title}」学过的句型，用 1~2 句规范英文完成表达"
                    f"（注意句首大写与句尾标点）。"
                ),
                max_score=15,
                knowledge_keys=k_keys,
                exact_answer=write_ref,
                reference_solution=write_ref,
            ),
        ]
        return f"PEP {lesson.grade}{semester}·{lesson.unit_title} 单元综合验收卷", drafts

    def generate_paper(
        self,
        *,
        mode: EnglishQuestionGenMode | str = EnglishQuestionGenMode.UNIT_EXAM,
        student_id: str = "default_student",
        grade: str | int = 3,
        semester: str | None = "上册",
        lesson: LessonItem | None = None,
        unit_hint: str = "",
        target_mistake: MistakeRecord | None = None,
        difficulty: str = "standard",
        count: int | None = None,
        synthesize_audio: bool = False,
        region: str | None = None,
        track: str | None = None,
        fill_rejected_gaps: bool | None = None,
        use_llm: bool = True,
    ) -> GeneratedEnglishPaperBundle:
        """按指定模式、地区与赛道结合 PEP 教材/概念卡/真题母题三路 RAG 与命题蓝图生成英语试卷。"""
        en_mode = mode if isinstance(mode, EnglishQuestionGenMode) else EnglishQuestionGenMode(str(mode))
        eff_region = normalize_region(region)
        eff_track = normalize_track(track, subject="英语")
        if eff_track == "olympiad_math":
            eff_track = TRACK_OLYMPIAD_ENGLISH
        is_olympiad_en = eff_track == TRACK_OLYMPIAD_ENGLISH

        g_num, sem = normalize_grade_semester(grade, semester)
        if g_num < 3:
            g_num, sem = 3, "上册"
        allowed_keys = self.knowledge_map.get_grade_allowed_keys(g_num, sem)
        allowed_set = set(allowed_keys)

        # 定位目标课节与素材
        if lesson is None:
            syllabus = self.lesson_tutor.build_syllabus(g_num, sem, include_exercises=True)
            if unit_hint:
                low_hint = unit_hint.strip().lower()
                lesson = next((it for it in syllabus if low_hint in it.unit_title.lower()), syllabus[0])
            else:
                lesson = syllabus[0]

        pack = self.lesson_tutor.teach_lesson(
            student_id=student_id,
            lesson_or_id=lesson,
            grade=g_num,
            semester=sem,
            synthesize_audio=False,
        )
        dialogue_lines = [(t.speaker, t.text) for t in pack.step3_dialogue_turns]
        target_keys = [k for k in lesson.knowledge_keys if k in allowed_set]
        if target_mistake and target_mistake.knowledge_key in allowed_set and target_mistake.knowledge_key not in target_keys:
            target_keys.insert(0, target_mistake.knowledge_key)
        if not target_keys:
            target_keys = allowed_keys[:2]

        recent_prompts: list[str] = []
        if self.store is not None and student_id:
            try:
                recent_prompts = self.store.list_recent_question_prompts(student_id, subject="英语", limit=18)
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
                applied_memory_facts = [f.fact_value for f in (hints.get("active_facts") or [])][:5]
            except Exception:
                memory_block = ""

        norm_diff = (difficulty or "standard").strip().lower()
        if norm_diff not in ("easy", "standard", "challenge"):
            norm_diff = "standard"

        desired_n = count or (
            5
            if en_mode == EnglishQuestionGenMode.VOCAB_DICTATION
            else (4 if en_mode == EnglishQuestionGenMode.LISTENING_QUIZ else (2 if en_mode == EnglishQuestionGenMode.MISTAKE_VARIANT else 6))
        )
        blueprint = build_english_exam_blueprint(
            mode=en_mode,
            difficulty=norm_diff,
            target_keys=target_keys,
            count=desired_n,
        )
        blueprint_summary = format_english_blueprint_summary(blueprint)

        rag_ctx = self._retrieve_rag_context(
            grade_num=g_num,
            semester=sem,
            unit_title=lesson.unit_title,
            target_keys=target_keys,
            allowed_keys=allowed_keys,
            difficulty=norm_diff,
            lesson_doc_ids=list(lesson.doc_ids[:6]) if lesson.doc_ids else None,
            recent_prompts=recent_prompts,
            region=eff_region,
            track=eff_track,
        )

        title = ""
        drafts: list[_DraftEnglishQuestion] = []
        gen_source = "offline"
        gen_provider = "offline"
        gen_model = "deterministic"
        fallback_reason = ""
        critic_notes: list[str] = []
        diff_hint = {
            "easy": "基础巩固（核心词汇与简单问候/问答句型）",
            "standard": "标准单元测试（贴合人教版 PEP 单元测验难度）",
            "challenge": "综合拔高（增加情境对话理解与看图/情景写话，仍严守年级大纲）",
        }.get(norm_diff, "标准单元测试")

        # 注入完整本单元词卡 + 课文对话 + 三路 RAG（PEP 教材原文 / 概念卡语法陷阱 / 英语真题母题）+ 命题蓝图
        if use_llm and self.llm is not None:
            allowed_str = ", ".join(allowed_keys)
            word_summary = ", ".join(
                f"{w.word}({w.meaning_cn}, 例句:{w.example_sentence})" for w in pack.step2_word_cards[:16]
            )
            dialogue_summary = "\n".join(f"  {spk}: {txt}" for spk, txt in dialogue_lines[:8])
            en_track_desc = (
                "剑桥 KET / 奥林匹克英语竞赛拔高风（注重情景交际、高频易错语法辨析、短文细节阅读与逻辑应答）"
                if is_olympiad_en
                else "人教版 PEP 校内同步单元测验"
            )
            user_parts = [
                f"目标单元：{lesson.unit_title}（小学{g_num}年级{sem}）",
                f"赛道定位：{en_track_desc}",
                f"地区考风偏好：{eff_region}",
                f"本单元完整核心词汇：{word_summary}",
                f"难度要求：{diff_hint}",
                f"模式：{en_mode.value}，目标题量：{desired_n}",
            ]
            if dialogue_summary:
                user_parts.append(f"\n【本单元核心课文对话】：\n{dialogue_summary}")
            if target_mistake is not None:
                orig_p = target_mistake.question_snapshot.get("prompt", "")
                user_parts.append(
                    f"\n【目标错题（必须出同考点新情景变式，严禁照抄）】：考点={target_mistake.knowledge_key}，"
                    f"原题=「{orig_p}」，学生错答=「{target_mistake.student_answer}」"
                )
            if blueprint:
                user_parts.append("\n【英语命题蓝图（请按以下题型与考点逐题命制）】：")
                for sl in blueprint:
                    user_parts.append(
                        f"  第 {sl.slot_no} 题 | 题型={sl.question_type.value} | 考点={sl.knowledge_key} "
                        f"| 建议分值={sl.score_hint} | 命题要点={sl.focus_point}"
                    )
            if rag_ctx.textbook_snippets:
                user_parts.append("\n【PEP 课本真实课文与练习切片（请严格贴合课本原句与词汇表）】：")
                for tb in rag_ctx.textbook_snippets[:3]:
                    user_parts.append(f"  - [{tb['path']}] {tb['content'][:260]}")
            if rag_ctx.concept_snippets:
                user_parts.append("\n【核心语法规则与高频易错陷阱（优先转化为选择题干扰项）】：")
                for cs in rag_ctx.concept_snippets[:3]:
                    user_parts.append(f"  - [{cs['path']}] {cs['content'][:220]}")
            if rag_ctx.exemplars:
                user_parts.append(
                    "\n【英语真题母题 Few-shot 参考（请学习题风、情境对话与设坑方式做原创变式，严禁照抄）】：",
                )
                for idx_ex, ex in enumerate(rag_ctx.exemplars[:5], start=1):
                    trap_p = f" | 设坑：{ex.trap_type}" if ex.trap_type else ""
                    user_parts.append(f"  样题{idx_ex}（{ex.question_type.value} · {ex.region}/{ex.track}{trap_p}）：{ex.prompt[:220]}")
            if recent_prompts:
                user_parts.append("\n【近期已做题干（严禁重复）】：\n" + "\n".join(f"  - {p[:90]}" for p in recent_prompts[:6]))
            if memory_block:
                user_parts.append(
                    "\n"
                    + memory_block
                    + "\n（请在不超纲前提下贴合学生兴趣偏好，并在 1~2 题里针对学生易错习惯做规范检验）"
                )

            messages = [
                {
                    "role": "system",
                    "content": (
                        f"你是资深人教版 PEP 小学{g_num}年级{sem}英语教研员，负责命制地道、零错误、贴合校内真实考情且适合打印作答的 {en_mode.value} 试卷。\n"
                        f"严格红线：\n"
                        f"1) 所有题目的 knowledge_keys 只能从 [{allowed_str}] 中选择，严禁出现超出本年级的时态与语法；\n"
                        "2) LISTENING_CHOICE 和 DICTATION 必须提供地道、自然的非空 `audio_script`；\n"
                        "3) 选择题干扰项必须取自同单元/同类词或真实中式英语易错陷阱（如 a/an、am/is/are、单复数、does/did 后动词原形），绝不用敷衍选项；\n"
                        "4) SENTENCE_ORDER 题干格式必须为 `连词成句：word1 / word2 / ... (?)`，词袋必须与 `exact_answer` 完全一致；\n"
                        "5) 题干开头不要自带“1.”序号，分值使用干净整数（单元卷合计 100 分），`reference_solution` 简明扼要（≤40 字）；\n"
                        "6) 仅输出纯 JSON 对象：`{\"title\": \"...\", \"questions\": [...]}`，每题必须包含字段："
                        "`question_type` (listening_choice|dictation|choice|fill_blank|sentence_order|reading_writing)、"
                        "`prompt`、`max_score`(正数)、`knowledge_keys`(字符串数组)、`exact_answer`、`audio_script`、`reference_solution`。"
                    ),
                },
                {"role": "user", "content": "\n".join(user_parts)},
            ]
            max_toks = min(6144, max(2400, desired_n * 480))
            use_strong_tier = (os.getenv("K12_EXAM_MODEL_TIER") or "fast").strip().lower() == "strong"
            en_tier = ModelTier.STRONG if use_strong_tier else ModelTier.FAST
            env_effort = (os.getenv("K12_EXAM_REASONING_EFFORT") or "").strip()
            if env_effort:
                effort: str | None = env_effort
            elif is_olympiad_en:
                effort = "medium"
            else:
                effort = "low"
            res = self.llm.complete_structured(
                messages,
                _LLMEnglishPaperDraft,
                tier=en_tier,
                max_retries=1,
                max_tokens=max_toks,
                reasoning_effort=effort,
            )
            if res.ok and res.parsed is not None and res.parsed.questions:
                title = res.parsed.title.strip()
                drafts = list(res.parsed.questions)
                gen_source = "llm"
                gen_provider = res.provider or "llm"
                gen_model = res.model or ""
            else:
                fallback_reason = res.error or "LLM 未返回有效英语试卷，已降级离线确定性出卷"

        if not drafts:
            title, drafts = self._build_offline_drafts(
                mode=en_mode,
                grade_num=g_num,
                semester=sem,
                lesson=lesson,
                words=pack.step2_word_cards,
                dialogue_lines=dialogue_lines,
                target_mistake=target_mistake,
                count=count,
            )

        # 逐题执行防超纲、选项核验、防空脚本、连词成句词袋质检与去重
        questions: list[ExamQuestion] = []
        audits: list[VerificationAuditEntry] = []
        rejected = 0
        rejected_reasons: list[str] = []
        seen_hashes: set[str] = set()
        fallback_keys = [k for k in lesson.knowledge_keys if k in allowed_set] or allowed_keys[:1]

        def _ingest_en_drafts(cand_drafts: list[_DraftEnglishQuestion]) -> None:
            nonlocal rejected
            for draft in cand_drafts:
                h = compute_stem_hash("英语", draft.prompt)
                if h in seen_hashes:
                    continue
                q, audit = self._audit_and_build_question(
                    draft=draft,
                    seq_no=len(questions) + 1,
                    allowed_set=allowed_set,
                    fallback_keys=fallback_keys,
                )
                audits.append(audit)
                if q is None:
                    rejected += 1
                    rejected_reasons.append(audit.note)
                else:
                    seen_hashes.add(h)
                    if not q.source_doc_ids and lesson.doc_ids:
                        q.source_doc_ids = list(lesson.doc_ids[:2])
                    questions.append(q)

        _ingest_en_drafts(drafts)

        # 若因超纲或选项质检被拦导致缺题：
        # - 显式传入 fill_rejected_gaps=True 或缺口 >2 题时走快速 LLM 补题；
        # - 1~2 题小缺口默认 0ms 用内置合规题补齐，避免额外 10s 等待。
        is_real_llm = self.llm is not None and not isinstance(self.llm, MockK12LLM)
        gap = desired_n - len(questions)
        do_fill_gaps = (
            fill_rejected_gaps
            if fill_rejected_gaps is not None
            else (is_real_llm and gap > 2)
        )
        if do_fill_gaps and self.llm is not None and gen_source == "llm" and 0 < len(questions) < desired_n:
            gap_res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你是 PEP 小学{g_num}年级{sem}英语教研员，请补齐 {gap} 道合规英语题，只输出纯 JSON："
                            "`{\"title\": \"补题\", \"questions\": [...]}`。"
                            f"严禁超纲，仅使用 [{', '.join(allowed_keys)}]。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"目标单元：{lesson.unit_title}\n"
                            f"拦截原因（请规避）：{'; '.join(rejected_reasons[:4])}\n"
                            "已有题干（禁止重复）：\n" + "\n".join(f"- {q.prompt[:80]}" for q in questions)
                        ),
                    },
                ],
                _LLMEnglishPaperDraft,
                tier=ModelTier.FAST,
                max_retries=0,
                max_tokens=min(2400, max(1000, gap * 480)),
                reasoning_effort="low",
            )
            if gap_res.ok and gap_res.parsed is not None and gap_res.parsed.questions:
                before_n = len(questions)
                _ingest_en_drafts(list(gap_res.parsed.questions[: gap + 1]))
                if len(questions) > before_n:
                    critic_notes.append(f"英语质检拦截缺口 {gap} 题，已定向补齐 {len(questions) - before_n} 道合规题")

        if is_real_llm and fill_rejected_gaps is None and gen_source == "llm" and 0 < len(questions) < desired_n:
            small_gap = desired_n - len(questions)
            _, pad_drafts = self._build_offline_drafts(
                mode=en_mode,
                grade_num=g_num,
                semester=sem,
                lesson=lesson,
                words=pack.step2_word_cards,
                dialogue_lines=dialogue_lines,
                target_mistake=target_mistake,
                count=small_gap + 2,
            )
            before_n = len(questions)
            _ingest_en_drafts(pad_drafts)
            if len(questions) > desired_n:
                questions = questions[:desired_n]
                for idx, q in enumerate(questions, start=1):
                    q.question_id = f"en_q{idx}"
                    q.seq_no = idx
            if len(questions) > before_n:
                critic_notes.append(f"英语质检缺口 {small_gap} 题，已 0ms 补齐 {len(questions) - before_n} 道合规题")

        # 如果 LLM 产出全部被超纲拦截，兜底补回离线合规卷
        if not questions:
            gen_source = "offline"
            gen_provider = "offline"
            gen_model = "deterministic"
            if not fallback_reason:
                fallback_reason = "LLM 英语题目全部触发超纲护栏，已降级离线合规卷"
            title, fallback_drafts = self._build_offline_drafts(
                mode=en_mode,
                grade_num=g_num,
                semester=sem,
                lesson=lesson,
                words=pack.step2_word_cards,
                dialogue_lines=dialogue_lines,
                target_mistake=target_mistake,
                count=count,
            )
            _ingest_en_drafts(fallback_drafts)

        final_title = title or f"PEP {lesson.grade}{sem}·{lesson.unit_title} 英语练习卷"
        if is_olympiad_en and "KET" not in final_title and "竞赛" not in final_title:
            final_title = f"【竞赛英语·KET】{final_title}"
        if eff_region != DEFAULT_REGION and eff_region not in final_title:
            final_title = f"【{eff_region}】{final_title}"

        paper = ExamPaper(
            paper_id=f"en_{en_mode.value}_{uuid.uuid4().hex[:8]}",
            title=final_title,
            student_id=student_id,
            grade=f"{lesson.grade}{sem}",
            subject="英语",
            questions=questions,
        )

        # 可选：为所有听力/听写题并发生成或命中 L1/L2 音频缓存（避免逐题串行阻塞 15~30s）
        audio_assets: dict[str, AudioAsset] = {}
        if synthesize_audio and self.tts is not None:
            audio_qs = [q for q in paper.questions if q.audio_script]
            if len(audio_qs) <= 1:
                for q in audio_qs:
                    audio_assets[q.question_id] = self.tts.synthesize(
                        q.audio_script or "",
                        voice=q.audio_voice,
                        rate=q.audio_rate,
                        repeat=q.audio_repeat,
                    )
            else:
                tts_svc = self.tts

                def _synth_q(q_item: ExamQuestion) -> tuple[str, AudioAsset]:
                    return q_item.question_id, tts_svc.synthesize(
                        q_item.audio_script or "",
                        voice=q_item.audio_voice,
                        rate=q_item.audio_rate,
                        repeat=q_item.audio_repeat,
                    )

                with ThreadPoolExecutor(max_workers=min(4, len(audio_qs))) as pool:
                    for qid, asset in pool.map(_synth_q, audio_qs):
                        audio_assets[qid] = asset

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

        en_student_md = render_english_student_paper_md(paper)
        if personalized_checklist:
            chk_lines = "\n".join(f"- [ ] {c}" for c in personalized_checklist)
            en_student_md = f"{en_student_md}\n\n---\n\n> **⚠️ 交卷前专属自查清单（结合你的 L2 学习画像）**：\n{chk_lines}"

        return GeneratedEnglishPaperBundle(
            mode=en_mode,
            paper=paper,
            student_markdown=en_student_md,
            teacher_markdown=render_english_teacher_key_md(paper),
            allowed_knowledge_keys=allowed_keys,
            audits=audits,
            rejected_count=rejected,
            audio_assets=audio_assets,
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
