"""`comedy_studio.schemas` — 脱口秀/社会讽刺双人一捧一逗核心数据模型与预设 IP 路由。

已拍板的默认双人 IP 路由规则：
- 职场赛道（`workplace`）→ **方案 A `workplace_human_duo`**：微丧清醒打工人小王（逗哏） × 画大饼笑面经理老张（捧哏）
- 其他所有赛道（消费/科技/社交/育儿/日常）→ **方案 B `pet_talkshow_duo`**：毒舌眼镜柴犬老柴（逗哏） × 冰美式懵圈橘猫大橘（捧哏）
- 可选扩展皮肤 → **方案 C `vinyl_cat_capybara_duo`**：酷拽墨镜黑猫 × 情绪稳定水豚卡皮巴拉
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_COMEDY_ASSETS_DIR = Path("data/comedy_studio_assets")
DEFAULT_COMEDY_HOSTS_DIR = DEFAULT_COMEDY_ASSETS_DIR / "hosts"


class ComedyTrack(str, Enum):
    """7 大高共鸣安全社会讽刺/搞笑赛道。"""

    WORKPLACE = "workplace"
    FINANCE_INDUSTRY = "finance_industry"
    CONSUMER = "consumer"
    TECH_AI = "tech_ai"
    SOCIAL = "social"
    PARENTING = "parenting"
    DAILY_LIFE = "daily_life"


TRACK_LABELS: dict[ComedyTrack, str] = {
    ComedyTrack.WORKPLACE: "💼 职场打工人（方案 A · 小王 × 老张）",
    ComedyTrack.FINANCE_INDUSTRY: "📊 财经民生与行业反讽（方案 B · 老柴 × 大橘）",
    ComedyTrack.CONSUMER: "🛒 消费与商家套路（方案 B · 老柴 × 大橘）",
    ComedyTrack.TECH_AI: "🤖 科技与 AI 荒诞（方案 B · 老柴 × 大橘）",
    ComedyTrack.SOCIAL: "💬 社交与婚恋名场面（方案 B · 老柴 × 大橘）",
    ComedyTrack.PARENTING: "📚 育儿与家长群内卷（方案 B · 老柴 × 大橘）",
    ComedyTrack.DAILY_LIFE: "☕ 当代生活自嘲（方案 B · 老柴 × 大橘）",
}


class DuoPresetId(str, Enum):
    """内置双人一捧一逗 IP 皮肤。"""

    WORKPLACE_HUMAN_DUO = "workplace_human_duo"  # 方案 A：职场皮克斯 3D 小人
    PET_TALKSHOW_DUO = "pet_talkshow_duo"  # 方案 B：拟人萌宠皮克斯 3D（柴犬 × 橘猫）
    VINYL_CAT_CAPYBARA_DUO = "vinyl_cat_capybara_duo"  # 方案 C：潮玩粘土（黑猫 × 水豚）


class ComedySfxTag(str, Enum):
    """综艺/脱口秀卡点灵魂音效枚举。"""

    NONE = "none"
    RIMSHOT = "rimshot"  # 咚哧（经典甩包袱）
    VINE_BOOM = "vine_boom"  # 震惊重低音（反转/扎心真相）
    CROW = "crow"  # 乌鸦飞过/冷场（无语尴尬）
    LAUGH = "laugh"  # 观众笑声/欢呼（大包袱）
    RECORD_SCRATCH = "record_scratch"  # 唱片刹车打断（神转折）
    BLEEP = "bleep"  # 哔声消音（假装骂人搞笑效果）
    DING = "ding"  # 叮（灵光一现/翻译器出结果）
    WHOOSH = "whoosh"  # 快速切镜转场


class MotionClipSlot(str, Enum):
    """5 个可无限复用的 9:16 舞台循环动作槽位（一次生成，日更 0 Flow 积分）。"""

    IDLE_BANTER = "idle_banter"  # 双人对口自然铺垫
    ROAST_ZOOM = "roast_zoom"  # 逗哏凑近镜头挑眉甩包袱
    DEADPAN_SHRUG = "deadpan_shrug"  # 捧哏懵圈摊手/无辜接梗
    AWKWARD_FREEZE = "awkward_freeze"  # 冷场石化/翻白眼特写
    MIC_DROP_OUTRO = "mic_drop_outro"  # 反转金句帅气收尾


class AudienceReactionType(str, Enum):
    """4 种台下观众席反打互动类型（支持 0 积分 3D 前排剪影+弹幕雨，或 Gemini Flow 电影级切镜）。"""

    NONE = "none"
    LAUGH = "laugh"  # 全场爆笑拍大腿/笑翻天
    SHOCK = "shock"  # 全场目瞪口呆/奶茶差点喷出
    CONFUSED = "confused"  # 全场安静眨眼满头问号
    CHEER = "cheer"  # 全场起立鼓掌竖大拇指欢呼


class BeatKind(str, Enum):
    """脱口秀 5 段式节拍类型。"""

    HOOK = "hook"  # 0~3s 黄金钩子
    SETUP = "setup"  # 痛点还原铺垫
    ESCALATION = "escalation"  # 荒诞递进加码
    PUNCHLINE = "punchline"  # 反转爆梗甩包袱
    CALLBACK = "callback"  # 神回扣 + 评论区互动收尾


class HostRole(BaseModel):
    """双人组中的单个角色设定（逗哏或捧哏）。"""

    speaker_id: Literal["roaster", "straight_man"]
    display_name: str
    role_label: str = Field(description="逗哏 / 捧哏")
    tts_voice: str = Field(description="复用 k12_tutor.tts 音色键，如 boy / narrator / gentle_teacher")
    visual_desc_en: str = Field(description="英文固定外貌锁定描述（供 Google Flow 保持人物一致性）")
    badge_color: str = "#facc15"


class HostDuoPreset(BaseModel):
    """双人一捧一逗固定主持 IP 档案。"""

    preset_id: DuoPresetId
    name: str
    short_code: Literal["A", "B", "C"]
    tagline: str
    reference_image_path: str
    stage_backdrop_en: str
    visual_style_prefix_en: str
    roaster: HostRole
    straight_man: HostRole
    default_tracks: list[ComedyTrack] = Field(default_factory=list)


HOST_DUO_PRESETS: dict[DuoPresetId, HostDuoPreset] = {
    DuoPresetId.WORKPLACE_HUMAN_DUO: HostDuoPreset(
        preset_id=DuoPresetId.WORKPLACE_HUMAN_DUO,
        name="方案 A · 职场双人组（小王 × 老张）",
        short_code="A",
        tagline="微丧清醒打工人 × 爱画金光大饼笑面经理 · 职场讽刺专属",
        reference_image_path=str(DEFAULT_COMEDY_HOSTS_DIR / "duo_workplace_a.jpg"),
        stage_backdrop_en="modern bright glass office mixed with warm stand-up comedy spotlights, vertical 9:16 framing",
        visual_style_prefix_en=(
            "High-end Pixar and Disney 3D CGI animated comedy duo, crisp stylized facial expressions, "
            "cinematic studio spotlights, rich cloth and skin textures, vertical 9:16 portrait composition"
        ),
        roaster=HostRole(
            speaker_id="roaster",
            display_name="打工人小王",
            role_label="逗哏 · 吐槽担当",
            tts_voice="kid_boy",
            visual_desc_en=(
                "cute young Chinese office worker guy in his late 20s with messy black hair, slight dark circles, "
                "grey hoodie with a blue office lanyard badge, holding a black microphone, wry sarcastic side-eye"
            ),
            badge_color="#38bdf8",
        ),
        straight_man=HostRole(
            speaker_id="straight_man",
            display_name="画饼经理老张",
            role_label="捧哏 · 笑面老板",
            tts_voice="narrator",
            visual_desc_en=(
                "slightly chubby cheerful middle-aged Chinese manager in a navy suit, patterned tie, and gold-rimmed glasses, "
                "slicked-back hair, huge exaggerated toothy grin giving thumbs-up"
            ),
            badge_color="#f59e0b",
        ),
        default_tracks=[ComedyTrack.WORKPLACE],
    ),
    DuoPresetId.PET_TALKSHOW_DUO: HostDuoPreset(
        preset_id=DuoPresetId.PET_TALKSHOW_DUO,
        name="方案 B · 拟人萌宠双人组（老柴 × 大橘）",
        short_code="B",
        tagline="毒舌黑框眼镜柴犬 × 懵圈冰美式大橘猫 · 社会/消费/AI/生活全赛道默认",
        reference_image_path=str(DEFAULT_COMEDY_HOSTS_DIR / "duo_pets_b.jpg"),
        stage_backdrop_en="cozy warm-lit brick-wall stand-up comedy club stage with string lights and two vintage desk mics, vertical 9:16 framing",
        visual_style_prefix_en=(
            "High-end Pixar 3D CGI anthropomorphic animal comedy duo, ultra-detailed soft fur and fabric micro-textures, "
            "warm amber comedy club spotlights, expressive cartoon faces, vertical 9:16 portrait composition"
        ),
        roaster=HostRole(
            speaker_id="roaster",
            display_name="毒舌老柴",
            role_label="逗哏 · 犀利开麦",
            tts_voice="kid_boy",
            visual_desc_en=(
                "witty anthropomorphic Shiba Inu dog wearing thick black-rimmed glasses and a red-and-navy plaid shirt, "
                "leaning toward a vintage microphone with raised eyebrow and cheeky smirk"
            ),
            badge_color="#fb923c",
        ),
        straight_man=HostRole(
            speaker_id="straight_man",
            display_name="懵圈大橘",
            role_label="捧哏 · 冰美式接梗",
            tts_voice="narrator",
            visual_desc_en=(
                "chubby anthropomorphic orange tabby cat wearing a white shirt, slightly crooked navy tie, and charcoal blazer, "
                "holding an iced coffee cup with wide innocent confused eyes and shrugging paw"
            ),
            badge_color="#facc15",
        ),
        default_tracks=[
            ComedyTrack.FINANCE_INDUSTRY,
            ComedyTrack.CONSUMER,
            ComedyTrack.TECH_AI,
            ComedyTrack.SOCIAL,
            ComedyTrack.PARENTING,
            ComedyTrack.DAILY_LIFE,
        ],
    ),
    DuoPresetId.VINYL_CAT_CAPYBARA_DUO: HostDuoPreset(
        preset_id=DuoPresetId.VINYL_CAT_CAPYBARA_DUO,
        name="方案 C · 潮玩粘土双人组（酷黑猫 × 水豚）",
        short_code="C",
        tagline="墨镜毒舌酷黑猫 × 头顶橘子喝奶茶佛系水豚 · 可选冷幽默扩展皮肤",
        reference_image_path=str(DEFAULT_COMEDY_HOSTS_DIR / "duo_vinyl_c.jpg"),
        stage_backdrop_en="cozy brick comedy club desk with glowing neon rings and miniature vintage mics, vertical 9:16 framing",
        visual_style_prefix_en=(
            "Pop Mart designer toy and tactile matte vinyl 3D clay stop-motion comedy duo, "
            "cozy neon comedy club lighting, charming miniature props, vertical 9:16 portrait composition"
        ),
        roaster=HostRole(
            speaker_id="roaster",
            display_name="酷拽黑猫",
            role_label="逗哏 · 火力输出",
            tts_voice="kid_boy",
            visual_desc_en="sleek matte-vinyl black cat wearing cool dark sunglasses and a black streetwear hoodie gesturing enthusiastically",
            badge_color="#a78bfa",
        ),
        straight_man=HostRole(
            speaker_id="straight_man",
            display_name="佛系水豚",
            role_label="捧哏 · 情绪稳定",
            tts_voice="narrator",
            visual_desc_en="ultra-calm chubby capybara in a crisp white office shirt and loose tie with a tangerine on its head sipping boba tea",
            badge_color="#34d399",
        ),
        default_tracks=[],
    ),
}


def get_host_duo_preset(preset_id: DuoPresetId | str | None) -> HostDuoPreset:
    """按 ID 或简称（A/B/C）查找双人主持 IP 档案，默认返回方案 B。"""
    if isinstance(preset_id, DuoPresetId):
        return HOST_DUO_PRESETS[preset_id]
    raw = (preset_id or "").strip().lower()
    if raw in ("a", "workplace", "workplace_human_duo", "human"):
        return HOST_DUO_PRESETS[DuoPresetId.WORKPLACE_HUMAN_DUO]
    if raw in ("c", "vinyl", "vinyl_cat_capybara_duo", "capybara"):
        return HOST_DUO_PRESETS[DuoPresetId.VINYL_CAT_CAPYBARA_DUO]
    return HOST_DUO_PRESETS[DuoPresetId.PET_TALKSHOW_DUO]


def auto_select_duo_for_track(track: ComedyTrack | str) -> HostDuoPreset:
    """按已拍板规则自动路由主持 IP：职场用方案 A，其他赛道一律用方案 B。"""
    try:
        t = track if isinstance(track, ComedyTrack) else ComedyTrack(str(track).strip().lower())
    except ValueError:
        t = ComedyTrack.DAILY_LIFE
    if t == ComedyTrack.WORKPLACE:
        return HOST_DUO_PRESETS[DuoPresetId.WORKPLACE_HUMAN_DUO]
    return HOST_DUO_PRESETS[DuoPresetId.PET_TALKSHOW_DUO]


def infer_comedy_track(topic: str) -> ComedyTrack:
    """根据用户输入的一句话主题自动判断所属讽刺赛道（决定自动切方案 A 还是方案 B）。"""
    text = (topic or "").strip()
    # 优先识别财经/行业/能源/汽车大主题，避免提到“某公司/某老板成首富”时误判成职场赛道
    finance_kw = (
        "中石化", "中石油", "石油", "油价", "汽油", "加油", "亏钱", "喊亏", "不赚钱", "财报", "亏损",
        "矿泉水", "几百亿", "首富", "中国汽车", "新能源", "电车", "车企", "降价", "背刺", "智驾",
        "充电桩", "高速免费", "股市", "大A", "房价", "房贷", "物业", "银行", "利率", "物价", "通胀", "经济",
    )
    if any(k.lower() in text.lower() for k in finance_kw):
        return ComedyTrack.FINANCE_INDUSTRY

    workplace_kw = (
        "职场", "加班", "画饼", "大饼", "工资", "薪资", "涨薪", "裁员", "周报", "开会",
        "打工人", "同事", "领导", "HR", "面试", "KPI", "OKR", "年终奖", "考勤", "打卡", "摸鱼",
        "团建", "汇报", "PPT", "工位", "辞职", "上班", "下班", "老板画", "老板让", "老板说",
    )
    if any(k.lower() in text.lower() for k in workplace_kw):
        return ComedyTrack.WORKPLACE

    tech_kw = (
        "AI", "人工智能", "智能客服", "转人工", "大数据", "杀熟", "算法", "手机", "广告", "APP",
        "弹窗", "会员广告", "机器人", "自动驾驶", "智能家电", "验证码", "密码", "科技", "扫码",
    )
    if any(k.lower() in text.lower() for k in tech_kw):
        return ComedyTrack.TECH_AI

    consumer_kw = (
        "消费", "商家", "套路", "咖啡", "冰块", "奶茶", "会员", "VIP", "SVIP", "满减", "外卖",
        "刺客", "涨价", "预制菜", "直播间", "购物", "退货", "健身房", "办卡", "理发", "景区",
    )
    if any(k.lower() in text.lower() for k in consumer_kw):
        return ComedyTrack.CONSUMER

    parenting_kw = (
        "家长群", "育儿", "孩子", "辅导作业", "作业", "兴趣班", "补课", "老师", "娃", "接龙",
        "亲子", "学校", "考试", "宝妈", "带娃",
    )
    if any(k.lower() in text.lower() for k in parenting_kw):
        return ComedyTrack.PARENTING

    social_kw = (
        "相亲", "婚恋", "结婚", "份子钱", "朋友圈", "亲戚", "催婚", "恋爱", "社交", "社恐",
        "聚会", "酒局", "借钱", "搭子", "邻居",
    )
    if any(k.lower() in text.lower() for k in social_kw):
        return ComedyTrack.SOCIAL

    return ComedyTrack.DAILY_LIFE


class ComedyBeat(BaseModel):
    """脱口秀单个快节奏笑点节拍（通常 3~6 秒，一捧一逗交替推进）。"""

    beat_id: str
    seq_no: int = Field(ge=1)
    kind: BeatKind = BeatKind.SETUP
    speaker_id: Literal["roaster", "straight_man"] = "roaster"
    speaker_name: str = ""
    tts_voice: str = "kid_boy"
    line: str = Field(description="口语化爆梗台词（建议 12~38 字，一气呵成）")
    highlight_words: list[str] = Field(default_factory=list, description="综艺大字高亮弹跳关键词（1~3 个）")
    callout_card: str = Field(default="", description="可选弹出的大字梗卡/翻译条，如『画饼翻译：共克时艰 = 暂不涨薪』")
    sfx: ComedySfxTag = ComedySfxTag.NONE
    sfx_timing: Literal["start", "end"] = "end"
    motion_slot: MotionClipSlot = MotionClipSlot.IDLE_BANTER
    camera_fx: Literal["none", "zoom_punch", "shake", "slow_zoom", "flash_cut"] = "none"
    audience_reaction: AudienceReactionType = AudienceReactionType.NONE
    audience_danmaku: list[str] = Field(default_factory=list, description="该拍触发的台下观众弹幕/起哄气泡（1~3条）")
    scene_prompt_en: str = Field(default="", description="精装 Flow 3D 情景模式用的英文镜头词")
    audio_duration_ms: int = Field(default=3800, ge=800, le=60000)
    audio_path: str = ""
    audio_url: str = ""
    clip_asset_key: str = ""


class ComplianceReport(BaseModel):
    """社会讽刺安全脱敏审查报告。"""

    passed: bool = True
    risk_level: Literal["safe", "rewritten", "blocked"] = "safe"
    flagged_terms: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    rewritten_count: int = 0


class ComedyDouyinCopy(BaseModel):
    """抖音/视频号脱口秀爆款发布文案与热评钩子。"""

    title: str
    description: str
    hashtags: list[str] = Field(default_factory=list)
    cover_headline: str = ""
    cover_subheadline: str = ""
    comment_bait: str = Field(default="", description="置顶评论区引导互动问题")
    ai_disclosure: str = "本视频由 AI 辅助创作（内容含 AI 生成画面与配音），发布时请勾选平台「AI 生成内容」声明。"


class ComedyVoiceStyle(BaseModel):
    """脱口秀表演声线组合（仅模拟喜剧/播音/唠嗑表演腔调，不克隆真人声纹）。"""

    style_id: str
    name: str
    tagline: str
    roaster_voice: str
    straight_man_voice: str


VOICE_STYLE_PRESETS: dict[str, ComedyVoiceStyle] = {
    "deadpan_host": ComedyVoiceStyle(
        style_id="deadpan_host",
        name="🎙️ 冷面幽默名嘴反讽腔（默认）",
        tagline="慢条斯理、一本正经冷幽默反讽（财经/油价/汽车/社会热点绝配）",
        roaster_voice="comedy_deadpan_host",
        straight_man_voice="comedy_deadpan_sidekick",
    ),
    "news_satire": ComedyVoiceStyle(
        style_id="news_satire",
        name="📺 庄重播音腔 · 一本正经胡说八道",
        tagline="字正腔圆新闻播报腔读荒诞吐槽，最强反差笑果",
        roaster_voice="comedy_anchor_serious",
        straight_man_voice="comedy_anchor_sidekick",
    ),
    "dongbei_sketch": ComedyVoiceStyle(
        style_id="dongbei_sketch",
        name="🥟 东北喜剧唠嗑 · 幽默大爷 × 爽朗大姐",
        tagline="小品式松弛笑意、重音抖包袱、反问语气拉满",
        roaster_voice="comedy_dongbei_uncle",
        straight_man_voice="comedy_dongbei_auntie",
    ),
    "standup_duo": ComedyVoiceStyle(
        style_id="standup_duo",
        name="🎭 毒舌脱口秀 · 相声捧逗快嘴腔",
        tagline="逗哏语速轻快带坏笑，捧哏憨萌懵圈接梗",
        roaster_voice="comedy_roaster_fast",
        straight_man_voice="comedy_shrug_sidekick",
    ),
}


def get_voice_style_preset(style_id: str | None) -> ComedyVoiceStyle:
    key = (style_id or "deadpan_host").strip().lower()
    return VOICE_STYLE_PRESETS.get(key) or VOICE_STYLE_PRESETS["deadpan_host"]


class ComedyEpisode(BaseModel):
    """一部完整的双人一捧一逗脱口秀/社会讽刺短视频剧本。"""

    episode_id: str
    topic: str
    title: str
    track: ComedyTrack = ComedyTrack.WORKPLACE
    duo_preset_id: DuoPresetId = DuoPresetId.WORKPLACE_HUMAN_DUO
    duo_name: str = ""
    voice_style: str = "deadpan_host"
    aspect_ratio: Literal["9:16", "16:9"] = "9:16"
    fps: int = 30
    bgm_mood: Literal["comedy_jazzy", "office_quirky", "satire_funk", "none"] = "comedy_jazzy"
    beats: list[ComedyBeat] = Field(default_factory=list)
    compliance: ComplianceReport = Field(default_factory=ComplianceReport)
    douyin_copy: ComedyDouyinCopy
    generated_by: str = "preset"

    @property
    def total_duration_ms(self) -> int:
        return sum(max(1200, int(b.audio_duration_ms)) for b in self.beats)

    @property
    def total_duration_sec(self) -> float:
        return round(self.total_duration_ms / 1000.0, 2)


def apply_voice_style_to_episode(episode: ComedyEpisode, voice_style: str | None) -> ComedyEpisode:
    """将指定脱口秀表演声线风格应用到整集每一拍的逗哏/捧哏音色。"""
    ep = episode.model_copy(deep=True)
    vs = get_voice_style_preset(voice_style or ep.voice_style)
    ep.voice_style = vs.style_id
    for b in ep.beats:
        b.tts_voice = vs.roaster_voice if b.speaker_id == "roaster" else vs.straight_man_voice
    return ep


def estimate_comedy_beat_ms(line: str, *, sfx: ComedySfxTag = ComedySfxTag.NONE) -> int:
    """按脱口秀快语速（约 205ms/字 + 甩包袱停顿）估算单拍时长（毫秒）。"""
    clean = "".join(ch for ch in (line or "") if not ch.isspace())
    base = max(2000, min(11000, int(len(clean) * 205) + 550))
    if sfx in (ComedySfxTag.RIMSHOT, ComedySfxTag.VINE_BOOM, ComedySfxTag.CROW, ComedySfxTag.LAUGH):
        base += 450
    return base
