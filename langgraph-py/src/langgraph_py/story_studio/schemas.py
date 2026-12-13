"""`story_studio.schemas` — AI 绘本角色与语文故事动画工坊统一数据模型（S1）。

设计原则：
1. 与 `k12_tutor` 完全解耦，专注语文绘本故事、成语寓言（如《守株待兔》）、经典童话（如《灰姑娘》）与古诗动画；
2. 同时兼容「本地导入/对话生成的高清 PNG 透明立绘 + 绘本背景图」与「0 费用离线占位模式」；
3. 支持语文教学专属浮层动作：田字格生字卡（`hanzi_card`）、成语溯源卡（`idiom_card`）、
   古风卷轴原文/寓意（`moral_scroll`）、魔法换装/道具特效（`prop_anim`）与故事对话框（`story_dialogue`）。
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class StoryStyle(str, Enum):
    """绘本与动画美术风格枚举（同时用于生图提示词与舞台粒子/字体主题）。"""

    ANIMATED_3D = "animated_3d"            # 3D 动画电影风（立体光影、细腻布料与生动大眼，默认推荐）
    CHINESE_INK = "chinese_ink"            # 国风水墨绘本（成语寓言/古诗：《守株待兔》）
    FAIRY_WATERCOLOR = "fairy_watercolor"  # 柔和童话水彩（经典童话：《灰姑娘》）
    MODERN_PICTUREBOOK = "modern_picturebook"  # 现代温暖儿童绘本


class StoryAspectRatio(str, Enum):
    """画幅比例（16:9 横屏绘本课 / 9:16 竖屏故事短视频）。"""

    LANDSCAPE_16_9 = "16:9"
    PORTRAIT_9_16 = "9:16"


class CharacterEmotion(str, Enum):
    """绘本角色立绘表情/换装状态（对应不同情绪的透明 PNG 立绘）。"""

    NEUTRAL = "neutral"        # 默认站姿
    HAPPY = "happy"            # 开心微笑
    SURPRISED = "surprised"    # 惊讶惊喜（如兔子撞树桩、魔法生效）
    SAD = "sad"                # 难过/叹气（如颗粒无收、受委屈）
    THINKING = "thinking"      # 托腮发呆/幻想
    MAGICAL = "magical"        # 特殊换装态（如灰姑娘魔法礼服）


class CameraMotion(str, Enum):
    """背景 Ken Burns 电影级缓慢镜头运动。"""

    STATIC = "static"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    PAN_LEFT = "pan_left"
    PAN_RIGHT = "pan_right"


class CharacterProfile(BaseModel):
    """故事角色设定表（含本地 L1 / 飞书 L2 透明立绘资产映射与语音音色）。"""

    character_id: str = Field(description="角色唯一 ID，如 farmer / rabbit / cinderella / fairy")
    display_name: str = Field(description="角色中文名，如 宋国农夫 / 灰姑娘")
    role_desc: str = Field(default="", description="角色外貌与性格设定")
    voice: str = Field(default="teacher_bilingual", description="对应 k12_tutor.tts 逻辑音色或具体音色 ID")
    anchor_prompt: str = Field(default="", description="纯白底定妆照提示词（供生图或重绘复用）")
    sprite_assets: dict[str, str] = Field(
        default_factory=dict,
        description="表情/状态 -> 本地或云端资产逻辑 key（如 {'happy': 'farmer_happy'}）",
    )


class BackgroundProfile(BaseModel):
    """绘本场景背景设定。"""

    background_id: str = Field(description="背景 ID，如 ancient_field / castle_ballroom")
    title: str = Field(default="", description="场景中文名称")
    prompt: str = Field(default="", description="绘本背景提示词")
    asset_key: str = Field(default="", description="对应资产库中的背景图 key")
    fallback_theme: str = Field(default="ink_field", description="无真图时的内置 SVG/CSS 兜底主题")
    particles: str = Field(default="none", description="前景环境粒子：none | leaves | sparkles | snow | petals")


class StoryCharacterCue(BaseModel):
    """单幕中的角色站位、立绘表情、入场与动作指令。"""

    character_id: str
    display_name: str = ""
    emotion: CharacterEmotion = CharacterEmotion.NEUTRAL
    position: str = Field(default="left", description="站位：left | center | right | offscreen")
    scale: float = Field(default=1.0, ge=0.4, le=1.8)
    flip_x: bool = Field(default=False, description="是否水平镜像面向另一侧角色")
    active_speaker: bool = Field(default=True, description="当前是否正在说话（自动聚焦放大+微晃动）")
    motion: str = Field(default="breathe", description="动画：breathe | hop | dash_in | magic_transform | droop")
    sprite_url: str = Field(default="", description="解析后的透明立绘 URL 或本地路径（由资产管理器回填）")


class StoryOverlayAction(BaseModel):
    """语文故事专属舞台浮层与道具动作（按当前幕台词进度 [start_f, end_f] 驱动）。"""

    action_type: str = Field(
        description=(
            "title_banner（章节封面） | story_dialogue（绘本气泡） | hanzi_card（田字格生字卡） | "
            "idiom_card（成语/好词卡） | moral_scroll（古风卷轴原文与寓意） | prop_anim（兔子撞树桩/魔法星光/午夜时钟）"
        )
    )
    start_f: float = Field(default=0.0, ge=0.0, le=1.0)
    end_f: float = Field(default=1.0, ge=0.0, le=1.0)
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _ensure_order(self) -> "StoryOverlayAction":
        if self.end_f < self.start_f:
            self.end_f = self.start_f
        return self


class StoryCheckpoint(BaseModel):
    """故事中途互动思考/语文小测节点（网页版自动暂停，导出 MP4 自动展示思考与揭晓）。"""

    question_prompt: str
    options: list[str] = Field(default_factory=list)
    expected_answer: str = ""
    explanation: str = ""


class HanziCardItem(BaseModel):
    """语文田字格生字学习卡（随故事同步沉淀）。"""

    char: str = Field(min_length=1, max_length=2)
    pinyin: str
    radical: str = ""
    words: list[str] = Field(default_factory=list)
    tip: str = ""


class DouyinPublishCopy(BaseModel):
    """抖音/视频号一键发布文案包（含封面标题、正文、话题标签与 AI 生成声明提醒）。"""

    title: str = Field(default="", description="吸睛短视频标题（20~35 字）")
    description: str = Field(default="", description="短视频简介正文（引导互动评论）")
    hashtags: list[str] = Field(default_factory=list, description="推荐话题标签（不含 # 或含 # 均可）")
    cover_headline: str = Field(default="", description="封面大字主标题（4~10 字）")
    cover_subheadline: str = Field(default="", description="封面副标题（6~14 字）")
    ai_disclosure: str = Field(
        default="本视频由 AI 辅助创作（内容含 AI 生成画面与配音），发布时请勾选平台「AI 生成内容」声明。",
        description="平台合规 AI 生成声明提示",
    )


class StoryScene(BaseModel):
    """单个故事分镜幕（严格以真实配音时长为唯一时钟基准）。"""

    scene_id: str
    seq_no: int = Field(ge=1)
    title: str = ""
    speaker: str = "故事姐姐"
    voice: str = "teacher_bilingual"
    rate: float = Field(default=1.0, ge=0.5, le=2.0)
    narration: str = Field(description="送入 TTS 合成的口播台词")
    subtitle_primary: str = Field(default="", description="主字幕")
    subtitle_secondary: str = Field(default="", description="辅助注释/古文对照/好词提示")
    pause_after_ms: int = Field(default=500, ge=0, le=4000)

    # 场景、镜头、真动画视频片段与角色
    background_id: str = ""
    scene_image_asset_key: str = Field(default="", description="本幕专属 3D 情景全画幅关键帧 key（优先于通用背景）")
    background_url: str = Field(default="", description="解析后的高清绘本背景或本幕 3D 情景图 URL")
    has_full_scene_art: bool = Field(default=False, description="本幕是否已绑定含角色在内的整幅 3D 情景图或真动画视频（自动隐藏冗余静态贴纸立绘）")
    clip_asset_key: str = Field(default="", description="本幕真 3D 动画 MP4 片段逻辑 key（如 Google Flow / Veo 导出）")
    video_clip_url: str = Field(default="", description="解析后的真动画 MP4 视频片段 URL")
    video_clip_volume: float = Field(default=0.0, ge=0.0, le=1.0, description="视频片段原声音量（默认 0.0 静音，让位给百炼中文配音）")
    flow_prompt: str = Field(default="", description="可直接粘贴到 Google Flow (Veo) 的英文电影级运镜/动作提示词")
    fallback_theme: str = Field(default="ink_field")
    particles: str = Field(default="none")
    camera: CameraMotion = CameraMotion.ZOOM_IN
    characters: list[StoryCharacterCue] = Field(default_factory=list)
    overlay_actions: list[StoryOverlayAction] = Field(default_factory=list)
    checkpoint: StoryCheckpoint | None = None

    # 音频与口型元数据
    audio_cache_key: str = ""
    audio_url: str = ""
    audio_file_path: str = ""
    duration_ms: int = Field(default=3200, ge=300)
    lip_envelope: list[float] = Field(default_factory=list)


class StoryStoryboard(BaseModel):
    """一部完整语文绘本/寓言/童话动画故事分镜剧本。"""

    story_id: str
    title: str
    category: str = Field(default="成语寓言", description="成语寓言 | 经典童话 | 古诗绘本 | 语文课文")
    style: StoryStyle = StoryStyle.CHINESE_INK
    style_recipe: str = Field(
        default="pixar_3d_warm",
        description="视觉风格配方 ID：pixar_3d_warm | clay_stopmotion | ink_papercut | fairy_watercolor",
    )
    aspect_ratio: StoryAspectRatio = StoryAspectRatio.LANDSCAPE_16_9
    fps: int = Field(default=30, ge=15, le=60)
    moral_summary: str = Field(default="", description="核心寓意 / 读后感金句")
    source_excerpt: str = Field(default="", description="典籍原文（如《韩非子·五蠹》）")
    bgm_mood: str = Field(
        default="guofeng_warm",
        description="推荐背景纯音乐氛围：guofeng_warm | fairy_magical | playful_cheerful | none",
    )
    douyin_copy: DouyinPublishCopy | None = Field(default=None, description="自动生成的抖音/视频号发布文案包")
    generated_by: str = Field(default="preset", description="剧本来源：preset | gemini | qwen | openai | template")
    hanzi_cards: list[HanziCardItem] = Field(default_factory=list)
    characters: list[CharacterProfile] = Field(default_factory=list)
    backgrounds: list[BackgroundProfile] = Field(default_factory=list)
    scenes: list[StoryScene] = Field(default_factory=list)
    total_duration_ms: int = Field(default=0, ge=0)
    srt_subtitles: str = ""

    def recompute_total_duration_ms(self) -> int:
        total = 0
        for idx, sc in enumerate(self.scenes):
            total += int(sc.duration_ms)
            if idx < len(self.scenes) - 1:
                total += int(sc.pause_after_ms)
            elif sc.pause_after_ms > 0:
                total += min(600, int(sc.pause_after_ms))
        self.total_duration_ms = total
        return total

    def scene_timings(self) -> list[dict[str, int | str]]:
        cursor = 0
        out: list[dict[str, int | str]] = []
        for idx, sc in enumerate(self.scenes):
            start_ms = cursor
            end_ms = start_ms + int(sc.duration_ms)
            out.append(
                {
                    "scene_id": sc.scene_id,
                    "seq_no": sc.seq_no,
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "duration_ms": int(sc.duration_ms),
                    "pause_after_ms": int(sc.pause_after_ms),
                }
            )
            cursor = end_ms + (
                int(sc.pause_after_ms) if idx < len(self.scenes) - 1 else min(600, int(sc.pause_after_ms))
            )
        return out
