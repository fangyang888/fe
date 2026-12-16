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
import re
from typing import Any
import uuid

from pydantic import BaseModel, Field

from .english_lesson_tutor import EnglishLessonTutor
from .english_memory_kit import build_word_memory_aid
from .english_verifier import EnglishVerifyOutcome, verify_english_spelling
from .knowledge_map import normalize_grade_semester
from .learner_memory import LearnerMemoryManager
from .llm import BaseK12LLM, ModelTier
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


_MINI_EN_CN_DICT: dict[str, str] = {
    "sunny": "晴朗的",
    "rainy": "下雨的",
    "cloudy": "多云的",
    "windy": "刮风的",
    "snowy": "下雪的",
    "warm": "温暖的",
    "cool": "凉爽的",
    "cold": "寒冷的",
    "hot": "炎热的",
    "today": "今天",
    "tomorrow": "明天",
    "little": "小小的",
    "happy": "开心的",
    "hungry": "饥饿的",
    "thirsty": "口渴的",
    "yummy": "美味的",
    "funny": "有趣的",
    "kind": "和蔼的/友好的",
    "cute": "可爱的",
    "nice": "美好的/友好的",
    "big": "大的",
    "small": "小的",
    "tall": "高的",
    "short": "矮的/短的",
    "panda": "熊猫",
    "elephant": "大象",
    "monkey": "猴子",
    "tiger": "老虎",
    "bear": "小熊",
    "duck": "鸭子",
    "cat": "小猫",
    "dog": "小狗",
    "bird": "小鸟",
    "rabbit": "小兔子",
    "dinosaur": "恐龙",
    "park": "公园",
    "zoo": "动物园",
    "school": "学校",
    "classroom": "教室",
    "library": "图书馆",
    "home": "家",
    "cake": "蛋糕",
    "milk": "牛奶",
    "bread": "面包",
    "juice": "果汁",
    "water": "水",
    "apple": "苹果",
    "banana": "香蕉",
    "egg": "鸡蛋",
    "rice": "米饭",
    "fish": "鱼",
    "pencil": "铅笔",
    "ruler": "尺子",
    "eraser": "橡皮",
    "crayon": "蜡笔",
    "book": "书本",
    "schoolbag": "书包",
    "bag": "包/书包",
    "teacher": "老师",
    "student": "学生",
    "friend": "朋友",
    "friends": "朋友们",
    "share": "分享",
    "play": "玩耍",
    "read": "阅读",
    "look": "看",
    "like": "喜欢",
    "love": "喜爱",
    "go": "去",
    "goes": "去（三单）",
    "see": "看见",
    "eat": "吃",
    "drink": "喝",
    "red": "红色的",
    "blue": "蓝色的",
    "green": "绿色的",
    "yellow": "黄色的",
    "orange": "橙色/橙子",
    "white": "白色的",
    "black": "黑色的",
    "hello": "你好",
    "morning": "早上",
    "weekend": "周末",
    "birthday": "生日",
    "spring": "春天",
    "summer": "夏天",
    "autumn": "秋天",
    "winter": "冬天",
}


class GradedStorySentence(BaseModel):
    en: str
    cn: str


class StoryWordGlossary(BaseModel):
    word: str
    meaning_cn: str
    phonics_segments: list[dict[str, Any]] = Field(default_factory=list)
    memory_method: str = ""
    memory_hook: str = ""
    in_vocab_book: bool = False


class GradedStoryPack(BaseModel):
    """OpenLingo 范式：按学生 SM-2 易忘词与兴趣画像定制的小学 PEP 分级双语伴读短文。"""

    story_id: str
    title: str
    grade_label: str
    theme: str = "趣味日常"
    target_words: list[str] = Field(default_factory=list)
    sentences: list[GradedStorySentence] = Field(default_factory=list)
    glossary: dict[str, StoryWordGlossary] = Field(default_factory=dict)
    source: str = "offline"


class _LLMGradedStoryPayload(BaseModel):
    title: str
    sentences: list[GradedStorySentence] = Field(default_factory=list)


