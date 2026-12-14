"""k12_tutor 英语单词 SM-2 动态艾宾浩斯记忆本与多题型闯关引擎（VocabTrainer）。

核心能力：
1. 一键把 PEP 课本单元核心词汇导入学生的 `vocab_mastery` 记忆本；
2. 每日按 **SM-2 动态间隔（首轮对齐 1/3 天遗忘阶梯，后续按易度因子 `ease_factor` 自适应缩放）** 抽取到期词汇；
3. 支持 **4 种题型轮换**（借鉴 OpenLingo / Duolingo 闯关范式）：
   - `dictation`（听音拼写）
   - `audio_to_meaning`（听音选中文释义）
   - `phonics_fill`（自然拼读首尾字母骨架补全）
   - `context_cloze`（小学生活例句语境填空）
4. 提交后执行确定性拼写诊断，自动更新熟悉度、SM-2 下次复测排期及连胜 XP 星星。
"""

from __future__ import annotations

from datetime import datetime
import hashlib
from typing import Any

from pydantic import BaseModel, Field

from .english_lesson_tutor import EnglishLessonTutor
from .english_verifier import EnglishVerifyOutcome, verify_english_spelling
from .store import K12StudyStore
from .tts import K12TTSService

VOCAB_QUIZ_MODES: tuple[str, ...] = (
    "audio_to_meaning",
    "phonics_fill",
    "context_cloze",
    "dictation",
)

_FALLBACK_DISTRACTOR_MEANINGS: tuple[str, ...] = (
    "铅笔",
    "书包",
    "尺子",
    "苹果",
    "大象",
    "熊猫",
    "牛奶",
    "蛋糕",
    "老师",
    "朋友",
    "教室",
    "公园",
)


class VocabRecord(BaseModel):
    """单个英语词汇的 SM-2 艾宾浩斯掌握档案。"""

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
    ease_factor: float = 2.5
    interval_days: float = 0.0
    streak_count: int = 0
    last_quality: int = 0


class VocabDictationItem(BaseModel):
    """到期单词复习单中的一道题（支持 4 种闯关题型，默认隐藏英文答案）。"""

    word: str
    meaning_cn: str
    unit_key: str = ""
    familiarity: float = 0.0
    review_stage: int = 0
    last_wrong_spelling: str = ""
    audio_key_normal: str = ""
    audio_key_slow: str = ""
    ease_factor: float = 2.5
    interval_days: float = 0.0
    streak_count: int = 0
    quiz_mode: str = "dictation"
    prompt_hint: str = ""
    options: list[str] = Field(default_factory=list)


class VocabReviewOutcome(BaseModel):
    """单次单词复习提交结果（含拼写诊断、SM-2 动态排期与连胜奖励）。"""

    record: VocabRecord
    passed: bool
    verify: EnglishVerifyOutcome
    next_review_at: str = ""
    review_stage: int = 0
    interval_days: float = 0.0
    ease_factor: float = 2.5
    gamification: dict[str, Any] = Field(default_factory=dict)


def _make_phonics_skeleton(word: str) -> str:
    clean = (word or "").strip()
    if len(clean) <= 2:
        return clean[0] + " _" if clean else "_"
    chars = list(clean)
    masked = []
    for i, ch in enumerate(chars):
        if not ch.isalpha() or i == 0 or i == len(chars) - 1:
            masked.append(ch)
        else:
            masked.append("_")
    return " ".join(masked)


def _make_context_sentence(word: str, meaning_cn: str) -> str:
    clean = (word or "").strip().lower()
    if clean in ("hello", "hi", "goodbye", "bye"):
        return f"\"______, Sarah!\" \"Nice to meet you!\"（提示：{meaning_cn}）"
    if clean in ("red", "blue", "yellow", "green", "black", "white", "orange", "brown"):
        return f"Look! I see a ______ rainbow!（提示：{meaning_cn}）"
    if clean in ("cat", "dog", "duck", "pig", "bear", "elephant", "monkey", "bird", "tiger", "panda"):
        return f"Look at the funny ______ at the zoo!（提示：{meaning_cn}）"
    if clean in ("milk", "bread", "cake", "water", "juice", "fish", "rice", "egg", "apple", "pear", "banana"):
        return f"I'd like some ______, please.（提示：{meaning_cn}）"
    return f"I have a nice ______ in my schoolbag.（提示：{meaning_cn}）"


