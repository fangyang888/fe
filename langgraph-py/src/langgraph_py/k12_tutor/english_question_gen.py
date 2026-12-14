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

from enum import Enum
import hashlib
import re
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_lesson_tutor import EnglishLessonTutor, WordCard
from .english_verifier import strip_sentence_punctuation, validate_sentence_order_tokens
from .knowledge_map import normalize_grade_semester
from .lesson_tutor import LessonItem
from .llm import BaseK12LLM, ModelTier
from .paper_grader import build_default_english_writing_rubric
from .question_gen import VerificationAuditEntry
from .schemas import ExamPaper, ExamQuestion, K12QuestionType, MistakeRecord
from .tts import AudioAsset, K12TTSService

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
    """人教版 PEP 小学英语自动出卷、词袋校验与防超纲引擎。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        tts: K12TTSService | None = None,
        lesson_tutor: EnglishLessonTutor | None = None,
        knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
    ) -> None:
        self.llm = llm
        self.tts = tts
        self.knowledge_map = knowledge_map or get_default_english_knowledge_map()
        self.lesson_tutor = lesson_tutor or EnglishLessonTutor(knowledge_map=self.knowledge_map, tts=tts)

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
        prompt = draft.prompt.strip()
        audio_script = (draft.audio_script or "").strip() or None
        exact = (draft.exact_answer or "").strip() or None
        status = "passed"
        note = "通过英语大纲与确定性质检"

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
    ) -> GeneratedEnglishPaperBundle:
        """按指定模式自动生成英语试卷，执行防超纲与词袋质检，可选绑定 TTS 缓存音频。"""
        en_mode = mode if isinstance(mode, EnglishQuestionGenMode) else EnglishQuestionGenMode(str(mode))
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

        title = ""
        drafts: list[_DraftEnglishQuestion] = []
        gen_source = "offline"
        gen_provider = "offline"
        gen_model = "deterministic"
        fallback_reason = ""
        norm_diff = (difficulty or "standard").strip().lower()
        diff_hint = {
            "easy": "基础巩固（核心词汇与简单问候/问答句型）",
            "standard": "标准单元测试（贴合人教版 PEP 单元测验难度）",
            "challenge": "综合拔高（增加情境对话理解与看图/情景写话，仍严守年级大纲）",
        }.get(norm_diff, "标准单元测试")

        # 若注入了 LLM（默认 Google Gemini 优先 -> 百炼/OpenAI 兜底），优先基于本单元素材与大纲上限生成草稿，失败无缝回退离线确定性出卷
        if self.llm is not None:
            allowed_str = ", ".join(allowed_keys)
            word_summary = ", ".join(f"{w.word}({w.meaning_cn})" for w in pack.step2_word_cards[:8])
            desired_n = count or (5 if en_mode == EnglishQuestionGenMode.VOCAB_DICTATION else 6)
            messages = [
                {
                    "role": "system",
                    "content": (
                        f"你是人教版 PEP 小学{g_num}年级{sem}英语教研员，负责命制适合打印作答的 {en_mode.value} 试卷。\n"
                        f"严格红线：1) 所有题目的 knowledge_keys 只能从 [{allowed_str}] 中选择，严禁超纲；\n"
                        "2) LISTENING_CHOICE 和 DICTATION 必须提供非空 `audio_script`；\n"
                        "3) SENTENCE_ORDER 题干格式必须为 `连词成句：word1 / word2 / ... (?)`，词袋必须与 `exact_answer` 完全一致；\n"
                        "4) 题干开头不要自带“1.”序号，分值使用整数（单元卷合计 100 分）；\n"
                        "5) 仅输出纯 JSON 对象，含 `title` 和 `questions` 数组。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"目标单元：{lesson.unit_title}\n"
                        f"核心词汇：{word_summary}\n"
                        f"难度要求：{diff_hint}\n"
                        f"模式：{en_mode.value}，题量参考：{desired_n}"
                    ),
                },
            ]
            max_toks = min(8192, max(3072, desired_n * 600))
            res = self.llm.complete_structured(
                messages,
                _LLMEnglishPaperDraft,
                tier=ModelTier.STRONG,
                max_retries=1,
                max_tokens=max_toks,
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

        # 逐题执行防超纲、防空脚本、连词成句词袋质检
        questions: list[ExamQuestion] = []
        audits: list[VerificationAuditEntry] = []
        rejected = 0
        fallback_keys = [k for k in lesson.knowledge_keys if k in allowed_set] or allowed_keys[:1]

        for draft in drafts:
            q, audit = self._audit_and_build_question(
                draft=draft,
                seq_no=len(questions) + 1,
                allowed_set=allowed_set,
                fallback_keys=fallback_keys,
            )
            audits.append(audit)
            if q is None:
                rejected += 1
            else:
                questions.append(q)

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
            for draft in fallback_drafts:
                q, audit = self._audit_and_build_question(
                    draft=draft,
                    seq_no=len(questions) + 1,
                    allowed_set=allowed_set,
                    fallback_keys=fallback_keys,
                )
                audits.append(audit)
                if q is not None:
                    questions.append(q)

        paper = ExamPaper(
            paper_id=f"en_{en_mode.value}_{uuid.uuid4().hex[:8]}",
            title=title or f"PEP {lesson.grade}{sem}·{lesson.unit_title} 英语练习卷",
            student_id=student_id,
            grade=f"{lesson.grade}{sem}",
            subject="英语",
            questions=questions,
        )

        # 可选：为所有听力/听写题生成或命中 L1/L2 音频缓存
        audio_assets: dict[str, AudioAsset] = {}
        if synthesize_audio and self.tts is not None:
            for q in paper.questions:
                if q.audio_script:
                    audio_assets[q.question_id] = self.tts.synthesize(
                        q.audio_script,
                        voice=q.audio_voice,
                        rate=q.audio_rate,
                        repeat=q.audio_repeat,
                    )

        return GeneratedEnglishPaperBundle(
            mode=en_mode,
            paper=paper,
            student_markdown=render_english_student_paper_md(paper),
            teacher_markdown=render_english_teacher_key_md(paper),
            allowed_knowledge_keys=allowed_keys,
            audits=audits,
            rejected_count=rejected,
            audio_assets=audio_assets,
            generation_source=gen_source,
            generation_provider=gen_provider,
            generation_model=gen_model,
            fallback_reason=fallback_reason,
        )
