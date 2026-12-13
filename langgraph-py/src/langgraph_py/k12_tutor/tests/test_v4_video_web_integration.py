"""V4 端到端集成测试：主 Web 界面「动画微课剧场」页签 + MP4 导出/进度轮询/下载 API（全离线 0 费用）。"""

from __future__ import annotations

from collections.abc import Iterator
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from starlette.testclient import TestClient

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.video import K12VideoExporter
from langgraph_py.k12_tutor.web_app import create_k12_web_app


def _make_fake_exporter(cache_dir: Path) -> K12VideoExporter:
    def fake_frames(storyboard, width: int, height: int, fps: int, progress_cb) -> Iterator[bytes]:
        total = max(1, int(math.ceil(storyboard.total_duration_ms * fps / 1000.0)))
        for i in range(min(total, 12)):
            if progress_cb:
                progress_cb(i + 1, min(total, 12), f"frame {i + 1}")
            yield b"\xff\xd8\xff\xd9"

    def fake_ffmpeg(cmd: list[str], frames: Iterator[bytes]) -> None:
        list(frames)
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x00\x00\x00\x18ftypmp42FAKE_MP4_DATA")

    return K12VideoExporter(
        cache_dir=cache_dir,
        frame_generator=fake_frames,
        ffmpeg_runner=fake_ffmpeg,
    )


class TestV4VideoWebIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.tts = K12TTSService(
            provider=MockK12TTS(),
            cache_dir=self.tmp_dir / "audio",
            store=self.store,
        )
        self.fake_exporter = _make_fake_exporter(self.tmp_dir / "videos")
        self.app = create_k12_web_app(
            kb_dir=self.tmp_dir / "empty_kb",
            store=self.store,
            tts=self.tts,
            video_exporter=self.fake_exporter,
            use_env_llm=False,
            use_env_tts=False,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_web_ui_contains_video_theater_tab_and_lesson_shortcut(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.text
        self.assertIn("动画微课剧场", html)
        self.assertIn('id="tab-video"', html)
        self.assertIn('/video/stage?embed=1', html)
        self.assertIn("watchCurrentLessonAsVideo()", html)
        self.assertIn("startVideoMp4Export()", html)

    def test_prerequisites_sync_async_render_and_download_flow(self) -> None:
        # 1) 环境探测接口
        pr = self.client.get("/api/video/prerequisites")
        self.assertEqual(pr.status_code, 200)
        pdata = pr.json()
        self.assertIn("ffmpeg_available", pdata)
        self.assertIn("playwright_available", pdata)
        self.assertIn("install_hint", pdata)

        # 2) 同步导出 + 下载 MP4 与 SRT
        r_sync = self.client.post(
            "/api/video/render",
            json={
                "subject": "数学",
                "topic": "02_加法和减法",
                "grade": 3,
                "semester": "上册",
                "quality": "720p",
                "fps": 15,
                "sync": True,
            },
        )
        self.assertEqual(r_sync.status_code, 200)
        sdata = r_sync.json()
        self.assertEqual(sdata["status"], "done")
        vid = sdata["result"]["video_id"]

        mp4_resp = self.client.get(sdata["download_mp4_url"])
        self.assertEqual(mp4_resp.status_code, 200)
        self.assertEqual(mp4_resp.headers["content-type"], "video/mp4")
        self.assertIn(b"ftypmp42", mp4_resp.content)

        srt_resp = self.client.get(sdata["download_srt_url"])
        self.assertEqual(srt_resp.status_code, 200)
        self.assertIn("-->", srt_resp.text)

        # 非法 video_id 防路径穿越拦截
        bad_resp = self.client.get("/api/video/download/..%2Fsecret")
        self.assertIn(bad_resp.status_code, (400, 404))

        # 3) 异步导出任务轮询（英语情景剧场）
        r_async = self.client.post(
            "/api/video/render",
            json={
                "subject": "英语",
                "unit_hint": "Unit 1",
                "grade": 3,
                "semester": "上册",
                "quality": "720p",
                "fps": 15,
                "sync": False,
            },
        )
        self.assertEqual(r_async.status_code, 202)
        job_id = r_async.json()["job_id"]
        final_job = None
        for _ in range(30):
            jr = self.client.get(f"/api/video/jobs/{job_id}")
            self.assertEqual(jr.status_code, 200)
            final_job = jr.json()
            if final_job["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertIsNotNone(final_job)
        self.assertEqual(final_job["status"], "done")
        self.assertTrue(final_job["result"]["download_mp4_url"].startswith("/api/video/download/"))
        self.assertNotEqual(final_job["result"]["video_id"], vid)

    def test_render_returns_412_when_prerequisites_missing(self) -> None:
        raw_app = create_k12_web_app(
            kb_dir=self.tmp_dir / "empty_kb",
            store=self.store,
            tts=self.tts,
            video_cache_dir=self.tmp_dir / "videos_raw",
            use_env_llm=False,
            use_env_tts=False,
        )
        with (
            TestClient(raw_app) as raw_client,
            mock.patch("langgraph_py.k12_tutor.video.exporter.resolve_ffmpeg_bin", return_value=""),
            mock.patch("langgraph_py.k12_tutor.video.exporter.importlib.util.find_spec", return_value=None),
        ):
            r = raw_client.post(
                "/api/video/render",
                json={"subject": "数学", "topic": "08_分数加减法", "sync": False},
            )
            self.assertEqual(r.status_code, 412)
            body = r.json()
            self.assertIn("ffmpeg", body["error"])
            self.assertIn("prerequisites", body)


if __name__ == "__main__":
    unittest.main()