def _make_context_sentence(word: str, meaning_cn: str) -> str:
    """按词性与主题生成地道自然的小学语境填空句（杜绝把 teacher/sunny 塞进 schoolbag）。"""
    clean = (word or "").strip().lower()
    m_cn = (meaning_cn or "").strip()

    if clean in ("hello", "hi", "goodbye", "bye"):
        return f"\"______, Sarah!\" \"Nice to meet you!\"（提示：{m_cn or '打招呼'}）"
    if clean in ("red", "blue", "yellow", "green", "black", "white", "orange", "brown", "pink", "purple"):
        return f"Look! I see a ______ rainbow in the sky!（提示：{m_cn or '颜色'}）"
    if clean in ("cat", "dog", "duck", "pig", "bear", "elephant", "monkey", "bird", "tiger", "panda", "rabbit", "dinosaur"):
        return f"Look at the cute ______ at the zoo!（提示：{m_cn or '动物'}）"
    if clean in ("milk", "bread", "cake", "water", "juice", "fish", "rice", "egg", "apple", "pear", "banana", "noodles", "soup", "watermelon", "strawberry"):
        return f"I'd like some ______, please.（提示：{m_cn or '食物/饮品'}）"
    if clean in ("pencil", "pen", "ruler", "eraser", "crayon", "book", "notebook", "schoolbag", "bag"):
        return f"I have a new ______ in my schoolbag.（提示：{m_cn or '文具'}）"
    if clean in ("sunny", "rainy", "cloudy", "windy", "snowy", "warm", "cool", "cold", "hot"):
        return f"It is ______ today. Let's go outside!（提示：{m_cn or '天气'}）"
    if clean in ("spring", "summer", "autumn", "fall", "winter"):
        return f"My favourite season is ______.（提示：{m_cn or '季节'}）"
    if clean in ("teacher", "student", "friend", "doctor", "nurse", "farmer", "driver", "policeman", "postman"):
        return f"Miss White is a very kind ______.（提示：{m_cn or '人物/职业'}）"
    if clean in ("mother", "mom", "mum", "father", "dad", "sister", "brother", "grandpa", "grandma", "family"):
        return f"This is my ______. I love my family!（提示：{m_cn or '家人'}）"
    if clean in ("park", "zoo", "school", "classroom", "library", "hospital", "bookstore", "supermarket", "playground", "bedroom", "bathroom", "kitchen", "home"):
        return f"Let's go to the ______ together!（提示：{m_cn or '地点'}）"
    if clean in ("happy", "sad", "hungry", "thirsty", "tall", "short", "big", "small", "funny", "kind", "cute", "nice", "strong", "quiet", "clever", "helpful", "yummy"):
        return f"The little panda looks very ______ today!（提示：{m_cn or '形容词'}）"
    if clean in ("eye", "ear", "nose", "mouth", "face", "hand", "arm", "leg", "foot", "head"):
        return f"Touch your ______ and smile!（提示：{m_cn or '身体部位'}）"
    if clean in ("run", "jump", "swim", "read", "write", "sing", "dance", "draw", "play", "eat", "drink", "sleep", "cook", "share", "help", "wash"):
        return f"I can ______ very well!（提示：{m_cn or '动作'}）"
    if clean in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "weekend", "today", "tomorrow", "birthday"):
        return f"We have English class on ______.（提示：{m_cn or '时间/星期'}）"

    # 按中文释义词性线索兜底，确保语境自然不违和
    if any(k in m_cn for k in ("的", "开心", "高兴", "大", "小", "高", "矮", "晴", "冷", "热")):
        return f"Today feels so ______!（提示：{m_cn}）"
    if any(k in m_cn for k in ("吃", "喝", "跑", "跳", "读", "写", "玩", "看", "听", "做", "去", "分享")):
        return f"Let's ______ together after class!（提示：{m_cn}）"
    if any(k in m_cn for k in ("师", "生", "爸", "妈", "姐", "妹", "哥", "弟", "友", "人")):
        return f"That friendly person is my ______.（提示：{m_cn}）"
    return f"Can you read and spell the word ______?（提示：{m_cn or '核心词汇'}）"


