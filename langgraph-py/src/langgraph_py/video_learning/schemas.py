"""视频拉片学习库（video_learning）核心数据模型。

独立封装，完全不侵入 `langgraph_py.doc_chunking` 源码；
产出的 `VideoBreakdown` 可一键转换为 `doc_chunking.TreeNode` 与人工可编辑拉片 Markdown。
"""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class ShotSegment(BaseModel):
    """物理层切分出的单个镜头片段（由 OpenCV/FFmpeg 本地提取）。"""

    shot_index: int = Field(description="镜头序号（从 1 开始）")
    start_sec: float = Field(description="镜头起始时间（秒）")
    end_sec: float = Field(description="镜头结束时间（秒）")
    duration_sec: float = Field(description="镜头时长（秒）")
    start_frame: int = Field(default=0)
    end_frame: int = Field(default=0)
    keyframe_start: str = Field(default="", description="起始关键帧本地路径")
    keyframe_mid: str = Field(default="", description="中段高光关键帧本地路径")
    keyframe_end: str = Field(default="", description="结束关键帧本地路径")
    contact_strip: str = Field(default="", description="三联缩略图路径（供多模态 VLM 低成本拉片）")
    motion_score: float = Field(default=0.0, description="本地估算画面运镜/动态强度（0~10）")
    audio_rms_db: float = Field(default=-60.0, description="该镜头平均音频响度（dB）")
    dominant_colors: list[str] = Field(default_factory=list, description="主色调 HEX 列表")

    @property
    def timecode(self) -> str:
        return f"{self.start_sec:05.2f}s - {self.end_sec:05.2f}s"


class ShotAnalysis(BaseModel):
    """语义层拉片分析结果（由多模态 VLM 或人工笔记产出，聚焦影视导演可复用经验）。"""

    shot_index: int
    title: str = Field(default="", description="镜头简短标题，例如「光束横扫点亮现代玻璃幕墙」")
    shot_scale: str = Field(default="", description="景别，如 特写 / 中景 / 大全景 / 航拍俯视 / 第一人称POV")
    camera_motion: str = Field(default="", description="运镜方式，如 推进 / 环绕 / FPV穿梭 / 固定延时 / 甩镜")
    lighting_and_vfx: str = Field(default="", description="光影与特效，如 一抹暖金体积光、镜头光晕、线框扫描、粒子")
    architecture_and_material: str = Field(
        default="", description="主体与材质质感（为何有精装感/高级感：玻璃反射、水波、植被、室内光等）"
    )
    transition_in: str = Field(default="", description="入场转场手法，如 光幕扫屏 / 遮罩穿越 / 匹配剪辑 / 硬切")
    transition_out: str = Field(default="", description="出场转场手法")
    hud_and_typography: str = Field(
        default="", description="边介绍边展示的文字/标注/HUD 排版动效（无则写「无」）"
    )
    audio_and_rhythm: str = Field(default="", description="音效与卡点（如 Whoosh、重低音、人声停顿、环境音）")
    immersion_secret: str = Field(default="", description="最核心的「代入感/高级感」来源总结")
    reusable_prompt: str = Field(default="", description="反向提炼的可复用 Veo / 生图英文 Prompt 骨架")
    style_tags: list[str] = Field(default_factory=list, description="检索标签，如 ['一抹光', '现代建筑', '3D环绕']")


class VideoMetadata(BaseModel):
    """参考视频基础技术参数。"""

    video_path: str
    file_name: str
    file_sha256: str = ""
    width: int = 0
    height: int = 0
    fps: float = 0.0
    duration_sec: float = 0.0
    has_audio: bool = False
    dominant_colors: list[str] = Field(default_factory=list)


class VideoBreakdown(BaseModel):
    """整条参考视频的完整拉片档案（同时保留物理切镜 + 导演级语义分析 + 用户批注）。"""

    video_id: str = Field(description="视频唯一标识，如 ref_fuzhou_01")
    title: str = Field(description="视频名称 / 学习主题")
    meta: VideoMetadata
    overall_style: str = Field(default="", description="全片视觉基调与导演风格总结")
    pacing_summary: str = Field(default="", description="全片叙事结构、剪辑节奏与情绪曲线")
    audio_style: str = Field(default="", description="配乐风格、音效设计与旁白特点")
    key_takeaways: list[str] = Field(default_factory=list, description="最值得复刻的 3~5 条核心技法")
    user_notes: str = Field(default="", description="用户指定的重点喜爱片段/批注（如「最喜欢 0:05 的光扫过建筑」）")
    tags: list[str] = Field(default_factory=list, description="全局风格标签")
    analyzer_name: str = Field(default="", description="使用的分析器名称")
    shots: list[ShotSegment] = Field(default_factory=list)
    analyses: list[ShotAnalysis] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    def analysis_by_index(self) -> dict[int, ShotAnalysis]:
        return {a.shot_index: a for a in self.analyses}
