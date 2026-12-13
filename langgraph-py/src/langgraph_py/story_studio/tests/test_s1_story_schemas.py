"""S1 单元测试：语文绘本故事分镜模型、示范剧本（《守株待兔》/《灰姑娘》）与 TTS 绑定（全离线 0 费用）。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.story_studio import (
    StoryAspectRatio,
    StoryStoryboardBuilder,
    StoryStyle,
    export_asset_manifest,
    render_story_srt,
)


class TestS1StorySchemasAndPresets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.mock_tts_provider = MockK12TTS()
        self.tts = K12TTSService(
            provider=self.mock_tts_provider,
            cache_dir=self.tmp_dir / "audio",
            store=self.store,
        )
        self.builder = StoryStoryboardBuilder(tts=self.tts)

    def tearDown(self) -> None:
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_shou_zhu_dai_tu_and_cinderella_presets(self) -> None:
        presets = self.builder.list_presets()
        self.assertEqual(len(presets), 2)

        # 1) 《守株待兔》国风水墨寓言
        sb_sz = self.builder.build_story("守株待兔", aspect_ratio=StoryAspectRatio.LANDSCAPE_16_9)
        self.assertEqual(sb_sz.story_id, "story_shou_zhu_dai_tu")
        self.assertEqual(sb_sz.style, StoryStyle.CHINESE_INK)
        self.assertEqual(len(sb_sz.scenes), 6)
        self.assertGreaterEqual(len(sb_sz.hanzi_cards), 4)
        self.assertIn("宋人有耕者", sb_sz.source_excerpt)
        actions = {a.action_type for sc in sb_sz.scenes for a in sc.overlay_actions}
        self.assertTrue({"title_banner", "hanzi_card", "idiom_card", "moral_scroll", "prop_anim"}.issubset(actions))
        self.assertTrue(any(sc.checkpoint is not None for sc in sb_sz.scenes))
        self.assertIn("-->", sb_sz.srt_subtitles)

        # 2) 《灰姑娘》水彩童话（竖屏 9:16）
        sb_cn = self.builder.build_story("灰姑娘", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        self.assertEqual(sb_cn.story_id, "story_cinderella")
        self.assertEqual(sb_cn.style, StoryStyle.FAIRY_WATERCOLOR)
        self.assertEqual(sb_cn.aspect_ratio, StoryAspectRatio.PORTRAIT_9_16)
        self.assertEqual(len(sb_cn.scenes), 6)
        self.assertTrue(any(c.motion == "magic_transform" for sc in sb_cn.scenes for c in sc.characters))

        # 资产清单可用于对话生图与飞书云盘导入
        manifest = export_asset_manifest(sb_cn)
        self.assertEqual(manifest["story_id"], "story_cinderella")
        self.assertGreaterEqual(len(manifest["characters"]), 3)
        self.assertGreaterEqual(len(manifest["backgrounds"]), 3)

    def test_custom_story_template_and_tts_binding(self) -> None:
        sb = self.builder.build_story(
            "狐假虎威",
            category="成语寓言",
            style=StoryStyle.CHINESE_INK,
            bind_tts=True,
        )
        self.assertIn("狐假虎威", sb.title)
        self.assertEqual(len(sb.scenes), 3)
        self.assertGreater(self.mock_tts_provider.call_count, 0)
        for sc in sb.scenes:
            self.assertTrue(sc.audio_cache_key)
            self.assertTrue(sc.audio_url.startswith("/api/audio/"))
            self.assertTrue(Path(sc.audio_file_path).exists())
            self.assertGreater(len(sc.lip_envelope), 0)

        # 验证时间轴严格单调递增
        timings = sb.scene_timings()
        prev_end = 0
        for tm in timings:
            self.assertGreaterEqual(int(tm["start_ms"]), prev_end)
            self.assertGreater(int(tm["end_ms"]), int(tm["start_ms"]))
            prev_end = int(tm["end_ms"])
        self.assertIn("-->", render_story_srt(sb))


if __name__ == "__main__":
    unittest.main()
