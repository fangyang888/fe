"""k12_tutor 小学英语（人教版 PEP）分节互动讲课引擎（EnglishLessonTutor）。

核心能力：
1. PEP 3~6 年级课表生成与教材切片对齐（`build_syllabus`）：
   - 精准对齐 `PEP_UNIT_MAPPINGS`（8 册全覆盖）并自动关联 `data/k12_kb_data/kb_meta.db` 中已入库的
     `k12_primary_english_pep` 真实卡片 `doc_ids` 与原页码；
   - 即使某册教材尚未入库，也可无缝回退到内置 PEP 单元大纲与精选词句对话库，保证开箱即用；
2. 英语 5 步互动微课（`teach_lesson`）：
   - ① 情境听音热身 → ② 核心单词卡（音标 + 释义 + 自然拼读拆词 + 1.0x/0.75x 点读）→
     ③ 课文多角色对话跟读（支持逐句点读/连播/角色静音配音）→ ④ 小老师纠错（中式英语/拼写避坑）→
     ⑤ 2 道隐藏答案与听力脚本的过关微测 + 一句记忆口诀；
3. 三阶英语脚手架提示（`give_hint`）：
   - Level 1（方向提示 + 慢速重听建议）→ Level 2（首尾字母词长骨架如 `a _ _ _ e` 或句型框架）→
     Level 3（拼读/语法精讲 + 极简确认题），Level 1/2 严格防剧透最终答案。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

from pydantic import BaseModel, Field

from .english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    ENGLISH_TEXTBOOK_KB_ID,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_memory_kit import (
    EnglishGrammarChant,
    PhonicsSegment,
    UnitRhythmChant,
    WordFamilyWheel,
    build_unit_rhythm_chant,
    build_word_memory_aid,
    pick_grammar_chants,
    pick_word_families_for_words,
)
from .knowledge_map import normalize_grade_semester
from .lesson_tutor import HintResponse, LessonItem, LessonKind
from .llm import BaseK12LLM, ModelTier
from .paper_grader import DEFAULT_K12_KB_DIR
from .schemas import ExamQuestion, K12QuestionType
from .store import K12StudyStore
from .tts import DialogueAudioBundle, DialogueTurn, K12TTSService, infer_voice_for_speaker

_GRADE_CN = {3: "三年级", 4: "四年级", 5: "五年级", 6: "六年级"}
_UNIT_WORD_MAP = {
    "Unit 1": ("unit 1", "unit one"),
    "Unit 2": ("unit 2", "unit two"),
    "Unit 3": ("unit 3", "unit three"),
    "Unit 4": ("unit 4", "unit four"),
    "Unit 5": ("unit 5", "unit five"),
    "Unit 6": ("unit 6", "unit six"),
    "Recycle 1": ("recycle 1", "recycle one"),
    "Recycle 2": ("recycle 2", "recycle two"),
    "Recycle": ("recycle",),
}


class WordCard(BaseModel):
    """小学英语核心词汇点读卡。"""

    word: str
    phonetic: str = ""
    meaning_cn: str
    phonics_split: str = ""
    example_sentence: str = ""
    example_cn: str = ""
    knowledge_key: str = ""
    audio_key_normal: str = ""
    audio_key_slow: str = ""
    memory_method: str = ""
    memory_hook: str = ""
    pictograph_kind: str = ""
    phonics_segments: list[PhonicsSegment] = Field(default_factory=list)


class EnglishLessonTeachingPack(BaseModel):
    """英语 5 步互动微课讲义包（含单词卡、多角色对话、防剧透微测与音频绑定）。"""

    lesson: LessonItem
    student_id: str
    step1_listening_warmup: str
    step2_word_cards: list[WordCard] = Field(default_factory=list)
    step3_dialogue_turns: list[DialogueTurn] = Field(default_factory=list)
    step3_dialogue_audio: DialogueAudioBundle | None = None
    step4_spot_the_mistake: str
    mistake_case: str = ""
    mistake_fix: str = ""
    step5_micro_quiz: list[ExamQuestion] = Field(default_factory=list)
    memory_chant: str
    unit_rhythm_chant: UnitRhythmChant | None = None
    grammar_chants: list[EnglishGrammarChant] = Field(default_factory=list)
    word_families: list[WordFamilyWheel] = Field(default_factory=list)
    allowed_knowledge_keys: list[str] = Field(default_factory=list)
    evidence_paths: list[str] = Field(default_factory=list)
    source_file_id: str = ""
    textbook_pages: list[int] = Field(default_factory=list)

    def to_markdown(self, *, show_answers: bool = False) -> str:
        """导出 5 步英语微课 Markdown 讲义（默认隐藏微测答案与听力脚本，严防剧透）。"""
        k_tags = "、".join(f"`{k}`" for k in self.lesson.knowledge_keys) or "综合"
        lines = [
            f"# 🔤 英语互动微课：{self.lesson.unit_title} · {self.lesson.section_title}",
            "",
            f"> **学段**：{self.lesson.grade}{self.lesson.semester} · 英语（PEP） ｜ "
            f"**课节 ID**：`{self.lesson.lesson_id}` ｜ **关联知识点**：{k_tags}",
            "",
            "## ① 情境听音热身",
            self.step1_listening_warmup,
            "",
            "## ② 核心单词点读与自然拼读拆词",
        ]
        for wc in self.step2_word_cards:
            split_txt = f"（拼读拆解：`{wc.phonics_split}`）" if wc.phonics_split else ""
            ph_txt = f" `{wc.phonetic}`" if wc.phonetic else ""
            lines.append(f"- 🔊 **{wc.word}**{ph_txt} — {wc.meaning_cn}{split_txt}")
            if wc.example_sentence:
                cn = f"（{wc.example_cn}）" if wc.example_cn else ""
                lines.append(f"  - 例句：{wc.example_sentence}{cn}")

        lines.extend(["", "## ③ 课文多角色对话跟读"])
        for turn in self.step3_dialogue_turns:
            lines.append(f"- **{turn.speaker}**: {turn.text}")

        lines.extend(["", "## ④ 小老师纠错（中式英语 / 拼写避坑）", self.step4_spot_the_mistake, "", "## ⑤ 过关微测"])
        for idx, q in enumerate(self.step5_micro_quiz, start=1):
            badge = "🎧 听力/听写" if q.audio_script else "✏️ 句型/选择"
            lines.append(f"{idx}. 【{badge}】{q.prompt}")
            if show_answers:
                if q.audio_script:
                    lines.append(f"   - 🎧 听力原文：`{q.audio_script}`")
                lines.append(f"   - 参考答案：`{q.exact_answer}`")
                if q.reference_solution:
                    lines.append(f"   - 解析：{q.reference_solution}")

        lines.extend(["", "## 💡 一句话记忆口诀", f"> {self.memory_chant}"])
        if self.evidence_paths:
            lines.extend(["", "---", f"**教材与概念出处**：{'；'.join(self.evidence_paths)}"])
        return "\n".join(lines)


# 内置 PEP 核心单元精选词句与真实课本角色对话（保证离线 0 API 费用也能提供地道教学内容）
_PEP_CURATED_UNITS: dict[tuple[int, str, str], dict[str, Any]] = {
    (3, "上册", "Unit 1"): {
        "warmup": "开学第一天认识新朋友！先听 Sarah 和 Mike 怎么互相打招呼、问名字，试着听出他们的名字吧。",
        "words": [
            WordCard(word="hello", phonetic="/həˈləʊ/", meaning_cn="你好", phonics_split="hel-lo", example_sentence="Hello! I'm Sarah.", example_cn="你好！我是萨拉。", knowledge_key="en_01_greetings_intro"),
            WordCard(word="ruler", phonetic="/ˈruːlə/", meaning_cn="尺子", phonics_split="ru-ler", example_sentence="I have a ruler.", example_cn="我有一把尺子。", knowledge_key="en_02_letters_phonics"),
            WordCard(word="pencil", phonetic="/ˈpensl/", meaning_cn="铅笔", phonics_split="pen-cil", example_sentence="Show me your pencil.", example_cn="给我看看你的铅笔。", knowledge_key="en_02_letters_phonics"),
            WordCard(word="eraser", phonetic="/ɪˈreɪzə/", meaning_cn="橡皮", phonics_split="e-ra-ser", example_sentence="I have an eraser.", example_cn="我有一块橡皮。", knowledge_key="en_06_articles_a_an_the"),
            WordCard(word="crayon", phonetic="/ˈkreɪən/", meaning_cn="蜡笔", phonics_split="cray-on", example_sentence="I have a crayon.", example_cn="我有一支蜡笔。", knowledge_key="en_02_letters_phonics"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Miss White", text="Hello! I'm Miss White."),
            DialogueTurn(speaker="Sarah", text="Hi! My name's Sarah."),
            DialogueTurn(speaker="Mike", text="Hello, I'm Mike. What's your name?"),
            DialogueTurn(speaker="Wu Binbin", text="My name's Wu Binbin. Goodbye!"),
        ],
    },
    (3, "上册", "Unit 2"): {
        "warmup": "彩虹里藏着哪些英文颜色？听一听 Mr Jones 和同学们怎么用英语打招呼和介绍身边的颜色。",
        "words": [
            WordCard(word="red", phonetic="/red/", meaning_cn="红色；红色的", phonics_split="r-e-d", example_sentence="I see red.", example_cn="我看见红色。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="green", phonetic="/ɡriːn/", meaning_cn="绿色；绿色的", phonics_split="gr-ee-n", example_sentence="I see green.", example_cn="我看见绿色。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="yellow", phonetic="/ˈjeləʊ/", meaning_cn="黄色；黄色的", phonics_split="yel-low", example_sentence="Show me yellow.", example_cn="给我看黄色。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="blue", phonetic="/bluː/", meaning_cn="蓝色；蓝色的", phonics_split="bl-ue", example_sentence="It's blue.", example_cn="它是蓝色的。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="orange", phonetic="/ˈɒrɪndʒ/", meaning_cn="橙色；橙子", phonics_split="or-ange", example_sentence="Colour it orange!", example_cn="把它涂成橙色！", knowledge_key="en_03_colors_body_animals"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Wu Binbin", text="Good afternoon, Mike."),
            DialogueTurn(speaker="Mike", text="Good afternoon! Dad, this is Mr Jones."),
            DialogueTurn(speaker="Mr Jones", text="Nice to meet you."),
            DialogueTurn(speaker="Dad", text="Nice to meet you, too."),
        ],
    },
    (3, "上册", "Unit 3"): {
        "warmup": "用英语互相问候“你好吗？”，并指一指自己的眼睛、耳朵和鼻子！",
        "words": [
            WordCard(word="face", phonetic="/feɪs/", meaning_cn="脸", phonics_split="f-a-ce", example_sentence="Look at my face.", example_cn="看我的脸。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="ear", phonetic="/ɪə/", meaning_cn="耳朵", phonics_split="ear", example_sentence="Touch your ear.", example_cn="摸摸你的耳朵。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="eye", phonetic="/aɪ/", meaning_cn="眼睛", phonics_split="eye", example_sentence="Close your eyes.", example_cn="闭上你的眼睛。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="nose", phonetic="/nəʊz/", meaning_cn="鼻子", phonics_split="n-o-se", example_sentence="Look at my nose!", example_cn="看我的鼻子！", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="mouth", phonetic="/maʊθ/", meaning_cn="嘴", phonics_split="m-ou-th", example_sentence="Open your mouth.", example_cn="张开你的嘴巴。", knowledge_key="en_03_colors_body_animals"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Chen Jie", text="Good morning! How are you?"),
            DialogueTurn(speaker="Mike", text="I'm fine, thank you. How are you?"),
            DialogueTurn(speaker="Chen Jie", text="Very well, thanks. Let's make a puppet!"),
            DialogueTurn(speaker="Mike", text="Great!"),
        ],
    },
    (3, "上册", "Unit 4"): {
        "warmup": "我们一起去动物园认一认小动物吧！注意听 What's this? 和 What's that? 的回答方式。",
        "words": [
            WordCard(word="duck", phonetic="/dʌk/", meaning_cn="鸭子", phonics_split="d-u-ck", example_sentence="It's a duck.", example_cn="它是一只鸭子。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="panda", phonetic="/ˈpændə/", meaning_cn="大熊猫", phonics_split="pan-da", example_sentence="Look at the panda.", example_cn="看这只大熊猫。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="elephant", phonetic="/ˈelɪfənt/", meaning_cn="大象", phonics_split="el-e-phant", example_sentence="It's an elephant.", example_cn="它是一头大象。", knowledge_key="en_06_articles_a_an_the"),
            WordCard(word="monkey", phonetic="/ˈmʌŋki/", meaning_cn="猴子", phonics_split="mon-key", example_sentence="Act like a monkey.", example_cn="模仿一只猴子。", knowledge_key="en_03_colors_body_animals"),
            WordCard(word="tiger", phonetic="/ˈtaɪɡə/", meaning_cn="老虎", phonics_split="ti-ger", example_sentence="Cool! I like the tiger.", example_cn="酷！我喜欢这只老虎。", knowledge_key="en_03_colors_body_animals"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Wu Binbin", text="What's this?"),
            DialogueTurn(speaker="Mike", text="It's a duck."),
            DialogueTurn(speaker="Wu Binbin", text="What's that?"),
            DialogueTurn(speaker="Mike", text="It's an elephant. Cool! I like it!"),
        ],
    },
    (3, "上册", "Unit 5"): {
        "warmup": "肚子饿啦！听一听 Mike 和 Sarah 怎么用礼貌的 I'd like some... 点早餐和饮料。",
        "words": [
            WordCard(word="juice", phonetic="/dʒuːs/", meaning_cn="果汁", phonics_split="j-ui-ce", example_sentence="I'd like some juice, please.", example_cn="请给我来点果汁。", knowledge_key="en_04_food_numbers"),
            WordCard(word="bread", phonetic="/bred/", meaning_cn="面包", phonics_split="br-ea-d", example_sentence="Have some bread.", example_cn="吃点面包吧。", knowledge_key="en_04_food_numbers"),
            WordCard(word="egg", phonetic="/eɡ/", meaning_cn="鸡蛋", phonics_split="e-gg", example_sentence="I'd like an egg.", example_cn="我想要一个鸡蛋。", knowledge_key="en_06_articles_a_an_the"),
            WordCard(word="milk", phonetic="/mɪlk/", meaning_cn="牛奶", phonics_split="m-i-l-k", example_sentence="Drink some milk.", example_cn="喝点牛奶。", knowledge_key="en_04_food_numbers"),
            WordCard(word="water", phonetic="/ˈwɔːtə/", meaning_cn="水", phonics_split="wa-ter", example_sentence="Can I have some water, please?", example_cn="请问我可以喝点水吗？", knowledge_key="en_04_food_numbers"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Mike", text="I'd like some juice, please."),
            DialogueTurn(speaker="Mum", text="Here you are. Have some bread, too."),
            DialogueTurn(speaker="Mike", text="Thanks. Can I have some water, please?"),
            DialogueTurn(speaker="Mum", text="Here you are."),
        ],
    },
    (3, "上册", "Unit 6"): {
        "warmup": "今天是 Sam 的生日！学着用英语祝福生日快乐、问年龄，并用 How many...? 数一数蛋糕和盘子。",
        "words": [
            WordCard(word="cake", phonetic="/keɪk/", meaning_cn="蛋糕", phonics_split="c-a-ke", example_sentence="Eat the cake.", example_cn="吃蛋糕。", knowledge_key="en_04_food_numbers"),
            WordCard(word="five", phonetic="/faɪv/", meaning_cn="五", phonics_split="f-i-ve", example_sentence="How many plates? Five.", example_cn="要几个盘子？五个。", knowledge_key="en_04_food_numbers"),
            WordCard(word="seven", phonetic="/ˈsevn/", meaning_cn="七", phonics_split="sev-en", example_sentence="I'm seven years old.", example_cn="我七岁了。", knowledge_key="en_04_food_numbers"),
            WordCard(word="eight", phonetic="/eɪt/", meaning_cn="八", phonics_split="eigh-t", example_sentence="Show me eight.", example_cn="给我比划八。", knowledge_key="en_04_food_numbers"),
            WordCard(word="birthday", phonetic="/ˈbɜːθdeɪ/", meaning_cn="生日", phonics_split="birth-day", example_sentence="Happy birthday!", example_cn="生日快乐！", knowledge_key="en_01_greetings_intro"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Sarah", text="Happy birthday, Sam!"),
            DialogueTurn(speaker="Mike", text="How old are you?"),
            DialogueTurn(speaker="Wu Binbin", text="I'm six years old."),
            DialogueTurn(speaker="Sarah", text="Let's eat the birthday cake!"),
        ],
    },
    (3, "下册", "Unit 5"): {
        "warmup": "水果超市开张啦！听一听怎么用 Do you like...? 询问别人喜欢什么水果，注意可数名词要加 -s 哦。",
        "words": [
            WordCard(word="apple", phonetic="/ˈæpl/", meaning_cn="苹果", phonics_split="ap-ple", example_sentence="Do you like apples?", example_cn="你喜欢苹果吗？", knowledge_key="en_09_noun_plurals"),
            WordCard(word="pear", phonetic="/peə/", meaning_cn="梨", phonics_split="p-ear", example_sentence="Yes, I do. I like pears.", example_cn="是的，我喜欢梨。", knowledge_key="en_09_noun_plurals"),
            WordCard(word="banana", phonetic="/bəˈnɑːnə/", meaning_cn="香蕉", phonics_split="ba-na-na", example_sentence="I don't like bananas.", example_cn="我不喜欢香蕉。", knowledge_key="en_10_do_like_have"),
            WordCard(word="strawberry", phonetic="/ˈstrɔːbəri/", meaning_cn="草莓", phonics_split="straw-ber-ry", example_sentence="Have some strawberries.", example_cn="吃点草莓吧。", knowledge_key="en_09_noun_plurals"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Sarah", text="Honey, let's buy some fruit. Do you like oranges?"),
            DialogueTurn(speaker="Mike", text="No, I don't. I like apples."),
            DialogueTurn(speaker="Sarah", text="Do you like pears?"),
            DialogueTurn(speaker="Mike", text="Yes, I do!"),
        ],
    },
    (4, "上册", "Unit 1"): {
        "warmup": "新学期换新教室啦！一起来用方位介词 in / on / under / near 描述教室里的黑板、电灯和课桌。",
        "words": [
            WordCard(word="classroom", phonetic="/ˈklɑːsruːm/", meaning_cn="教室", phonics_split="class-room", example_sentence="We have a new classroom.", example_cn="我们有一间新教室。", knowledge_key="en_08_prepositions_place"),
            WordCard(word="window", phonetic="/ˈwɪndəʊ/", meaning_cn="窗户", phonics_split="win-dow", example_sentence="It's near the window.", example_cn="它在窗户附近。", knowledge_key="en_08_prepositions_place"),
            WordCard(word="blackboard", phonetic="/ˈblækbɔːd/", meaning_cn="黑板", phonics_split="black-board", example_sentence="Clean the blackboard.", example_cn="擦黑板。", knowledge_key="en_08_prepositions_place"),
            WordCard(word="picture", phonetic="/ˈpɪktʃə/", meaning_cn="图画", phonics_split="pic-ture", example_sentence="Where is my picture?", example_cn="我的画在哪里？", knowledge_key="en_08_prepositions_place"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Sarah", text="Hey, Zhang Peng. We have a new classroom."),
            DialogueTurn(speaker="Mike", text="Really? What's in the classroom?"),
            DialogueTurn(speaker="Sarah", text="Let's go and see! Where is my picture?"),
            DialogueTurn(speaker="Mike", text="It's near the window."),
        ],
    },
    (5, "上册", "Unit 5"): {
        "warmup": "欢迎参观张鹏的房间！听一听怎么用 There is / There are 介绍房间里的大床、照片和植物。",
        "words": [
            WordCard(word="clock", phonetic="/klɒk/", meaning_cn="时钟", phonics_split="cl-o-ck", example_sentence="There is a clock on the wall.", example_cn="墙上有一个时钟。", knowledge_key="en_16_there_be_sentence"),
            WordCard(word="plant", phonetic="/plɑːnt/", meaning_cn="植物", phonics_split="pl-a-nt", example_sentence="There is a green plant here.", example_cn="这里有一盆绿色植物。", knowledge_key="en_16_there_be_sentence"),
            WordCard(word="photo", phonetic="/ˈfəʊtəʊ/", meaning_cn="照片", phonics_split="pho-to", example_sentence="There are so many photos.", example_cn="这里有好多照片。", knowledge_key="en_16_there_be_sentence"),
            WordCard(word="behind", phonetic="/bɪˈhaɪnd/", meaning_cn="在……后面", phonics_split="be-hind", example_sentence="The ball is behind the dog.", example_cn="球在狗后面。", knowledge_key="en_08_prepositions_place"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Sarah", text="Your room is really nice!"),
            DialogueTurn(speaker="Mike", text="Thanks. There is a big bed."),
            DialogueTurn(speaker="Sarah", text="And there is a nice photo, too."),
            DialogueTurn(speaker="Mike", text="Look! My computer is here on the desk."),
        ],
    },
    (6, "下册", "Unit 2"): {
        "warmup": "上个周末过得怎么样？听一听 Mike 和爷爷聊聊上周做了什么，留意动词的过去式变化哦！",
        "words": [
            WordCard(word="cleaned", phonetic="/kliːnd/", meaning_cn="打扫（过去式）", phonics_split="clean-ed", example_sentence="I cleaned my room.", example_cn="我打扫了我的房间。", knowledge_key="en_24_past_simple"),
            WordCard(word="stayed", phonetic="/steɪd/", meaning_cn="停留；待（过去式）", phonics_split="stay-ed", example_sentence="I stayed at home with your grandma.", example_cn="我和你奶奶待在家里。", knowledge_key="en_24_past_simple"),
            WordCard(word="watched", phonetic="/wɒtʃt/", meaning_cn="看（过去式）", phonics_split="watch-ed", example_sentence="We watched TV.", example_cn="我们看了电视。", knowledge_key="en_24_past_simple"),
            WordCard(word="yesterday", phonetic="/ˈjestədeɪ/", meaning_cn="昨天", phonics_split="yes-ter-day", example_sentence="What did you do yesterday?", example_cn="你昨天做了什么？", knowledge_key="en_24_past_simple"),
        ],
        "dialogue": [
            DialogueTurn(speaker="Mike", text="Hi, Grandpa. How was your weekend?"),
            DialogueTurn(speaker="Mr Jones", text="It was good, thank you."),
            DialogueTurn(speaker="Mike", text="What did you do?"),
            DialogueTurn(speaker="Mr Jones", text="I stayed at home and watched TV."),
        ],
    },
}


def build_word_skeleton(word: str) -> str:
    """为 Level 2 提示生成防剧透首尾字母词长骨架（如 `apple` -> `a _ _ _ e（共 5 个字母）`）。"""
    clean = (word or "").strip()
    if len(clean) <= 2:
        return f"{clean[0]} _（共 {len(clean)} 个字母）" if clean else ""
    if " " in clean:
        parts = [build_word_skeleton(p).split("（")[0].strip() for p in clean.split() if p]
        return "  /  ".join(parts)
    middle = " ".join("_" for _ in range(len(clean) - 2))
    return f"{clean[0]} {middle} {clean[-1]}（共 {len(clean)} 个字母）"


class EnglishLessonTutor:
    """人教版 PEP 小学英语分节互动讲课与三阶提示服务。"""

    def __init__(
        self,
        *,
        kb_dir: str | Path = DEFAULT_K12_KB_DIR,
        llm: BaseK12LLM | None = None,
        store: K12StudyStore | None = None,
        tts: K12TTSService | None = None,
        knowledge_map: PrimaryEnglishKnowledgeMap | None = None,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.llm = llm
        self.store = store
        self.tts = tts
        self.knowledge_map = knowledge_map or get_default_english_knowledge_map()
        self._cache_lock = threading.RLock()
        self._book_docs_cache: dict[tuple[int, str, float], tuple[str, list[tuple[str, str, str, int | None]]]] = {}
        self._syllabus_cache: dict[tuple[int, str, bool, float], list[LessonItem]] = {}

    def _meta_db_mtime(self) -> float:
        meta_db = self.kb_dir / "kb_meta.db"
        try:
            return meta_db.stat().st_mtime if meta_db.exists() else 0.0
        except OSError:
            return 0.0

    def _load_book_docs(self, grade_num: int, semester: str) -> tuple[str, list[tuple[str, str, str, int | None]]]:
        """一次性加载该册 PEP 英语课本全部文档切片并缓存，彻底消除每单元 N+1 全表扫描。"""
        mtime = self._meta_db_mtime()
        ck = (grade_num, semester, mtime)
        with self._cache_lock:
            cached = self._book_docs_cache.get(ck)
        if cached is not None:
            return cached

        meta_db = self.kb_dir / "kb_meta.db"
        if not meta_db.exists():
            return "", []

        grade_cn = _GRADE_CN.get(grade_num, "三年级")
        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            f_row = conn.execute(
                """
                SELECT file_id, file_name FROM kb_files
                WHERE kb_id = ? AND file_name LIKE ? AND file_name LIKE ?
                LIMIT 1
                """,
                (ENGLISH_TEXTBOOK_KB_ID, f"%{grade_cn}%", f"%{semester}%"),
            ).fetchone()
            if not f_row:
                result: tuple[str, list[tuple[str, str, str, int | None]]] = ("", [])
            else:
                file_id = str(f_row["file_id"])
                rows = conn.execute(
                    "SELECT doc_id, doc_json FROM kb_documents WHERE file_id = ? ORDER BY doc_id ASC",
                    (file_id,),
                ).fetchall()
                parsed: list[tuple[str, str, str, int | None]] = []
                for r in rows:
                    d = json.loads(r["doc_json"])
                    bc = d.get("breadcrumbs") or []
                    bc_low = " ".join(str(x) for x in bc).lower()
                    path = " / ".join(str(x) for x in bc)
                    meta = d.get("metadata") or {}
                    raw_pno = meta.get("page_no") or meta.get("page_start") or meta.get("page")
                    pno = raw_pno if isinstance(raw_pno, int) and raw_pno > 0 else None
                    parsed.append((str(r["doc_id"]), bc_low, path, pno))
                result = (file_id, parsed)
        finally:
            conn.close()

        with self._cache_lock:
            self._book_docs_cache[ck] = result
        return result

    def _lookup_textbook_file_and_unit_docs(
        self,
        grade_num: int,
        semester: str,
        unit_code: str,
        unit_title: str,
    ) -> tuple[str, list[str], list[int], list[str]]:
        """从缓存的 PEP 分册文档列表中毫秒级匹配对应单元 `doc_ids` 与页码。"""
        file_id, parsed_docs = self._load_book_docs(grade_num, semester)
        if not file_id:
            return "", [], [], []

        aliases = list(_UNIT_WORD_MAP.get(unit_code, (unit_code.lower(),)))
        clean_title = re.sub(r"[!?.,'’]+", "", unit_title).strip().lower()
        if clean_title and clean_title not in aliases:
            aliases.append(clean_title)

        doc_ids: list[str] = []
        pages: list[int] = []
        paths: list[str] = []
        for doc_id, bc_low, path, pno in parsed_docs:
            if any(a in bc_low for a in aliases):
                doc_ids.append(doc_id)
                if path and path not in paths:
                    paths.append(path)
                if pno is not None and pno not in pages:
                    pages.append(pno)
        return file_id, doc_ids[:8], sorted(pages)[:8], paths[:4]

    def build_syllabus(
        self,
        grade: str | int = 3,
        semester: str | None = "上册",
        *,
        include_exercises: bool = True,
    ) -> list[LessonItem]:
        """生成指定小学年级学期（PEP 三年级起点）清洗后的英语课表（带内存缓存）。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        if g_num < 3:
            g_num, sem = 3, "上册"
        ck = (g_num, sem, bool(include_exercises), self._meta_db_mtime())
        with self._cache_lock:
            cached = self._syllabus_cache.get(ck)
        if cached is not None:
            return list(cached)

        grade_cn = _GRADE_CN.get(g_num, "三年级")
        units = self.knowledge_map.list_units_for_term(g_num, sem)

        lessons: list[LessonItem] = []
        for u_idx, u in enumerate(units, start=1):
            u_code = str(u["unit_code"])
            u_title = str(u["unit_title"])
            k_keys = list(u["knowledge_keys"])
            is_recycle = u_code.lower().startswith("recycle")
            if is_recycle and not include_exercises:
                continue

            file_id, doc_ids, _, paths = self._lookup_textbook_file_and_unit_docs(
                g_num, sem, u_code, u_title
            )
            full_unit_title = u_code if u_code == u_title else f"{u_code} {u_title}"

            if is_recycle:
                sections = [("综合复习与情境闯关", LessonKind.EXERCISE)]
            else:
                sections = [
                    ("Part A · 核心词汇与情景对话 (Let's talk & Let's learn)", LessonKind.LECTURE),
                    ("Part B · 句型拓展与读写训练 (Read and write)", LessonKind.LECTURE),
                ]
                if include_exercises:
                    sections.append(("Part C · 拼读趣闻与单元听写过关 (Story & Dictation)", LessonKind.EXERCISE))

            for s_idx, (sec_title, kind) in enumerate(sections, start=1):
                lid = f"en_g{g_num}_{'s1' if sem == '上册' else 's2'}_u{u_idx:02d}_s{s_idx:02d}"
                lessons.append(
                    LessonItem(
                        lesson_id=lid,
                        grade=f"小学{grade_cn}",
                        semester=sem,
                        subject="英语",
                        unit_index=u_idx,
                        unit_title=full_unit_title,
                        section_index=s_idx,
                        section_title=sec_title,
                        lesson_kind=kind,
                        doc_ids=doc_ids,
                        knowledge_keys=k_keys,
                        source_file=file_id or f"PEP英语·{grade_cn}{sem}",
                        breadcrumbs_path=paths[0] if paths else f"英语·{grade_cn}{sem} / {full_unit_title}",
                    )
                )
        with self._cache_lock:
            self._syllabus_cache[ck] = lessons
        return list(lessons)

    def _build_default_content_for_lesson(
        self,
        lesson: LessonItem,
        grade_num: int,
    ) -> tuple[str, list[WordCard], list[DialogueTurn], str, str, str, list[ExamQuestion], str]:
        """根据内置 PEP 词句库 + 英语概念卡构造高质量离线 5 步微课素材。"""
        u_match = re.match(r"^(Unit\s+\d+|Recycle(?:\s+\d+)?)", lesson.unit_title, re.IGNORECASE)
        u_code = u_match.group(1) if u_match else lesson.unit_title
        curated = _PEP_CURATED_UNITS.get((grade_num, lesson.semester, u_code))

        primary_key = lesson.knowledge_keys[0] if lesson.knowledge_keys else "en_01_greetings_intro"
        card = ENGLISH_CONCEPT_CARD_MAP.get(primary_key)

        if curated:
            warmup = curated["warmup"]
            words = [w.model_copy() for w in curated["words"]]
            turns = [
                t.model_copy(update={"voice": t.voice or infer_voice_for_speaker(t.speaker)})
                for t in curated["dialogue"]
            ]
        else:
            # 通用 PEP 单元兜底：从对应核心英语概念卡自动提炼例句与词汇
            topic_title = card.title if card else lesson.unit_title
            warmup = f"今天我们来学习 **{lesson.unit_title}**（重点攻克「{topic_title}」）。先听两句课本核心表达，猜猜它们在什么生活场景下用吧！"
            examples = card.example_sentences if card else ("Hello! Nice to meet you.", "Let's learn English together.")
            words = []
            for ex in examples[:3]:
                tokens = [t for t in re.findall(r"[A-Za-z]{4,}", ex) if t.lower() not in ("that", "this", "what", "with", "your", "have", "from")]
                w = tokens[-1].lower() if tokens else "english"
                words.append(
                    WordCard(
                        word=w,
                        meaning_cn=f"本节核心词汇（出自 {lesson.unit_title}）",
                        phonics_split=w,
                        example_sentence=ex,
                        knowledge_key=primary_key,
                    )
                )
            turns = [
                DialogueTurn(speaker="Sarah", text=examples[0], voice="kid_girl"),
                DialogueTurn(
                    speaker="Mike",
                    text=examples[1] if len(examples) > 1 else "Great! Let's practice together.",
                    voice="kid_boy",
                ),
            ]

        if card and card.common_mistakes:
            m_case, m_fix = card.common_mistakes[0]
            spot_md = f"- ❌ **小迷糊常犯错**：`{m_case}`\n- ✅ **小老师来纠正**：{m_fix}"
            chant = card.chant
        else:
            m_case = "句子开头忘记大写或句尾漏写标点"
            m_fix = "英文句子开头首字母和人名/I 都要大写，陈述句结尾加 `.`，疑问句结尾加 `?`。"
            spot_md = f"- ❌ **小迷糊常犯错**：{m_case}\n- ✅ **小老师来纠正**：{m_fix}"
            chant = "大声跟读记发音，拼写拆分找元音，句首大写加标点，英语高分真轻松！"

        # 构造 2 道防剧透微测题（1 道听写 + 1 道听力选择）
        w0 = words[0]
        w1 = words[1] if len(words) > 1 else words[0]
        d0 = turns[0]
        micro_quiz = [
            ExamQuestion(
                question_id=f"{lesson.lesson_id}_mq1",
                seq_no=1,
                question_type=K12QuestionType.DICTATION,
                prompt=f"听录音，拼写出你听到的核心英文单词（中文提示：{w0.meaning_cn}）。",
                max_score=5,
                knowledge_keys=list(lesson.knowledge_keys),
                exact_answer=w0.word,
                audio_script=w0.word,
                audio_voice="teacher_bilingual",
                audio_repeat=2,
                reference_solution=f"正确拼写：{w0.word}（拼读：{w0.phonics_split or w0.word}，意为“{w0.meaning_cn}”）。",
            ),
            ExamQuestion(
                question_id=f"{lesson.lesson_id}_mq2",
                seq_no=2,
                question_type=K12QuestionType.LISTENING_CHOICE,
                prompt=(
                    f"听录音，选出与你听到的句子最匹配的选项：\n"
                    f"A. {d0.text}\n"
                    f"B. {w1.example_sentence or 'Goodbye, see you tomorrow!'}\n"
                    f"C. Sorry, I don't know."
                ),
                max_score=5,
                knowledge_keys=list(lesson.knowledge_keys),
                exact_answer="A",
                audio_script=d0.text,
                audio_voice=d0.voice or "kid_girl",
                audio_repeat=2,
                reference_solution=f"录音原文是 \"{d0.text}\"，故选 A。",
            ),
        ]
        return warmup, words, turns, spot_md, m_case, m_fix, micro_quiz, chant

    def teach_lesson(
        self,
        student_id: str,
        lesson_or_id: LessonItem | str,
        *,
        grade: str | int = 3,
        semester: str | None = "上册",
        synthesize_audio: bool = False,
    ) -> EnglishLessonTeachingPack:
        """输出 5 步英语互动微课（可选立即调用 `self.tts` 生成并缓存词句与对话音频），自动落盘进度。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        if g_num < 3:
            g_num, sem = 3, "上册"

        if isinstance(lesson_or_id, LessonItem):
            lesson = lesson_or_id
        else:
            syllabus = self.build_syllabus(g_num, sem, include_exercises=True)
            found = next((item for item in syllabus if item.lesson_id == lesson_or_id), None)
            if found is None:
                found = syllabus[0]
            lesson = found

        allowed = self.knowledge_map.get_grade_allowed_keys(g_num, sem)
        warmup, words, turns, spot_md, m_case, m_fix, micro_quiz, chant = self._build_default_content_for_lesson(
            lesson, g_num
        )

        # 为每张核心词卡注入自然拼读彩色音块 + 记忆钩子/象形图提示（0 API 成本确定性引擎）
        for wc in words:
            if not wc.phonics_segments or not wc.memory_hook:
                aid = build_word_memory_aid(
                    wc.word,
                    meaning_cn=wc.meaning_cn,
                    phonics_split=wc.phonics_split,
                )
                wc.memory_method = wc.memory_method or aid.memory_method
                wc.memory_hook = wc.memory_hook or aid.memory_hook
                wc.pictograph_kind = wc.pictograph_kind or aid.pictograph_kind
                if not wc.phonics_segments:
                    wc.phonics_segments = aid.phonics_segments

        unit_rhythm_chant = build_unit_rhythm_chant(words, unit_title=lesson.unit_title)
        grammar_chants = pick_grammar_chants(list(lesson.knowledge_keys), limit=4)
        word_families = pick_word_families_for_words([w.word for w in words], limit=3)

        # 如注入了 TTS 且请求立即预热音频，则并发合成词卡（原速/0.75x慢速）与多角色对话并命中 L1/L2 缓存
        dialogue_audio: DialogueAudioBundle | None = None
        if synthesize_audio and self.tts is not None:
            tts_svc = self.tts

            def _synth_word(wc_item: WordCard) -> None:
                a_norm = tts_svc.synthesize(wc_item.word, voice="teacher_bilingual", rate=1.0)
                a_slow = tts_svc.synthesize(wc_item.word, voice="teacher_bilingual", rate=0.75)
                wc_item.audio_key_normal = a_norm.cache_key
                wc_item.audio_key_slow = a_slow.cache_key

            with ThreadPoolExecutor(max_workers=4) as pool:
                word_futs = [pool.submit(_synth_word, wc) for wc in words]
                dlg_fut = pool.submit(tts_svc.synthesize_dialogue, turns, rate=1.0, merge_wav=False)
                for f in word_futs:
                    f.result()
                dialogue_audio = dlg_fut.result()

        # 查真实教材页码与证据路径
        u_match = re.match(r"^(Unit\s+\d+|Recycle(?:\s+\d+)?)", lesson.unit_title, re.IGNORECASE)
        u_code = u_match.group(1) if u_match else lesson.unit_title
        file_id, _, pages, paths = self._lookup_textbook_file_and_unit_docs(
            g_num, sem, u_code, lesson.unit_title
        )
        evidence_paths = list(paths)
        for k in lesson.knowledge_keys:
            card = ENGLISH_CONCEPT_CARD_MAP.get(k)
            if card:
                ep = f"英语概念卡 / {card.title}"
                if ep not in evidence_paths:
                    evidence_paths.append(ep)

        if self.store is not None:
            self.store.upsert_lesson_progress(
                student_id=student_id,
                lesson_id=lesson.lesson_id,
                grade=lesson.grade,
                semester=lesson.semester,
                status="in_progress",
                step_index=1,
            )

        return EnglishLessonTeachingPack(
            lesson=lesson,
            student_id=student_id,
            step1_listening_warmup=warmup,
            step2_word_cards=words,
            step3_dialogue_turns=turns,
            step3_dialogue_audio=dialogue_audio,
            step4_spot_the_mistake=spot_md,
            mistake_case=m_case,
            mistake_fix=m_fix,
            step5_micro_quiz=micro_quiz,
            memory_chant=chant,
            unit_rhythm_chant=unit_rhythm_chant,
            grammar_chants=grammar_chants,
            word_families=word_families,
            allowed_knowledge_keys=allowed,
            evidence_paths=evidence_paths[:4],
            source_file_id=file_id,
            textbook_pages=pages,
        )

    def give_hint(
        self,
        question_prompt: str,
        *,
        expected_answer: str = "",
        student_attempt: str = "",
        hint_level: int = 1,
        question_type: K12QuestionType = K12QuestionType.DICTATION,
        knowledge_key: str = "",
    ) -> HintResponse:
        """英语三阶脚手架提示（Level 1/2 严格防剧透最终答案，Level 3 拼读精讲+极简确认题）。"""
        level = max(1, min(3, int(hint_level)))
        clean_ans = (expected_answer or "").strip()
        card = ENGLISH_CONCEPT_CARD_MAP.get(knowledge_key)

        if level == 1:
            if question_type in (K12QuestionType.DICTATION, K12QuestionType.FILL_BLANK):
                hint_text = (
                    "💡 第一步提示：先点击 0.75x 慢速再听一遍发音，数一数有几个音节，"
                    "想想开头字母发什么音、中间藏着哪个元音字母（a / e / i / o / u）！"
                )
            elif question_type == K12QuestionType.SENTENCE_ORDER:
                hint_text = (
                    "💡 第一步提示：先看句尾标点！如果是 `?` 就把疑问词或助动词放最前面；"
                    "如果是 `.` 就先找“谁（主语）+ 做什么（动词）”。"
                )
            else:
                hint_text = "💡 第一步提示：点击慢速重听录音，先抓住关键词（人名、动作、颜色或数字）再排除错误选项！"
            if card:
                hint_text += f"\n📌 口诀提醒：{card.chant}"
            return HintResponse(
                hint_level=1,
                hint_title="Level 1 · 方向关键词与慢速重听",
                hint_content=hint_text,
                reveals_final_answer=False,
            )

        if level == 2:
            if question_type in (K12QuestionType.DICTATION, K12QuestionType.FILL_BLANK) and clean_ans:
                skel = build_word_skeleton(clean_ans)
                hint_text = (
                    f"💡 第二步提示（字母骨架，不直接吐答案）：`{skel}`。\n"
                    "顺着读音把中间空缺的字母填进去吧！"
                )
            elif question_type == K12QuestionType.SENTENCE_ORDER and clean_ans:
                words = clean_ans.split()
                first_w = words[0] if words else ""
                last_p = clean_ans[-1] if clean_ans and clean_ans[-1] in ".?!" else "."
                hint_text = (
                    f"💡 第二步提示（句型框架）：这句话以 **`{first_w} ...`** 开头，共 {len(words)} 个词，结尾用 **`{last_p}`**。"
                )
            else:
                hint_text = "💡 第二步提示：把题干选项逐个默读一遍，和刚才录音里的重读词对照，只剩 2 个候选选项啦！"
            # 防剧透二次检查
            if clean_ans and len(clean_ans) >= 3 and clean_ans.lower() in hint_text.lower():
                hint_text = re.sub(re.escape(clean_ans), "[提示已隐藏答案]", hint_text, flags=re.IGNORECASE)
            return HintResponse(
                hint_level=2,
                hint_title="Level 2 · 字母骨架与句型框架",
                hint_content=hint_text,
                reveals_final_answer=False,
            )

        # Level 3：分步精讲 + 极简确认题
        rule_txt = card.core_rules[0] if (card and card.core_rules) else "注意自然拼读、大小写与句尾标点规范。"
        if student_attempt:
            attempt_note = f"你刚才写了 `{student_attempt}`，离目标只差一步啦！"
        else:
            attempt_note = "没关系，我们一步一步拆解它！"
        hint_text = (
            f"🎯 第三步精讲：{attempt_note}\n"
            f"1. 关键规则：{rule_txt}\n"
            f"2. 标准答案：`{clean_ans or '请结合参考解析核对'}`\n"
            "3. 建议现在大声跟读两遍并默写一遍加深印象！"
        )
        follow_up = (
            f"确认小任务：请盖住答案，再把 `{clean_ans}` 按读音完整拼写一遍！"
            if clean_ans
            else "确认小任务：用刚才学到的句型自己造一句简单英文吧！"
        )
        return HintResponse(
            hint_level=3,
            hint_title="Level 3 · 拼读规则精讲与确认题",
            hint_content=hint_text,
            follow_up_check=follow_up,
            reveals_final_answer=True,
        )
