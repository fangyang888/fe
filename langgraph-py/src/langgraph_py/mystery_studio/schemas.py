"""`mystery_studio.schemas` — 暗黑历史阳谋 & 细思极恐冷知识 核心数据模型、导演画风与历史主讲人 IP 预设。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
import hashlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_MYSTERY_ASSETS_DIR = Path("data/mystery_studio_assets")
DEFAULT_MYSTERY_EPISODES_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "episodes"
DEFAULT_MYSTERY_HOSTS_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "hosts"
DEFAULT_MYSTERY_HOST_CLIPS_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "host_clips"
DEFAULT_MYSTERY_CLIPS_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "clips"
DEFAULT_MYSTERY_SFX_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "sfx"
DEFAULT_MYSTERY_BGM_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "bgm"
DEFAULT_MYSTERY_PUBLISH_DIR = DEFAULT_MYSTERY_ASSETS_DIR / "publish"


class MysteryCategory(str, Enum):
    """四大高完播垂直子题材。"""

    YANGMOU = "yangmou"               # 历史顶级阳谋 / 帝王权谋
    EERIE_TRIVIA = "eerie_trivia"     # 细思极恐历史冷知识
    IDIOM_TRUTH = "idiom_truth"       # 成语/典故暗黑真实原意
    ANCIENT_WEIRD = "ancient_weird"   # 古代离谱偏门 / 人性博弈局


CATEGORY_LABELS: dict[str, str] = {
    MysteryCategory.YANGMOU.value: "♟️ 历史顶级阳谋",
    MysteryCategory.EERIE_TRIVIA.value: "🕯️ 细思极恐冷知识",
    MysteryCategory.IDIOM_TRUTH.value: "📜 成语暗黑原意",
    MysteryCategory.ANCIENT_WEIRD.value: "🗡️ 古代偏门人性局",
}


class HostPersonaId(str, Enum):
    """三套已定稿的暗黑历史风格主讲人 IP。"""

    STRATEGIST_A = "host_a_strategist"    # 方案 A：暗夜执棋谋士（历史阳谋默认主力）
    STORYTELLER_B = "host_b_storyteller"  # 方案 B：深夜提灯说书人（冷知识/志怪氛围）
    ARCHIVIST_C = "host_c_archivist"      # 方案 C：黑金锦衣密档官（细思极恐/全题材默认主力）


class HostActionSlot(str, Enum):
    """主讲人 4 个通用可复用电影动作槽位（Flow 一次生成，以后所有同 IP 剧集 0 积分复用）。"""

    HOOK_INTRO = "hook_intro"           # 0-3s 暴击开场（直视镜头、落子/举灯/展卷）
    CALM_ANALYSIS = "calm_analysis"     # 沉稳布局拆解（微倾身讲述、手势克制有力）
    SHARP_TWIST = "sharp_twist"         # 核心反转震慑（骤然抬眸、重落棋子/合卷压迫感）
    OUTRO_BAIT = "outro_bait"           # 结尾军师发问（缓抬下颌、意味深长凝视观众）


HOST_PERSONA_SPECS: dict[str, dict[str, str]] = {
    HostPersonaId.STRATEGIST_A.value: {
        "id": HostPersonaId.STRATEGIST_A.value,
        "code": "方案 A",
        "name": "暗夜执棋谋士",
        "tagline": "历史顶级阳谋主力 · 权谋映画质感",
        "portrait_file": "host_a_strategist.jpg",
        "recommended_style": "candlelight_court",
        "recommended_voice": "deep_storyteller",
        "visual_desc_en": (
            "The charismatic mid-30s ancient Chinese male strategist in dark obsidian silk Hanfu robes with burnished gold trim, "
            "jade waist pendant, and bronze hairpin, seated behind a dark lacquered table with an antique Go board and bamboo scroll "
            "in a candlelit crimson-pillared imperial hall"
        ),
    },
    HostPersonaId.STORYTELLER_B.value: {
        "id": HostPersonaId.STORYTELLER_B.value,
        "code": "方案 B",
        "name": "深夜提灯说书人",
        "tagline": "冷雾古巷志怪 · 细思极恐深夜档",
        "portrait_file": "host_b_storyteller.jpg",
        "recommended_style": "misty_folklore",
        "recommended_voice": "eerie_midnight",
        "visual_desc_en": (
            "The wise enigmatic late-40s ancient Chinese storyteller with trimmed beard and deep indigo-charcoal scholar robes, "
            "standing beneath misty ancient courtyard eaves at midnight holding a warm glowing crimson-amber paper lantern "
            "amid rolling silver fog and pale moonlight"
        ),
    },
    HostPersonaId.ARCHIVIST_C.value: {
        "id": HostPersonaId.ARCHIVIST_C.value,
        "code": "方案 C",
        "name": "黑金锦衣密档官",
        "tagline": "细思极恐/密档通吃 · 划屏视觉天花板",
        "portrait_file": "host_c_archivist.jpg",
        "recommended_style": "dark_ink_cinema",
        "recommended_voice": "cold_investigator",
        "visual_desc_en": (
            "The enigmatic ancient Chinese imperial secret archivist wearing a black-and-burnished-gold embroidered Feiyu robe, "
            "dark crimson cape, and tilted woven bamboo hat, standing inside a towering candlelit secret scroll archive room "
            "holding an antique dossier with drifting golden sparks and incense smoke"
        ),
    },
}


def auto_select_host_persona(category: MysteryCategory | str) -> HostPersonaId:
    """默认智能路由：历史顶级阳谋 → 方案 A 执棋谋士；其他冷知识/成语/偏门 → 方案 C 锦衣密档官。"""
    key = category.value if isinstance(category, MysteryCategory) else str(category or "")
    if key == MysteryCategory.YANGMOU.value:
        return HostPersonaId.STRATEGIST_A
    return HostPersonaId.ARCHIVIST_C


def get_host_persona_spec(persona_id: HostPersonaId | str) -> dict[str, str]:
    key = persona_id.value if isinstance(persona_id, HostPersonaId) else str(persona_id or "")
    return HOST_PERSONA_SPECS.get(key, HOST_PERSONA_SPECS[HostPersonaId.STRATEGIST_A.value])


class DirectorStyle(str, Enum):
    """四大暗黑电影视觉画风预设（全英文注入 Google Flow，杜绝儿童绘本感与乱码汉字）。"""

    DARK_INK_CINEMA = "dark_ink_cinema"       # 暗黑水墨电影风（炭黑+暗红+鎏金，默认主力）
    CANDLELIGHT_COURT = "candlelight_court"   # 烛火宫廷权谋风（长安十二时辰式明暗对比）
    MISTY_FOLKLORE = "misty_folklore"         # 冷雾志怪悬疑风（冷蓝月光+古道迷雾）
    CRIMSON_ARCHIVE = "crimson_archive"       # 鎏金暗红档案风（古卷密档+微距特写）


DIRECTOR_STYLE_SPECS: dict[str, dict[str, str]] = {
    DirectorStyle.DARK_INK_CINEMA.value: {
        "label": "暗黑水墨电影风（默认主力）",
        "accent_hex": "#f5c451",
        "danger_hex": "#e11d48",
        "bgm_style": "dark_guqin_drone",
        "visual_prompt_prefix_en": (
            "Dark cinematic Chinese historical thriller film still in motion, moody ink-wash and chiaroscuro lighting, "
            "deep obsidian shadows, crimson ember accents and antique burnished gold rim light, floating dust motes, "
            "dramatic 35mm anamorphic lens, ultra-detailed realistic historical texture, ominous suspenseful atmosphere"
        ),
    },
    DirectorStyle.CANDLELIGHT_COURT.value: {
        "label": "烛火宫廷权谋风（长安十二时辰质感）",
        "accent_hex": "#f59e0b",
        "danger_hex": "#dc2626",
        "bgm_style": "court_tension",
        "visual_prompt_prefix_en": (
            "Prestige Chinese palace political drama cinematography, low-key flickering candlelight in a vast dark imperial hall, "
            "heavy lacquered wood shadows, amber firelight against midnight blue darkness, shallow depth of field, "
            "tense silent conspiracy mood, 4K film grain"
        ),
    },
    DirectorStyle.MISTY_FOLKLORE.value: {
        "label": "冷雾志怪悬疑风（深夜冷知识专用）",
        "accent_hex": "#93c5fd",
        "danger_hex": "#f43f5e",
        "bgm_style": "midnight_mist",
        "visual_prompt_prefix_en": (
            "Eerie atmospheric ancient Chinese night mystery film, dense rolling silver mist, cold pale moonlight cutting through "
            "ancient stone courtyards and silhouetted eaves, solitary glowing paper lantern, spine-chilling stillness, "
            "cinematic dark teal and charcoal palette"
        ),
    },
    DirectorStyle.CRIMSON_ARCHIVE.value: {
        "label": "鎏金暗红档案风（成语/史料揭秘）",
        "accent_hex": "#fbbf24",
        "danger_hex": "#ef4444",
        "bgm_style": "dark_guqin_drone",
        "visual_prompt_prefix_en": (
            "Dark luxury historical documentary macro cinematography, aged bamboo slips and antique calligraphy scrolls under "
            "a single warm spotlight, curling incense smoke, deep burgundy lacquer and tarnished bronze shadows, "
            "slow creeping camera push, secretive forbidden archive aesthetic"
        ),
    },
}


class MysterySfxTag(str, Enum):
    """电影级悬疑反转卡点音效。"""

    NONE = "none"
    SUB_BOOM = "sub_boom"               # 深度电影重低音冲击（核心钩子/反转）
    GO_STONE = "go_stone"               # 围棋玉子落盘（布局/算计）
    BLADE_UNSHEATHE = "blade_unsheathe" # 寒铁出鞘（杀招/致命破局）
    HEARTBEAT_PULSE = "heartbeat_pulse" # 急促低频心跳（紧张倒计时/细思极恐）
    SCROLL_BURN = "scroll_burn"         # 竹简翻卷与暗火（圣旨/史料揭秘）
    EERIE_CHIME = "eerie_chime"         # 远古冷铁钟鸣（毛骨悚然的真相）
    THUNDER_CRACK = "thunder_crack"     # 远雷破空（降维打击金句）


class MysteryVoicePreset(str, Enum):
    """三大 0 成本 Gemini 悬疑说书人演播风格。"""

    DEEP_STORYTELLER = "deep_storyteller"   # 低沉权谋说书人（Charon · 默认主力）
    COLD_INVESTIGATOR = "cold_investigator" # 冷静悬疑档案官（Orus · 字字锋利）
    EERIE_MIDNIGHT = "eerie_midnight"       # 深夜冷雾讲古人（Fenrir · 微哑诡谲）


MYSTERY_VOICE_SPECS: dict[str, dict[str, Any]] = {
    MysteryVoicePreset.DEEP_STORYTELLER.value: {
        "label": "低沉权谋说书人（推荐 · 历史阳谋主力）",
        "tts_voice": "mystery_narrator_deep",
        "rate": 1.12,
        "desc": "深沉磁性、自带帝王权谋压迫感，句尾停顿干脆，最抓历史/权谋完播率。",
    },
    MysteryVoicePreset.COLD_INVESTIGATOR.value: {
        "label": "冷静悬疑档案官（纪录片揭秘质感）",
        "tts_voice": "mystery_narrator_cold",
        "rate": 1.14,
        "desc": "冷静克制、字字锋利，把细思极恐的真相平静地说出来，反差感极强。",
    },
    MysteryVoicePreset.EERIE_MIDNIGHT.value: {
        "label": "深夜冷雾讲古人（成语暗黑/冷知识）",
        "tts_voice": "mystery_narrator_whisper",
        "rate": 1.08,
        "desc": "低沉微哑带深夜故事感，铺垫沉稳、反转瞬间落音极具后劲。",
    },
}


class MysteryScene(BaseModel):
    """单幕暗黑悬疑分镜（4~8 秒/幕，整集 6 幕 ≈ 35~48 秒黄金完播区）。"""

    scene_id: str = Field(description="如 s1, s2 ...")
    seq_no: int = Field(ge=1)
    phase: str = Field(
        default="twist",
        description="hook(0-3s反常识暴击) | deadlock(抛死局) | twist(层层扒皮反转) | verdict(降维金句) | bait(评论区破局诱饵)",
    )
    narration: str = Field(description="本幕中文旁白（严格 18~42 字，节奏短促有力）")
    highlight_words: list[str] = Field(
        default_factory=list,
        description="本幕字幕里要鎏金/暗红放大高亮的 2~4 个关键炸词",
    )
    headline_stamp: str = Field(
        default="",
        description="可选极简印章关键词（最多 6 字）",
    )
    sfx: MysterySfxTag = Field(default=MysterySfxTag.NONE)
    camera_motion: str = Field(
        default="slow_push_in",
        description="slow_push_in | dramatic_pull_back | ominous_pan_left | ominous_pan_right | impact_zoom",
    )
    use_host_camera: bool = Field(
        default=False,
        description="True 表示由主讲人出镜（自动锁定参考图并优先 0 积分复用通用动作库）；False 为历史场景空镜",
    )
    host_slot: HostActionSlot = Field(default=HostActionSlot.CALM_ANALYSIS)
    visual_prompt_en: str = Field(
        default="",
        description="100% 纯英文暗黑电影镜头提示词（给 Google Flow 生视频用，严禁任何中文字与文字元素）",
    )
    # 运行时绑定资产
    clip_path: str = ""
    clip_url: str = ""
    image_path: str = ""
    image_url: str = ""
    visual_source: str = ""  # "scene_flow" | "host_flow" | "host_portrait" | "dark_canvas"
    audio_path: str = ""
    audio_url: str = ""
    duration_ms: int = Field(default=5500, ge=1500, le=30000)


class MysteryDouyinCopy(BaseModel):
    """暗黑悬疑垂类专用抖音爆款文案与评论区诱饵。"""

    title: str = Field(description="高点击抖音标题（<=30字，带反常识悬念）")
    description: str = Field(description="正文简介（含评论区军师互动提问）")
    hashtags: list[str] = Field(default_factory=list)
    cover_headline: str = Field(description="暗金封面大字主标题（6~10字）")
    cover_subheadline: str = Field(description="暗金封面副标题（8~14字）")
    pinned_comment: str = Field(
        default="",
        description="发布后作者自己置顶的评论区引战/破局问题，大幅拉升评论率",
    )


class MysteryEpisode(BaseModel):
    """完整一集暗黑历史阳谋 / 细思极恐短视频剧集。"""

    episode_id: str
    topic: str
    category: MysteryCategory = MysteryCategory.YANGMOU
    host_persona: HostPersonaId = HostPersonaId.STRATEGIST_A
    director_style: DirectorStyle = DirectorStyle.DARK_INK_CINEMA
    voice_preset: MysteryVoicePreset = MysteryVoicePreset.DEEP_STORYTELLER
    title: str
    hook_summary: str = ""
    bgm_style: str = "dark_guqin_drone"
    scenes: list[MysteryScene] = Field(default_factory=list)
    douyin_copy: MysteryDouyinCopy
    source_notes: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    @property
    def total_duration_ms(self) -> int:
        return sum(s.duration_ms for s in self.scenes)

    @property
    def total_duration_sec(self) -> float:
        return round(self.total_duration_ms / 1000.0, 1)


def make_episode_id(topic: str, category: str) -> str:
    slug = hashlib.sha1(f"{category}:{topic.strip()}".encode("utf-8")).hexdigest()[:10]
    return f"mystery_{category}_{slug}"


def get_director_style_spec(style: DirectorStyle | str) -> dict[str, str]:
    key = style.value if isinstance(style, DirectorStyle) else str(style)
    return DIRECTOR_STYLE_SPECS.get(key, DIRECTOR_STYLE_SPECS[DirectorStyle.DARK_INK_CINEMA.value])


def get_voice_preset_spec(preset: MysteryVoicePreset | str) -> dict[str, Any]:
    key = preset.value if isinstance(preset, MysteryVoicePreset) else str(preset)
    return MYSTERY_VOICE_SPECS.get(key, MYSTERY_VOICE_SPECS[MysteryVoicePreset.DEEP_STORYTELLER.value])
