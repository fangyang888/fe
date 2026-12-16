"""k12_tutor 错题三步消错教练（MistakeCoach）。

完整落地「三步消错法」：
- **Step 1（引导重做原题）**：隐藏原解析，调 `LessonTutor.give_hint` 渐进提示；
  若仍做错，顺着 `knowledge_map.get_prerequisites` 自动提示先补前置基础；做对则状态推进至 `VERIFYING`。
- **Step 2（提炼避坑口诀）**：原题做对后，结合错因与考点生成 1 句个性化避坑口诀，落盘 `mistake_book.pitfall_note`。
- **Step 3（变式题验证闭环）**：调 `QuestionGenerator(mode="mistake_variant")` 生成同考点换场景变式题，
  经 `K12PaperGrader` 验算通过后，状态机推进至 `MASTERED` 并按 `[1, 3, 7, 14]` 天艾宾浩斯遗忘曲线排下次复测！
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_lesson_tutor import EnglishLessonTutor
from .english_question_gen import EnglishQuestionGenMode, EnglishQuestionGenerator
from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .learner_memory import LearnerMemoryManager
from .lesson_tutor import HintResponse, LessonTutor
from .llm import BaseK12LLM, ModelTier
from .paper_grader import DEFAULT_K12_KB_DIR, K12PaperGrader
from .question_gen import QuestionGenMode, QuestionGenerator
from .schemas import (
    ExamQuestion,
    K12MistakeType,
    K12QuestionType,
    MistakeRecord,
    MistakeStatus,
    QuestionGradingResult,
)
from .store import K12StudyStore

# 离线兜底避坑口诀库：按 (knowledge_key, mistake_type) 或 mistake_type 精准生成
_PITFALL_BY_TOPIC_AND_TYPE: dict[tuple[str, K12MistakeType], str] = {
    ("08_分数加减法", K12MistakeType.CONCEPT_GAP): "同分母分数相加减，分母（每份大小）坚决不变，只把分子相加减！",
    ("08_分数加减法", K12MistakeType.FORMAT_INCOMPLETE): "分数算完别急着交卷：先看分子分母能不能同除以一个数，化成最简分数才算完工！",
    ("07_分数的意义与大小", K12MistakeType.CONCEPT_GAP): "写分数先确认“平均分”，分母写总份数、分子写取出的份数，上下千万别颠倒！",
    ("18_平面图形与周长", K12MistakeType.FORMAT_INCOMPLETE): "求周长算完数值立刻查“两件事”：一查有没有乘 2 绕满一圈，二查长度单位和答句！",
    ("18_平面图形与周长", K12MistakeType.CONCEPT_GAP): "周长是外边框一整圈的总长：长方形 (长+宽)×2，正方形 边长×4，别和面积搞混！",
    ("19_平面图形面积", K12MistakeType.FORMAT_INCOMPLETE): "面积结果必须带“平方”单位（平方厘米/平方米），绝不能只写长度单位！",
    ("03_乘法和除法", K12MistakeType.CONCEPT_GAP): "有余数除法铁律：余数一定严格小于除数，并用“商×除数+余数=被除数”验算！",
}

_PITFALL_BY_TYPE: dict[K12MistakeType, str] = {
    K12MistakeType.CONCEPT_GAP: "先背准核心定义与公式含义，再代数字计算，绝不凭感觉凑算式！",
    K12MistakeType.PREREQUISITE_WEAK: "遇到复杂题先回看前置基础步骤，把每一步中间结果写清楚再往下算！",
    K12MistakeType.CARELESS_CALCULATION: "草稿纸对齐数位写工整，算完用逆运算倒推验算一遍，消灭粗心丢分！",
    K12MistakeType.MISREAD_CONDITION: "读题先拿笔圈出关键数字、单位和“一共/还剩/比……多”等题眼词再列式！",
    K12MistakeType.STRATEGY_STUCK: "没思路时不空题：先画线段图或列表把已知条件摆出来，第一步自然就浮现！",
    K12MistakeType.FORMAT_INCOMPLETE: "交卷前必做 10 秒三查清单：一查最简约分、二查单位名称、三查完整“答”句！",
}


class RetryPromptCard(BaseModel):
    """Step 1 重做原题卡片（严格隐藏原解析与答案）。"""

    mistake_id: str
    knowledge_key: str
    mistake_type: K12MistakeType
    prompt: str
    previous_wrong_answer: str
    hint: HintResponse
    status: MistakeStatus

    def to_markdown(self) -> str:
        lines = [
            f"### 🔁 Step 1 · 引导重做原题（`{self.knowledge_key}`）",
            f"- **题目**：{self.prompt}",
            f"- **上次作答**：`{self.previous_wrong_answer or '（未作答）'}` *(解析与答案已隐藏，先自己再试一次！)*",
            f"- **{self.hint.hint_title}**：{self.hint.hint_content}",
        ]
        return "\n".join(lines)


class RetryAttemptOutcome(BaseModel):
    """Step 1 提交原题重做后的评估结果（含失败时的前置补基建议，成功时的 Step 2 避坑口诀）。"""

    mistake: MistakeRecord
    passed: bool
    grading: QuestionGradingResult
    next_hint: HintResponse | None = None
    recommended_prereqs: list[str] = Field(default_factory=list)
    prereq_advice: str = ""
    pitfall_note: str = ""


class VariantVerifyOutcome(BaseModel):
    """Step 3 变式题验证结果（通过即推进至 MASTERED 并排定艾宾浩斯下次复测）。"""

    mistake: MistakeRecord
    variant_question: ExamQuestion
    passed: bool
    grading: QuestionGradingResult
    next_review_at: str = ""
    review_stage: int = 0
    recommended_prereqs: list[str] = Field(default_factory=list)
    summary_markdown: str = ""


class _LLMPitfallPayload(BaseModel):
    pitfall_note: str = Field(description="1 句简短好记、贴合学生年级的个性化避坑口诀（<= 45 字）")


def _rebuild_question_from_mistake(mistake: MistakeRecord) -> ExamQuestion:
    """从 `mistake_book.question_snapshot` 还原可被 `K12PaperGrader` 复评的 `ExamQuestion`。"""
    snap: dict[str, Any] = mistake.question_snapshot or {}
    q_type_raw = snap.get("question_type", K12QuestionType.CALCULATION.value)
    try:
        q_type = K12QuestionType(q_type_raw)
    except ValueError:
        q_type = K12QuestionType.CALCULATION

    k_keys = snap.get("knowledge_keys") or ([mistake.knowledge_key] if mistake.knowledge_key else [])
    return ExamQuestion(
        question_id=mistake.question_id,
        seq_no=int(snap.get("seq_no", 1) or 1),
        question_type=q_type,
        prompt=str(snap.get("prompt", "")),
        max_score=float(snap.get("max_score", 10.0) or 10.0),
        knowledge_keys=list(k_keys),
        source_doc_ids=list(snap.get("evidence_doc_ids") or []),
        exact_answer=snap.get("exact_answer"),
        require_simplified=True,
        require_unit=snap.get("require_unit"),
        audio_script=snap.get("audio_script"),
        audio_voice=str(snap.get("audio_voice") or "teacher_bilingual"),
        audio_rate=float(snap.get("audio_rate", 1.0) or 1.0),
        audio_repeat=int(snap.get("audio_repeat", 2) or 2),
        accepted_answers=list(snap.get("accepted_answers") or []),
        reference_solution=str(snap.get("reference_solution", "")),
    )


def _is_english_mistake(mistake: MistakeRecord, q: ExamQuestion | None = None) -> bool:
    if mistake.knowledge_key.startswith("en_"):
        return True
    if q is not None and q.question_type in (
        K12QuestionType.LISTENING_CHOICE,
        K12QuestionType.DICTATION,
        K12QuestionType.SENTENCE_ORDER,
    ):
        return True
    snap_type = str((mistake.question_snapshot or {}).get("question_type", ""))
    return snap_type in (
        K12QuestionType.LISTENING_CHOICE.value,
        K12QuestionType.DICTATION.value,
        K12QuestionType.SENTENCE_ORDER.value,
    )


class MistakeCoach:
    """K12 错题三步消错教练（串联 LessonTutor + QuestionGenerator + K12PaperGrader + K12StudyStore）。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        llm: BaseK12LLM | None = None,
        tutor: LessonTutor | None = None,
        question_gen: QuestionGenerator | None = None,
        grader: K12PaperGrader | None = None,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        english_knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
        english_tutor: EnglishLessonTutor | None = None,
        english_question_gen: EnglishQuestionGenerator | None = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.memory = memory or LearnerMemoryManager(store, llm=llm)
        self.knowledge_map = knowledge_map or get_default_knowledge_map()
        self.english_knowledge_map = english_knowledge_map or get_default_english_knowledge_map()
        self.tutor = tutor or LessonTutor(kb_dir=kb_dir, llm=llm, store=store, knowledge_map=self.knowledge_map)
        self.english_tutor = english_tutor or EnglishLessonTutor(
            kb_dir=kb_dir, llm=llm, store=store, knowledge_map=self.english_knowledge_map
        )
        self.question_gen = question_gen or QuestionGenerator(llm=llm, knowledge_map=self.knowledge_map)
        self.english_question_gen = english_question_gen or EnglishQuestionGenerator(
            llm=llm, lesson_tutor=self.english_tutor, knowledge_map=self.english_knowledge_map
        )
        self.grader = grader or K12PaperGrader(
            kb_dir=kb_dir,
            llm=llm,
            store=store,
            knowledge_map=self.knowledge_map,
            english_knowledge_map=self.english_knowledge_map,
            use_vector_kb=False,
        )

    def pick_due_mistakes(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        limit: int = 5,
    ) -> list[MistakeRecord]:
        """抽取当前到期或高频待攻克的错题列表。"""
        return self.store.get_due_mistakes(student_id, as_of=as_of, limit=limit)

    def _find_mistake(self, student_id: str, mistake_id: str) -> MistakeRecord:
        all_items = self.store.list_mistakes(student_id)
        found = next((m for m in all_items if m.mistake_id == mistake_id), None)
        if found is None:
            raise ValueError(f"未找到学生 {student_id!r} 的错题记录 mistake_id={mistake_id!r}")
        return found

    # ------------------------------------------------------------------
    # Step 1：隐藏原解析，用三阶提示引导重做原题
    # ------------------------------------------------------------------
    def start_retry(
        self,
        mistake: MistakeRecord,
        *,
        hint_level: int = 1,
        grade: str = "小学三年级",
        now: datetime | None = None,
    ) -> RetryPromptCard:
        """进入 Step 1：隐藏原解析，给出脚手架提示并将状态推进为 `RETRYING`。"""
        q = _rebuild_question_from_mistake(mistake)
        if _is_english_mistake(mistake, q):
            hint = self.english_tutor.give_hint(
                question_prompt=q.prompt,
                expected_answer=q.exact_answer or "",
                student_attempt=mistake.student_answer,
                hint_level=hint_level,
                question_type=q.question_type,
                knowledge_key=mistake.knowledge_key,
            )
        else:
            hint = self.tutor.give_hint(
                question=q.prompt,
                student_attempt=mistake.student_answer,
                hint_level=hint_level,
                grade=grade,
                expected_answer=q.exact_answer,
                knowledge_key=mistake.knowledge_key,
            )
        updated = self.store.update_mistake_status(
            mistake.mistake_id,
            MistakeStatus.RETRYING,
            advance_review_stage=False,
            now=now,
        )
        effective = updated or mistake
        return RetryPromptCard(
            mistake_id=effective.mistake_id,
            knowledge_key=effective.knowledge_key,
            mistake_type=effective.mistake_type,
            prompt=q.prompt,
            previous_wrong_answer=effective.student_answer,
            hint=hint,
            status=effective.status,
        )

    def submit_retry(
        self,
        mistake: MistakeRecord,
        retry_answer: str,
        *,
        current_hint_level: int = 1,
        grade: str = "小学三年级",
        now: datetime | None = None,
    ) -> RetryAttemptOutcome:
        """提交 Step 1 原题重做答案：
        - 若做对：推进至 `VERIFYING`，并自动执行 **Step 2 提炼个性化避坑口诀** 落盘 `pitfall_note`；
        - 若仍错：升级提示阶数，并沿 `knowledge_map.get_prerequisites` 自动推荐先补前置基础。
        """
        q = _rebuild_question_from_mistake(mistake)
        is_en = _is_english_mistake(mistake, q)
        grading = self.grader.grade_question(q, retry_answer, grade=grade, subject="英语" if is_en else "数学")

        if grading.is_full_score:
            pitfall_note = self.extract_pitfall_note(mistake, grade=grade)
            updated = self.store.update_mistake_status(
                mistake.mistake_id,
                MistakeStatus.VERIFYING,
                pitfall_note=pitfall_note,
                advance_review_stage=False,
                now=now,
            )
            return RetryAttemptOutcome(
                mistake=updated or mistake,
                passed=True,
                grading=grading,
                pitfall_note=pitfall_note,
            )

        # 仍未做对：升级脚手架提示 + 顺着知识图谱自动提示先补前置基础
        next_level = min(3, max(1, current_hint_level) + 1)
        if is_en:
            next_hint = self.english_tutor.give_hint(
                question_prompt=q.prompt,
                expected_answer=q.exact_answer or "",
                student_attempt=retry_answer,
                hint_level=next_level,
                question_type=q.question_type,
                knowledge_key=mistake.knowledge_key,
            )
            active_km: Any = self.english_knowledge_map
        else:
            next_hint = self.tutor.give_hint(
                question=q.prompt,
                student_attempt=retry_answer,
                hint_level=next_level,
                grade=grade,
                expected_answer=q.exact_answer,
                knowledge_key=mistake.knowledge_key,
            )
            active_km = self.knowledge_map
        prereqs = active_km.get_prerequisites(mistake.knowledge_key)
        prereq_names = [
            (active_km.get_topic(k).title if active_km.get_topic(k) else k)
            for k in prereqs
        ]
        if prereq_names:
            prereq_advice = (
                f"这道题还在卡壳没关系！根据知识图谱，「{mistake.knowledge_key}」依赖前置基础 "
                f"**{'、'.join(prereq_names)}**，建议先花 3 分钟巩固前置基础再来拿下它！"
            )
        else:
            prereq_advice = "别着急，先结合升级后的提示把题目拆成最小一步，再试一次！"

        updated = self.store.update_mistake_status(
            mistake.mistake_id,
            MistakeStatus.RETRYING,
            advance_review_stage=False,
            now=now,
        )
        return RetryAttemptOutcome(
            mistake=updated or mistake,
            passed=False,
            grading=grading,
            next_hint=next_hint,
            recommended_prereqs=prereqs,
            prereq_advice=prereq_advice,
        )

    # ------------------------------------------------------------------
    # Step 2：提炼 1 句个性化避坑口诀并写入 mistake_book.pitfall_note
    # ------------------------------------------------------------------
    def extract_pitfall_note(
        self,
        mistake: MistakeRecord,
        *,
        grade: str = "小学三年级",
    ) -> str:
        """根据错题知识点与错因，提炼 1 句朗朗上口的避坑口诀。"""
        if self.llm is not None:
            orig_prompt = mistake.question_snapshot.get("prompt", "")
            mem_block = self.memory.build_memory_prompt_block(mistake.student_id, max_items=4)
            sys_prompt = (
                f"你是温和的{grade}数学老师。学生刚订正了一道错题，请提炼 1 句简短押韵、容易记住的"
                "个人避坑口诀（不超过 45 字）。只输出纯 JSON：`{\"pitfall_note\": \"...\"}`。"
                + (f"\n{mem_block}" if mem_block else "")
            )
            usr_prompt = (
                f"知识点：{mistake.knowledge_key}\n"
                f"错因类型：{mistake.mistake_type.value}\n"
                f"原题：{orig_prompt}\n"
                f"学生原错答：{mistake.student_answer}"
            )
            res = self.llm.complete_structured(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                _LLMPitfallPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.3,
            )
            if res.ok and res.parsed is not None and res.parsed.pitfall_note.strip():
                return res.parsed.pitfall_note.strip()

        if _is_english_mistake(mistake):
            card = ENGLISH_CONCEPT_CARD_MAP.get(mistake.knowledge_key)
            if card:
                return card.chant
            if mistake.mistake_type == K12MistakeType.FORMAT_INCOMPLETE:
                return "英文写完先查三件事：句首大写、专有名词和 I 大写、句尾标点不漏掉！"
            return "听音拆分自然拼读，主谓搭配看单复，多读两遍就能稳稳拿满分！"

        return _PITFALL_BY_TOPIC_AND_TYPE.get(
            (mistake.knowledge_key, mistake.mistake_type),
            _PITFALL_BY_TYPE.get(
                mistake.mistake_type,
                f"攻克「{mistake.knowledge_key}」牢记：看清条件、算准过程、写全单位再检查！",
            ),
        )

    # ------------------------------------------------------------------
    # Step 3：生成同考点换场景变式题 -> 验算通过 -> 推进 MASTERED + 遗忘曲线排期
    # ------------------------------------------------------------------
    def generate_variant(
        self,
        mistake: MistakeRecord,
        *,
        grade: str = "小学三年级",
        semester: str = "上册",
        seed: int | None = None,
    ) -> ExamQuestion:
        """调用数学或英语出题器生成 1 道同考点变式验证题。"""
        if _is_english_mistake(mistake):
            bundle = self.english_question_gen.generate_paper(
                mode=EnglishQuestionGenMode.MISTAKE_VARIANT,
                student_id=mistake.student_id,
                grade=grade,
                semester=semester,
                target_mistake=mistake,
            )
            return bundle.paper.questions[0]

        bundle = self.question_gen.generate(
            mode=QuestionGenMode.MISTAKE_VARIANT,
            grade=grade,
            semester=semester,
            student_id=mistake.student_id,
            mistake=mistake,
            num_questions=1,
            seed=seed,
        )
        return bundle.paper.questions[0]

    def verify_variant(
        self,
        mistake: MistakeRecord,
        variant_question: ExamQuestion,
        student_answer: str,
        *,
        grade: str = "小学三年级",
        now: datetime | None = None,
    ) -> VariantVerifyOutcome:
        """批改变式题作答：通过则推进状态机至 `MASTERED` 并按 `[1, 3, 7, 14]` 天排下次复测。"""
        is_en = _is_english_mistake(mistake, variant_question)
        grading = self.grader.grade_question(
            variant_question,
            student_answer,
            grade=grade,
            subject="英语" if is_en else "数学",
        )

        if grading.is_full_score:
            updated = self.store.update_mistake_status(
                mistake.mistake_id,
                MistakeStatus.MASTERED,
                advance_review_stage=True,
                now=now,
            )
            eff = updated or mistake
            # 变式题独立通关后，自动衰减对应易错习惯置信度（L1→L2 演化闭环）
            decayed = self.memory.record_positive_practice(
                mistake.student_id,
                knowledge_key=mistake.knowledge_key,
                mistake_type=mistake.mistake_type,
                had_unit=bool(variant_question.require_unit),
                simplified_ok="/" in (student_answer or ""),
                now=now,
            )
            decay_note = (
                f"\n- **长期画像进化**：该类易错习惯风险已随本次通关自动下调（更新 {len(decayed)} 条 L2 记忆）。"
                if decayed
                else ""
            )
            summary = (
                f"### 🎉 三步消错通关！（`{eff.knowledge_key}`）\n"
                f"- **变式题**：{variant_question.prompt}\n"
                f"- **你的作答**：`{student_answer}`（✅ {grading.awarded_score:g}/{grading.max_score:g} 满分）\n"
                f"- **专属避坑口诀**：> {eff.pitfall_note or '细心审题，规范作答！'}\n"
                f"- **遗忘曲线排期**：状态已更新为 `MASTERED`（复测阶段 `stage={eff.review_stage}`），下次巩固复测时间：`{eff.next_review_at}`。"
                + decay_note
            )
            return VariantVerifyOutcome(
                mistake=eff,
                variant_question=variant_question,
                passed=True,
                grading=grading,
                next_review_at=eff.next_review_at,
                review_stage=eff.review_stage,
                summary_markdown=summary,
            )

        # 变式未通过：退回 RETRYING，避免虚假掌握
        updated = self.store.update_mistake_status(
            mistake.mistake_id,
            MistakeStatus.RETRYING,
            advance_review_stage=False,
            now=now,
        )
        eff = updated or mistake
        active_km_v: Any = self.english_knowledge_map if is_en else self.knowledge_map
        prereqs = active_km_v.get_prerequisites(mistake.knowledge_key)
        summary = (
            f"### 🛠️ 变式题还差一点点，继续加固！（`{eff.knowledge_key}`）\n"
            f"- **变式题**：{variant_question.prompt}\n"
            f"- **你的作答**：`{student_answer}`（{grading.awarded_score:g}/{grading.max_score:g}）\n"
            f"- **老师点评**：{grading.kid_friendly_feedback}\n"
            f"- **建议先回顾前置**：{'、'.join(prereqs) if prereqs else '回顾本节概念卡与避坑口诀后再练一道同类题'}"
        )
        return VariantVerifyOutcome(
            mistake=eff,
            variant_question=variant_question,
            passed=False,
            grading=grading,
            next_review_at=eff.next_review_at,
            review_stage=eff.review_stage,
            recommended_prereqs=prereqs,
            summary_markdown=summary,
        )
