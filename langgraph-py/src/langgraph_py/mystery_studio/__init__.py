"""`mystery_studio` — 暗黑历史阳谋 & 细思极恐冷知识 独立短视频创作工作台（端口 8096）。

独立代码目录：`src/langgraph_py/mystery_studio/`
独立素材目录：`data/mystery_studio_assets/`

复用本仓已验证的零额外费用底座：
- Gemini 优先编剧（失败自动回退百炼 Qwen）+ 16 个高完播历史阳谋/细思极恐选题库
- Gemini 免费悬疑说书人演播配音 + 暗黑电影程序化音效/BGM 自动闪避混音
- Chrome 直连 Google Flow（Pro 免费积分）生成暗黑电影动态镜头 + 0 积分暗黑水墨兜底
- 1080×1920 暗黑鎏金电影字幕渲染 + 一键自动填好抖音草稿（严格停在发布前）
"""

from .schemas import (
    DEFAULT_MYSTERY_ASSETS_DIR,
    DirectorStyle,
    MysteryCategory,
    MysteryDouyinCopy,
    MysteryEpisode,
    MysteryScene,
    MysterySfxTag,
    MysteryVoicePreset,
)

__all__ = [
    "DEFAULT_MYSTERY_ASSETS_DIR",
    "DirectorStyle",
    "MysteryCategory",
    "MysteryDouyinCopy",
    "MysteryEpisode",
    "MysteryScene",
    "MysterySfxTag",
    "MysteryVoicePreset",
]
