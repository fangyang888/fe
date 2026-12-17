"""独立视频拉片学习库（VideoLearningKB）。

完全独立的新文件夹，零修改 `langgraph_py.doc_chunking`，通过组合调用复用其
TreeNode、父子卡片、ImageChunker/CodeChunker/TableChunker、SQLite 缓存与 Milvus Lite 混合检索。
"""

from .analyzer import (
    BaseVideoAnalyzer,
    GeminiVisionAnalyzer,
    LocalHeuristicAnalyzer,
    OpenAIVisionAnalyzer,
    create_video_analyzer,
)
from .scene_splitter import split_video_into_shots
from .schemas import ShotAnalysis, ShotSegment, VideoBreakdown, VideoMetadata
from .service import (
    BatchVideoIngestSummary,
    DEFAULT_VIDEO_KB_DIR,
    DEFAULT_VIDEO_KB_ID,
    VIDEO_DIRECTOR_SYSTEM_PROMPT,
    VideoIngestOutcome,
    VideoLearningKB,
)
from .tree_builder import build_video_tree, render_breakdown_markdown, save_breakdown_artifacts

__all__ = [
    "VideoLearningKB",
    "VideoIngestOutcome",
    "BatchVideoIngestSummary",
    "DEFAULT_VIDEO_KB_DIR",
    "DEFAULT_VIDEO_KB_ID",
    "VIDEO_DIRECTOR_SYSTEM_PROMPT",
    "BaseVideoAnalyzer",
    "GeminiVisionAnalyzer",
    "OpenAIVisionAnalyzer",
    "LocalHeuristicAnalyzer",
    "create_video_analyzer",
    "split_video_into_shots",
    "build_video_tree",
    "render_breakdown_markdown",
    "save_breakdown_artifacts",
    "ShotSegment",
    "ShotAnalysis",
    "VideoMetadata",
    "VideoBreakdown",
]
