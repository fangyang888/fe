"""k12_tutor 动画微课与视频教学统一分镜数据模型（video/schemas.py）。

融合两大设计理念：
1. 借鉴 `wy51ai/edulab`：每条黑板/舞台动画指令绑定相对当前幕台词的进度区间 `[start_f, end_f]`（0.0 ~ 1.0），
   彻底解耦绝对秒数，换语速或换配音永不漂移；
2. 借鉴 `DozenTwelve/Papermorph`：支持 `math_board`（动态数学黑板 + 角落卡通老师）与
   `english_theater`（多角色纸偶情景剧场 + 双语气泡 + 自然拼读词卡）双舞台布局。
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class VideoLayout(str, Enum):
    """统一动画舞台布局类型。"""

    MATH_BOARD = "math_board"            # 数学动态黑板 + 角落卡通小老师
    ENGLISH_THEATER = "english_theater"  # 英语多角色纸偶情景剧场 + 词卡区


class VideoAspectRatio(str, Enum):
    """输出画幅比例（同时服务网页剧场与 MP4 导出）。"""

    LANDSCAPE_16_9 = "16:9"  # 1920x1080 横屏标准微课
    PORTRAIT_9_16 = "9:16"   # 1080x1920 竖屏短视频（手机/视频号/抖音）


class AvatarMood(str, Enum):
    """卡通纸偶表情状态。"""

    HAPPY = "happy"          # 微笑亲和
    EXPLAIN = "explain"      # 认真讲解
    THINKING = "thinking"    # 托腮思考/提问
    SURPRISED = "surprised"  # 惊讶汗颜（小迷糊错例警示）
    CHEER = "cheer"          # 鼓掌欢呼（过关表扬/口诀收尾）


class AvatarGesture(str, Enum):
    """卡通纸偶肢体动作。"""

    IDLE = "idle"
    WAVE = "wave"
    POINT_BOARD = "point_board"
    NOD = "nod"
    CLAP = "clap"


class AvatarCue(BaseModel):
    """单幕中的卡通纸偶角色状态指令。"""

    character_id: str = Field(
        default="owl_teacher",
        description="纸偶角色 ID：owl_teacher | bear_teacher | sarah | mike | miss_white",
    )
    display_name: str = Field(default="猫头鹰博士", description="角色展示名")
    position: str = Field(default="left", description="站位：left | right | corner_left")
    mood: AvatarMood = AvatarMood.EXPLAIN
    gesture: AvatarGesture = AvatarGesture.IDLE
    active_speaker: bool = Field(default=True, description="是否为当前说话主角（剧场模式自动微放大聚焦）")


class BoardAction(BaseModel):
    """舞台/黑板分步动画指令（按相对台词进度 [start_f, end_f] 驱动，借鉴 edulab S.at(k, f)）。"""

    action_type: str = Field(
        description=(
            "数学动作：title_card | fraction_pie_cut | fraction_bar_merge | rect_perimeter_trace | "
            "vertical_calc_step | mistake_alert | formula_steps | chant_banner；"
            "英语动作：scene_backdrop | word_card_pop | phonics_split | dialogue_bubble | mistake_alert | chant_banner"
        )
    )
    start_f: float = Field(default=0.0, ge=0.0, le=1.0, description="动作开始于当前幕台词的相对进度")
    end_f: float = Field(default=1.0, ge=0.0, le=1.0, description="动作完成于当前幕台词的相对进度")
    params: dict[str, Any] = Field(default_factory=dict, description="动作参数（数学参数必须先经 math_verifier 验算）")

    @model_validator(mode="after")
    def _ensure_order(self) -> "BoardAction":
        if self.end_f < self.start_f:
            self.end_f = self.start_f
        return self


class InteractiveCheckpoint(BaseModel):
    """课中互动停顿答题/配音节点（网页播放自动暂停等待孩子交互，MP4 导出自动倒计时揭晓）。"""

    checkpoint_type: str = Field(default="quiz", description="quiz（数学/英语小测） | dubbing（英语角色配音跟读）")
    question_prompt: str = ""
    options: list[str] = Field(default_factory=list)
    expected_answer: str = ""
    explanation: str = ""
    question_type: str = "choice"
    knowledge_key: str = ""
    pause_seconds_in_export: float = Field(default=2.5, ge=0.5, le=10.0)


class StoryboardScene(BaseModel):
    """动画微课中的单个分镜幕（严格以真实音频时长作为唯一时钟基准）。"""

    scene_id: str
    seq_no: int = Field(ge=1)
    title: str = ""
    speaker: str = "猫头鹰博士"
    voice: str = "teacher_bilingual"
    rate: float = Field(default=1.0, ge=0.5, le=2.0)
    narration: str = Field(description="实际送入 TTS 合成的口播文本")
    subtitle_primary: str = Field(default="", description="主字幕（数学为中文，英语为英文）")
    subtitle_secondary: str = Field(default="", description="辅助字幕（如英语配套中文翻译）")
    pause_after_ms: int = Field(default=450, ge=0, le=4000, description="本幕结束后的自然停顿毫秒数")
    backdrop: str = Field(default="classroom_warm", description="舞台背景主题")

    # 卡通角色与舞台动画
    avatars: list[AvatarCue] = Field(default_factory=list)
    board_actions: list[BoardAction] = Field(default_factory=list)
    checkpoint: InteractiveCheckpoint | None = None

    # 音频绑定元数据（由 StoryboardGenerator.bind_audio 回填）
    audio_cache_key: str = ""
    audio_url: str = ""
    audio_file_path: str = ""
    duration_ms: int = Field(default=2500, ge=300, description="本幕精确音频时长（毫秒）")
    lip_envelope: list[float] = Field(
        default_factory=list,
        description="按 fps 采样的 [0.0~1.0] 归一化音量包络，用于精确驱动纸偶 4 档嘴型",
    )


class VideoStoryboard(BaseModel):
    """一节完整卡通动画教学微课的分镜剧本（同时驱动网页互动播放与 V3 1080P MP4 导出）。"""

    storyboard_id: str
    title: str
    subject: str = "数学"
    grade: str = "小学三年级"
    semester: str = "上册"
    lesson_id: str = ""
    knowledge_keys: list[str] = Field(default_factory=list)
    layout: VideoLayout = VideoLayout.MATH_BOARD
    aspect_ratio: VideoAspectRatio = VideoAspectRatio.LANDSCAPE_16_9
    fps: int = Field(default=30, ge=15, le=60)
    scenes: list[StoryboardScene] = Field(default_factory=list)
    math_verified: bool = Field(default=True, description="数学场景是否已通过 math_verifier 确定性验算")
    math_verification_notes: list[str] = Field(default_factory=list)
    total_duration_ms: int = Field(default=0, ge=0)
    srt_subtitles: str = ""

    def recompute_total_duration_ms(self) -> int:
        """按每幕真实音频时长 + 幕间停顿重新汇总总时长（毫秒）。"""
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
        """返回每幕在全局时间轴上的 `[start_ms, end_ms]` 区间（供播放器进度条、字幕与逐帧导出统一使用）。"""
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
            cursor = end_ms + (int(sc.pause_after_ms) if idx < len(self.scenes) - 1 else min(600, int(sc.pause_after_ms)))
        return out
