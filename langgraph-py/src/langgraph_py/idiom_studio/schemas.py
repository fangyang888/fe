"""`idiom_studio.schemas` — 历史名人成语由来工坊核心数据模型、国风画风、主讲人 IP 与音效预设。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
import hashlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_IDIOM_ASSETS_DIR = Path("data/idiom_studio_assets")
DEFAULT_IDIOM_EPISODES_DIR = DEFAULT_IDIOM_ASSETS_DIR / "episodes"
DEFAULT_IDIOM_HOSTS_DIR = DEFAULT_IDIOM_ASSETS_DIR / "hosts"
DEFAULT_IDIOM_HOST_CLIPS_DIR = DEFAULT_IDIOM_ASSETS_DIR / "host_clips"
DEFAULT_IDIOM_CLIPS_DIR = DEFAULT_IDIOM_ASSETS_DIR / "clips"
DEFAULT_IDIOM_SFX_DIR = DEFAULT_IDIOM_ASSETS_DIR / "sfx"
DEFAULT_IDIOM_BGM_DIR = DEFAULT_IDIOM_ASSETS_DIR / "bgm"
DEFAULT_IDIOM_PUBLISH_DIR = DEFAULT_IDIOM_ASSETS_DIR / "publish"


class IdiomCategory(str, Enum):
    """四大全年龄通吃「历史名人成语由来」垂类。"""

    BATTLE_GLORY = "battle_glory"         # 名将燃战与绝境翻盘
    WIT_STRATEGY = "wit_strategy"         # 智者奇谋与顶级情商
    LITERARY_TALENT = "literary_talent"   # 文豪名士与风流逸事
    GROWTH_VIRTUE = "growth_virtue"       # 逆袭成长与格局胸怀


IDIOM_CATEGORY_LABELS: dict[str, str] = {
    IdiomCategory.BATTLE_GLORY.value: "⚔️ 名将燃战与绝境翻盘",
    IdiomCategory.WIT_STRATEGY.value: "🪶 智者奇谋与顶级情商",
    IdiomCategory.LITERARY_TALENT.value: "🖋️ 文豪名士与风流逸事",
    IdiomCategory.GROWTH_VIRTUE.value: "🔥 逆袭成长与格局胸怀",
}


class IdiomHostPersonaId(str, Enum):
    """三套全年龄向国风历史主讲人 IP。"""

    SCHOLAR_QING = "host_a_scholar_qing"       # 方案 A：青衫讲史先生（全题材默认主力）
    STORYTELLER_ZHU = "host_b_storyteller_zhu" # 方案 B：朱袍说书名家（战争燃向主力）
    CURATOR_DANQING = "host_c_curator_danqing" # 方案 C：丹青藏书阁主（文豪逸事/考据主力）


class IdiomHostActionSlot(str, Enum):
    """主讲人 4 个通用可复用电影动作槽位（一次生成，同 IP 剧集 0 积分永久复用）。"""

    HOOK_OPEN = "hook_open"           # 0-4s 抛钩开场（抬眸直视镜头/醒木轻拍/展卷）
    STORY_TELL = "story_tell"         # 娓娓道来讲述（手势舒展、微倾身代入）
    CLIMAX_ACCENT = "climax_accent"   # 高潮强调转折（眼神骤亮、挥扇/落指点题）
    OUTRO_INVITE = "outro_invite"     # 结尾点单互动（从容微笑、拱手引导评论）


IDIOM_HOST_PERSONA_SPECS: dict[str, dict[str, str]] = {
    IdiomHostPersonaId.SCHOLAR_QING.value: {
        "id": IdiomHostPersonaId.SCHOLAR_QING.value,
        "code": "方案 A",
        "name": "青衫讲史先生",
        "tagline": "温润博雅全年龄主力 · 讲史有温度",
        "portrait_file": "host_a_scholar_qing.jpg",
        "recommended_style": "warm_court_drama",
        "recommended_voice": "warm_historian",
        "visual_desc_en": (
            "The approachable charismatic mid-30s Chinese cultural historian in refined celadon-teal and cream silk Hanfu robes "
            "with a jade pendant and bamboo folding fan, standing inside a sunlit warm wooden classical Chinese study hall "
            "with antique hanging mountain-water scrolls and soft golden dust beams"
        ),
    },
    IdiomHostPersonaId.STORYTELLER_ZHU.value: {
        "id": IdiomHostPersonaId.STORYTELLER_ZHU.value,
        "code": "方案 B",
        "name": "朱袍说书名家",
        "tagline": "燃战楚汉三国主力 · 醒木拍案气势足",
        "portrait_file": "host_b_storyteller_zhu.jpg",
        "recommended_style": "epic_crimson_gold",
        "recommended_voice": "epic_storyteller",
        "visual_desc_en": (
            "The spirited expressive early-40s traditional Chinese master storyteller wearing a majestic deep crimson and burnished gold "
            "embroidered robe, standing behind a carved rosewood storytelling table with a polished wooden gavel and brass censer, "
            "dramatic warm theater lantern lighting and rising ember glow"
        ),
    },
    IdiomHostPersonaId.CURATOR_DANQING.value: {
        "id": IdiomHostPersonaId.CURATOR_DANQING.value,
        "code": "方案 C",
        "name": "丹青藏书阁主",
        "tagline": "文豪风雅逸事主力 · 书卷国风美学",
        "portrait_file": "host_c_curator_danqing.jpg",
        "recommended_style": "ink_jade_scroll",
        "recommended_voice": "witty_scholar",
        "visual_desc_en": (
            "The graceful witty late-20s Chinese classical library curator in elegant ink-blue and pale jade silk Hanfu attire "
            "holding an unrolled antique silk scroll beside shelves of ancient bound books and a celadon porcelain vase with plum blossoms, "
            "luminous poetic morning light through carved lattice windows"
        ),
    },
}


def auto_select_idiom_host_persona(category: IdiomCategory | str) -> IdiomHostPersonaId:
    """按垂类智能匹配最契合的国风主讲人 IP。"""
    key = category.value if isinstance(category, IdiomCategory) else str(category or "")
    if key == IdiomCategory.BATTLE_GLORY.value:
        return IdiomHostPersonaId.STORYTELLER_ZHU
    if key == IdiomCategory.LITERARY_TALENT.value:
        return IdiomHostPersonaId.CURATOR_DANQING
    return IdiomHostPersonaId.SCHOLAR_QING


def get_idiom_host_persona_spec(persona_id: IdiomHostPersonaId | str) -> dict[str, str]:
    key = persona_id.value if isinstance(persona_id, IdiomHostPersonaId) else str(persona_id or "")
    return IDIOM_HOST_PERSONA_SPECS.get(key, IDIOM_HOST_PERSONA_SPECS[IdiomHostPersonaId.SCHOLAR_QING.value])


class IdiomDirectorStyle(str, Enum):
    """四大国风电影视觉画风预设（全英文注入 Google Flow，杜绝乱码汉字与低龄幼态）。"""

    EPIC_CRIMSON_GOLD = "epic_crimson_gold"   # 战国楚汉史诗玄红鎏金风
    INK_JADE_SCROLL = "ink_jade_scroll"       # 青绿水墨丹青画卷风
    WARM_COURT_DRAMA = "warm_court_drama"     # 盛世宫廷暖光历史剧风
    DAWN_HERO_CINEMA = "dawn_hero_cinema"     # 破晓山河励志电影风


IDIOM_DIRECTOR_STYLE_SPECS: dict[str, dict[str, str]] = {
    IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value: {
        "label": "史诗玄红鎏金风（名将燃战主力）",
        "accent_hex": "#f5c451",
        "seal_hex": "#c81e2b",
        "bgm_style": "epic_war_guzheng",
        "visual_prompt_prefix_en": (
            "Grand Chinese historical epic film cinematography in motion, sweeping dramatic amber firelight and deep crimson banners "
            "against stormy obsidian skies, burnished bronze armor textures, drifting sparks and battle smoke, "
            "35mm anamorphic cinema lens, heroic monumental framing, ultra-detailed realistic historical aesthetics"
        ),
    },
    IdiomDirectorStyle.INK_JADE_SCROLL.value: {
        "label": "青绿丹青画卷风（文豪风雅主力）",
        "accent_hex": "#34d399",
        "seal_hex": "#be2a2a",
        "bgm_style": "jade_flute_scroll",
        "visual_prompt_prefix_en": (
            "Luminous Chinese traditional blue-green mineral landscape and cinematic live-action painterly film fusion, "
            "misty emerald mountains, tranquil pavilion eaves, warm parchment glow, delicate drifting ink clouds and blossom petals, "
            "poetic Song-dynasty aesthetic lighting, refined atmospheric depth, 4K film texture"
        ),
    },
    IdiomDirectorStyle.WARM_COURT_DRAMA.value: {
        "label": "盛世暖光历史剧风（智谋情商主力）",
        "accent_hex": "#f59e0b",
        "seal_hex": "#b91c1c",
        "bgm_style": "court_pipa_stride",
        "visual_prompt_prefix_en": (
            "Prestige Chinese historical drama television cinematography, rich warm golden sunlight filtering through carved wooden palace screens, "
            "silk robes and lacquered tables, expressive lively character staging, crisp natural depth of field, "
            "vibrant authentic historical color grading, subtle cinematic camera movement"
        ),
    },
    IdiomDirectorStyle.DAWN_HERO_CINEMA.value: {
        "label": "破晓山河励志风（逆袭成长主力）",
        "accent_hex": "#fbbf24",
        "seal_hex": "#dc2626",
        "bgm_style": "dawn_bamboo_rise",
        "visual_prompt_prefix_en": (
            "Inspiring Chinese historical cinema at golden sunrise, brilliant dawn rays piercing morning river mist over ancient courtyards and mountains, "
            "determined noble atmosphere, warm amber and indigo contrast, uplifting majestic camera push, "
            "crisp ultra-detailed historical costume and scenery realism"
        ),
    },
}


class IdiomSfxTag(str, Enum):
    """国风历史成语短视频专属卡点音效。"""

    NONE = "none"
    WAR_DRUM = "war_drum"             # 战鼓雷鸣（开场暴击/出征）
    GAVEL_CLAP = "gavel_clap"         # 惊堂木拍案（说书转折/高能台词）
    BLADE_RING = "blade_ring"         # 刀剑出鞘鸣响（决战/破釜沉舟）
    SCROLL_UNROLL = "scroll_unroll"   # 竹简画卷舒展（建场/切幕）
    BRUSH_GONG = "brush_gong"         # 毛笔疾书 + 浑厚铜锣（四字成语定格拆解）
    GUZHENG_SWEEP = "guzheng_sweep"   # 清亮古筝滑音（文豪逸事/片尾档案卡）
    HORSE_GALLOP = "horse_gallop"     # 急促马蹄节奏（行军/危急时刻）


class IdiomVoicePreset(str, Enum):
    """三大 0 成本 Gemini 国风历史演播风格。"""

    WARM_HISTORIAN = "warm_historian"       # 温润博物讲史先生（全年龄默认主力）
    EPIC_STORYTELLER = "epic_storyteller"   # 激昂史诗说书名家（名将燃战主力）
    WITTY_SCHOLAR = "witty_scholar"         # 轻快风趣名士讲古（奇谋/逸事反差主力）


IDIOM_VOICE_SPECS: dict[str, dict[str, Any]] = {
    IdiomVoicePreset.WARM_HISTORIAN.value: {
        "label": "温润博物讲史先生（推荐 · 全年龄通吃）",
        "tts_voice": "idiom_narrator_warm",
        "rate": 1.08,
        "desc": "声音清朗大气、节奏张弛有度，年轻人爱刷、家长孩子也能轻松听懂收藏。",
    },
    IdiomVoicePreset.EPIC_STORYTELLER.value: {
        "label": "激昂史诗说书名家（名将燃战主力）",
        "tts_voice": "idiom_narrator_epic",
        "rate": 1.12,
        "desc": "浑厚铿锵带历史大片史诗感，砸锅沉船、背水一战类燃向名场面极具穿透力。",
    },
    IdiomVoicePreset.WITTY_SCHOLAR.value: {
        "label": "轻快风趣名士讲古（奇谋/文豪逸事）",
        "tts_voice": "idiom_narrator_witty",
        "rate": 1.14,
        "desc": "节奏明快有反差笑点，讲《望梅止渴》《东床快婿》等趣味名场面代入感拉满。",
    },
}


class IdiomWordNote(BaseModel):
    """成语逐字/分块白话拆解项（用于 decode 幕书法砸屏展示）。"""

    term: str = Field(description="成语片段，如 '破釜' 或 '沉舟'")
    meaning: str = Field(description="极简白话字面释义，如 '砸碎饭锅'")


class IdiomArchiveCard(BaseModel):
    """片尾专属「名人成语档案卡」，拉高学生党、家长与历史爱好者的收藏转发率。"""

    idiom: str = Field(description="四字成语本体，如 '破釜沉舟'")
    pinyin: str = Field(default="", description="汉语拼音，如 'pò fǔ chén zhōu'")
    celebrity: str = Field(description="核心历史名人，如 '项羽'")
    dynasty: str = Field(description="所处朝代/时期，如 '秦末楚汉'")
    source: str = Field(description="权威典籍出处，如 '《史记·项羽本纪》'")
    original_meaning: str = Field(description="历史原意（一句话，<=24字）")
    modern_meaning: str = Field(description="今义/常见用法或易错提醒（一句话，<=28字）")
    literal_breakdown: list[IdiomWordNote] = Field(
        default_factory=list,
        description="2~4 组字面拆解注释，供 decode 幕毛笔大字下方逐条浮现",
    )


class IdiomScene(BaseModel):
    """单幕名人成语分镜（5~11 秒/幕，整集 6~7 幕 ≈ 50~70 秒黄金全年龄节奏）。"""

    scene_id: str = Field(description="如 s1, s2 ...")
    seq_no: int = Field(ge=1)
    phase: str = Field(
        default="climax",
        description="hook(0-4s名人反常识开场) | setting(朝代局势建场) | climax(核心名场面) | turning(震撼结局) | decode(四字书法拆解) | card_outro(名人成语档案卡+点单收尾)",
    )
    narration: str = Field(description="本幕中文口播旁白（24~48 字，画面感强、老少皆宜）")
    highlight_words: list[str] = Field(
        default_factory=list,
        description="本幕字幕里要鎏金/朱红高亮放大的 2~4 个关键词",
    )
    scene_tag: str = Field(
        default="",
        description="可选画面小印章关键词（最多 6 字，如 '巨鹿之战'）",
    )
    sfx: IdiomSfxTag = Field(default=IdiomSfxTag.NONE)
    camera_motion: str = Field(
        default="slow_push_in",
        description="slow_push_in | dramatic_pull_back | pan_left | pan_right | impact_zoom",
    )
    use_host_camera: bool = Field(
        default=False,
        description="True 表示由国风主讲人出镜（优先 0 积分复用通用动作库）；False 为历史名人/战役场景镜头",
    )
    host_slot: IdiomHostActionSlot = Field(default=IdiomHostActionSlot.STORY_TELL)
    visual_prompt_en: str = Field(
        default="",
        description="100% 纯英文国风电影镜头提示词（给 Google Flow 生视频用，严禁任何中文字与文字元素）",
    )
    # 运行时绑定资产
    clip_path: str = ""
    clip_url: str = ""
    image_path: str = ""
    image_url: str = ""
    visual_source: str = ""  # "scene_flow" | "host_flow" | "host_portrait" | "scroll_canvas"
    audio_path: str = ""
    audio_url: str = ""
    duration_ms: int = Field(default=7500, ge=1500, le=30000)


class IdiomDouyinCopy(BaseModel):
    """历史名人成语垂类专用抖音/视频号爆款文案与评论区点单诱饵。"""

    title: str = Field(description="高点击抖音标题（<=30字，带名人+成语悬念）")
    description: str = Field(description="正文简介（含收藏引导与评论点单）")
    hashtags: list[str] = Field(default_factory=list)
    cover_headline: str = Field(description="国风海报大字主标题（4~9字，通常含成语或名人）")
    cover_subheadline: str = Field(description="海报副标题制造反差感（8~15字）")
    pinned_comment: str = Field(
        default="",
        description="作者置顶评论：引导观众点单下一位想看的历史名人或成语",
    )


class IdiomEpisode(BaseModel):
    """完整一集「历史名人成语由来」短视频剧集。"""

    episode_id: str
    idiom: str
    celebrity: str
    dynasty: str
    topic: str
    category: IdiomCategory = IdiomCategory.BATTLE_GLORY
    host_persona: IdiomHostPersonaId = IdiomHostPersonaId.SCHOLAR_QING
    director_style: IdiomDirectorStyle = IdiomDirectorStyle.EPIC_CRIMSON_GOLD
    voice_preset: IdiomVoicePreset = IdiomVoicePreset.WARM_HISTORIAN
    title: str
    hook_summary: str = ""
    bgm_style: str = "epic_war_guzheng"
    idiom_card: IdiomArchiveCard
    scenes: list[IdiomScene] = Field(default_factory=list)
    douyin_copy: IdiomDouyinCopy
    source_notes: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    @property
    def total_duration_ms(self) -> int:
        return sum(s.duration_ms for s in self.scenes)

    @property
    def total_duration_sec(self) -> float:
        return round(self.total_duration_ms / 1000.0, 1)


def make_idiom_episode_id(topic: str, category: str) -> str:
    slug = hashlib.sha1(f"{category}:{topic.strip()}".encode("utf-8")).hexdigest()[:10]
    return f"idiom_{category}_{slug}"


def get_idiom_director_style_spec(style: IdiomDirectorStyle | str) -> dict[str, str]:
    key = style.value if isinstance(style, IdiomDirectorStyle) else str(style)
    return IDIOM_DIRECTOR_STYLE_SPECS.get(key, IDIOM_DIRECTOR_STYLE_SPECS[IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value])


def get_idiom_voice_preset_spec(preset: IdiomVoicePreset | str) -> dict[str, Any]:
    key = preset.value if isinstance(preset, IdiomVoicePreset) else str(preset)
    return IDIOM_VOICE_SPECS.get(key, IDIOM_VOICE_SPECS[IdiomVoicePreset.WARM_HISTORIAN.value])
