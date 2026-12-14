"""k12_tutor 小学英语（人教版 PEP）易记口诀、自然拼读彩色音块、词族转盘与图像联想记忆工坊。

全部基于纯确定性规则 + 精选小学 PEP 词句口诀库，**0 API 费用、毫秒级响应**，并无缝配合现有 TTS 语音朗读：
1. 自然拼读彩色音块拆解（`build_phonics_segments`）：区分辅音、短元音、元音/辅音字母组合、Magic E 不发音尾音、复合词积木；
2. 单词“记忆钩子”与象形图提示（`build_word_memory_aid`）：攻克 `eye / bed / look / elephant / Wednesday / library` 等易错词；
3. 押韵词族转盘（`WORD_FAMILY_WHEELS`）：拨动首字母一秒带读 5~6 个同族词（如 `-ake`: cake/lake/make/take/bake）；
4. 小学高频语法「3 秒顺口溜」库（`ENGLISH_GRAMMAR_CHANTS`）：12 首覆盖 Be 动词、a/an、复数、介词、There be、三单、时态与比较级；
5. 单元拍手节拍童谣（`build_unit_rhythm_chant`）：把本课核心词编成 4 句双语韵律 Chant，配合前端节拍器 + TTS 跟读！
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

# 常见小学复合词拆分（像搭积木一样记长词）
_COMPOUND_SPLITS: dict[str, tuple[str, str, str]] = {
    "birthday": ("birth", "day", "birth（出生）+ day（日子）= 生日！"),
    "classroom": ("class", "room", "class（班级）+ room（房间）= 教室！"),
    "playground": ("play", "ground", "play（玩耍）+ ground（地面）= 操场！"),
    "watermelon": ("water", "melon", "water（水）+ melon（瓜）= 水分满满的西瓜！"),
    "strawberry": ("straw", "berry", "straw（稻草）+ berry（浆果）= 铺在稻草上长的草莓！"),
    "blackboard": ("black", "board", "black（黑色）+ board（板子）= 黑板！"),
    "schoolbag": ("school", "bag", "school（学校）+ bag（包）= 书包！"),
    "notebook": ("note", "book", "note（笔记）+ book（书）= 笔记本！"),
    "homework": ("home", "work", "home（家）+ work（任务）= 家庭作业！"),
    "breakfast": ("break", "fast", "break（打破）+ fast（禁食）= 早上第一顿早餐！"),
    "weekend": ("week", "end", "week（一周）+ end（末尾）= 周末！"),
    "football": ("foot", "ball", "foot（脚）+ ball（球）= 足球！"),
    "basketball": ("basket", "ball", "basket（篮筐）+ ball（球）= 篮球！"),
    "bedroom": ("bed", "room", "bed（床）+ room（房间）= 卧室！"),
    "bathroom": ("bath", "room", "bath（洗澡）+ room（房间）= 浴室/洗手间！"),
    "afternoon": ("after", "noon", "after（在……之后）+ noon（正午）= 下午！"),
    "goodbye": ("good", "bye", "good（好的）+ bye（再见）= 礼貌说再见！"),
    "supermarket": ("super", "market", "super（超级）+ market（市场）= 超市！"),
    "sunflower": ("sun", "flower", "sun（太阳）+ flower（花）= 向日葵！"),
    "snowman": ("snow", "man", "snow（雪）+ man（人）= 雪人！"),
    "grandpa": ("grand", "pa", "grand（大的/长辈）+ pa（爸爸）= 爷爷/外公！"),
    "grandma": ("grand", "ma", "grand（大的/长辈）+ ma（妈妈）= 奶奶/外婆！"),
    "ice-cream": ("ice", "cream", "ice（冰）+ cream（奶油）= 冰淇淋！"),
    "postcard": ("post", "card", "post（邮寄）+ card（卡片）= 明信片！"),
    "bookstore": ("book", "store", "book（书）+ store（商店）= 书店！"),
    "policeman": ("police", "man", "police（警察）+ man（人）= 男警察！"),
    "postman": ("post", "man", "post（邮寄）+ man（人）= 邮递员！"),
    "fisherman": ("fisher", "man", "fisher（捕鱼人）+ man（人）= 渔民！"),
    "sometimes": ("some", "times", "some（一些）+ times（次数）= 有时！"),
    "everyone": ("every", "one", "every（每一个）+ one（人）= 每个人！"),
}

# 精选高频/易错单词“记忆钩子”与象形图库
_CURATED_WORD_HOOKS: dict[str, tuple[str, str, str]] = {
    # word: (memory_method, memory_hook, pictograph_kind)
    "eye": ("象形图记", "两个 e 像两只圆眼睛，中间的 y 就像高鼻梁，左右对称绝不写错！", "eye"),
    "bed": ("象形图记", "b 像床头、d 像床尾、中间 e 像小枕头，整个词就是一张小床，一眼分清 b 和 d！", "bed"),
    "look": ("象形图记", "中间两个 oo 像两只睁大的眼睛在仔细看（look）！", "look"),
    "book": ("象形图记", "两个 oo 像翻开的两页书，和 look（看）、cook（做饭）是押韵好兄弟！", "book"),
    "moon": ("象形图记", "两个 oo 像两轮圆圆的月亮挂在夜空里！", "moon"),
    "banana": ("拆音顺口溜", "ba-na-na 三拍节奏：一个 ba 带两个 na（爸拿拿香蕉），数清 3 个 a！", "banana"),
    "elephant": ("拆音防漏", "el-e-phant：ph 组合发 /f/ 音！拆成「el + e + ph + ant（蚂蚁）」——大象旁边站只小蚂蚁 ant！", ""),
    "wednesday": ("拆音防漏", "按拼写偷读成 Wed-nes-day（喂-内斯-天），牢记中间隐藏不发音的 d！", ""),
    "february": ("拆音防漏", "拆成 Feb-ru-ary，二月很冷“如（ru）”冰，千万别漏写中间的 r！", ""),
    "library": ("拆音防漏", "拆成 li-bra-ry：图书馆要保持安静，记住后面有两个 r（bra-ry）！", ""),
    "pencil": ("拆音积木", "pen（钢笔）+ cil（刺儿）= 尖尖笔芯的铅笔！", ""),
    "eraser": ("Magic E 家族", "e-ra-ser：首音是元音 /ɪ/，所以必须说 an eraser（绝不说 a eraser）！", ""),
    "ruler": ("自然拼读", "ru-ler：u 发长音 /uː/，尺子是定规矩（rule）的直尺！", ""),
    "crayon": ("自然拼读", "cray-on：ay 组合发 /eɪ/，像 play / day 一样好读！", ""),
    "hello": ("顺口溜", "hel-lo：见到朋友大声说 Hello，双 l 站中间像两个人握手！", ""),
    "orange": ("冠词防错", "or-ange：既表示橙子又表示橙色，元音开头记得配 an orange！", ""),
    "green": ("自然拼读", "gr + ee + n：双 e 微笑发长音 /iː/，草地绿油油！", ""),
    "yellow": ("自然拼读", "yel-low：双 l 站中间，ow 发 /əʊ/ 像 snow / window！", ""),
    "blue": ("自然拼读", "bl + ue：ue 组合发长音 /uː/，蓝天像 glue（胶水）一样粘住白云！", ""),
    "face": ("Magic E 魔法", "f-a-ce：尾 e 不发音施魔法，a 念字母音 /eɪ/，c 见 e 变柔和发 /s/！", ""),
    "nose": ("Magic E 魔法", "n-o-se：尾 e 施魔法让 o 念字母音 /əʊ/，和 rose（玫瑰）押韵！", ""),
    "mouth": ("自然拼读", "m-ou-th：ou 组合发 /aʊ/，th 轻轻咬舌尖吹气！", ""),
    "ear": ("拆音记忆", "e-a-r 就藏在 hear（听见）和 bear（熊）里面：用 ear 去 hear！", ""),
    "duck": ("自然拼读", "d-u-ck：短元音 u 后面跟 ck 发清脆的 /k/，和 truck / luck 同族！", ""),
    "panda": ("拆音记忆", "pan（平底锅）+ da（大）= 圆滚滚像大锅的国宝熊猫！", ""),
    "monkey": ("拆音防错", "mon-key：尾巴藏着一把 key（钥匙），猴子拿钥匙开宝箱！", ""),
    "tiger": ("自然拼读", "ti-ger：i 发长音 /aɪ/，老虎霸气吼一声！", ""),
    "juice": ("拆音防漏", "j-ui-ce：ui 发 /uː/，记住 i 在 u 后面，且果汁不可数哦！", ""),
    "bread": ("自然拼读", "br-ea-d：这里的 ea 发短音 /e/（和 head / red 押韵），面包不可数！", ""),
    "egg": ("冠词防错", "双 g 像两个圆鸡蛋，元音开头一定配 an egg！", ""),
    "milk": ("自然拼读", "m-i-l-k 四个字母一音到底，牛奶是不可数名词（some milk）！", ""),
    "water": ("拆音记忆", "wa-ter：记住 er 结尾常发 /ə/，和 tiger / ruler / sister 一家！", ""),
    "cake": ("Magic E 魔法", "c-a-ke：词尾魔法 e 拉长 a，同族押韵：cake / lake / make / take！", ""),
    "five": ("Magic E 魔法", "f-i-ve：尾 e 不发音，i 念字母音 /aɪ/，五根手指击掌 High five！", ""),
    "eight": ("拆音防漏", "eigh-t：eigh 四个字母合体发 /eɪ/，gh 藏着不发音！", ""),
    "bicycle": ("词根积木", "bi（两个）+ cycle（轮子）= 两轮自行车！", ""),
    "science": ("拆音防漏", "sci-ence：记住开头 sc 组合，c 不发音只读 /s/！", ""),
    "because": ("拆音口诀", "be-cause：切记英语里 because 和 so 是“死对头”，不能同时出现在一句话里！", ""),
    "tomorrow": ("拆音防错", "to-mor-row：记住 1 个 m、2 个 r（像明天太阳升起两道光芒）！", ""),
    "favourite": ("拆音记忆", "fa-vou-rite：来自 favour（喜爱），记住它是“最喜欢的”！", ""),
    "hospital": ("拆音记忆", "hos-pi-tal：拆成三拍读出来，生病看医生去医院！", ""),
    "autumn": ("拆音防漏", "au-tumn：au 发 /ɔː/，词尾 n 像落叶安静藏着不发音！", ""),
    "dinosaur": ("拆音记忆", "di-no-saur：dino（恐怖大）+ saur（蜥蜴）= 恐龙！", ""),
}

# 自然拼读常见字母组合（按长度降序优先匹配）
_PHONICS_DIGRAPHS: tuple[tuple[str, str], ...] = (
    ("eigh", "四字母组合发 /eɪ/（gh 静音）"),
    ("tion", "常见名词尾音 /ʃn/"),
    ("igh", "三字母组合发长音 /aɪ/（gh 静音）"),
    ("ear", "字母组合常发 /ɪə/"),
    ("air", "字母组合常发 /eə/"),
    ("ck", "清脆尾音 /k/"),
    ("sh", "嘘声组合 /ʃ/"),
    ("ch", "火车声组合 /tʃ/"),
    ("th", "轻咬舌尖 /θ/ 或 /ð/"),
    ("ph", "合体发 /f/ 音"),
    ("wh", "疑问词常见组合 /w/"),
    ("ng", "鼻音组合 /ŋ/"),
    ("qu", "q 和 u 永远牵手 /kw/"),
    ("ee", "双 e 微笑发长音 /iː/"),
    ("ea", "元音组合常发 /iː/ 或 /e/"),
    ("oo", "双 o 组合发 /uː/ 或 /ʊ/"),
    ("ou", "元音组合常发 /aʊ/"),
    ("ow", "元音组合发 /əʊ/ 或 /aʊ/"),
    ("ai", "元音组合发 /eɪ/"),
    ("ay", "词尾组合发 /eɪ/"),
    ("oa", "元音组合发 /əʊ/"),
    ("oi", "元音组合发 /ɔɪ/"),
    ("oy", "词尾组合发 /ɔɪ/"),
    ("ue", "元音组合发 /uː/"),
    ("ui", "元音组合发 /uː/"),
    ("au", "元音组合发 /ɔː/"),
    ("aw", "元音组合发 /ɔː/"),
    ("ar", "r 控元音 /ɑː/"),
    ("er", "常见尾音 /ə/"),
    ("ir", "r 控元音 /ɜː/"),
    ("or", "r 控元音 /ɔː/"),
    ("ur", "r 控元音 /ɜː/"),
)

_VOWELS = frozenset("aeiou")
_MAGIC_E_RE = re.compile(r"^[a-z]*[aeiou][bcdfghjklmnpqrstvwxyz]e$")
_MAGIC_E_EXCEPTIONS = frozenset({"have", "give", "live", "love", "come", "some", "done", "gone", "none", "one", "are", "the", "orange", "juice"})


class PhonicsSegment(BaseModel):
    """自然拼读彩色音块单元。"""

    text: str
    kind: str = Field(description="consonant | short_vowel | digraph | magic_e | compound")
    tip: str = ""


class WordMemoryAid(BaseModel):
    """单个英语单词的自然拼读拆块 + 记忆钩子 + 可选象形图标识。"""

    word: str
    memory_method: str
    memory_hook: str
    pictograph_kind: str = ""
    phonics_segments: list[PhonicsSegment] = Field(default_factory=list)


class WordFamilyItem(BaseModel):
    onset: str
    word: str
    meaning_cn: str


class WordFamilyWheel(BaseModel):
    """押韵词族首字母转盘（记 1 个词根带读一串词）。"""

    family_id: str
    rime: str
    sound_hint: str
    chant: str
    items: list[WordFamilyItem] = Field(default_factory=list)


class EnglishGrammarChant(BaseModel):
    """小学 PEP 英语 3 秒语法顺口溜卡片。"""

    chant_id: str
    knowledge_key: str
    title: str
    formula: str
    rhyme_lines: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    pitfall_warning: str = ""
    tts_text: str = ""


class RhythmChantLine(BaseModel):
    en: str
    cn: str
    beats: str = "👏 👏 👏 👏"


class UnitRhythmChant(BaseModel):
    """结合本课核心词生成的 4 句双语拍手说唱 Chant。"""

    title: str
    bpm: int = 92
    lines: list[RhythmChantLine] = Field(default_factory=list)
    full_tts_text: str = ""


WORD_FAMILY_WHEELS: tuple[WordFamilyWheel, ...] = (
    WordFamilyWheel(
        family_id="fam_ake",
        rime="-ake",
        sound_hint="/eɪk/（Magic E 拉长 a）",
        chant="Make a cake by the lake, take a bite and stay awake!",
        items=[
            WordFamilyItem(onset="c", word="cake", meaning_cn="蛋糕"),
            WordFamilyItem(onset="m", word="make", meaning_cn="制作"),
            WordFamilyItem(onset="l", word="lake", meaning_cn="湖泊"),
            WordFamilyItem(onset="t", word="take", meaning_cn="拿走/带走"),
            WordFamilyItem(onset="b", word="bake", meaning_cn="烘焙"),
            WordFamilyItem(onset="w", word="wake", meaning_cn="醒来"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_at",
        rime="-at",
        sound_hint="/æt/（短元音 a 扁嘴）",
        chant="A fat cat in a hat sits on a red mat!",
        items=[
            WordFamilyItem(onset="c", word="cat", meaning_cn="小猫"),
            WordFamilyItem(onset="h", word="hat", meaning_cn="帽子"),
            WordFamilyItem(onset="m", word="mat", meaning_cn="垫子"),
            WordFamilyItem(onset="f", word="fat", meaning_cn="胖胖的"),
            WordFamilyItem(onset="b", word="bat", meaning_cn="球拍/蝙蝠"),
            WordFamilyItem(onset="r", word="rat", meaning_cn="小老鼠"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ook",
        rime="-ook",
        sound_hint="/ʊk/（oo 短音）",
        chant="Look! The cook reads a good book!",
        items=[
            WordFamilyItem(onset="b", word="book", meaning_cn="书本"),
            WordFamilyItem(onset="l", word="look", meaning_cn="看一看"),
            WordFamilyItem(onset="c", word="cook", meaning_cn="厨师/做饭"),
            WordFamilyItem(onset="t", word="took", meaning_cn="拿了(过去式)"),
            WordFamilyItem(onset="h", word="hook", meaning_cn="挂钩"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ed",
        rime="-ed",
        sound_hint="/ed/（短元音 e）",
        chant="A red teddy bear jumps on my bed!",
        items=[
            WordFamilyItem(onset="r", word="red", meaning_cn="红色"),
            WordFamilyItem(onset="b", word="bed", meaning_cn="小床"),
            WordFamilyItem(onset="f", word="fed", meaning_cn="喂食(过去式)"),
            WordFamilyItem(onset="l", word="led", meaning_cn="带领(过去式)"),
            WordFamilyItem(onset="sl", word="sled", meaning_cn="雪橇"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ig",
        rime="-ig",
        sound_hint="/ɪɡ/（短元音 i）",
        chant="A big pink pig likes to dig a wig!",
        items=[
            WordFamilyItem(onset="p", word="pig", meaning_cn="小猪"),
            WordFamilyItem(onset="b", word="big", meaning_cn="大大的"),
            WordFamilyItem(onset="d", word="dig", meaning_cn="挖土"),
            WordFamilyItem(onset="f", word="fig", meaning_cn="无花果"),
            WordFamilyItem(onset="w", word="wig", meaning_cn="假发"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ay",
        rime="-ay",
        sound_hint="/eɪ/（ay 组合在词尾）",
        chant="Let's play all day in sunny May!",
        items=[
            WordFamilyItem(onset="d", word="day", meaning_cn="一天/白天"),
            WordFamilyItem(onset="pl", word="play", meaning_cn="玩耍"),
            WordFamilyItem(onset="s", word="say", meaning_cn="说"),
            WordFamilyItem(onset="M", word="May", meaning_cn="五月"),
            WordFamilyItem(onset="w", word="way", meaning_cn="道路/方式"),
            WordFamilyItem(onset="st", word="stay", meaning_cn="停留"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ee",
        rime="-ee",
        sound_hint="/iː/（双 e 微笑长音）",
        chant="I see three little bees under the green tree!",
        items=[
            WordFamilyItem(onset="s", word="see", meaning_cn="看见"),
            WordFamilyItem(onset="tr", word="tree", meaning_cn="大树"),
            WordFamilyItem(onset="b", word="bee", meaning_cn="蜜蜂"),
            WordFamilyItem(onset="thr", word="three", meaning_cn="数字三"),
            WordFamilyItem(onset="fr", word="free", meaning_cn="空闲/自由"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_uck",
        rime="-uck",
        sound_hint="/ʌk/（短 u + ck）",
        chant="A lucky yellow duck rides on a big truck!",
        items=[
            WordFamilyItem(onset="d", word="duck", meaning_cn="鸭子"),
            WordFamilyItem(onset="tr", word="truck", meaning_cn="卡车"),
            WordFamilyItem(onset="l", word="luck", meaning_cn="好运"),
            WordFamilyItem(onset="b", word="buck", meaning_cn="雄鹿"),
        ],
    ),
    WordFamilyWheel(
        family_id="fam_ight",
        rime="-ight",
        sound_hint="/aɪt/（gh 静音组合）",
        chant="Turn on the bright light at night, everything is right!",
        items=[
            WordFamilyItem(onset="n", word="night", meaning_cn="夜晚"),
            WordFamilyItem(onset="l", word="light", meaning_cn="灯光/轻的"),
            WordFamilyItem(onset="r", word="right", meaning_cn="右边/正确"),
            WordFamilyItem(onset="br", word="bright", meaning_cn="明亮的"),
            WordFamilyItem(onset="fl", word="flight", meaning_cn="航班/飞行"),
        ],
    ),
)

ENGLISH_GRAMMAR_CHANTS: tuple[EnglishGrammarChant, ...] = (
    EnglishGrammarChant(
        chant_id="chant_be_verb",
        knowledge_key="en_09_be_verb",
        title="Be 动词万能歌（am / is / are）",
        formula="I + am ｜ you/复数 + are ｜ he/she/it/单数 + is",
        rhyme_lines=[
            "我(I)用 am，你(you)用 are，",
            "is 连着他(he)、她(she)、它(it)；",
            "单数名词都用 is，复数名词全用 are；",
            "变否定加 not，变疑问往前提！",
        ],
        examples=["I am a student.", "She is happy.", "They are my friends."],
        pitfall_warning="绝不说 I is / You is / They is；缩写时 I'm 的 I 永远大写！",
        tts_text="I am, you are, he is, she is, it is! Singular is, plural are!",
    ),
    EnglishGrammarChant(
        chant_id="chant_articles",
        knowledge_key="en_06_articles_a_an_the",
        title="冠词 a / an 一秒辨别歌",
        formula="辅音音素开头用 a ｜ 元音音素开头用 an",
        rhyme_lines=[
            "a 和 an 都是“一个”，千万别光看字母；",
            "耳朵听见元音头（a/e/i/o/u 音），赶紧请出 an 帮忙；",
            "apple / egg / eraser / elephant，通通牵手 an；",
            "遇到 hour（h 静音）也用 an，university 读 /juː/ 要用 a！",
        ],
        examples=["an apple", "an eraser", "an elephant", "a ruler"],
        pitfall_warning="an elephant / an eraser / an orange 是小学三四年级最高频扣分点！",
        tts_text="An apple, an egg, an eraser, an orange, an elephant! A ruler, a book, a pencil!",
    ),
    EnglishGrammarChant(
        chant_id="chant_magic_e",
        knowledge_key="en_02_letters_phonics",
        title="Magic E 神奇尾音 e 口诀",
        formula="元音 + 辅音 + 不发音 e → 前面元音念字母本音",
        rhyme_lines=[
            "词尾小 e 魔法大，自己安静不说话；",
            "拉着前面元音哥，大声念出字母名；",
            "cap 戴帽变 cape，kit 加 e 飞起 kite；",
            "看尾 e、听长音，背词再也不用死抄写！",
        ],
        examples=["cap → cape", "cake / face / name", "kit → kite / five / nose"],
        pitfall_warning="别忘了把词尾不发音的 e 写出来，漏写 e 读音和词义都会变！",
        tts_text="Magic E is silent, makes the vowel say its name! Cake, face, kite, five, nose!",
    ),
    EnglishGrammarChant(
        chant_id="chant_plurals",
        knowledge_key="en_05_plurals_demonstratives",
        title="名词变复数 4 步顺口溜",
        formula="一般 +s ｜ s/x/ch/sh +es ｜ 辅+y → ies ｜ f/fe → ves",
        rhyme_lines=[
            "名词复数最爱 s，一般直接挂后头；",
            "s、x、ch、sh 尾巴长，统统请出 es 帮（boxes / watches）；",
            "辅音加 y 要变身，去 y 改成 ies（strawberries）；",
            "f / fe 小刀切，变成 ves 别忘掉（leaf → leaves）！",
        ],
        examples=["two books", "three boxes", "many strawberries", "two feet (不规则)"],
        pitfall_warning="不可数名词（water / milk / bread / juice / rice）绝对不能加 s！",
        tts_text="One book, two books! One box, two boxes! One leaf, two leaves!",
    ),
    EnglishGrammarChant(
        chant_id="chant_prepositions",
        knowledge_key="en_13_prepositions_time_place",
        title="时间介词 in / on / at 口诀",
        formula="年月季节用 in ｜ 具体某天/星期用 on ｜ 钟点时刻用 at",
        rhyme_lines=[
            "大范围年月季节用 in（in May / in spring）；",
            "具体某天、星期几，统统站在 on 上面（on Monday / on June 1st）；",
            "具体钟点和小地点，精准打点就用 at（at 7:00 / at home）；",
            "in 大、on 天、at 点，3 秒选对不犯迷糊！",
        ],
        examples=["in spring", "on Monday", "on Children's Day", "at 7:30"],
        pitfall_warning="星期几（Monday~Sunday）首字母必大写，且前面一律用 on 不用 in！",
        tts_text="In May, in spring! On Monday, on Sunday! At seven o'clock, at home!",
    ),
    EnglishGrammarChant(
        chant_id="chant_there_be",
        knowledge_key="en_16_there_be_sentence",
        title="There be 句型“近视眼”口诀",
        formula="There is + 单数/不可数 ｜ There are + 复数（就近原则）",
        rhyme_lines=[
            "There be 表示“某地有”，千万别和 have 混着用；",
            "There be 还是“近视眼”，只看后面第一个词；",
            "单数不可数选 is，复数赶紧换成 are；",
            "否定 some 变 any，疑问 is/are 往前提！",
        ],
        examples=["There is a pen and two books on the desk.", "There are two books and a pen on the desk."],
        pitfall_warning="中式英语头号坑：绝不能说 There have a book！",
        tts_text="There is a pen and two books. There are two books and a pen!",
    ),
    EnglishGrammarChant(
        chant_id="chant_present_3rd",
        knowledge_key="en_19_present_simple_3rd",
        title="一般现在时“三单”现原形口诀",
        formula="he/she/it + 动词s/es ｜ does 一出现，动词现原形",
        rhyme_lines=[
            "主语 he / she / it 或单个人，后面动词要穿 s 衣；",
            "像 likes / watches / goes / studies 别忘变；",
            "助动词 does 是“照妖镜”，疑问否定它一出；",
            "后面动词立刻脱外衣，变回原形别多加 s！",
        ],
        examples=["He likes apples.", "Does he like apples?", "She doesn't watch TV."],
        pitfall_warning="Does he likes... ❌ 错！有了 does 后面必须用原形 like！",
        tts_text="He likes apples. Does he like apples? Yes, he does!",
    ),
    EnglishGrammarChant(
        chant_id="chant_present_cont",
        knowledge_key="en_18_present_continuous",
        title="现在进行时“双胞胎”口诀",
        formula="be (am/is/are) + 动词-ing（缺一不可！）",
        rhyme_lines=[
            "看见 now / look / listen，表示“正在做某事”；",
            "be 和 V-ing 是双胞胎，手拉手来缺一不可；",
            "哑音 e 结尾去 e 加 ing（make → making）；",
            "重读闭音双写尾字母（run → running / swim → swimming）！",
        ],
        examples=["I am reading a book now.", "Look! They are swimming."],
        pitfall_warning="最常见扣分：只写 I reading ❌ 漏了 am，或 swiming ❌ 漏了双写 m！",
        tts_text="I am reading. She is making a cake. They are swimming now!",
    ),
    EnglishGrammarChant(
        chant_id="chant_future",
        knowledge_key="en_20_future_be_going_to",
        title="一般将来时计划歌（be going to）",
        formula="be going to + 动词原形 ｜ will + 动词原形",
        rhyme_lines=[
            "tomorrow / next week 计划将来事，",
            "be going to 后面永远跟动词原形；",
            "be 随主语变 am / is / are，going 永远不用改；",
            "去某地简写直接 be going to + 地点！",
        ],
        examples=["I am going to visit my grandparents tomorrow.", "She is going to the bookstore."],
        pitfall_warning="be going to 后绝不能接动词 ing 或过去式！",
        tts_text="I am going to visit my grandparents tomorrow!",
    ),
    EnglishGrammarChant(
        chant_id="chant_past_simple",
        knowledge_key="en_24_past_simple",
        title="一般过去时“时光机”口诀",
        formula="yesterday / last weekend → 动词过去式 ｜ did 出场现原形",
        rhyme_lines=[
            "yesterday / last weekend 坐上时光机，动词统统变过去；",
            "规则结尾加 ed，不规则常考记心里（go-went / eat-ate / see-saw）；",
            "助动词 did 也是照妖镜，Did you...? / didn't 一出场；",
            "后面动词马上现原形，绝不重复变过去！",
        ],
        examples=["I went to the park yesterday.", "Did you go swimming? No, I didn't."],
        pitfall_warning="Did you went...? ❌ 错！有 did 必须恢复原形 go！",
        tts_text="I went to the park yesterday. Did you go too? Yes, I did!",
    ),
    EnglishGrammarChant(
        chant_id="chant_comparatives",
        knowledge_key="en_23_comparatives",
        title="形容词比较级“比高矮”口诀",
        formula="A + be + 形容词比较级(-er) + than + B",
        rhyme_lines=[
            "两个人比高比胖，than 前面要用比较级；",
            "一般直接加 er（taller / shorter）；",
            "重读闭音双写加（bigger / thinner），辅音加 y 改 ier（heavier）；",
            "多音节太长加 more，good 变 better 记牢它！",
        ],
        examples=["I am taller than you.", "The elephant is heavier than the monkey."],
        pitfall_warning="记住 big → bigger（双写 g）、thin → thinner（双写 n）、heavy → heavier（改 y 为 i）！",
        tts_text="Taller, shorter, bigger, thinner, heavier! An elephant is heavier than a monkey!",
    ),
    EnglishGrammarChant(
        chant_id="chant_pronouns",
        knowledge_key="en_07_pronouns_possessive",
        title="人称代词主格/宾格切换歌",
        formula="动词前用主格（I/he/she/they）｜ 动词/介词后用宾格（me/him/her/them）",
        rhyme_lines=[
            "动作前面站主格，动词介词后面请宾格；",
            "I 变 me，he 变 him，she 变 her；",
            "we 变 us，they 变 them，you 和 it 模样不变；",
            "Show me / Look at him / Let us (Let's) 开口就对！",
        ],
        examples=["Show me your pencil.", "Let's (Let us) play!", "Look at her."],
        pitfall_warning="绝不说 Show I ❌ 或 Look at he ❌，动词和介词后必须用宾格！",
        tts_text="Show me, help him, look at her, play with us, tell them!",
    ),
)

_CHANT_BY_KEY: dict[str, EnglishGrammarChant] = {c.knowledge_key: c for c in ENGLISH_GRAMMAR_CHANTS}


def build_phonics_segments(word: str, phonics_split: str = "") -> list[PhonicsSegment]:
    """将任意英语单词拆解为自然拼读彩色音块（辅音/短元音/组合音/Magic E/复合词）。"""
    clean = (word or "").strip()
    low = clean.lower()
    if not low:
        return []

    # 1) 优先识别复合词积木（如 birthday = birth + day）
    if low in _COMPOUND_SPLITS:
        left, right, tip = _COMPOUND_SPLITS[low]
        return [
            PhonicsSegment(text=left, kind="compound", tip=tip),
            PhonicsSegment(text=right, kind="compound", tip=tip),
        ]

    # 若含空格（短语）按词分段
    if " " in clean:
        return [PhonicsSegment(text=tok, kind="compound", tip="短语意群") for tok in clean.split() if tok]

    # 2) 检测词尾 Magic E（如 cake / face / nose / five）
    has_magic_e = (
        len(low) >= 4
        and low not in _MAGIC_E_EXCEPTIONS
        and bool(_MAGIC_E_RE.match(low))
    )
    body = clean[:-1] if has_magic_e else clean
    body_low = body.lower()

    segs: list[PhonicsSegment] = []
    i = 0
    n = len(body_low)
    while i < n:
        ch = body_low[i]
        if not ch.isalpha():
            segs.append(PhonicsSegment(text=body[i], kind="consonant"))
            i += 1
            continue

        matched_dg: tuple[str, str] | None = None
        for dg, dg_tip in _PHONICS_DIGRAPHS:
            if body_low.startswith(dg, i):
                matched_dg = (dg, dg_tip)
                break
        if matched_dg is not None:
            dg, dg_tip = matched_dg
            segs.append(PhonicsSegment(text=body[i : i + len(dg)], kind="digraph", tip=dg_tip))
            i += len(dg)
            continue

        if ch in _VOWELS:
            tip = "被词尾 Magic E 拉长念字母本音" if (has_magic_e and i == n - 2) else f"短元音 {ch}"
            segs.append(PhonicsSegment(text=body[i], kind="short_vowel", tip=tip))
        else:
            segs.append(PhonicsSegment(text=body[i], kind="consonant", tip=f"辅音 {ch}"))
        i += 1

    if has_magic_e:
        segs.append(
            PhonicsSegment(
                text=clean[-1],
                kind="magic_e",
                tip="Magic E：词尾不发音，施魔法让前面元音念字母本音！",
            )
        )
    return segs


def build_word_memory_aid(word: str, *, meaning_cn: str = "", phonics_split: str = "") -> WordMemoryAid:
    """为任意单词生成“自然拼读彩色音块 + 易记口诀钩子 + 可选象形图标识”。"""
    clean = (word or "").strip()
    low = clean.lower()
    segments = build_phonics_segments(clean, phonics_split=phonics_split)

    if low in _CURATED_WORD_HOOKS:
        method, hook, pic = _CURATED_WORD_HOOKS[low]
        return WordMemoryAid(
            word=clean,
            memory_method=method,
            memory_hook=hook,
            pictograph_kind=pic,
            phonics_segments=segments,
        )

    if low in _COMPOUND_SPLITS:
        _, _, tip = _COMPOUND_SPLITS[low]
        return WordMemoryAid(
            word=clean,
            memory_method="复合词积木",
            memory_hook=tip,
            pictograph_kind="",
            phonics_segments=segments,
        )

    if any(s.kind == "magic_e" for s in segments):
        return WordMemoryAid(
            word=clean,
            memory_method="Magic E 魔法",
            memory_hook=f"词尾 e 安静不发音，把前面元音拉长念字母本音（{phonics_split or clean}）！",
            pictograph_kind="",
            phonics_segments=segments,
        )

    digraphs = [s.text for s in segments if s.kind == "digraph"]
    if digraphs:
        dg_str = " / ".join(dict.fromkeys(digraphs))
        return WordMemoryAid(
            word=clean,
            memory_method="自然拼读组合",
            memory_hook=f"抓住核心组合音「{dg_str}」，按「{phonics_split or clean}」分块拼读一遍就能写出来！",
            pictograph_kind="",
            phonics_segments=segments,
        )

    if phonics_split and "-" in phonics_split:
        parts = [p for p in phonics_split.split("-") if p]
        return WordMemoryAid(
            word=clean,
            memory_method="音节分拍记",
            memory_hook=f"像打节拍一样分成 {len(parts)} 拍念：{ ' · '.join(parts) }（{meaning_cn or clean}）！",
            pictograph_kind="",
            phonics_segments=segments,
        )

    return WordMemoryAid(
        word=clean,
        memory_method="自然拼读",
        memory_hook=f"按每个字母发音直拼 {clean}，读 2 遍再遮住默写 1 遍最牢靠！",
        pictograph_kind="",
        phonics_segments=segments,
    )


def pick_word_families_for_words(words: list[str], *, limit: int = 3) -> list[WordFamilyWheel]:
    """根据本课单词自动匹配最相关的押韵词族转盘（未直接命中时补齐精选启蒙词族）。"""
    low_words = {(w or "").strip().lower() for w in words if (w or "").strip()}
    matched: list[WordFamilyWheel] = []
    for fam in WORD_FAMILY_WHEELS:
        rime_clean = fam.rime.lstrip("-").lower()
        fam_words = {it.word.lower() for it in fam.items}
        if (low_words & fam_words) or any(w.endswith(rime_clean) and len(w) > len(rime_clean) for w in low_words):
            matched.append(fam)
        if len(matched) >= limit:
            break

    if len(matched) < limit:
        for fam in WORD_FAMILY_WHEELS:
            if fam not in matched:
                matched.append(fam)
            if len(matched) >= limit:
                break
    return matched[:limit]


def pick_grammar_chants(knowledge_keys: list[str] | None = None, *, limit: int = 4) -> list[EnglishGrammarChant]:
    """按课节或错题知识点匹配对应 3 秒语法顺口溜；若未传知识点则返回全部顺口溜库。"""
    if not knowledge_keys:
        return list(ENGLISH_GRAMMAR_CHANTS)
    picked: list[EnglishGrammarChant] = []
    seen: set[str] = set()
    for k in knowledge_keys:
        c = _CHANT_BY_KEY.get(k)
        if c and c.chant_id not in seen:
            picked.append(c)
            seen.add(c.chant_id)
    # 总是至少附带最核心的 Be 动词 / 冠词 / Magic E 顺口溜便于查阅
    for default_key in ("en_02_letters_phonics", "en_06_articles_a_an_the", "en_09_be_verb", "en_05_plurals_demonstratives"):
        if len(picked) >= limit:
            break
        c = _CHANT_BY_KEY.get(default_key)
        if c and c.chant_id not in seen:
            picked.append(c)
            seen.add(c.chant_id)
    return picked[:limit]


def build_unit_rhythm_chant(
    words: list[dict[str, str]] | list[Any],
    *,
    unit_title: str = "Unit 1",
) -> UnitRhythmChant:
    """将本课核心词编成 4 句朗朗上口的拍手节拍双语 Chant（搭配前端节拍器 + TTS 跟读）。"""
    pairs: list[tuple[str, str]] = []
    for item in words:
        if isinstance(item, dict):
            w = str(item.get("word") or "").strip()
            cn = str(item.get("meaning_cn") or "").strip()
        else:
            w = str(getattr(item, "word", "") or "").strip()
            cn = str(getattr(item, "meaning_cn", "") or "").strip()
        if w:
            pairs.append((w, cn))

    if not pairs:
        pairs = [("hello", "你好"), ("pencil", "铅笔"), ("book", "书本"), ("ruler", "尺子")]

    while len(pairs) < 4:
        pairs.append(pairs[len(pairs) % len(pairs)])

    (w0, c0), (w1, c1), (w2, c2), (w3, c3) = pairs[:4]
    lines = [
        RhythmChantLine(
            en=f"Clap, clap! {w0.capitalize()}, {w0}! Show me {w0}!",
            cn=f"拍拍手！{c0}、{c0}！快把{c0}指给我！",
            beats="👏 👏 🎵 🎵",
        ),
        RhythmChantLine(
            en=f"Tap, tap! {w1.capitalize()}, {w1}! I like {w1}!",
            cn=f"跺跺脚！{c1}、{c1}！我最喜欢{c1}啦！",
            beats="👟 👟 🎵 🎵",
        ),
        RhythmChantLine(
            en=f"One, two! {w2.capitalize()}, {w2}! Here is {w2}!",
            cn=f"一二拍！{c2}、{c2}！这里就是{c2}呀！",
            beats="👏 👟 🎵 🎵",
        ),
        RhythmChantLine(
            en=f"Yeah, yeah! {w3.capitalize()}, {w3}! Say {w0}, {w1}, {w2}, {w3}!",
            cn=f"耶耶耶！{c3}、{c3}！四个词儿全记住！",
            beats="👏 👏 🙌 ✨",
        ),
    ]
    full_tts = " ".join(ln.en for ln in lines)
    return UnitRhythmChant(
        title=f"🥁 {unit_title} 拍手节奏歌谣（4 拍跟读）",
        bpm=92,
        lines=lines,
        full_tts_text=full_tts,
    )


def get_english_memory_kit(
    *,
    knowledge_keys: list[str] | None = None,
    words: list[str] | None = None,
) -> dict[str, Any]:
    """汇总返回英语易记口诀全集、词族转盘与指定单词的自然拼读助记包。"""
    chants = pick_grammar_chants(knowledge_keys, limit=12 if not knowledge_keys else 6)
    families = pick_word_families_for_words(words or [], limit=len(WORD_FAMILY_WHEELS) if not words else 3)
    word_aids = [build_word_memory_aid(w).model_dump(mode="json") for w in (words or []) if w.strip()]
    return {
        "grammar_chants": [c.model_dump(mode="json") for c in chants],
        "word_families": [f.model_dump(mode="json") for f in families],
        "word_aids": word_aids,
    }
