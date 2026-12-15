"""小学英语（人教版 PEP 三年级起点）24 课知识图谱、前置拓扑排序与 8 册单元/年级大纲映射。

核心职责：
1. 定义 24 个核心小学英语知识点（`PRIMARY_ENGLISH_TOPICS`，统一 `en_XX_*` 前缀，与数学 `01_~30_` 零冲突）；
2. 维护三类知识关系边：`prereq`（严格无环 DAG）、`contrast`（易混对比）、`extension`（迁移拔高）；
3. 精准映射人教版 PEP 3~6 年级上下册（8 册、46 个正式单元 + Recycle）到大纲上限，支撑讲课/出题防超纲；
4. 内置 24 篇小学英语核心概念与语法卡（`ENGLISH_CONCEPT_CARDS`），可直接一键导入 `k12_primary_english_concepts` 知识库。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import re

from .knowledge_map import TopicMeta, normalize_grade_semester
from .schemas import KnowledgeEdge, KnowledgeRelationType

ENGLISH_CONCEPTS_KB_ID = "k12_primary_english_concepts"
ENGLISH_TEXTBOOK_KB_ID = "k12_primary_english_pep"


@dataclass(frozen=True)
class EnglishConceptCard:
    """小学英语核心概念/语法卡（支持离线查证与入库 `k12_primary_english_concepts`）。"""

    key: str
    title: str
    domain: str
    intro_grade: int
    intro_semester: str
    summary: str
    core_rules: tuple[str, ...]
    common_mistakes: tuple[tuple[str, str], ...]  # (错例, 纠正说明)
    chant: str
    example_sentences: tuple[str, ...]

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            f"- 知识点编号：`{self.key}`",
            f"- 所属领域：{self.domain}",
            f"- 首次引入：小学{self.intro_grade}年级{self.intro_semester}",
            "",
            "## 核心概念",
            self.summary,
            "",
            "## 关键规则",
        ]
        for rule in self.core_rules:
            lines.append(f"- {rule}")
        lines.extend(["", "## 典型易错点（避坑指南）"])
        for wrong, fix in self.common_mistakes:
            lines.append(f"- ❌ 错例：{wrong}")
            lines.append(f"  - ✅ 纠正：{fix}")
        lines.extend(["", "## 教材常见例句"])
        for sent in self.example_sentences:
            lines.append(f"- {sent}")
        lines.extend(["", "## 一句话记忆口诀", f"> {self.chant}"])
        return "\n".join(lines) + "\n"


# 24 个主知识点（统一 `en_` 前缀，与小学数学 30 课物理隔离）
PRIMARY_ENGLISH_TOPICS: dict[str, TopicMeta] = {
    "en_01_greetings_intro": TopicMeta(
        "en_01_greetings_intro", "问候、道别与自我介绍", "交际与表达", 3, "上册",
        ("hello", "hi", "goodbye", "name", "welcome", "问候", "自我介绍"),
    ),
    "en_02_letters_phonics": TopicMeta(
        "en_02_letters_phonics", "26个字母与自然拼读基础", "语音与拼读", 3, "上册",
        ("alphabet", "letters", "spell", "phonics", "元音", "辅音", "自然拼读"),
    ),
    "en_03_colors_body_animals": TopicMeta(
        "en_03_colors_body_animals", "颜色、身体部位与动物词汇", "词汇与主题", 3, "上册",
        ("colours", "colors", "look at me", "animals", "zoo", "颜色", "身体", "动物"),
    ),
    "en_04_food_numbers": TopicMeta(
        "en_04_food_numbers", "食物饮料与基数词", "词汇与主题", 3, "上册",
        ("eat", "food", "birthday", "how many", "dinner", "numbers", "食物", "数字"),
    ),
    "en_05_pronouns_be_verb": TopicMeta(
        "en_05_pronouns_be_verb", "人称代词与Be动词(am/is/are)", "基础语法", 3, "下册",
        ("am", "is", "are", "he", "she", "it", "they", "be动词", "人称代词"),
    ),
    "en_06_articles_a_an_the": TopicMeta(
        "en_06_articles_a_an_the", "冠词(a/an/the)用法", "基础语法", 3, "上册",
        ("a", "an", "the", "article", "冠词", "元音音素"),
    ),
    "en_07_demonstratives_this_that": TopicMeta(
        "en_07_demonstratives_this_that", "指示代词(this/that/these/those)", "基础语法", 3, "下册",
        ("this", "that", "these", "those", "指示代词"),
    ),
    "en_08_prepositions_place": TopicMeta(
        "en_08_prepositions_place", "方位介词(in/on/under/near/behind)", "语法与句型", 3, "下册",
        ("where", "in", "on", "under", "near", "behind", "classroom", "home", "方位介词"),
    ),
    "en_09_noun_plurals": TopicMeta(
        "en_09_noun_plurals", "可数名词复数与不可数名词", "基础语法", 3, "下册",
        ("pears", "plural", "farm", "clothes", "名词复数", "不可数"),
    ),
    "en_10_do_like_have": TopicMeta(
        "en_10_do_like_have", "一般疑问句(Do you...?)与have/has", "语法与句型", 3, "下册",
        ("do you like", "have", "has", "schoolbag", "friends", "一般疑问句"),
    ),
    "en_11_family_appearance_adj": TopicMeta(
        "en_11_family_appearance_adj", "家庭成员、外貌性格与形容词", "词汇与主题", 4, "上册",
        ("family", "friends", "what's he like", "tall", "short", "quiet", "形容词"),
    ),
    "en_12_time_weather_daily": TopicMeta(
        "en_12_time_weather_daily", "时间表达、天气与日常作息", "交际与表达", 4, "下册",
        ("what time", "weather", "my day", "my school", "时间", "天气", "作息"),
    ),
    "en_13_possessives_whose": TopicMeta(
        "en_13_possessives_whose", "物主代词与Whose所有格", "基础语法", 4, "下册",
        ("whose", "mine", "yours", "his", "hers", "clothes", "物主代词", "所有格"),
    ),
    "en_14_shopping_how_much": TopicMeta(
        "en_14_shopping_how_much", "购物交际与How much/How many", "交际与表达", 4, "下册",
        ("shopping", "how much", "cheap", "expensive", "购物", "价格"),
    ),
    "en_15_modal_can_would": TopicMeta(
        "en_15_modal_can_would", "情态动词(can/would like/should)", "语法与句型", 5, "上册",
        ("can", "would like", "should", "what can you do", "情态动词"),
    ),
    "en_16_there_be_sentence": TopicMeta(
        "en_16_there_be_sentence", "There be存在句与就近原则", "语法与句型", 5, "上册",
        ("there is", "there are", "big bed", "nature park", "there be"),
    ),
    "en_17_days_months_ordinals": TopicMeta(
        "en_17_days_months_ordinals", "星期、月份、季节与序数词日期", "词汇与主题", 5, "上册",
        ("my week", "season", "calendar", "art show", "when", "星期", "月份", "序数词"),
    ),
    "en_18_present_continuous": TopicMeta(
        "en_18_present_continuous", "现在进行时(be + V-ing)", "核心时态", 5, "下册",
        ("work quietly", "ing", "listening", "eating", "现在进行时"),
    ),
    "en_19_directions_transport": TopicMeta(
        "en_19_directions_transport", "问路指路与交通方式表达", "交际与表达", 6, "上册",
        ("get there", "ways to go", "turn left", "by bus", "on foot", "问路", "交通"),
    ),
    "en_20_future_be_going_to": TopicMeta(
        "en_20_future_be_going_to", "一般将来时(be going to / will)", "核心时态", 6, "上册",
        ("weekend plan", "going to", "will", "tomorrow", "一般将来时"),
    ),
    "en_21_present_simple_3sg": TopicMeta(
        "en_21_present_simple_3sg", "一般现在时与第三人称单数", "核心时态", 6, "上册",
        ("pen pal", "what does he do", "likes", "lives", "goes", "第三人称单数", "三单"),
    ),
    "en_22_feelings_advice": TopicMeta(
        "en_22_feelings_advice", "情绪表达与建议句型(should/Don't)", "交际与表达", 6, "上册",
        ("how do you feel", "angry", "afraid", "worried", "take a deep breath", "情绪"),
    ),
    "en_23_comparatives": TopicMeta(
        "en_23_comparatives", "形容词比较级(taller/bigger/heavier)", "语法与句型", 6, "下册",
        ("how tall", "taller", "shorter", "heavier", "than", "比较级"),
    ),
    "en_24_past_simple": TopicMeta(
        "en_24_past_simple", "一般过去时与动词过去式", "核心时态", 6, "下册",
        ("last weekend", "where did you go", "then and now", "did", "went", "一般过去时"),
    ),
}

# 三类英语知识关系边（PREREQ 严格构成 DAG）
PRIMARY_ENGLISH_EDGES: tuple[KnowledgeEdge, ...] = (
    # 1. 前置依赖链：字母拼读 -> 词汇 -> 基础语法 -> 句型 -> 四大时态
    KnowledgeEdge(from_key="en_02_letters_phonics", to_key="en_03_colors_body_animals", relation_type=KnowledgeRelationType.PREREQ, note="字母发音与自然拼读是记单词的基础"),
    KnowledgeEdge(from_key="en_02_letters_phonics", to_key="en_04_food_numbers", relation_type=KnowledgeRelationType.PREREQ, note="先掌握字母拼读再拼写食物和数字词"),
    KnowledgeEdge(from_key="en_02_letters_phonics", to_key="en_06_articles_a_an_the", relation_type=KnowledgeRelationType.PREREQ, note="a/an 取决于首音素是否为元音"),
    KnowledgeEdge(from_key="en_01_greetings_intro", to_key="en_05_pronouns_be_verb", relation_type=KnowledgeRelationType.PREREQ, note="从 I'm / My name is 过渡到完整 Be 动词搭配"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_07_demonstratives_this_that", relation_type=KnowledgeRelationType.PREREQ, note="this/that 配 is，these/those 配 are"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_08_prepositions_place", relation_type=KnowledgeRelationType.PREREQ, note="Where is/are... 句型依赖 Be 动词"),
    KnowledgeEdge(from_key="en_04_food_numbers", to_key="en_09_noun_plurals", relation_type=KnowledgeRelationType.PREREQ, note="数词与数量表达引出可数名词复数"),
    KnowledgeEdge(from_key="en_06_articles_a_an_the", to_key="en_09_noun_plurals", relation_type=KnowledgeRelationType.PREREQ, note="单数加 a/an，复数去 a/an 加 -s/-es"),
    KnowledgeEdge(from_key="en_09_noun_plurals", to_key="en_10_do_like_have", relation_type=KnowledgeRelationType.PREREQ, note="Do you like pears? 常用可数名词复数"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_11_family_appearance_adj", relation_type=KnowledgeRelationType.PREREQ, note="描述外貌性格需熟练用 He/She is + 形容词"),
    KnowledgeEdge(from_key="en_04_food_numbers", to_key="en_12_time_weather_daily", relation_type=KnowledgeRelationType.PREREQ, note="读懂钟点时间需要先掌握基数词"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_13_possessives_whose", relation_type=KnowledgeRelationType.PREREQ, note="物主代词由人称代词主格变形而来"),
    KnowledgeEdge(from_key="en_09_noun_plurals", to_key="en_14_shopping_how_much", relation_type=KnowledgeRelationType.PREREQ, note="购物问价需区分单数 is 与复数 are"),
    KnowledgeEdge(from_key="en_08_prepositions_place", to_key="en_16_there_be_sentence", relation_type=KnowledgeRelationType.PREREQ, note="There is/are 句型常与方位介词短语连用"),
    KnowledgeEdge(from_key="en_09_noun_plurals", to_key="en_16_there_be_sentence", relation_type=KnowledgeRelationType.PREREQ, note="There is/are 的选择取决于名词单复数"),
    KnowledgeEdge(from_key="en_12_time_weather_daily", to_key="en_17_days_months_ordinals", relation_type=KnowledgeRelationType.PREREQ, note="由时刻拓展到星期、月份与序数词日期"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_18_present_continuous", relation_type=KnowledgeRelationType.PREREQ, note="现在进行时结构为 be(am/is/are) + V-ing"),
    KnowledgeEdge(from_key="en_08_prepositions_place", to_key="en_19_directions_transport", relation_type=KnowledgeRelationType.PREREQ, note="问路指路建立在基础方位表达之上"),
    KnowledgeEdge(from_key="en_05_pronouns_be_verb", to_key="en_20_future_be_going_to", relation_type=KnowledgeRelationType.PREREQ, note="be going to + 动词原形依赖 Be 动词"),
    KnowledgeEdge(from_key="en_10_do_like_have", to_key="en_21_present_simple_3sg", relation_type=KnowledgeRelationType.PREREQ, note="从 Do you 升级到 Does he/she 与三单变化"),
    KnowledgeEdge(from_key="en_15_modal_can_would", to_key="en_22_feelings_advice", relation_type=KnowledgeRelationType.PREREQ, note="提建议句型 You should + 动词原形复用情态动词规则"),
    KnowledgeEdge(from_key="en_11_family_appearance_adj", to_key="en_23_comparatives", relation_type=KnowledgeRelationType.PREREQ, note="先掌握基础形容词，再学比较级变形"),
    KnowledgeEdge(from_key="en_21_present_simple_3sg", to_key="en_24_past_simple", relation_type=KnowledgeRelationType.PREREQ, note="先稳固一般现在时动词变化，再过渡到一般过去时"),

    # 2. 横向易混对比
    KnowledgeEdge(from_key="en_06_articles_a_an_the", to_key="en_09_noun_plurals", relation_type=KnowledgeRelationType.CONTRAST, note="易混：a/an 后绝不能加复数，不可数名词不能直接加 a/an 或 -s"),
    KnowledgeEdge(from_key="en_07_demonstratives_this_that", to_key="en_13_possessives_whose", relation_type=KnowledgeRelationType.CONTRAST, note="易混：these/those 指代复数物品 vs mine/yours/his/hers 名词性物主代词"),
    KnowledgeEdge(from_key="en_14_shopping_how_much", to_key="en_04_food_numbers", relation_type=KnowledgeRelationType.CONTRAST, note="易混：How many 问可数数量 vs How much 问价格或不可数数量"),
    KnowledgeEdge(from_key="en_16_there_be_sentence", to_key="en_10_do_like_have", relation_type=KnowledgeRelationType.CONTRAST, note="高频中式错误：There is 表示“某处有”，不能写成 There have"),
    KnowledgeEdge(from_key="en_18_present_continuous", to_key="en_21_present_simple_3sg", relation_type=KnowledgeRelationType.CONTRAST, note="时态对比：现在正在做(be + V-ing) vs 经常/习惯做(三单 V-s)"),
    KnowledgeEdge(from_key="en_20_future_be_going_to", to_key="en_18_present_continuous", relation_type=KnowledgeRelationType.CONTRAST, note="易混：be going to + 动词原形(将来) vs be going to + 地点(正在去)"),
    KnowledgeEdge(from_key="en_24_past_simple", to_key="en_21_present_simple_3sg", relation_type=KnowledgeRelationType.CONTRAST, note="时态对比：did 后动词要打回原形，不能写成 Did you went"),

    # 3. 向上拔高/综合迁移
    KnowledgeEdge(from_key="en_16_there_be_sentence", to_key="en_19_directions_transport", relation_type=KnowledgeRelationType.EXTENSION, note="把房间物品描述迁移为社区地图与路线描述"),
    KnowledgeEdge(from_key="en_18_present_continuous", to_key="en_24_past_simple", relation_type=KnowledgeRelationType.EXTENSION, note="结合多时态完成看图写话与周末日记写作"),
    KnowledgeEdge(from_key="en_23_comparatives", to_key="en_24_past_simple", relation_type=KnowledgeRelationType.EXTENSION, note="Unit 4 Then and now 综合运用过去与现在对比表达"),
)

# 人教版 PEP 小学英语（三年级起点）8 册单元 -> 知识点精准映射表
# 格式：(grade_num, semester, unit_code, unit_title, knowledge_keys)
PEP_UNIT_MAPPINGS: tuple[tuple[int, str, str, str, tuple[str, ...]], ...] = (
    # 三年级上册
    (3, "上册", "Unit 1", "Hello!", ("en_01_greetings_intro", "en_02_letters_phonics")),
    (3, "上册", "Unit 2", "Colours", ("en_03_colors_body_animals", "en_01_greetings_intro", "en_02_letters_phonics")),
    (3, "上册", "Unit 3", "Look at me!", ("en_03_colors_body_animals", "en_02_letters_phonics")),
    (3, "上册", "Recycle 1", "Recycle 1", ("en_01_greetings_intro", "en_02_letters_phonics", "en_03_colors_body_animals")),
    (3, "上册", "Unit 4", "We love animals", ("en_03_colors_body_animals", "en_06_articles_a_an_the")),
    (3, "上册", "Unit 5", "Let's eat!", ("en_04_food_numbers", "en_06_articles_a_an_the")),
    (3, "上册", "Unit 6", "Happy birthday!", ("en_04_food_numbers", "en_01_greetings_intro")),
    (3, "上册", "Recycle 2", "Recycle 2", ("en_03_colors_body_animals", "en_04_food_numbers", "en_06_articles_a_an_the")),
    # 三年级下册
    (3, "下册", "Unit 1", "Welcome back to school!", ("en_05_pronouns_be_verb", "en_01_greetings_intro", "en_02_letters_phonics")),
    (3, "下册", "Unit 2", "My family", ("en_05_pronouns_be_verb", "en_07_demonstratives_this_that")),
    (3, "下册", "Unit 3", "At the zoo", ("en_03_colors_body_animals", "en_05_pronouns_be_verb")),
    (3, "下册", "Recycle 1", "Recycle 1", ("en_05_pronouns_be_verb", "en_07_demonstratives_this_that", "en_03_colors_body_animals")),
    (3, "下册", "Unit 4", "Where is my car?", ("en_08_prepositions_place", "en_05_pronouns_be_verb")),
    (3, "下册", "Unit 5", "Do you like pears?", ("en_10_do_like_have", "en_09_noun_plurals")),
    (3, "下册", "Unit 6", "How many?", ("en_04_food_numbers", "en_09_noun_plurals")),
    (3, "下册", "Recycle 2", "Recycle 2", ("en_08_prepositions_place", "en_09_noun_plurals", "en_10_do_like_have")),
    # 四年级上册
    (4, "上册", "Unit 1", "My classroom", ("en_08_prepositions_place", "en_02_letters_phonics")),
    (4, "上册", "Unit 2", "My schoolbag", ("en_06_articles_a_an_the", "en_09_noun_plurals", "en_10_do_like_have")),
    (4, "上册", "Unit 3", "My friends", ("en_11_family_appearance_adj", "en_05_pronouns_be_verb", "en_10_do_like_have")),
    (4, "上册", "Recycle 1", "Recycle 1", ("en_08_prepositions_place", "en_09_noun_plurals", "en_11_family_appearance_adj")),
    (4, "上册", "Unit 4", "My home", ("en_08_prepositions_place", "en_05_pronouns_be_verb")),
    (4, "上册", "Unit 5", "Dinner's ready", ("en_04_food_numbers", "en_15_modal_can_would")),
    (4, "上册", "Unit 6", "Meet my family!", ("en_11_family_appearance_adj", "en_05_pronouns_be_verb")),
    (4, "上册", "Recycle 2", "Recycle 2", ("en_08_prepositions_place", "en_04_food_numbers", "en_11_family_appearance_adj")),
    # 四年级下册
    (4, "下册", "Unit 1", "My school", ("en_08_prepositions_place", "en_07_demonstratives_this_that", "en_12_time_weather_daily")),
    (4, "下册", "Unit 2", "What time is it?", ("en_12_time_weather_daily", "en_04_food_numbers")),
    (4, "下册", "Unit 3", "Weather", ("en_12_time_weather_daily", "en_15_modal_can_would")),
    (4, "下册", "Recycle 1", "Recycle 1", ("en_12_time_weather_daily", "en_08_prepositions_place")),
    (4, "下册", "Unit 4", "At the farm", ("en_07_demonstratives_this_that", "en_09_noun_plurals")),
    (4, "下册", "Unit 5", "My clothes", ("en_13_possessives_whose", "en_09_noun_plurals")),
    (4, "下册", "Unit 6", "Shopping", ("en_14_shopping_how_much", "en_09_noun_plurals")),
    (4, "下册", "Recycle 2", "Recycle 2", ("en_09_noun_plurals", "en_13_possessives_whose", "en_14_shopping_how_much")),
    # 五年级上册
    (5, "上册", "Unit 1", "What's he like?", ("en_11_family_appearance_adj", "en_05_pronouns_be_verb")),
    (5, "上册", "Unit 2", "My week", ("en_17_days_months_ordinals", "en_10_do_like_have")),
    (5, "上册", "Unit 3", "What would you like?", ("en_15_modal_can_would", "en_04_food_numbers", "en_09_noun_plurals")),
    (5, "上册", "Recycle 1", "Recycle 1", ("en_11_family_appearance_adj", "en_17_days_months_ordinals", "en_15_modal_can_would")),
    (5, "上册", "Unit 4", "What can you do?", ("en_15_modal_can_would",)),
    (5, "上册", "Unit 5", "There is a big bed", ("en_16_there_be_sentence", "en_08_prepositions_place")),
    (5, "上册", "Unit 6", "In a nature park", ("en_16_there_be_sentence", "en_09_noun_plurals")),
    (5, "上册", "Recycle 2", "Recycle 2", ("en_15_modal_can_would", "en_16_there_be_sentence")),
    # 五年级下册
    (5, "下册", "Unit 1", "My day", ("en_12_time_weather_daily", "en_10_do_like_have")),
    (5, "下册", "Unit 2", "My favourite season", ("en_17_days_months_ordinals", "en_12_time_weather_daily")),
    (5, "下册", "Unit 3", "My school calendar", ("en_17_days_months_ordinals",)),
    (5, "下册", "Recycle 1", "Recycle 1", ("en_12_time_weather_daily", "en_17_days_months_ordinals")),
    (5, "下册", "Unit 4", "When is the art show?", ("en_17_days_months_ordinals",)),
    (5, "下册", "Unit 5", "Whose dog is it?", ("en_13_possessives_whose", "en_18_present_continuous")),
    (5, "下册", "Unit 6", "Work quietly!", ("en_18_present_continuous",)),
    (5, "下册", "Recycle 2", "Recycle 2", ("en_17_days_months_ordinals", "en_13_possessives_whose", "en_18_present_continuous")),
    # 六年级上册
    (6, "上册", "Unit 1", "How can I get there?", ("en_19_directions_transport", "en_08_prepositions_place")),
    (6, "上册", "Unit 2", "Ways to go to school", ("en_19_directions_transport", "en_15_modal_can_would")),
    (6, "上册", "Unit 3", "My weekend plan", ("en_20_future_be_going_to",)),
    (6, "上册", "Recycle 1", "Recycle 1", ("en_19_directions_transport", "en_20_future_be_going_to")),
    (6, "上册", "Unit 4", "I have a pen pal", ("en_21_present_simple_3sg",)),
    (6, "上册", "Unit 5", "What does he do?", ("en_21_present_simple_3sg",)),
    (6, "上册", "Unit 6", "How do you feel?", ("en_22_feelings_advice", "en_15_modal_can_would")),
    (6, "上册", "Recycle 2", "Recycle 2", ("en_21_present_simple_3sg", "en_22_feelings_advice")),
    # 六年级下册
    (6, "下册", "Unit 1", "How tall are you?", ("en_23_comparatives", "en_11_family_appearance_adj")),
    (6, "下册", "Unit 2", "Last weekend", ("en_24_past_simple",)),
    (6, "下册", "Unit 3", "Where did you go?", ("en_24_past_simple",)),
    (6, "下册", "Unit 4", "Then and now", ("en_24_past_simple", "en_16_there_be_sentence")),
    (6, "下册", "Recycle", "Mike's happy days", ("en_21_present_simple_3sg", "en_18_present_continuous", "en_20_future_be_going_to", "en_24_past_simple")),
)


ENGLISH_CONCEPT_CARDS: tuple[EnglishConceptCard, ...] = (
    EnglishConceptCard(
        key="en_01_greetings_intro",
        title="问候、道别与自我介绍",
        domain="交际与表达",
        intro_grade=3,
        intro_semester="上册",
        summary="掌握日常打招呼（Hello/Hi/Good morning）、道别（Goodbye/Bye）及询问和介绍姓名（What's your name? / My name's ... / I'm ...）。",
        core_rules=(
            "人名和称呼首字母必须大写，如 Mike、Sarah、Miss White。",
            "I（我）在句子任何位置都要大写；I'm = I am，My name's = My name is。",
            "问句结尾用问号 ?，陈述句结尾用句号 .。",
        ),
        common_mistakes=(
            ("i'm mike.", "首字母和人名要大写，应写为：I'm Mike."),
            ("What your name?", "漏了 Be 动词 is，应写为：What's your name?"),
        ),
        chant="见面问好说 Hello，介绍自己 I'm + 名字；人名与 I 永大写，句尾标点别忘记！",
        example_sentences=("Hello! I'm Sarah.", "What's your name?", "My name's Wu Binbin."),
    ),
    EnglishConceptCard(
        key="en_02_letters_phonics",
        title="26个字母与自然拼读基础",
        domain="语音与拼读",
        intro_grade=3,
        intro_semester="上册",
        summary="熟练认读和书写 26 个英文字母大小写，掌握 5 个元音字母（a, e, i, o, u）在闭音节和开音节中的常见发音规律，做到“见词能读、听音能拼”。",
        core_rules=(
            "5 个元音字母是 a, e, i, o, u，其余 21 个是辅音字母。",
            "CVC 闭音节（辅音+元音+辅音）通常发短元音：cat /æ/、pen /e/、pig /ɪ/、dog /ɒ/、duck /ʌ/。",
            "辅音字母+元音字母+辅音字母+不发音 e（a-e / i-e / o-e / u-e）通常发字母本身音：cake, kite, nose, cute。",
        ),
        common_mistakes=(
            ("把 b 和 d、p 和 q 写反", "记口诀：左手 b 右手 d，合起拳头 bed 像小床。"),
            ("拼写漏元音如 apl 代替 apple", "按音节拆词：ap-ple，每个音节里都藏着元音。"),
        ),
        chant="五个元音 a e i o u，闭音节里发短音，末尾遇到魔法 e，元音立刻读本名！",
        example_sentences=("A is for apple.", "The cat has a red cap.", "I like to make a cake."),
    ),
    EnglishConceptCard(
        key="en_03_colors_body_animals",
        title="颜色、身体部位与动物词汇",
        domain="词汇与主题",
        intro_grade=3,
        intro_semester="上册",
        summary="积累高频颜色词（red, yellow, green, blue...）、身体部位（head, face, ear, eye, nose, mouth...）与常见动物词（cat, dog, duck, panda, elephant...），能在 Look at... / It's... 句型中流利运用。",
        core_rules=(
            "描述物品颜色：It's + 颜色词（如 It's blue.），或 颜色 + 名词（a red apple）。",
            "介绍动物：What's this/that? — It's a duck / an elephant.",
        ),
        common_mistakes=(
            ("It's a elephant.", "elephant 以元音音素 /e/ 开头，应用 an elephant。"),
            ("Look me!", "look 是不及物动词，看某人/某物要加 at：Look at me!"),
        ),
        chant="Look 后面要加 at，颜色放在名词前；听音拼词分音节，动物身体记心间！",
        example_sentences=("I see green.", "Look at my nose!", "It's a cute panda."),
    ),
    EnglishConceptCard(
        key="en_04_food_numbers",
        title="食物饮料与基数词",
        domain="词汇与主题",
        intro_grade=3,
        intro_semester="上册",
        summary="掌握常见食物饮料（bread, juice, egg, milk, cake, rice, water）和基数词 1~20 的听说读写，会用 I'd like some... / Can I have some...? 点餐及 How many...? 问数量。",
        core_rules=(
            "water, milk, juice, bread, rice 是不可数名词，不能直接加 a 或 -s，常用 some + 不可数名词。",
            "13~19 以 -teen 结尾（注意 thirteen, fifteen, eighteen 拼写变化）。",
        ),
        common_mistakes=(
            ("I'd like a water.", "water 不可数，应说 I'd like some water. 或 a glass of water."),
            ("fourteen 写成 forteen / forty 写成 fourty", "14 有 u（fourteen），40 没 u（forty）！"),
        ),
        chant="点餐礼貌说 I'd like some...，水奶面包不可数；十四有 u 四十无，数字拼写要记牢！",
        example_sentences=("I'd like some juice, please.", "Can I have some water?", "How many plates? Five."),
    ),
    EnglishConceptCard(
        key="en_05_pronouns_be_verb",
        title="人称代词与Be动词(am/is/are)",
        domain="基础语法",
        intro_grade=3,
        intro_semester="下册",
        summary="掌握人称代词主格（I, you, he, she, it, we, they）与 Be 动词（am, is, are）的精准搭配，以及否定句和一般疑问句变形。",
        core_rules=(
            "I 用 am，you 用 are；is 跟着 he, she, it；单数名词用 is，复数名词（we/you/they）全用 are。",
            "变否定：在 am/is/are 后直接加 not（isn't / aren't）。",
            "变一般疑问句：把 Am/Is/Are 提到句首并大写。",
        ),
        common_mistakes=(
            ("He are a student.", "he 是第三人称单数，应用 He is a student."),
            ("You is my friend.", "you 永远搭配 are：You are my friend."),
        ),
        chant="我用 am，你用 are，is 跟着他她它；单数 is 复数 are，变问句 Be 往前拉！",
        example_sentences=("I'm from China.", "She is my sister.", "Are they teachers?"),
    ),
    EnglishConceptCard(
        key="en_06_articles_a_an_the",
        title="冠词(a/an/the)用法",
        domain="基础语法",
        intro_grade=3,
        intro_semester="上册",
        summary="正确区分不定冠词 a/an（泛指“一个”）与定冠词 the（特指“这个/那个”或独一无二事物）。",
        core_rules=(
            "a 用在以辅音音素开头的单数可数名词前（a book, a dog, a university）。",
            "an 用在以元音音素开头的单数可数名词前（an apple, an egg, an orange, an umbrella, an hour）。",
            "the 表示双方都知道的特定事物（the blackboard）或世界独一无二事物（the sun）。",
        ),
        common_mistakes=(
            ("a orange / a apple", "orange 和 apple 以元音音素开头，应用 an orange / an apple。"),
            ("an useful book", "useful 首音素是辅音 /j/，应说 a useful book。"),
        ),
        chant="a 和 an 看发音不看字母：元音音素前用 an，辅音音素前用 a，特指别忘加上 the！",
        example_sentences=("I have an English book.", "That is a big elephant.", "Open the door, please."),
    ),
    EnglishConceptCard(
        key="en_07_demonstratives_this_that",
        title="指示代词(this/that/these/those)",
        domain="基础语法",
        intro_grade=3,
        intro_semester="下册",
        summary="按距离（近/远）和数量（单/复）正确选用 this, that, these, those，并掌握对应答句主语。",
        core_rules=(
            "近单 this，远单 that（配 is）；近复 these，远复 those（配 are）。",
            "回答 What's this/that? 用 It's...；回答 What are these/those? 用 They're...。",
        ),
        common_mistakes=(
            ("This are carrots.", "this 是单数，复数近指应说 These are carrots."),
            ("Are these tomatoes? — Yes, these are.", "答句需用人称代词 they：Yes, they are."),
        ),
        chant="近单 this 远单 that，近复 these 远复 those；答句单数换 it，复数统统换成 they！",
        example_sentences=("This is my father.", "What are those?", "They are sheep."),
    ),
    EnglishConceptCard(
        key="en_08_prepositions_place",
        title="方位介词(in/on/under/near/behind)",
        domain="语法与句型",
        intro_grade=3,
        intro_semester="下册",
        summary="熟练运用 in（在里面）、on（在表面上）、under（在下面）、near（在附近）、behind（在后面）、in front of（在前面）、beside（在旁边）描述物品位置。",
        core_rules=(
            "问单数物品位置：Where is the...? — It's in/on/under the...。",
            "问复数物品位置：Where are the...? — They're ...。",
        ),
        common_mistakes=(
            ("It's on the desk under.", "方位介词放在名词短语前面：under the desk。"),
            ("Where is my keys?", "keys 是复数，应用 Where are my keys?"),
        ),
        chant="in 在里面 on 在上，under 藏在正下方；near 附近 behind 后，介词放在名词前！",
        example_sentences=("Where is my pencil box?", "It's under your book.", "The ball is behind the dog."),
    ),
    EnglishConceptCard(
        key="en_09_noun_plurals",
        title="可数名词复数与不可数名词",
        domain="基础语法",
        intro_grade=3,
        intro_semester="下册",
        summary="掌握名词单数变复数的规则变化、小学高频不规则复数，以及不可数名词的用法边界。",
        core_rules=(
            "一般直接加 -s（books, apples）；以 s, x, ch, sh 结尾加 -es（boxes, buses, watches）。",
            "辅音字母 + y 结尾，变 y 为 i 加 -es（strawberries, families）；部分 o 结尾加 -es（tomatoes, potatoes）。",
            "高频不规则复数：sheep → sheep（单复同形）、foot → feet、child → children、man → men。",
        ),
        common_mistakes=(
            ("two sheeps", "sheep 单复数同形，应写 two sheep。"),
            ("three tomatos", "tomato 和 potato 复数加 -es：tomatoes, potatoes。"),
        ),
        chant="一般加 s，s/x/ch/sh 加 es，辅音加 y 变 ies；绵羊 sheep 单复同，西红柿土豆加 es！",
        example_sentences=("I like apples and strawberries.", "How many sheep are there?", "These tomatoes are red."),
    ),
    EnglishConceptCard(
        key="en_10_do_like_have",
        title="一般疑问句(Do you...?)与have/has",
        domain="语法与句型",
        intro_grade=3,
        intro_semester="下册",
        summary="掌握实义动词一般疑问句 Do you...? 及肯定/否定回答，区分主语搭配 have 还是 has。",
        core_rules=(
            "Do you like...? 肯定答 Yes, I do.；否定答 No, I don't.。",
            "I/You/We/They/复数 用 have；He/She/It/单数人名 用 has。",
        ),
        common_mistakes=(
            ("Do you like apples? — Yes, I am.", "Do 开头提问必须用 do 回答：Yes, I do."),
            ("He have big eyes.", "He 是第三人称单数，应用 He has big eyes."),
        ),
        chant="Do 问 Do 答莫串台，I/you/复数都用 have，他她它单数换成 has！",
        example_sentences=("Do you like pears? Yes, I do.", "I have a new schoolbag.", "She has long hair."),
    ),
    EnglishConceptCard(
        key="en_11_family_appearance_adj",
        title="家庭成员、外貌性格与形容词",
        domain="词汇与主题",
        intro_grade=4,
        intro_semester="上册",
        summary="会用形容词（tall, strong, friendly, quiet, kind, strict, polite, hard-working）描述家人与朋友的外貌和性格，区分 What's he like? 与 Who's he?。",
        core_rules=(
            "What's he/she like? 用来询问外貌或性格（He is polite and clever.）。",
            "形容词既可放在 be 动词后（She is quiet.），也可放在名词前（a friendly teacher）。",
        ),
        common_mistakes=(
            ("He is a clever.", "形容词不能单独加 a，必须带名词：He is a clever boy. 或 He is clever."),
            ("What does he like? 用来问性格", "问性格用 What's he like?；What does he like? 是问“他喜欢什么”。"),
        ),
        chant="问性格外貌 What's he like?，Be + 形容词真痛快；前面有 a 后面必跟名词来！",
        example_sentences=("What's your English teacher like?", "She is kind and funny.", "He is tall and strong."),
    ),
    EnglishConceptCard(
        key="en_12_time_weather_daily",
        title="时间表达、天气与日常作息",
        domain="交际与表达",
        intro_grade=4,
        intro_semester="下册",
        summary="掌握问时间（What time is it? / It's 7:30.）、问天气（What's the weather like?）及 It's time to + 动词 / It's time for + 名词 的区别。",
        core_rules=(
            "It's time for + 名词（It's time for lunch / English class.）。",
            "It's time to + 动词原形（It's time to get up / go to school.）。",
            "具体钟点前用介词 at（at 7 o'clock）。",
        ),
        common_mistakes=(
            ("It's time to lunch.", "lunch 是名词，应说 It's time for lunch. 或 It's time to have lunch."),
            ("in 7:00", "具体时刻前必须用 at：at 7:00。"),
        ),
        chant="for 接名词 to 接动，具体钟点前面用 at；问天气用 What's the weather like?！",
        example_sentences=("What time is it? It's 6:30.", "It's time to get up.", "It's sunny and warm in Beijing."),
    ),
    EnglishConceptCard(
        key="en_13_possessives_whose",
        title="物主代词与Whose所有格",
        domain="基础语法",
        intro_grade=4,
        intro_semester="下册",
        summary="区分形容词性物主代词（my, your, his, her, our, their，后必须接名词）与名词性物主代词（mine, yours, his, hers, ours, theirs，后不接名词）及名词所有格（Mike's）。",
        core_rules=(
            "形容词性物主代词 + 名词 = 名词性物主代词（my dog = mine；her coat = hers）。",
            "Whose 用来问“谁的”，Whose coat is this? — It's mine / Mike's.",
        ),
        common_mistakes=(
            ("This book is my.", "句尾后面没有名词，应用名词性物主代词：This book is mine."),
            ("Whose is this dog? 回答 It's Mike.", "表示“迈克的”要加 's：It's Mike's."),
        ),
        chant="有名用形（my book），无名用名（mine）；人名后面加 's，表示“某某的”别丢掉！",
        example_sentences=("Whose pants are those?", "They are your father's.", "The yellow picture is mine."),
    ),
    EnglishConceptCard(
        key="en_14_shopping_how_much",
        title="购物交际与How much/How many",
        domain="交际与表达",
        intro_grade=4,
        intro_semester="下册",
        summary="掌握购物全流程用语（Can I help you? / Can I try them on? / How much is it? / I'll take it.）并严格区分 How much 与 How many。",
        core_rules=(
            "How much is this skirt?（单数） / How much are these shoes?（复数）。",
            "How many + 可数名词复数（问数量）；How much 问价格或不可数名词数量。",
        ),
        common_mistakes=(
            ("How much is these gloves?", "gloves 是复数，应用 How much are these gloves?"),
            ("How many money?", "问多少钱用 How much，不用 How many。"),
        ),
        chant="问价统统 How much，单用 is 来复用 are；How many 专问可数复数有几个！",
        example_sentences=("Can I help you?", "How much is this umbrella?", "They are too expensive."),
    ),
    EnglishConceptCard(
        key="en_15_modal_can_would",
        title="情态动词(can/would like/should)",
        domain="语法与句型",
        intro_grade=5,
        intro_semester="上册",
        summary="掌握情态动词 can（会/能）、should（应该）和 polite 表达 would like（想要）的用法，牢记“情态动词后面动词一律用原形”。",
        core_rules=(
            "can / can't / should 后必须接动词原形，不随主语变三单（He can swim.）。",
            "play + 球类/棋类不加 the（play basketball）；play + the + 西洋乐器（play the pipa / piano）。",
            "would like + 名词 / would like to + 动词原形。",
        ),
        common_mistakes=(
            ("She can swims.", "情态动词 can 后必须用动词原形：She can swim."),
            ("play pipa / play the football", "乐器加 the，球类不加 the：play the pipa / play football。"),
        ),
        chant="情态动词像照妖镜，后面动词现原形；打球不加 the，弹琴乐器要加 the！",
        example_sentences=("What can you do for the party?", "I can play the pipa.", "What would you like to drink?"),
    ),
    EnglishConceptCard(
        key="en_16_there_be_sentence",
        title="There be存在句与就近原则",
        domain="语法与句型",
        intro_grade=5,
        intro_semester="上册",
        summary="熟练运用 There is / There are 描述“某处有某物”，掌握一般疑问句（Is/Are there...?）、some/any 转换和“就近原则”。",
        core_rules=(
            "单数或不可数名词用 There is；复数名词用 There are。",
            "就近原则：多个名词并列时，be 动词只看离它最近的那个名词（There is a pen and two books.）。",
            "肯定句常用 some，变疑问/否定句时 some 通常变 any（Are there any lakes?）。",
        ),
        common_mistakes=(
            ("There have a big bed.", "表示“某处有”只能用 There is/are，绝不能用 There have！"),
            ("Are there some rivers?", "一般疑问句中 some 要改为 any：Are there any rivers?"),
        ),
        chant="某处有物 There be，绝不写 There have；并列看最近，疑否 some 变 any！",
        example_sentences=("There is a big bed in my room.", "There are so many pictures here.", "Are there any tall buildings in the park?"),
    ),
    EnglishConceptCard(
        key="en_17_days_months_ordinals",
        title="星期、月份、季节与序数词日期",
        domain="词汇与主题",
        intro_grade=5,
        intro_semester="上册",
        summary="掌握星期一到日、1~12 月、四季及序数词（1st~31st）的拼写与日期介词搭配（in/on/at）。",
        core_rules=(
            "星期和月份首字母必须大写（Monday, January）。",
            "时间介词口诀：in 年/月/季节（in May, in spring），on 具体某天/星期（on Monday, on April 5th），at 钟点（at 8:00）。",
            "序数词特殊变化：first(1st), second(2nd), third(3rd), fifth(5th), eighth(8th), ninth(9th), twelfth(12th)。",
        ),
        common_mistakes=(
            ("in April 5th", "具体到某一天用 on，不是 in：on April 5th。"),
            ("nineth / fiveth", "九去 e（ninth），五和十二 ve 变 f（fifth, twelfth）。"),
        ),
        chant="in 年月季 on 具体天，at 加在钟点前；一二三特殊记，八去 t 九去 e，ve 要用 f 替！",
        example_sentences=("When is the school trip? It's in October.", "My birthday is on April 4th.", "I like autumn best."),
    ),
    EnglishConceptCard(
        key="en_18_present_continuous",
        title="现在进行时(be + V-ing)",
        domain="核心时态",
        intro_grade=5,
        intro_semester="下册",
        summary="用 be(am/is/are) + 动词-ing 表示“此刻正在进行的动作”，掌握常见时间标志词（now, look, listen）与 V-ing 拼写规则。",
        core_rules=(
            "结构缺一不可：主语 + am/is/are + 动词-ing。",
            "V-ing 变化：一般直接加 -ing；去不发音 e 加 -ing（making, writing）；重读闭音节双写尾字母加 -ing（running, swimming, sitting, shopping）。",
        ),
        common_mistakes=(
            ("He reading a book now.", "丢了 Be 动词 is！应写 He is reading a book now."),
            ("swiming / runing", "重读闭音节要双写尾辅音：swimming / running。"),
        ),
        chant="正在进行两兄弟，Be 和 ing 莫分离；去哑 e、双写尾，Look/Listen/now 是信号灯！",
        example_sentences=("What is the little monkey doing?", "It's playing with its mother.", "They are listening to music."),
    ),
    EnglishConceptCard(
        key="en_19_directions_transport",
        title="问路指路与交通方式表达",
        domain="交际与表达",
        intro_grade=6,
        intro_semester="上册",
        summary="掌握问路（Where is...? / How can I get to...?）、指路（Turn left/right, Go straight）与交通方式（by bus/subway/plane, on foot）。",
        core_rules=(
            "乘交通工具用 by + 交通工具单数且不加冠词（by bus, by bike）；步行固定用 on foot。",
            "get to + 地点名词（get to the hospital），但 get there / get home 不加 to。",
        ),
        common_mistakes=(
            ("by foot / by a bus", "步行固定用 on foot；by 和交通工具之间不加 a/the：by bus。"),
            ("How can I get to there?", "there/here/home 是副词，前面不加 to：get there。"),
        ),
        chant="乘车乘船都用 by，中间莫加 a 和 the；唯独步行用 on foot，get there/home 不加 to！",
        example_sentences=("Turn left at the bookstore.", "I usually come to school on foot.", "Slow down and stop at a yellow light."),
    ),
    EnglishConceptCard(
        key="en_20_future_be_going_to",
        title="一般将来时(be going to / will)",
        domain="核心时态",
        intro_grade=6,
        intro_semester="上册",
        summary="用 be going to + 动词原形 或 will + 动词原形 表达计划、打算或将来要发生的事情（tomorrow, next week, this evening）。",
        core_rules=(
            "be going to 后必须接动词原形（I'm going to visit my grandparents.）。",
            "will 后也接动词原形，且没有人称变化（He will go tomorrow.）。",
        ),
        common_mistakes=(
            ("I'm going to seeing a film.", "be going to 后接动词原形，不是 -ing：see a film。"),
            ("She going to buy a comic book.", "漏了 Be 动词 is：She is going to buy...。"),
        ),
        chant="打算将来怎么说，be going to 加原形；明天、下周、今晚到，Be 动词千万别忘掉！",
        example_sentences=("What are you going to do tomorrow?", "I'm going to see a film.", "We will have a party next week."),
    ),
    EnglishConceptCard(
        key="en_21_present_simple_3sg",
        title="一般现在时与第三人称单数",
        domain="核心时态",
        intro_grade=6,
        intro_semester="上册",
        summary="用一般现在时描述经常性、习惯性动作或客观事实，核心攻克“主语为第三人称单数（he/she/it/单数人名）时动词变三单及助动词用 does”。",
        core_rules=(
            "三单肯定句：动词加 -s/-es（likes, goes, watches, studies, has）。",
            "三单疑问/否定句：请出助动词 does / doesn't，后面的实义动词立刻打回原形！（Does he live in Sydney?）",
        ),
        common_mistakes=(
            ("Does he likes singing?", "does 已经承担了三单，动词必须回原形：Does he like singing?"),
            ("My father go to work by car.", "My father 是三单，应写 goes to work。"),
        ),
        chant="主语三单肯定句，动词尾巴加 s/es；一旦请出 does 帮忙，实义动词立刻回原形！",
        example_sentences=("He lives in Canberra.", "Does she like doing word puzzles?", "What does your father do? He is a pilot."),
    ),
    EnglishConceptCard(
        key="en_22_feelings_advice",
        title="情绪表达与建议句型(should/Don't)",
        domain="交际与表达",
        intro_grade=6,
        intro_semester="上册",
        summary="掌握常见情绪形容词（happy, sad, angry, afraid, worried）与固定搭配（be afraid of / be angry with），学会用 You should... / Don't be... 提建议。",
        core_rules=(
            "be afraid of（害怕……）；be angry with（生某人的气）。",
            "Don't + 动词原形（祈使句否定，如 Don't be sad / Don't worry.）。",
        ),
        common_mistakes=(
            ("Don't sad!", "sad 是形容词，祈使句前要加 be：Don't be sad!"),
            ("She is angry to him.", "生某人的气用 with：be angry with him。"),
        ),
        chant="害怕用 of 生气 with，提建议说 You should + 原形；安慰别人 Don't be + 形容词！",
        example_sentences=("The mice are afraid of the cat.", "You should take a deep breath and count to ten.", "Don't be worried."),
    ),
    EnglishConceptCard(
        key="en_23_comparatives",
        title="形容词比较级(taller/bigger/heavier)",
        domain="语法与句型",
        intro_grade=6,
        intro_semester="下册",
        summary="掌握两者比较句型 A + be + 形容词比较级 + than + B，以及比较级规则变化与少量不规则变化。",
        core_rules=(
            "一般加 -er（taller, shorter）；以 e 结尾加 -r（nicer）；重读闭音节双写尾字母加 -er（bigger, thinner）；辅音+y 变 i 加 -er（heavier, funnier）。",
            "看到标志词 than，前面形容词必须用比较级。",
        ),
        common_mistakes=(
            ("I'm tall than you.", "有 than 必须用比较级：I'm taller than you."),
            ("heavyer / biger", "辅音+y 变 ier（heavier），重读闭音节双写（bigger, thinner）。"),
        ),
        chant="看到 than 用比较级：一般 er，双写 big/thin，辅音 y 变 ier，比较身高体重全搞定！",
        example_sentences=("How tall are you? I'm 1.65 metres.", "You're taller than me.", "My shoes are bigger than yours."),
    ),
    EnglishConceptCard(
        key="en_24_past_simple",
        title="一般过去时与动词过去式",
        domain="核心时态",
        intro_grade=6,
        intro_semester="下册",
        summary="用一般过去时描述过去发生的事情（yesterday, last weekend, before），掌握规则动词 -ed 变化、高频不规则过去式及 did 疑问/否定句。",
        core_rules=(
            "规则变化：直接加 -ed（watched, cleaned, stayed）；去 e 加 -d（liked）；辅音+y 变 ied（studied）；双写加 -ed（stopped）。",
            "小学必背不规则过去式：go→went, do→did, see→saw, eat→ate, buy→bought, take→took, read→read, sleep→slept, have→had, am/is→was, are→were。",
            "疑问/否定句请出 did / didn't，后面动词必须打回原形！（Did you go to Turpan?）",
        ),
        common_mistakes=(
            ("Did you went to the park?", "did 后面动词必须用原形：Did you go to the park?"),
            ("I goed / eated yesterday.", "go 和 eat 是不规则动词，过去式是 went 和 ate。"),
        ),
        chant="过去发生用过去式，规则 ed 不规则单独背；一旦出现 did/didn't，动词立刻回原形！",
        example_sentences=("What did you do last weekend?", "I stayed at home and watched TV.", "Where did you go over the winter holiday?"),
    ),
)

ENGLISH_CONCEPT_CARD_MAP: dict[str, EnglishConceptCard] = {c.key: c for c in ENGLISH_CONCEPT_CARDS}


def _term_rank(grade_num: int, semester: str) -> int:
    return grade_num * 2 + (0 if semester == "上册" else 1)


class PrimaryEnglishKnowledgeMap:
    """小学英语（PEP 3~6 年级）24 课知识图谱、拓扑排序与大纲边界服务。"""

    subject: str = "英语"

    def __init__(
        self,
        topics: dict[str, TopicMeta] | None = None,
        edges: tuple[KnowledgeEdge, ...] | list[KnowledgeEdge] | None = None,
    ) -> None:
        self.topics: dict[str, TopicMeta] = dict(topics or PRIMARY_ENGLISH_TOPICS)
        self.edges: list[KnowledgeEdge] = list(edges if edges is not None else PRIMARY_ENGLISH_EDGES)
        self._topic_order: dict[str, int] = {k: idx for idx, k in enumerate(self.topics.keys())}

        self._prereq_parents: dict[str, list[str]] = {k: [] for k in self.topics}
        self._prereq_children: dict[str, list[str]] = {k: [] for k in self.topics}
        self._contrasts: dict[str, list[str]] = {k: [] for k in self.topics}
        self._extensions: dict[str, list[str]] = {k: [] for k in self.topics}

        for edge in self.edges:
            if edge.relation_type == KnowledgeRelationType.PREREQ:
                self._prereq_parents.setdefault(edge.to_key, []).append(edge.from_key)
                self._prereq_children.setdefault(edge.from_key, []).append(edge.to_key)
            elif edge.relation_type == KnowledgeRelationType.CONTRAST:
                self._contrasts.setdefault(edge.from_key, []).append(edge.to_key)
                self._contrasts.setdefault(edge.to_key, []).append(edge.from_key)
            elif edge.relation_type == KnowledgeRelationType.EXTENSION:
                self._extensions.setdefault(edge.from_key, []).append(edge.to_key)

    def get_topic(self, key: str) -> TopicMeta | None:
        return self.topics.get(key)

    def get_concept_card(self, key: str) -> EnglishConceptCard | None:
        return ENGLISH_CONCEPT_CARD_MAP.get(key)

    def get_all_edges(self) -> list[KnowledgeEdge]:
        return list(self.edges)

    def get_prerequisites(self, key: str, *, recursive: bool = False) -> list[str]:
        """查询某英语知识点的前置依赖。"""
        if not recursive:
            return list(dict.fromkeys(self._prereq_parents.get(key, [])))

        visited: set[str] = set()
        queue = deque(self._prereq_parents.get(key, []))
        while queue:
            cur = queue.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            for parent in self._prereq_parents.get(cur, []):
                if parent not in visited:
                    queue.append(parent)
        return self.topological_weakness_order(list(visited))

    def get_contrasts(self, key: str) -> list[str]:
        return list(dict.fromkeys(self._contrasts.get(key, [])))

    def get_extensions(self, key: str) -> list[str]:
        return list(dict.fromkeys(self._extensions.get(key, [])))

    def topological_weakness_order(
        self,
        weak_keys: list[str],
        *,
        include_missing_prereqs: bool = False,
    ) -> list[str]:
        """对一组英语薄弱知识点做稳定拓扑排序（前置基础优先于后继语法/时态）。"""
        dedup_input = list(dict.fromkeys(k for k in weak_keys if k))
        if not dedup_input:
            return []

        node_set: set[str] = set(dedup_input)
        if include_missing_prereqs:
            stack = list(dedup_input)
            while stack:
                cur = stack.pop()
                for p in self._prereq_parents.get(cur, []):
                    if p not in node_set:
                        node_set.add(p)
                        stack.append(p)

        in_degree: dict[str, int] = {k: 0 for k in node_set}
        adj: dict[str, list[str]] = {k: [] for k in node_set}

        ancestors_cache: dict[str, set[str]] = {}
        for k in node_set:
            anc: set[str] = set()
            q = deque(self._prereq_parents.get(k, []))
            while q:
                p = q.popleft()
                if p not in anc:
                    anc.add(p)
                    q.extend(self._prereq_parents.get(p, []))
            ancestors_cache[k] = anc

        for target in node_set:
            for anc in ancestors_cache[target]:
                if anc in node_set and anc != target:
                    adj[anc].append(target)
                    in_degree[target] += 1

        input_pos = {k: i for i, k in enumerate(dedup_input)}

        def _sort_key(k: str) -> tuple[int, int]:
            return (self._topic_order.get(k, 999), input_pos.get(k, 999))

        ready = sorted([k for k, deg in in_degree.items() if deg == 0], key=_sort_key)
        ordered: list[str] = []
        while ready:
            cur = ready.pop(0)
            ordered.append(cur)
            for nxt in adj[cur]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    ready.append(nxt)
                    ready.sort(key=_sort_key)

        if len(ordered) < len(node_set):
            remaining = sorted([k for k in node_set if k not in ordered], key=_sort_key)
            ordered.extend(remaining)
        return ordered

    def get_grade_allowed_keys(self, grade: str | int, semester: str | None = None) -> list[str]:
        """返回指定小学年级与学期（PEP 三年级起点）大纲允许考查的全部 `en_*` 知识点。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        # PEP 三年级起点：若传入 1/2 年级，按三年级上册启蒙范围返回
        if g_num < 3:
            g_num, sem = 3, "上册"
        limit_rank = _term_rank(g_num, sem)
        allowed = [
            key
            for key, meta in self.topics.items()
            if _term_rank(meta.intro_grade, meta.intro_semester) <= limit_rank
        ]
        for m_grade, m_sem, _, _, keys in PEP_UNIT_MAPPINGS:
            if _term_rank(m_grade, m_sem) <= limit_rank:
                for k in keys:
                    if k in self.topics and k not in allowed:
                        allowed.append(k)
        return sorted(allowed, key=lambda k: self._topic_order.get(k, 999))

    def is_within_grade_syllabus(
        self,
        knowledge_key: str,
        grade: str | int,
        semester: str | None = None,
    ) -> bool:
        return knowledge_key in set(self.get_grade_allowed_keys(grade, semester))

    def list_units_for_term(
        self,
        grade: str | int,
        semester: str | None = None,
    ) -> list[dict[str, object]]:
        """返回指定年级学期 PEP 教材的全部单元清单与挂载知识点。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        if g_num < 3:
            g_num, sem = 3, "上册"
        return [
            {
                "grade_num": m_g,
                "semester": m_s,
                "unit_code": code,
                "unit_title": title,
                "knowledge_keys": list(keys),
            }
            for m_g, m_s, code, title, keys in PEP_UNIT_MAPPINGS
            if m_g == g_num and m_s == sem
        ]

    def map_unit_to_knowledge_keys(
        self,
        grade: str | int,
        semester: str | None,
        unit_title: str,
    ) -> list[str]:
        """将 PEP 单元标题（如 `Unit 1 Hello!` / `Unit 5 There is a big bed`）映射到 `en_*` 知识点。"""
        g_num, sem = normalize_grade_semester(grade, semester)
        if g_num < 3:
            g_num, sem = 3, "上册"
        raw = (unit_title or "").strip()
        if not raw:
            return []
        norm = re.sub(r"[‘’`]", "'", raw).lower()

        matched: list[str] = []
        # 1) 同年级同学期优先匹配 unit_title 或 unit_code
        same_term = [
            (code, title, keys)
            for m_g, m_s, code, title, keys in PEP_UNIT_MAPPINGS
            if m_g == g_num and m_s == sem
        ]
        for code, title, keys in same_term:
            code_low = code.lower()
            title_low = title.lower()
            if title_low in norm or norm in title_low or re.search(rf"\b{re.escape(code_low)}\b", norm):
                for k in keys:
                    if k not in matched:
                        matched.append(k)
        if matched:
            return matched

        # 2) 按关键词兜底匹配（受当前年级大纲上限约束）
        allowed_set = set(self.get_grade_allowed_keys(g_num, sem))
        for key, meta in self.topics.items():
            if key not in allowed_set:
                continue
            if any(kw.lower() in norm for kw in meta.keywords):
                if key not in matched:
                    matched.append(key)
        return matched


_DEFAULT_ENGLISH_KNOWLEDGE_MAP: PrimaryEnglishKnowledgeMap | None = None


def get_default_english_knowledge_map() -> PrimaryEnglishKnowledgeMap:
    """获取默认 24 课小学英语（PEP）知识图谱单例。"""
    global _DEFAULT_ENGLISH_KNOWLEDGE_MAP
    if _DEFAULT_ENGLISH_KNOWLEDGE_MAP is None:
        _DEFAULT_ENGLISH_KNOWLEDGE_MAP = PrimaryEnglishKnowledgeMap()
    return _DEFAULT_ENGLISH_KNOWLEDGE_MAP


def seed_english_concepts_kb(
    kb_dir: str = "data/k12_kb_data",
    *,
    kb_id: str = ENGLISH_CONCEPTS_KB_ID,
    force: bool = False,
) -> dict[str, int]:
    """将 24 篇小学英语核心概念卡以 Markdown 形式幂等导入 `k12_primary_english_concepts` 知识库。"""
    from pathlib import Path
    from langgraph_py.doc_chunking import KnowledgeBaseManager

    cards_dir = Path(kb_dir) / "_english_concept_cards_src"
    cards_dir.mkdir(parents=True, exist_ok=True)
    added = 0
    skipped = 0
    with KnowledgeBaseManager(storage_dir=kb_dir) as kb:
        existing_paths = {
            f.source_path for f in kb.list_files(kb_id=kb_id)
        } if hasattr(kb, "list_files") else set()
        for card in ENGLISH_CONCEPT_CARDS:
            md_path = cards_dir / f"{card.key}.md"
            md_path.write_text(card.to_markdown(), encoding="utf-8")
            if not force and str(md_path.resolve()) in existing_paths:
                skipped += 1
                continue
            report = kb.add_file(kb_id=kb_id, file_path=md_path)
            if report is not None:
                added += 1
    return {"total": len(ENGLISH_CONCEPT_CARDS), "added": added, "skipped": skipped}


def sync_pep_english_textbooks_to_kb(
    *,
    textbook_dir: str = "data/china_textbook/小学/英语/人教版（PEP）（三年级起点）（主编：吴欣）",
    kb_dir: str = "data/k12_kb_data",
    kb_id: str = ENGLISH_TEXTBOOK_KB_ID,
    force: bool = False,
) -> dict[str, object]:
    """将本地人教版 PEP 小学英语 3~6 年级 8 册 PDF 快速按单元结构化写入 `kb_meta.db`（跳过已入库分册）。

    采用 `pypdfium2` 提取原生 PDF 文字层并按 `Unit 1~6 / Recycle 1~2 / Appendix` 自动切片，
    严格对齐 `doc_chunking` 的 `kb_files / kb_documents / kb_chunks` 表结构，
    同时写入精确 `page_no`，使英语讲课、教材原页预览与自动出题 RAG 立即覆盖全 8 册。
    """
    from datetime import datetime, timezone
    import hashlib
    import json
    from pathlib import Path
    import sqlite3

    import pypdfium2 as pdfium

    src_root = Path(textbook_dir)
    meta_db = Path(kb_dir) / "kb_meta.db"
    if not src_root.is_dir():
        return {"error": f"教材目录不存在: {src_root}", "added": 0, "skipped": 0, "books": []}
    if not meta_db.is_file():
        return {"error": f"教材索引库不存在: {meta_db}", "added": 0, "skipped": 0, "books": []}

    grade_map = {"三年级": 3, "四年级": 4, "五年级": 5, "六年级": 6}
    word_to_unit = {
        "one": "Unit 1",
        "two": "Unit 2",
        "three": "Unit 3",
        "four": "Unit 4",
        "five": "Unit 5",
        "six": "Unit 6",
        "1": "Unit 1",
        "2": "Unit 2",
        "3": "Unit 3",
        "4": "Unit 4",
        "5": "Unit 5",
        "6": "Unit 6",
    }
    km = get_default_english_knowledge_map()

    pdfs = sorted(src_root.glob("*.pdf"))
    added_books: list[str] = []
    skipped_books: list[str] = []
    total_docs = 0

    conn = sqlite3.connect(str(meta_db), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")

        existing_ready = {
            str(r["file_name"])
            for r in conn.execute(
                "SELECT file_name FROM kb_files WHERE kb_id = ? AND status = 'ready' AND doc_count > 0",
                (kb_id,),
            ).fetchall()
        }

        for pdf_path in pdfs:
            fname = pdf_path.name
            clean_fn = re.sub(r"[（(][^）)]*起点[）)]", "", fname)
            g_cn = next((k for k in grade_map if k in clean_fn), "")
            sem = "上册" if "上册" in clean_fn else ("下册" if "下册" in clean_fn else "")
            if not g_cn or not sem:
                continue

            # 若同学期教材已处于 ready 状态且未强制刷新，直接跳过（保留已有 Docling 精细索引）
            if not force and any((g_cn in ex and sem in ex) for ex in existing_ready):
                skipped_books.append(fname)
                continue

            g_num = grade_map[g_cn]
            term_units = {
                str(u["unit_code"]).lower(): str(u["unit_title"])
                for u in km.list_units_for_term(g_num, sem)
            }
            book_label = f"英语·{g_cn}{sem}"
            raw_bytes = pdf_path.read_bytes()
            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            file_id = f"f_{hashlib.md5(f'{kb_id}:{pdf_path.resolve()}'.encode('utf-8')).hexdigest()[:12]}"

            pdf_doc = pdfium.PdfDocument(str(pdf_path))
            try:
                page_entries: list[tuple[int, str, str]] = []
                current_unit = "Front Matter"
                for idx in range(len(pdf_doc)):
                    page_no = idx + 1
                    txt = (pdf_doc[idx].get_textpage().get_text_range() or "").replace("\r\n", "\n").strip()
                    if not txt:
                        continue

                    # 跳过目录页的单元名误切，正文从第 6 页开始跟踪单元切换
                    if page_no >= 6:
                        m_u = re.search(r"\bUnit\s+(One|Two|Three|Four|Five|Six|[1-6])\b", txt, re.IGNORECASE)
                        m_r = re.search(r"\bRecycle\s+([12])\b", txt, re.IGNORECASE)
                        m_a = re.search(r"\bAppendix\s*\d*\b|Words\s+in\s+each\s+unit", txt, re.IGNORECASE)
                        if m_a:
                            current_unit = "Appendix & Vocabulary"
                        elif m_r:
                            current_unit = f"Recycle {m_r.group(1)}"
                        elif m_u:
                            u_code = word_to_unit.get(m_u.group(1).lower(), f"Unit {m_u.group(1)}")
                            u_title = term_units.get(u_code.lower(), "")
                            current_unit = f"{u_code} {u_title}".strip() if u_title and u_title != u_code else u_code

                    # 识别本页子栏目（Let's talk / Let's learn / Read and write / Story time 等）
                    sec_m = re.search(
                        r"(Let['’]s\s+(?:talk|learn|spell|check|do|play|sing|chant)|Read\s+and\s+write|Story\s+time|Main\s+scene)",
                        txt,
                        re.IGNORECASE,
                    )
                    sec_label = sec_m.group(1).replace("’", "'") if sec_m else f"Page {page_no}"
                    if page_no < 6:
                        continue
                    page_entries.append((page_no, current_unit, f"{sec_label}\n{txt}"))
            finally:
                pdf_doc.close()

            # 按单元聚合，保持每条卡片 1~2 页、内容充实且带准确页码
            grouped_docs: list[dict[str, object]] = []
            buf_unit = ""
            buf_pages: list[int] = []
            buf_texts: list[str] = []

            def _flush_buf() -> None:
                if not buf_texts:
                    return
                p_start = buf_pages[0]
                p_end = buf_pages[-1]
                sec_tag = f"P{p_start}" if p_start == p_end else f"P{p_start}-P{p_end}"
                grouped_docs.append(
                    {
                        "breadcrumbs": [book_label, buf_unit, sec_tag],
                        "content": "\n\n".join(buf_texts).strip(),
                        "page_no": p_start,
                        "page_end": p_end,
                    }
                )

            for pno, u_name, p_txt in page_entries:
                if u_name != buf_unit or len(buf_texts) >= 2 or sum(len(x) for x in buf_texts) > 1200:
                    _flush_buf()
                    buf_unit = u_name
                    buf_pages = [pno]
                    buf_texts = [p_txt]
                else:
                    buf_pages.append(pno)
                    buf_texts.append(p_txt)
            _flush_buf()

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            with conn:
                conn.execute("DELETE FROM kb_chunks WHERE file_id = ?", (file_id,))
                conn.execute("DELETE FROM kb_documents WHERE file_id = ?", (file_id,))
                conn.execute(
                    """
                    INSERT OR REPLACE INTO kb_files (
                        file_id, kb_id, file_name, file_path, content_hash,
                        status, doc_count, chunk_count, error_msg, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'ready', ?, ?, '', ?)
                    """,
                    (
                        file_id,
                        kb_id,
                        fname,
                        str(pdf_path.resolve()),
                        sha256,
                        len(grouped_docs),
                        len(grouped_docs),
                        now_str,
                    ),
                )
                for idx_d, gdoc in enumerate(grouped_docs, start=1):
                    doc_id = f"{file_id}_doc_{idx_d:04d}"
                    bcs = list(gdoc["breadcrumbs"])  # type: ignore[arg-type]
                    content = str(gdoc["content"])
                    p_no = int(gdoc["page_no"])  # type: ignore[arg-type]
                    doc_payload = {
                        "doc_id": doc_id,
                        "kb_id": kb_id,
                        "file_id": file_id,
                        "source_id": str(pdf_path.resolve()),
                        "node_type": "section",
                        "parent_id": "",
                        "breadcrumbs": bcs,
                        "content": content,
                        "surrounding_context": "",
                        "child_refs": [],
                        "indexable": True,
                        "meta": {"page_no": p_no, "page_end": int(gdoc["page_end"])},  # type: ignore[arg-type]
                        "metadata": {"page_no": p_no, "page_end": int(gdoc["page_end"])},  # type: ignore[arg-type]
                    }
                    conn.execute(
                        """
                        INSERT INTO kb_documents (doc_id, file_id, kb_id, parent_id, node_type, doc_json)
                        VALUES (?, ?, ?, '', 'section', ?)
                        """,
                        (doc_id, file_id, kb_id, json.dumps(doc_payload, ensure_ascii=False)),
                    )
                    chunk_id = f"{doc_id}_chunk_000"
                    path_str = " / ".join(str(x) for x in bcs)
                    conn.execute(
                        """
                        INSERT INTO kb_chunks (
                            chunk_id, kb_id, file_id, doc_id, parent_doc_id, node_type,
                            chunk_index, breadcrumbs_json, index_text, content, referenced_doc_ids_json
                        ) VALUES (?, ?, ?, ?, '', 'section', 0, ?, ?, ?, '[]')
                        """,
                        (
                            chunk_id,
                            kb_id,
                            file_id,
                            doc_id,
                            json.dumps(bcs, ensure_ascii=False),
                            f"[路径] {path_str}\n[类型] 章节\n---\n{content}",
                            content,
                        ),
                    )
            added_books.append(fname)
            total_docs += len(grouped_docs)
    finally:
        conn.close()

    return {
        "kb_id": kb_id,
        "added": len(added_books),
        "skipped": len(skipped_books),
        "total_docs_added": total_docs,
        "added_books": added_books,
        "skipped_books": skipped_books,
    }
