"""A4 单元测试：网页全自动导演台 API + 单幕审片批注热修 + 抖音 4 件套发布包与半自动草稿填表助手（全离线 0 费用）。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import tempfile
import time
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.story_studio import (
    MockImageProvider,
    MockVideoClipProvider,
    StoryAssetManager,
    StoryDirector,
    StoryPipelineRunner,
    StoryVideoExporter,
    create_story_studio_app,
    list_publish_bundles,
    parse_douyin_post_txt,
    prefill_douyin_creator_draft,
)


class TestA4WebDirectorAndDouyinHelper(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.tts = K12TTSService(provider=MockK12TTS(), cache_dir=self.tmp_dir / "audio", store=self.store)
        self.mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", enable_env_feishu=False)

        def fake_frames(sb, width: int, height: int, fps: int, cb) -> Iterator[bytes]:
            yield b"\xff\xd8\xff\xd9"

        def fake_ffmpeg(cmd: list[str], frames: Iterator[bytes]) -> None:
            list(frames)
            out = Path(cmd[-1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"\x00\x00\x00\x18ftypmp42A4_DIRECTOR_MP4")

        self.exporter = StoryVideoExporter(
            cache_dir=self.tmp_dir / "assets" / "videos",
            asset_manager=self.mgr,
            frame_generator=fake_frames,
            ffmpeg_runner=fake_ffmpeg,
        )
        self.clip_prov = MockVideoClipProvider()
        self.runner = StoryPipelineRunner(
            asset_manager=self.mgr,
            director=StoryDirector(use_env_llm=False, scripts_dir=self.tmp_dir / "scripts"),
            tts=self.tts,
            image_provider=MockImageProvider(),
            video_provider_factory=lambda _kind: self.clip_prov,
            video_exporter=self.exporter,
            checkpoint_db_path=self.tmp_dir / "pipeline.db",
            publish_root=self.tmp_dir / "publish",
        )
        self.app = create_story_studio_app(
            assets_dir=self.tmp_dir / "assets",
            asset_manager=self.mgr,
            video_exporter=self.exporter,
            pipeline_runner=self.runner,
            tts=self.tts,
            enable_env_feishu=False,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.mgr.close()
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_director_console_html_pipeline_hotfix_and_douyin_draft_end_to_end(self) -> None:
        # 1) 网页首页包含一键全自动导演台、单幕审片批注与抖音发布包抽屉
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("一键全自动生产流水线", home.text)
        self.assertIn("runAutoPipeline()", home.text)
        self.assertIn("hotfixScene(", home.text)
        self.assertIn("prefillDouyin(", home.text)

        # 2) 异步启动全自动流水线（默认 9:16 抖音竖屏）
        r_run = self.client.post(
            "/api/story/pipeline/run",
            json={
                "stories": ["守株待兔"],
                "aspect_ratio": "9:16",
                "style_recipe": "clay_stopmotion",
                "video_provider": "mock",
                "quality": "720p",
                "sync": False,
            },
        )
        self.assertEqual(r_run.status_code, 202)
        job_id = r_run.json()["job_id"]
        final = None
        for _ in range(50):
            jr = self.client.get(f"/api/story/pipeline/jobs/{job_id}")
            self.assertEqual(jr.status_code, 200)
            final = jr.json()
            if final["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertIsNotNone(final)
        self.assertEqual(final["status"], "done")
        self.assertEqual(len(final["results"]), 1)
        bundle = final["results"][0]["publish_bundle"]
        self.assertTrue(bundle["qa_passed"])
        self.assertEqual(len(self.clip_prov.calls), 6)

        # 3) 单幕审片批注热修：仅重绘第 3 幕，其余 5 幕 0 成本命中缓存
        r_hot = self.client.post(
            "/api/story/pipeline/hotfix",
            json={
                "story": "守株待兔",
                "thread_id": final["results"][0]["thread_id"],
                "scene_seq": 3,
                "review_note": "farmer laughs even brighter",
                "video_provider": "mock",
                "sync": True,
            },
        )
        self.assertEqual(r_hot.status_code, 200)
        hdata = r_hot.json()["result"]
        self.assertEqual(hdata["clips_report"]["generated_count"], 1)
        self.assertEqual(hdata["clips_report"]["cached_count"], 5)
        self.assertEqual(len(self.clip_prov.calls), 7)
        self.assertIn("farmer laughs even brighter", self.clip_prov.calls[-1]["prompt"])

        # 4) 列出 4 件套发布包 + 抖音草稿解析与 dry_run 校验（严格停在发布按钮前）
        pub_list = self.client.get("/api/story/publish/list")
        self.assertEqual(pub_list.status_code, 200)
        bundles = pub_list.json()["bundles"]
        self.assertEqual(len(bundles), 1)
        self.assertEqual(bundles[0]["aspect_ratio"], "9:16")

        parsed_txt = parse_douyin_post_txt(bundle["douyin_post_txt"])
        self.assertIn("守株待兔", parsed_txt["title"])
        self.assertTrue(len(parsed_txt["hashtags"]) >= 3)

        draft_resp = self.client.post(
            "/api/story/publish/douyin-draft",
            json={"bundle_dir": bundle["bundle_dir"], "dry_run": True},
        )
        self.assertEqual(draft_resp.status_code, 200)
        dbody = draft_resp.json()
        self.assertTrue(dbody["ok"])
        self.assertEqual(dbody["status"], "dry_run")
        self.assertTrue(dbody["stopped_before_publish"])
        self.assertIn("守株待兔", dbody["payload"]["title"])

        # 直接验证 list_publish_bundles 与未开启 CDP 端口时的友好错误返回
        self.assertEqual(len(list_publish_bundles(self.tmp_dir / "publish")), 1)
        closed_res = prefill_douyin_creator_draft(bundle["bundle_dir"], cdp_url="http://127.0.0.1:19998", dry_run=False)
        self.assertFalse(closed_res.ok)
        self.assertTrue(closed_res.stopped_before_publish)
        self.assertIn("--remote-debugging-port=19998", closed_res.error)


if __name__ == "__main__":
    unittest.main()
