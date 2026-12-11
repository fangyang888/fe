"""k12_tutor 英语单词艾宾浩斯听写记忆本（VocabTrainer）。

核心能力：
1. 一键把 PEP 课本单元核心词汇导入学生的 `vocab_mastery` 记忆本；
2. 每日按 `[1, 3, 7, 14]` 天艾宾浩斯遗忘曲线抽取到期词汇并生成带音频键（原速/0.75x 慢速）的听写复习包；
3. 提交听写拼写后，调用 `verify_english_spelling` 做确定性拼写差异诊断（笔误/专有名词大小写/词汇盲区），
   自动更新熟悉度 EMA 与下次复测排期。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .english_lesson_tutor import EnglishLessonTutor
from .english_verifier import EnglishVerifyOutcome, verify_english_spelling
from .store import K12StudyStore
from .tts import K12TTSService


class VocabRecord(BaseModel):
    """单个英语词汇的艾宾浩斯掌握档案。"""

    student_id: str
    word: str
    unit_key: str = ""
    meaning_cn: str = ""
    familiarity: float = 0.0
    attempt_count: int = 0
    wrong_count: int = 0
    review_stage: int = 0
    last_wrong_spelling: str = ""
    next_review_at: str = ""
    updated_at: str = ""


class VocabDictationItem(BaseModel):
    """到期单词听写复习单中的一道题（学生端隐藏 word，仅展示中文提示与音频）。"""

    word: str
    meaning_cn: str
    unit_key: str = ""
    familiarity: float = 0.0
    review_stage: int = 0
    last_wrong_spelling: str = ""
    audio_key_normal: str = ""
    audio_key_slow: str = ""


class VocabReviewOutcome(BaseModel):
    """单次单词听写提交结果（含拼写诊断与更新后的艾宾浩斯排期）。"""

    record: VocabRecord
    passed: bool
    verify: EnglishVerifyOutcome
    next_review_at: str = ""
    review_stage: int = 0


class VocabTrainer:
    """英语单词艾宾浩斯听写本服务（串联 `K12StudyStore` + `EnglishLessonTutor` + `K12TTSService`）。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        lesson_tutor: EnglishLessonTutor | None = None,
        tts: K12TTSService | None = None,
    ) -> None:
        self.store = store
        self.lesson_tutor = lesson_tutor or EnglishLessonTutor(store=store, tts=tts)
        self.tts = tts

    @staticmethod
    def _to_record(raw: dict[str, Any]) -> VocabRecord:
        return VocabRecord(
            student_id=str(raw["student_id"]),
            word=str(raw["word"]),
            unit_key=str(raw.get("unit_key", "")),
            meaning_cn=str(raw.get("meaning_cn", "")),
            familiarity=float(raw.get("familiarity", 0.0)),
            attempt_count=int(raw.get("attempt_count", 0)),
            wrong_count=int(raw.get("wrong_count", 0)),
            review_stage=int(raw.get("review_stage", 0)),
            last_wrong_spelling=str(raw.get("last_wrong_spelling", "")),
            next_review_at=str(raw.get("next_review_at", "")),
            updated_at=str(raw.get("updated_at", "")),
        )

    def seed_unit_vocab(
        self,
        student_id: str,
        *,
        grade: str | int = 3,
        semester: str | None = "上册",
        unit_hint: str = "Unit 1",
        now: datetime | None = None,
    ) -> list[VocabRecord]:
        """将指定 PEP 单元的核心词卡幂等导入学生单词记忆本。"""
        syllabus = self.lesson_tutor.build_syllabus(grade, semester, include_exercises=True)
        low_hint = (unit_hint or "").strip().lower()
        target = next((it for it in syllabus if low_hint and low_hint in it.unit_title.lower()), syllabus[0])
        pack = self.lesson_tutor.teach_lesson(
            student_id=student_id,
            lesson_or_id=target,
            grade=grade,
            semester=semester,
            synthesize_audio=False,
        )
        records: list[VocabRecord] = []
        for wc in pack.step2_word_cards:
            raw = self.store.upsert_vocab_word(
                student_id=student_id,
                word=wc.word,
                unit_key=wc.knowledge_key or (target.knowledge_keys[0] if target.knowledge_keys else ""),
                meaning_cn=wc.meaning_cn,
                now=now,
            )
            records.append(self._to_record(raw))
        return records

    def get_due_words(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        limit: int = 10,
    ) -> list[VocabRecord]:
        rows = self.store.get_due_vocab(student_id, as_of=as_of, limit=limit)
        return [self._to_record(r) for r in rows]

    def build_due_dictation_pack(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        limit: int = 8,
        synthesize_audio: bool = False,
    ) -> list[VocabDictationItem]:
        """构造今日到期单词听写包（可选为每个词自动合成/命中 1.0x 与 0.75x 音频缓存）。"""
        due = self.get_due_words(student_id, as_of=as_of, limit=limit)
        items: list[VocabDictationItem] = []
        for rec in due:
            k_norm = ""
            k_slow = ""
            if synthesize_audio and self.tts is not None:
                a_norm = self.tts.synthesize(rec.word, voice="teacher_bilingual", rate=1.0, repeat=2)
                a_slow = self.tts.synthesize(rec.word, voice="teacher_bilingual", rate=0.75, repeat=1)
                k_norm = a_norm.cache_key
                k_slow = a_slow.cache_key
            items.append(
                VocabDictationItem(
                    word=rec.word,
                    meaning_cn=rec.meaning_cn,
                    unit_key=rec.unit_key,
                    familiarity=rec.familiarity,
                    review_stage=rec.review_stage,
                    last_wrong_spelling=rec.last_wrong_spelling,
                    audio_key_normal=k_norm,
                    audio_key_slow=k_slow,
                )
            )
        return items

    def submit_dictation_attempt(
        self,
        student_id: str,
        word: str,
        student_spelling: str,
        *,
        meaning_cn: str = "",
        unit_key: str = "",
        now: datetime | None = None,
    ) -> VocabReviewOutcome:
        """提交单词听写拼写，执行确定性拼写诊断并按遗忘曲线推进复测时间。"""
        verify = verify_english_spelling(student_spelling, word, max_score=10.0)
        raw = self.store.record_vocab_attempt(
            student_id=student_id,
            word=word,
            correct=verify.is_full_score,
            wrong_spelling="" if verify.is_full_score else student_spelling,
            unit_key=unit_key,
            meaning_cn=meaning_cn,
            now=now,
        )
        rec = self._to_record(raw)
        return VocabReviewOutcome(
            record=rec,
            passed=verify.is_full_score,
            verify=verify,
            next_review_at=rec.next_review_at,
            review_stage=rec.review_stage,
        )
