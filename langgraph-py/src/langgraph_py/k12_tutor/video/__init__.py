"""`k12_tutor.video` — 独立解耦的数学/英语卡通动画微课与视频导出子包（V1 ~ V4）。"""

from pathlib import Path

from .exporter import (
    DEFAULT_VIDEO_CACHE_DIR,
    ExportPrerequisiteError,
    ExportPrerequisites,
    IntroClipProvider,
    K12VideoExporter,
    VideoExportResult,
    build_ffmpeg_command,
    check_export_prerequisites,
    compute_storyboard_cache_key,
    merge_storyboard_audio_wav,
    resolve_resolution,
)
from .schemas import (
    AvatarCue,
    AvatarGesture,
    AvatarMood,
    BoardAction,
    InteractiveCheckpoint,
    StoryboardScene,
    VideoAspectRatio,
    VideoLayout,
    VideoStoryboard,
)
from .storyboard import (
    StoryboardGenerator,
    extract_wav_lip_envelope,
    render_srt,
    synthesize_fallback_lip_envelope,
)

STAGE_HTML_PATH = Path(__file__).with_name("stage.html")

__all__ = [
    "STAGE_HTML_PATH",
    "DEFAULT_VIDEO_CACHE_DIR",
    "ExportPrerequisiteError",
    "ExportPrerequisites",
    "IntroClipProvider",
    "K12VideoExporter",
    "VideoExportResult",
    "build_ffmpeg_command",
    "check_export_prerequisites",
    "compute_storyboard_cache_key",
    "merge_storyboard_audio_wav",
    "resolve_resolution",
    "VideoLayout",
    "VideoAspectRatio",
    "AvatarMood",
    "AvatarGesture",
    "AvatarCue",
    "BoardAction",
    "InteractiveCheckpoint",
    "StoryboardScene",
    "VideoStoryboard",
    "StoryboardGenerator",
    "extract_wav_lip_envelope",
    "synthesize_fallback_lip_envelope",
    "render_srt",
]
