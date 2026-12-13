"""V2 单元测试：双舞台 HTML5 卡通动画播放器 `video/stage.html` 与 Web 预览 API（全离线 0 费用）。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.web_app import create_k12_web_app


class TestV2VideoStageAndAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.mock_provider = MockK12TTS()
        self.tts = K12TTSService(
            provider=self.mock_provider,
            cache_dir=self.tmp_dir / "audio",
            store=self.store,
        )
        self.app = create_k12_web_app(
            kb_dir=self.tmp_dir / "empty_kb",
            store=self.store,
            tts=self.tts,
            llm=None,
            use_env_llm=False,
            use_env_tts=False,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_video_stage_html_has_puppets_actions_and_export_hooks(self) -> None:
        resp = self.client.get("/video/stage")
        self.assertEqual(resp.status_code, 200)
        html = resp.text

        # 5 套内置 SVG 纸偶角色
        for puppet in ("owl_teacher", "bear_teacher", "sarah", "mike", "miss_white"):
            self.assertIn(puppet, html, f"stage.html 缺少纸偶角色 {puppet}")

        # 数学与英语全部核心舞台动作渲染器
        for action in (
            "title_card",
            "fraction_pie_cut",
            "fraction_bar_merge",
            "rect_perimeter_trace",
            "vertical_calc_step",
            "formula_steps",
            "mistake_alert",
            "chant_banner",
            "word_card_pop",
            "phonics_split",
            "dialogue_bubble",
        ):
            self.assertIn(action, html, f"stage.html 缺少动作渲染器 {action}")

        # V3 Playwright 逐帧导出确定性接口 + iframe 消息协议
        for hook in ("window.__loadStoryboard", "window.__seekToMs", "window.__getStageInfo", "LOAD_STORYBOARD"):
            self.assertIn(hook, html, f"stage.html 缺少标准钩子 {hook}")

    def test_api_video_storyboard_math_offline_and_with_mock_tts(self) -> None:
        # 1) 离线 0 费用分镜（竖屏 9:16）
        r1 = self.client.post(
            "/api/video/storyboard",
            json={
                "subject": "数学",
                "topic": "18_平面图形与周长",
                "grade": 3,
                "semester": "上册",
                "aspect_ratio": "9:16",
                "bind_tts": False,
            },
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        sb1 = d1["storyboard"]
        self.assertEqual(sb1["layout"], "math_board")
        self.assertEqual(sb1["aspect_ratio"], "9:16")
        self.assertTrue(sb1["math_verified"])
        self.assertEqual(len(d1["timings"]), len(sb1["scenes"]))
        self.assertEqual(self.mock_provider.call_count, 0)

        # 2) 开启音频绑定（走 MockK12TTS）并验证 /api/audio/{cache_key} 可直接流式读取 WAV
        r2 = self.client.post(
            "/api/video/storyboard",
            json={
                "subject": "数学",
                "topic": "08_分数加减法",
                "grade": 3,
                "semester": "上册",
                "aspect_ratio": "16:9",
                "bind_tts": True,
            },
        )
        self.assertEqual(r2.status_code, 200)
        sb2 = r2.json()["storyboard"]
        self.assertGreater(self.mock_provider.call_count, 0)
        first_url = sb2["scenes"][0]["audio_url"]
        self.assertTrue(first_url.startswith("/api/audio/"))
        audio_resp = self.client.get(first_url)
        self.assertEqual(audio_resp.status_code, 200)
        self.assertTrue(audio_resp.content.startswith(b"RIFF"))

    def test_api_video_storyboard_english_theater_with_audio(self) -> None:
        resp = self.client.post(
            "/api/video/storyboard",
            json={
                "subject": "英语",
                "unit_hint": "Unit 1",
                "grade": 3,
                "semester": "上册",
                "bind_tts": True,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        sb = data["storyboard"]
        self.assertEqual(sb["layout"], "english_theater")
        self.assertEqual(sb["subject"], "英语")
        actions = {a["action_type"] for sc in sb["scenes"] for a in sc["board_actions"]}
        self.assertIn("word_card_pop", actions)
        self.assertIn("phonics_split", actions)
        self.assertIn("dialogue_bubble", actions)
        self.assertTrue(all(sc["audio_url"].startswith("/api/audio/") for sc in sb["scenes"]))


if __name__ == "__main__":
    unittest.main()