class VocabTrainer:
    """英语单词 SM-2 艾宾浩斯听写、多题型闯关与分级双语伴读服务。"""

    def __init__(
        self,
        *,
        store: K12StudyStore,
        lesson_tutor: EnglishLessonTutor | None = None,
        tts: K12TTSService | None = None,
        llm: BaseK12LLM | None = None,
        memory: LearnerMemoryManager | None = None,
    ) -> None:
        self.store = store
        self.lesson_tutor = lesson_tutor or EnglishLessonTutor(store=store, tts=tts)
        self.tts = tts
        self.llm = llm
        self.memory = memory or LearnerMemoryManager(store, llm=llm)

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

    def lookup_story_word(
        self,
        student_id: str,
        word: str,
        *,
        meaning_cn: str = "",
    ) -> StoryWordGlossary:
        """点词即查：返回自然拼读彩色音块 + 记忆钩子 + 是否已在 SM-2 记忆本中。"""
        clean = re.sub(r"[^A-Za-z'-]", "", (word or "").strip()).lower()
        if not clean:
            raise ValueError("word 不能为空")
        existing = {str(r["word"]).lower(): r for r in self.store.list_vocab(student_id, limit=200)}
        in_book = clean in existing
        resolved_cn = (
            (meaning_cn or "").strip()
            or (str(existing[clean].get("meaning_cn") or "").strip() if in_book else "")
            or _MINI_EN_CN_DICT.get(clean, "")
            or _MINI_EN_CN_DICT.get(clean.rstrip("s"), "")
            or "小学英语核心词"
        )
        aid = build_word_memory_aid(clean)
        return StoryWordGlossary(
            word=clean,
            meaning_cn=resolved_cn,
            phonics_segments=[seg.model_dump(mode="json") for seg in aid.phonics_segments],
            memory_method=aid.memory_method,
            memory_hook=aid.memory_hook,
            in_vocab_book=in_book,
        )

    def quick_add_word(
        self,
        student_id: str,
        word: str,
        *,
        meaning_cn: str = "",
        unit_key: str = "graded_reader",
        now: datetime | None = None,
    ) -> VocabRecord:
        """在分级伴读中点击任意生词，一键收录进 SM-2 艾宾浩斯单词本。"""
        clean = re.sub(r"[^A-Za-z'-]", "", (word or "").strip()).lower()
        if not clean:
            raise ValueError("word 不能为空")
        resolved_cn = (
            (meaning_cn or "").strip()
            or _MINI_EN_CN_DICT.get(clean, "")
            or _MINI_EN_CN_DICT.get(clean.rstrip("s"), "")
            or "伴读收藏词"
        )
        raw = self.store.upsert_vocab_word(
            student_id=student_id,
            word=clean,
            unit_key=unit_key,
            meaning_cn=resolved_cn,
            now=now,
        )
        return self._to_record(raw)

    def generate_graded_story(
        self,
        student_id: str,
        *,
        grade: str | int = 3,
        semester: str | None = "上册",
        unit_hint: str = "",
        custom_words: list[str] | None = None,
        max_sentences: int = 5,
    ) -> GradedStoryPack:
        """OpenLingo 范式：用孩子 SM-2 易忘词 + 兴趣画像生成 PEP 分级双语伴读短文，支持点词即查即加词本。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        g_eff = max(3, g_num)
        grade_label = f"小学{g_eff}年级{sem}"

        vocab_rows = self.store.list_vocab(student_id, limit=60)
        vocab_map = {str(r["word"]).lower(): str(r.get("meaning_cn") or "") for r in vocab_rows}

        # 优先挑选到期/错词或自定义词；若词本为空，则取当前单元核心词
        target_words: list[str] = []
        if custom_words:
            for w in custom_words:
                cw = re.sub(r"[^A-Za-z'-]", "", str(w or "").strip()).lower()
                if cw and cw not in target_words:
                    target_words.append(cw)
        if not target_words:
            due_rows = self.store.get_due_vocab(student_id, limit=6)
            for r in due_rows:
                cw = str(r["word"]).strip().lower()
                if cw and cw not in target_words:
                    target_words.append(cw)
        if not target_words:
            for r in vocab_rows[:6]:
                cw = str(r["word"]).strip().lower()
                if cw and cw not in target_words:
                    target_words.append(cw)
        if not target_words:
            target_words = ["sunny", "panda", "park", "cake", "milk"]
        target_words = target_words[:6]

        hints = self.memory.get_personalization_hints(student_id)
        interests = list(hints.get("interests") or [])
        theme = f"{interests[0]}趣味冒险" if interests else (unit_hint.strip() or "校园与公园小故事")

        title = ""
        sentences: list[GradedStorySentence] = []
        source = "offline"

        if self.llm is not None:
            word_list_str = ", ".join(
                f"{w}({vocab_map.get(w) or _MINI_EN_CN_DICT.get(w, '')})" for w in target_words
            )
            res = self.llm.complete_structured(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你是资深人教版 PEP {grade_label}英语绘本作家。请用严格不超纲的小学高频词，"
                            f"写一篇 {max(3, min(6, max_sentences))} 句的有趣双语伴读小故事，必须自然融入全部目标复习词！\n"
                            f"主题偏好：{theme}\n"
                            "要求：每句英文不超过 14 个词，语气温馨童趣，附地道中文翻译。\n"
                            '输出 JSON: {"title": "英文+中文小标题", "sentences": [{"en": "...", "cn": "..."}]}'
                        ),
                    },
                    {"role": "user", "content": f"必须自然融入的目标单词：{word_list_str}"},
                ],
                _LLMGradedStoryPayload,
                tier=ModelTier.FAST,
                max_retries=1,
                temperature=0.45,
            )
            if res.ok and res.parsed is not None and res.parsed.sentences:
                title = res.parsed.title.strip()
                sentences = res.parsed.sentences[: max(3, min(8, max_sentences))]
                source = "llm"

        if not sentences:
            # 0 API 费用离线高质量分级短文编排（把目标词自然揉进可读小故事）
            w0 = target_words[0] if len(target_words) > 0 else "panda"
            w1 = target_words[1] if len(target_words) > 1 else "park"
            w2 = target_words[2] if len(target_words) > 2 else "cake"
            w3 = target_words[3] if len(target_words) > 3 else "milk"
            w4 = target_words[4] if len(target_words) > 4 else "happy"

            def _cn(w: str) -> str:
                return vocab_map.get(w) or _MINI_EN_CN_DICT.get(w, w)

            if set(target_words) >= {"sunny", "panda", "park", "cake", "milk"}:
                title = "A Sunny Picnic with Little Panda（小熊猫的晴天野餐）"
                sentences = [
                    GradedStorySentence(
                        en="It is sunny today, and a little panda goes to the park.",
                        cn="今天天气晴朗，一只小熊猫去公园玩。",
                    ),
                    GradedStorySentence(
                        en="Soon the panda is hungry and looks in his bag.",
                        cn="不一会儿，小熊猫肚子饿了，便往包里看。",
                    ),
                    GradedStorySentence(
                        en="He has a yummy cake and some milk for lunch.",
                        cn="他带了一块美味的蛋糕和一些牛奶当午餐。",
                    ),
                    GradedStorySentence(
                        en="He is happy to share the cake with his friends!",
                        cn="他很开心地和朋友们一起分享蛋糕！",
                    ),
                ]
            else:
                hero = "Little Dinosaur" if any("恐龙" in i for i in interests) else "Little Panda"
                hero_cn = "小恐龙" if hero == "Little Dinosaur" else "小熊猫"
                title = f"{hero}'s Fun Day（{hero_cn}的快乐英语日）"
                sentences = [
                    GradedStorySentence(
                        en=f"It is sunny today, and {hero} meets Sarah at the park.",
                        cn=f"今天天气真好，{hero_cn}在公园里遇见了 Sarah。",
                    ),
                    GradedStorySentence(
                        en=f"Look! They talk about {w0} and {w1} together.",
                        cn=f"快看！他们一起开心地聊着「{_cn(w0)}」和「{_cn(w1)}」。",
                    ),
                    GradedStorySentence(
                        en=f"Then {hero} says, \"I like {w2} and {w3} very much!\"",
                        cn=f"接着{hero_cn}说：“我非常喜欢「{_cn(w2)}」和「{_cn(w3)}”！”",
                    ),
                    GradedStorySentence(
                        en=f"They play a fun game with {w4} and share a big smile!",
                        cn=f"他们一起玩了关于「{_cn(w4)}」的小游戏，开心地笑了起来！",
                    ),
                ]

        # 为文中每个可点查英文词构建即时自然拼读词典表
        glossary: dict[str, StoryWordGlossary] = {}
        for sent in sentences:
            for tok in re.findall(r"[A-Za-z]+", sent.en):
                low = tok.lower()
                if len(low) <= 1 or low in glossary:
                    continue
                if low in target_words or low in vocab_map or low in _MINI_EN_CN_DICT:
                    glossary[low] = self.lookup_story_word(
                        student_id,
                        low,
                        meaning_cn=vocab_map.get(low) or _MINI_EN_CN_DICT.get(low, ""),
                    )

        return GradedStoryPack(
            story_id=f"story_{uuid.uuid4().hex[:8]}",
            title=title or "Fun English Graded Story",
            grade_label=grade_label,
            theme=theme,
            target_words=target_words,
            sentences=sentences,
            glossary=glossary,
            source=source,
        )
