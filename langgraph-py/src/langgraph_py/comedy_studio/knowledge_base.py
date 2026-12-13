"""`comedy_studio.knowledge_base` — 社会热点素材库 + 反向思维喜剧公式 + 金牌语料库（0 算力 Few-Shot 进化引擎）。

为什么做社会热点脱口秀不需要微调模型权重？
1. **实时+经典热点素材池 (`HOTSPOT_SEEDS` + `fetch_live_hot_topics`)**：
   既有「石油巨头喊亏」「中国汽车疯狂内卷」「高速免费露营」等长尾高共鸣社会/财经选题，
   也支持一键拉取当日公开热榜并自动过滤敏感新闻；
2. **反向思维喜剧公式库 (`COMEDY_ANGLES`)**：
   把顶级脱口秀演员的技巧结构化（反向共情/正话反说、一本正经算大账、行业暗语翻译器、三段式荒诞递进等）；
3. **个人金牌语料库 (`golden_scripts.json`) + 去 AI 味黑名单 + 角色口头禅**：
   用户在 `8094` 改满意的稿子或抖音数据爆了的作品，点一下「⭐ 收藏进金牌库」，
   以后每次写新热点自动按赛道/关键词检索最像的 2 篇范文注入 Prompt —— **越攒越像你自己的毒舌风格！**
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from .compliance import HARD_BLOCK_PATTERNS
from .schemas import (
    DEFAULT_COMEDY_ASSETS_DIR,
    ComedyEpisode,
    ComedyTrack,
    infer_comedy_track,
)

DEFAULT_COMEDY_KB_DIR = DEFAULT_COMEDY_ASSETS_DIR / "kb"


class ComedyAngleFormula(BaseModel):
    """喜剧创作角度 / 抖包袱结构公式。"""

    angle_id: str
    name: str
    tagline: str
    prompt_instruction: str


COMEDY_ANGLES: dict[str, ComedyAngleFormula] = {
    "cross_contrast": ComedyAngleFormula(
        angle_id="cross_contrast",
        name="⚡ 跨界拉踩 · 横向神对比（最辛辣）",
        tagline="拿毫不相干的隔壁行业做降维对比（如2块钱矿泉水赚几百亿 vs 8块钱汽油喊亏），反差直接拉满",
        prompt_instruction=(
            "必须使用【跨界拉踩 / 横向神对比】手法（脱口秀专场最杀的降维打击！）：\n"
            "- 绝不孤立吐槽当前话题！必须在第 2~5 拍里强行拉入 1~2 个『看似毫不相干、但一对比瞬间荒诞炸裂的隔壁行业/日常标杆』：\n"
            "  * 例如聊油价与石油巨头喊亏：立刻横向拉对比『隔壁卖 2 块钱一瓶矿泉水的，一年轻轻松松赚几百个亿干出首富；卖 4 块钱柠檬水的都能满大街开几万家店；您卖 8 块多一升的刚需汽油居然跟我哭穷？！』\n"
            "  * 例如聊中国新能源车卷配置：横向对比『精装样板间房价 vs 车里冰箱彩电大沙发』、『数码手机半年掉价』、『股市追高站岗』；\n"
            "  * 例如聊职场画饼：横向对比『寺庙许愿池』『健身房预付卡』『不保本理财产品』；\n"
            "- 捧哏先试图辩解『那两个行业能一样吗？』，逗哏用更荒诞的跨界算账一刀封喉（如『建议巨头赶紧跨界卖两块钱矿泉水，好歹贴补一下加油站的家用！』）。"
        ),
    ),
    "reverse_thinking": ComedyAngleFormula(
        angle_id="reverse_thinking",
        name="🔄 反向思维 · 荒诞礼赞（含跨界对比）",
        tagline="一本正经替离谱现象“歌功颂德/喊冤洗白” + 横向拉隔壁行业反衬荒谬真相",
        prompt_instruction=(
            "必须使用【高级正话反说 / 荒诞礼赞 + 跨界横向对比】组合手法：\n"
            "- 捧哏绝不能只问『啊？为什么？』，而要一本正经替巨头/老板/离谱规则『洗白辩护』甚至歌功颂德；\n"
            "- 逗哏顺着荒诞前提往上推导，并且【必须至少拉入 1 个隔壁行业的跨界对比】（比如拿『2块钱矿泉水年赚几百亿』反衬『8块钱汽油喊亏』），把商业潜规则翻译成啼笑皆非的『慈善/福报/功勋』；\n"
            "- 越严肃、越客气、越替对方着想，反讽杀伤力就越强！"
        ),
    ),
    "absurd_accounting": ComedyAngleFormula(
        angle_id="absurd_accounting",
        name="🧮 降维算大账（财经/消费刀刀见血）",
        tagline="把宏大叙事和高大上商业话术拉回菜市场算小账，数字一对比当场现原形",
        prompt_instruction=(
            "必须使用【降维算大账】手法：\n"
            "- 把宏观概念、车企参数、景区套票、会员分层拆解成极度扎心的日常算术对比（如把半年降三万的老车主算成『中国汽车工业研发众筹功勋』）；\n"
            "- 善用反用成语与中式熟语（如『降本增笑』『精神股东』『含泪血赚』『消费升级、钱包降级』『买车送爹』），句句带刺但优雅好笑。"
        ),
    ),
    "translator": ComedyAngleFormula(
        angle_id="translator",
        name="🗣️ 黑话剥皮翻译器（职场/行业潜规则）",
        tagline="把冠冕堂皇的官方话术、大厂黑话、商家免责声明一层层剥皮还原成赤裸大实话",
        prompt_instruction=(
            "必须使用【黑话剥皮翻译器】手法：\n"
            "- 捧哏负责用极度官方、体面、冠冕堂皇的腔调念黑话（如『赋能、抓手、闭环、颗粒度、动态调整、优化毕业』）；\n"
            "- 逗哏冷面拆台，用最接地气、最辛辣的一句话剥开画皮，把虚伪感撕得粉碎，并配屏幕梗卡二次暴击。"
        ),
    ),
    "rule_of_three": ComedyAngleFormula(
        angle_id="rule_of_three",
        name="📈 三段式荒诞递进（笑点层层加压）",
        tagline="第一句写实共鸣、第二句加倍荒唐、第三句直插荒诞本质并回扣开头",
        prompt_instruction=(
            "必须使用【三段式递进反转 + 结尾神回扣】手法：\n"
            "- 连续三个层层升级的社会观察：一写实、二荒谬、三荒诞到让人拍案叫绝；\n"
            "- 结尾绝不鸡汤说教，必须用第 1 拍埋下的伏笔做【冷面神回扣】收刀！"
        ),
    ),
}


class SatireLevelSpec(BaseModel):
    """讽刺辛辣度档位配置。"""

    level_id: str
    name: str
    instruction: str


SATIRE_LEVELS: dict[str, SatireLevelSpec] = {
    "spicy": SatireLevelSpec(
        level_id="spicy",
        name="🌶️🌶️ 辛辣反讽 · 呼兰/冷面名嘴风（默认）",
        instruction=(
            "【辛辣反讽标准（必须达到以下犀利度，严禁温和挠痒痒！）】：\n"
            "1. 每一拍必须带『锋利观点 + 文化梗/反用成语/中式人情世故双关』（如：降本增笑、精神股东、善意画饼、含泪血赚、双向奔赴式割韭菜、电子孝子、众筹研发功勋）；\n"
            "2. 拒绝白开水吐槽！对比示范：\n"
            "   ❌ 温和废话：『车企降价太快了，老车主心里肯定不好受。』\n"
            "   ✅ 辛辣反讽：『上半年提车销售喊你尊贵先享车主，下半年新款降三万还白送激光雷达，你瞬间荣升中国汽车工业研发众筹功勋烈士！』\n"
            "3. 捧哏必须当『一本正经的荒诞辩护人』，帮离谱现象强行找高大上借口，给逗哏递足炮弹；\n"
            "4. 结尾严禁任何鸡汤升华（严禁『希望大家理性看待』『互相理解』），必须冷面补刀再甩评论区钓鱼钩子！"
        ),
    ),
    "savage": SatireLevelSpec(
        level_id="savage",
        name="🌶️🌶️🌶️ 极致黑色幽默 · 一针见血毒舌版",
        instruction=(
            "【极致黑色幽默标准（高密度社会洞察 + 降维打击，但绝不脏话、绝不点名真实公司/涉政！）】：\n"
            "1. 像鲁迅式冷幽默 + 顶级脱口秀专场压轴段子：表面极度客气礼貌、甚至替荒诞制度鼓掌，骨子里刀刀戳中阶层/消费/算法/资本逻辑的荒谬本质；\n"
            "2. 每两句话必须有一个让人倒吸一口凉气又笑出声的『神类比』或『荒诞推论』；\n"
            "3. 去掉一切无意义语气垫词，刀刀见骨、字字珠玑，结尾留一句让观众忍不住截图发朋友圈的犀利金句！"
        ),
    ),
    "mild": SatireLevelSpec(
        level_id="mild",
        name="🌶️ 轻松幽默 · 大众合家欢",
        instruction="保持轻松俏皮、自嘲为主的生活化幽默，适合全年龄段观众轻松一笑。",
    ),
}


# 跨界讽刺横向对比弹药库（按赛道自动注入给 AI 编剧，制造一针见血的荒诞反差！）
CROSS_DOMAIN_CONTRASTS: dict[str, list[str]] = {
    ComedyTrack.FINANCE_INDUSTRY.value: [
        "隔壁卖 2 块钱一瓶矿泉水的公司，靠搬运大自然一年轻轻松松赚几百个亿干出首富；卖 4 块钱柠檬水的开遍全国；对比卖 8 块多一升刚需汽油却总喊亏钱",
        "买一套精装房掏空六个钱包，买台中国新能源车十几万把冰箱彩电大沙发零重力座椅全送齐，唯一没送的是『半年不降价保修卡』",
        "以前买合资车加个倒车影像要选装加钱，现在国产车恨不得买车送半套精装房，老车主一夜之间从消费者晋升为『研发众筹功勋』",
        "节假日高速省下 150 块过路费，结果在服务区排队喝咖啡吃泡面花了 200 块，顺便免费参加了 8 小时露天堵车音乐节",
    ],
    ComedyTrack.WORKPLACE.value: [
        "老板画大饼 vs 健身房预付卡/寺庙许愿池：都是先让你虔诚投入，回报全靠来世和明年上市",
        "外卖超时 10 分钟平台赔你准时宝，打工人加班 3 小时老板只赔你一句『年轻人多锻炼』",
        "大厂黑话『降本增效』『向社会输送人才』对比菜市场明码标价：菜贩子至少不会把涨价叫『蔬菜价值赋能』",
    ],
    ComedyTrack.CONSUMER.value: [
        "景区摆渡车 10 公里卖 60 块，换算成每公里单价直接吊打复兴号高铁商务座",
        "视频网站会员套娃（VIP → SVIP → 电视端尊享 VVIP）对比俄罗斯套娃：剥开一层还有一层，剥到最后发现还得看 90 秒广告",
        "38 块钱网红冰美式里冰块占八成，换算下来买的是 30 块钱的固态自来水加 8 块钱的心理安慰",
    ],
    ComedyTrack.TECH_AI.value: [
        "智能客服转人工难度直接吊打 200 元一场的密室逃脱，密室还有 NPC 提示，智能客服只会让你打五星好评",
        "手机刚和朋友聊完脱发，3 分钟后购物软件精准推送假发片：隐私保护像筛子，唯独找客服的时候防得像铜墙铁壁",
    ],
    ComedyTrack.PARENTING.value: [
        "家长群花式夸夸接龙的文学修辞密度，直接吊打晚清奏折与大厂年终述职 PPT",
    ],
    ComedyTrack.SOCIAL.value: [
        "相亲简历里的『情绪稳定、微胖、有潜力』对比房产中介话术『温馨小户型、潜力地段、步行可达地铁』",
    ],
    ComedyTrack.DAILY_LIFE.value: [
        "办年卡健身房全年去洗两次澡，单次洗澡成本 999 元，直接对标五星级温泉私汤",
    ],
}


# 经典长尾高共鸣社会/财经/汽车/民生反向思维选题库（自带真实背景素材，可直接喂给 AI 写稿！）
CLASSIC_HOTSPOT_SEEDS: list[dict[str, Any]] = [
    {
        "id": "oil_giant_loss",
        "topic": "卖2块钱矿泉水都能赚几百亿，卖8块一升汽油怎么还总喊亏？",
        "track": ComedyTrack.FINANCE_INDUSTRY.value,
        "angle": "cross_contrast",
        "material": (
            "背景素材：隔壁某知名瓶装水公司，一瓶矿泉水只卖 2 块钱，一年轻轻松松赚几百个亿、老板都成首富了；街头卖 4 块钱柠檬水的也开出几万家店稳稳赚钱。"
            "反观油价动辄 8 块多一升、全国车主刚需排队加满，隔三差五财报或新闻还说炼油/销售板块承压亏损。"
            "网友神评：『同样是液体，2 块钱的水赚几百亿，8 块钱的油居然喊亏？』『建议石油巨头赶紧跨界卖 2 块钱矿泉水，好歹贴补一下加油站的家用！』『我们每次加满油，加油站不该开发票，该颁爱心车主功德证书！』"
        ),
    },
    {
        "id": "china_ev_competition",
        "topic": "中国新能源汽车卷到飞起：冰箱彩电大沙发全配齐，唯一卷不动的是老车主心态",
        "track": ComedyTrack.FINANCE_INDUSTRY.value,
        "angle": "reverse_thinking",
        "material": (
            "背景素材：中国汽车工业这几年卷出新高度，十几万的车已经配齐激光雷达、零重力座椅、大彩电、车载冰箱甚至能 K 歌露营；"
            "以前合资车加个倒车影像都要选装加钱，现在国产车恨不得买车送半套精装房。但迭代太快，今年刚提车，半年后新款降价 3 万还多送智驾！"
            "反向思路：先狠狠夸中国汽车把配置卷成移动豪宅让外国人看傻眼，再反向调侃早买早享受、晚买享折扣，老车主买的不是车，是给中国汽车工业众筹研发费的功勋纪念章！"
        ),
    },
    {
        "id": "highway_free_camping",
        "topic": "节假日高速免费：到底是省了过路费，还是免费体验8小时露天露营",
        "track": ComedyTrack.FINANCE_INDUSTRY.value,
        "angle": "absurd_accounting",
        "material": (
            "背景素材：每到节假日高速免费，导航地图瞬间红得发紫，本来 3 小时的路程堵成 9 小时，服务区泡面和充电桩排起长龙。"
            "网友热评：『省了 150 块过路费，在服务区买烤肠喝咖啡花了 200，还免费认识了前后三辆车的邻居。』"
            "反向思路：一本正经算账，把高速堵车反讽成『全国最大规模免费社交露营音乐节』。"
        ),
    },
    {
        "id": "scenic_shuttle_bus",
        "topic": "景区门票只要30块，但坐摆渡车加索道够飞一趟周边游",
        "track": ComedyTrack.CONSUMER.value,
        "angle": "absurd_accounting",
        "material": (
            "背景素材：现在很多景区大门修得离景点十几公里远，号称免门票或低价门票，但想进去必须买高价区间摆渡车、观光电梯、索道套票，一趟下来比门票贵五倍。"
            "反向思路：反讽景区这是在用心良苦帮游客锻炼身体——要么腿着走 15 公里练成马拉松选手，要么花钱买个『尊贵短途头等舱体验』。"
        ),
    },
    {
        "id": "ai_customer_service",
        "topic": "永远转不了人工的智能客服",
        "track": ComedyTrack.TECH_AI.value,
        "angle": "reverse_thinking",
        "material": (
            "背景素材：发八遍转人工，智能客服永远让你选 1234 或者先给五星好评；打电话语音提示让你回 APP 找在线客服，形成完美闭环。"
            "网友热评：『智能客服唯一的智能，就是用 AI 消耗掉你的耐心，等你自己气消了问题就自动解决了。』"
        ),
    },
    {
        "id": "boss_pie_translator",
        "topic": "老板画大饼翻译器",
        "track": ComedyTrack.WORKPLACE.value,
        "angle": "translator",
        "material": (
            "背景素材：职场高频话术『公司正在关键爬坡期』『我们都是一家人』『年轻人不要只看眼前工资，要看成长空间』『明年上市配期权』。"
        ),
    },
    {
        "id": "qr_order_follow",
        "topic": "去餐厅吃碗面，扫码点餐前先被迫关注三个公众号和授权手机号",
        "track": ComedyTrack.CONSUMER.value,
        "angle": "rule_of_three",
        "material": (
            "背景素材：进饭店想点一碗 18 块钱的面，桌上没纸质菜单，扫码先跳广告、再要授权手机号、再要注册会员、最后才给你看菜单，吃完饭接下来半年每天收到促销短信。"
        ),
    },
    {
        "id": "friday_meeting_1755",
        "topic": "周五下午五点五十五分通知开会对齐颗粒度",
        "track": ComedyTrack.WORKPLACE.value,
        "angle": "rule_of_three",
        "material": (
            "背景素材：周五 17:55 刚把电脑合上、拉上背包拉链，工作群弹出『大家留一下，花两分钟同步下周重点，对齐一下颗粒度』，结果开到晚上八点半。"
        ),
    },
]

DEFAULT_ANTI_AI_CLICHES: list[str] = [
    "总而言之",
    "综上所述",
    "让我们拭目以待",
    "不可否认的是",
    "这是一把双刃剑",
    "引发了广泛热议",
    "值得我们深思",
    "亲爱的朋友们大家好",
    "欢迎来到本期节目",
    "家人们谁懂啊",
    "真离谱",
    "太坑了",
    "希望大家理性看待",
    "我们要互相理解",
]

DEFAULT_CATCHPHRASES: dict[str, dict[str, list[str]]] = {
    "workplace_human_duo": {
        "roaster": ["咱就是说", "按人话翻译", "好家伙", "我算看透了"],
        "straight_man": ["格局打开嘛", "这叫长期主义", "都是为了赋能你", "别总谈钱太俗气"],
    },
    "pet_talkshow_duo": {
        "roaster": ["你品，你细品", "这逻辑简直是诺贝尔经济学奖级别", "反向一想", "咱得心疼人家呀"],
        "straight_man": ["人家这叫商业模式创新", "那可能是成本太高了呢", "听着居然挺有道理", "我喝口冰美式压压惊"],
    },
    "vinyl_cat_capybara_duo": {
        "roaster": ["笑不活了", "这波属于降本增笑", "高端商战往往如此朴素"],
        "straight_man": ["淡定，先喝口奶茶", "习惯了就好", "情绪稳定就行"],
    },
}


class GoldenScriptRecord(BaseModel):
    """用户收藏的金牌脱口秀训练范例（Few-Shot 风格记忆）。"""

    episode_id: str
    title: str
    topic: str
    track: str
    duo_preset_id: str
    angle: str = "reverse_thinking"
    is_viral: bool = False
    rating_note: str = ""
    saved_at: str = ""
    sample_lines: list[str] = Field(default_factory=list)
    episode_json: dict[str, Any] = Field(default_factory=dict)


class ComedyKnowledgeBase:
    """脱口秀热点素材 + 反向思维公式 + 个人金牌语料库（0 算力 Few-Shot 进化引擎）。"""

    def __init__(self, kb_dir: Path | str = DEFAULT_COMEDY_KB_DIR) -> None:
        self.kb_dir = Path(kb_dir)
        self.golden_file = self.kb_dir / "golden_scripts.json"
        self.cliches_file = self.kb_dir / "anti_ai_cliches.json"
        self.catchphrases_file = self.kb_dir / "catchphrases.json"

    def _ensure_defaults(self) -> None:
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        if not self.cliches_file.exists():
            self.cliches_file.write_text(
                json.dumps(DEFAULT_ANTI_AI_CLICHES, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if not self.catchphrases_file.exists():
            self.catchphrases_file.write_text(
                json.dumps(DEFAULT_CATCHPHRASES, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def get_anti_ai_cliches(self) -> list[str]:
        self._ensure_defaults()
        try:
            data = json.loads(self.cliches_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x).strip() for x in data if str(x).strip()]
        except Exception:
            pass
        return list(DEFAULT_ANTI_AI_CLICHES)

    def get_catchphrases(self, duo_preset_id: str) -> dict[str, list[str]]:
        self._ensure_defaults()
        try:
            data = json.loads(self.catchphrases_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and duo_preset_id in data:
                return data[duo_preset_id]
        except Exception:
            pass
        return DEFAULT_CATCHPHRASES.get(duo_preset_id, DEFAULT_CATCHPHRASES["pet_talkshow_duo"])

    def list_golden_scripts(self) -> list[GoldenScriptRecord]:
        if not self.golden_file.exists():
            return []
        try:
            raw = json.loads(self.golden_file.read_text(encoding="utf-8"))
            return [GoldenScriptRecord.model_validate(item) for item in (raw or [])]
        except Exception:
            return []

    def save_golden_episode(
        self,
        episode: ComedyEpisode,
        *,
        angle: str = "reverse_thinking",
        rating_note: str = "",
        is_viral: bool = False,
    ) -> GoldenScriptRecord:
        """将你满意的脱口秀剧本（或抖音爆款）存入金牌训练库，后续写新热点自动仿写此风格。"""
        self._ensure_defaults()
        items = self.list_golden_scripts()
        rec = GoldenScriptRecord(
            episode_id=episode.episode_id,
            title=episode.title,
            topic=episode.topic,
            track=episode.track.value,
            duo_preset_id=episode.duo_preset_id.value,
            angle=angle or "reverse_thinking",
            is_viral=bool(is_viral),
            rating_note=rating_note.strip(),
            saved_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            sample_lines=[f"[{b.speaker_name}/{b.kind.value}] {b.line}" for b in episode.beats[:8]],
            episode_json=episode.model_dump(mode="json"),
        )
        # 同 episode_id 覆盖更新，最新的排在最前面
        items = [it for it in items if it.episode_id != rec.episode_id]
        items.insert(0, rec)
        self.golden_file.write_text(
            json.dumps([it.model_dump(mode="json") for it in items], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return rec

    def retrieve_few_shot_examples(
        self,
        topic: str,
        *,
        track: ComedyTrack | str,
        top_k: int = 2,
    ) -> list[GoldenScriptRecord]:
        """按『爆款星标 + 同赛道匹配 + 关键词重合度』自动挑选最适合参考的金牌范文。"""
        items = self.list_golden_scripts()
        if not items:
            return []
        track_val = track.value if isinstance(track, ComedyTrack) else str(track)
        topic_chars = {ch for ch in (topic or "") if "\u4e00" <= ch <= "\u9fff"}

        def _score(rec: GoldenScriptRecord) -> tuple[int, int, int]:
            viral_bonus = 1 if rec.is_viral else 0
            same_track = 1 if rec.track == track_val else 0
            rec_chars = {ch for ch in (rec.topic + rec.title) if "\u4e00" <= ch <= "\u9fff"}
            overlap = len(topic_chars & rec_chars)
            return (viral_bonus * 3 + same_track * 2 + min(overlap, 6), viral_bonus, overlap)

        ranked = sorted(items, key=_score, reverse=True)
        return ranked[: max(1, int(top_k))]

    def build_style_training_prompt_block(
        self,
        topic: str,
        *,
        track: ComedyTrack | str,
        duo_preset_id: str,
        angle: str = "reverse_thinking",
        satire_level: str = "spicy",
        background_material: str = "",
    ) -> str:
        """拼装注入给编剧 LLM 的『辛辣讽刺心法 + 喜剧公式 + 热点喂料 + 金牌 Few-Shot 记忆 + 去 AI 味规则』上下文块。"""
        formula = COMEDY_ANGLES.get(angle) or COMEDY_ANGLES["reverse_thinking"]
        spice = SATIRE_LEVELS.get((satire_level or "spicy").strip().lower()) or SATIRE_LEVELS["spicy"]
        cliches = self.get_anti_ai_cliches()
        catch = self.get_catchphrases(duo_preset_id)
        examples = self.retrieve_few_shot_examples(topic, track=track, top_k=2)
        track_val = track.value if isinstance(track, ComedyTrack) else str(track)
        contrasts = CROSS_DOMAIN_CONTRASTS.get(track_val) or CROSS_DOMAIN_CONTRASTS[ComedyTrack.FINANCE_INDUSTRY.value]

        parts: list[str] = [
            f"【指定讽刺辛辣度：{spice.name}】\n{spice.instruction}",
            f"【指定喜剧结构公式：{formula.name}】\n{formula.prompt_instruction}",
            (
                "【跨界拉踩 / 横向对比弹药库（务必巧妙关联 1~2 个跨行业对比，用数字或商业反差把讽刺感拉满！）】\n"
                + "\n".join(f"- {c}" for c in contrasts[:3])
            ),
            (
                "【角色人设与口头禅（捧哏负责一本正经替荒诞辩护，逗哏负责冷面补刀拆台）】\n"
                f"- 逗哏常用语：{' / '.join(catch.get('roaster', []))}\n"
                f"- 捧哏常用语：{' / '.join(catch.get('straight_man', []))}"
            ),
            f"【绝对禁止出现的 AI 腔、鸡汤废话与水词】\n严禁出现：{'、'.join(cliches)}",
        ]
        if background_material.strip():
            parts.append(
                "【真实热点事实与网友槽点素材（必须紧扣其中的具体数字、细节或反转来写，不要空洞泛泛而谈）】\n"
                + background_material.strip()[:1600]
            )
        if examples:
            ex_lines = ["【账号金牌高分范文参考（请学习其节奏、反差感与毒舌分寸，不要照抄原句）】"]
            for idx, ex in enumerate(examples, start=1):
                tag = "🔥爆款" if ex.is_viral else "⭐金牌"
                ex_lines.append(f"范例 {idx}（{tag} · {ex.title}）：")
                ex_lines.extend(f"  {ln}" for ln in ex.sample_lines[:6])
            parts.append("\n".join(ex_lines))
        return "\n\n".join(parts)


# 实时热榜抓取过滤词（避开政治、灾难事故、暴力案件、明星绯闻隐私等不适合作喜剧的内容）
_LIVE_HOTSPOT_SKIP_RE = re.compile(
    r"(习近平|总理|人大|政协|两会|台独|台湾当局|美军|以军|俄乌|战争|空难|地震|遇难|身亡|坠楼|谋杀|强奸|涉毒|警方通报|刑事拘留|讣告)"
)


def fetch_live_hot_topics(*, limit: int = 8, timeout_sec: float = 6.0) -> list[dict[str, Any]]:
    """拉取当日公开热榜并自动筛出适合『反向思维/民生搞笑』的安全社会热点（断网自动回退经典选题库）。"""
    import httpx

    live_items: list[dict[str, Any]] = []
    # 尝试拉取百度实时热搜公开页面/接口（无需 API Key，不走代理或走默认直连均可）
    try:
        resp = httpx.get(
            "https://top.baidu.com/api/board?platform=wise&tab=realtime",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=timeout_sec,
            follow_redirects=True,
        )
        if resp.status_code == 200:
            cards = (((resp.json() or {}).get("data") or {}).get("cards") or [])
            content_list = (cards[0].get("content") or []) if cards else []
            for row in content_list:
                word = str(row.get("word") or row.get("query") or "").strip()
                desc = str(row.get("desc") or "").strip()
                if not word or len(word) < 4:
                    continue
                if _LIVE_HOTSPOT_SKIP_RE.search(word + " " + desc):
                    continue
                if any(p.search(word + " " + desc) for p in HARD_BLOCK_PATTERNS):
                    continue
                tr = infer_comedy_track(word + " " + desc)
                live_items.append(
                    {
                        "id": f"live_{len(live_items) + 1}",
                        "source": "🔥 今日热榜",
                        "topic": word,
                        "track": tr.value,
                        "angle": "reverse_thinking",
                        "material": (
                            f"今日实时热点：{word}。{desc}" if desc else f"今日实时热点：{word}。"
                        ) + " 请用反向思维、大众共鸣与幽默比喻进行安全调侃。",
                    }
                )
                if len(live_items) >= max(1, int(limit)):
                    break
    except Exception:
        pass

    # 无论实时热榜抓到多少，始终附带经典长尾高共鸣社会/财经/汽车热点种子
    classic = [
        {**item, "source": "🎯 经典高共鸣"}
        for item in CLASSIC_HOTSPOT_SEEDS
    ]
    return live_items + classic