class VocabTrainer:
    """英语单词 SM-2 艾宾浩斯听写与多题型闯关服务。"""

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
            ease_factor=float(raw.get("ease_factor", 2.5) or 2.5),
            interval_days=float(raw.get("interval_days", 0.0) or 0.0),
            streak_count=int(raw.get("streak_count", 0) or 0),
            last_quality=int(raw.get("last_quality", 0) or 0),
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

    def _build_meaning_options(self, target_meaning: str, all_vocab: list[VocabRecord], seed_key: str) -> list[str]:
        target = (target_meaning or "核心词汇").strip()
        pool = [r.meaning_cn.strip() for r in all_vocab if r.meaning_cn.strip() and r.meaning_cn.strip() != target]
        for fb in _FALLBACK_DISTRACTOR_MEANINGS:
            if fb != target and fb not in pool:
                pool.append(fb)
        # 确定性挑选 3 个干扰项并稳定打乱位置
        h = int(hashlib.md5(seed_key.encode("utf-8")).hexdigest()[:8], 16)
        distractors: list[str] = []
        for i in range(len(pool)):
            cand = pool[(h + i) % len(pool)]
            if cand not in distractors:
                distractors.append(cand)
            if len(distractors) == 3:
                break
        opts = [target] + distractors
        pos = h % len(opts)
        opts[0], opts[pos] = opts[pos], opts[0]
        return opts

    def build_due_dictation_pack(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        limit: int = 8,
        synthesize_audio: bool = False,
        mode: str = "dictation",
    ) -> list[VocabDictationItem]:
        """构造今日到期单词复习包（支持 `dictation` / `audio_to_meaning` / `phonics_fill` / `context_cloze` / `auto` 轮换）。"""
        due = self.get_due_words(student_id, as_of=as_of, limit=limit)
        all_vocab = [self._to_record(r) for r in self.store.list_vocab(student_id, limit=60)]
        items: list[VocabDictationItem] = []

        for idx, rec in enumerate(due):
            k_norm = ""
            k_slow = ""
            if synthesize_audio and self.tts is not None:
                a_norm = self.tts.synthesize(rec.word, voice="teacher_bilingual", rate=1.0, repeat=2)
                a_slow = self.tts.synthesize(rec.word, voice="teacher_bilingual", rate=0.75, repeat=1)
                k_norm = a_norm.cache_key
                k_slow = a_slow.cache_key

            if mode == "auto":
                # 熟悉度低先用听音选义/拼读骨架热身，高熟悉度用语境填空/全拼听写
                if rec.review_stage == 0 and idx % 2 == 0:
                    q_mode = "audio_to_meaning"
                elif rec.review_stage == 0:
                    q_mode = "phonics_fill"
                elif rec.review_stage == 1:
                    q_mode = "context_cloze"
                else:
                    q_mode = "dictation"
            elif mode in VOCAB_QUIZ_MODES:
                q_mode = mode
            else:
                q_mode = "dictation"

            options: list[str] = []
            prompt_hint = ""
            if q_mode == "audio_to_meaning":
                options = self._build_meaning_options(rec.meaning_cn, all_vocab, f"{student_id}:{rec.word}")
                prompt_hint = "先听读音，再选出正确的中文意思"
            elif q_mode == "phonics_fill":
                prompt_hint = f"拼读骨架提示：{_make_phonics_skeleton(rec.word)}"
            elif q_mode == "context_cloze":
                prompt_hint = _make_context_sentence(rec.word, rec.meaning_cn)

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
                    ease_factor=rec.ease_factor,
                    interval_days=rec.interval_days,
                    streak_count=rec.streak_count,
                    quiz_mode=q_mode,
                    prompt_hint=prompt_hint,
                    options=options,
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
        quiz_mode: str = "dictation",
        quality: int | None = None,
        now: datetime | None = None,
    ) -> VocabReviewOutcome:
        """提交单词复习作答（兼容听写拼词/选义/骨架/语境填空），按 SM-2 推进复测时间并记录连胜奖励。"""
        if quiz_mode == "audio_to_meaning" and meaning_cn.strip():
            ans_clean = (student_spelling or "").strip()
            passed = ans_clean == meaning_cn.strip() or meaning_cn.strip() in ans_clean
            verify = EnglishVerifyOutcome(
                is_correct=passed,
                is_full_score=passed,
                awarded_score=10.0 if passed else 0.0,
                max_score=10.0,
                normalized_student=ans_clean,
                normalized_expected=meaning_cn.strip(),
                feedback=(
                    f"选对啦！`{word}` 的意思就是「{meaning_cn}」！"
                    if passed
                    else f"差一点点哦，`{word}` 的意思是「{meaning_cn}」，再听两遍记住它吧！"
                ),
            )
        else:
            verify = verify_english_spelling(student_spelling, word, max_score=10.0)
            passed = verify.is_full_score

        eff_quality = quality
        if eff_quality is None:
            eff_quality = 4 if passed else (2 if verify.awarded_score > 0 else 1)

        raw = self.store.record_vocab_attempt(
            student_id=student_id,
            word=word,
            correct=passed,
            wrong_spelling="" if passed else student_spelling,
            unit_key=unit_key,
            meaning_cn=meaning_cn,
            quality=eff_quality,
            now=now,
        )
        rec = self._to_record(raw)
        gamif = (
            self.store.record_activity_xp(
                student_id,
                xp=10 if passed else 2,
                stars=1 if passed else 0,
                badge="🔤 词汇闯关小达人" if rec.review_stage >= 2 else None,
                now=now,
            )
            if passed
            else self.store.get_gamification_profile(student_id)
        )
        return VocabReviewOutcome(
            record=rec,
            passed=passed,
            verify=verify,
            next_review_at=rec.next_review_at,
            review_stage=rec.review_stage,
            interval_days=rec.interval_days,
            ease_factor=rec.ease_factor,
            gamification=gamif,
        )
