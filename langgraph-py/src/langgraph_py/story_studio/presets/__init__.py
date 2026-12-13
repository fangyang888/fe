"""内置语文绘本示范剧本库（持续可扩展）。"""

from .cinderella import build_cinderella_storyboard
from .shou_zhu_dai_tu import build_shou_zhu_dai_tu_storyboard

STORY_PRESET_BUILDERS = {
    "shou_zhu_dai_tu": build_shou_zhu_dai_tu_storyboard,
    "守株待兔": build_shou_zhu_dai_tu_storyboard,
    "cinderella": build_cinderella_storyboard,
    "灰姑娘": build_cinderella_storyboard,
}

__all__ = [
    "STORY_PRESET_BUILDERS",
    "build_shou_zhu_dai_tu_storyboard",
    "build_cinderella_storyboard",
]
