"""S3 单元测试：2.5D 语文绘本剧场 `story_studio/stage.html` 完整性与确定性接口校验（全离线 0 费用）。"""

from __future__ import annotations

import unittest

from langgraph_py.story_studio import STORY_STAGE_HTML_PATH


class TestS3StoryStage(unittest.TestCase):
    def test_stage_html_has_backdrops_chinese_overlays_motions_and_export_hooks(self) -> None:
        self.assertTrue(STORY_STAGE_HTML_PATH.exists())
        html = STORY_STAGE_HTML_PATH.read_text(encoding="utf-8")

        # 6 套国风/童话内置兜底背景
        for theme in ("ink_field", "ink_dusk", "ink_scroll", "fairy_cottage", "fairy_night", "fairy_castle"):
            self.assertIn(theme, html, f"stage.html 缺少兜底背景主题 {theme}")

        # 6 种语文绘本浮层与道具动作
        for action in ("title_banner", "hanzi_card", "idiom_card", "moral_scroll", "story_dialogue", "prop_anim"):
            self.assertIn(action, html, f"stage.html 缺少语文动作 {action}")

        # Ken Burns 镜头 + 透明立绘动效 + 粒子特效
        for token in (
            "zoom_in",
            "zoom_out",
            "pan_left",
            "pan_right",
            "magic_transform",
            "dash_in",
            "sparkles",
            "leaves",
            "midnight_clock",
            "stump_bump",
        ):
            self.assertIn(token, html, f"stage.html 缺少动效标识 {token}")

        # 确定性导出钩子与 iframe 消息协议
        for hook in ("window.__loadStoryboard", "window.__seekToMs", "window.__getStageInfo", "LOAD_STORYBOARD"):
            self.assertIn(hook, html, f"stage.html 缺少标准钩子 {hook}")


if __name__ == "__main__":
    unittest.main()
