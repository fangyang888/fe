"""S4 端到端集成测试：Story Studio 独立工坊 Web（8092）+ 网页上传自动抠图 + 飞书同步 + MP4 导出/下载（全离线 0 费用）。"""

from __future__ import annotations

import base64
from collections.abc import Iterator
import io
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from PIL import Image, ImageDraw
from starlette.testclient import TestClient

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache, K12TTSService, MockK12TTS
from langgraph_py.story_studio import (
    StoryAssetManager,
    StoryVideoExporter,
    create_story_studio_app,
)


def _sample_jpeg_b64() -> str:
    img = Image.new("RGB", (200, 200), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.ellipse([45, 35, 155, 165], fill=(210, 145, 95), outline=(70, 40, 20), width=4)
    d.ellipse([75, 75, 92, 92], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_fake_story_exporter(cache_dir: Path, mgr: StoryAssetManager) -> StoryVideoExporter:
    def fake_frames(sb, width: int, height: int, fps: int, cb) -> Iterator[bytes]:
        total = min(10, max(1, int(math.ceil(sb.total_duration_ms * fps / 1000.0))))
        for i in range(total):
            if cb:
                cb(i + 1, total, f"mock {i + 1}")
            yield b"\xff\xd8\xff\xd9"

    def fake_ffmpeg(cmd: list[str], frames: Iterator[bytes]) -> None:
        list(frames)
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x00\x00\x00\x18ftypmp42STORY_FAKE_MP4")

    return StoryVideoExporter(
        cache_dir=cache_dir,
        asset_manager=mgr,
        frame_generator=fake_frames,
        ffmpeg_runner=fake_ffmpeg,
    )


class TestS4StoryStudioExporterAndWeb(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.tts = K12TTSService(
            provider=MockK12TTS(),
            cache_dir=self.tmp_dir / "audio",
            store=self.store,
        )
        self.remote = InMemoryRemoteAudioCache()
        self.mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", remote_cache=self.remote)
        self.exporter = _make_fake_story_exporter(self.tmp_dir / "videos", self.mgr)
        self.app = create_story_studio_app(
            assets_dir=self.tmp_dir / "assets",
            asset_manager=self.mgr,
            video_exporter=self.exporter,
            tts=self.tts,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.mgr.close()
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_workbench_upload_cutout_bind_sync_and_render_end_to_end(self) -> None:
        # 1) 工作台首页、独立舞台与预设接口
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/story/stage").status_code, 200)
        pr = self.client.get("/api/story/presets")
        self.assertEqual(pr.status_code, 200)
        self.assertEqual(len(pr.json()["presets"]), 2)
        self.assertTrue(pr.json()["feishu_enabled"])

        # 2) 通过网页接口上传白底角色图 -> 自动透明抠图 -> 可读取 PNG 且已备份至 L2
        up = self.client.post(
            "/api/story/assets/upload",
            json={
                "kind": "character",
                "asset_key": "shou_zhu_dai_tu/farmer_happy",
                "data_base64": _sample_jpeg_b64(),
                "cutout": True,
                "upload_remote": True,
            },
        )
        self.assertEqual(up.status_code, 200)
        udata = up.json()
        self.assertTrue(udata["has_alpha"])
        self.assertEqual(self.remote.upload_count, 1)

        img_resp = self.client.get(udata["asset_url"])
        self.assertEqual(img_resp.status_code, 200)
        self.assertEqual(img_resp.headers["content-type"], "image/png")
        with Image.open(io.BytesIO(img_resp.content)) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.getpixel((0, 0))[3], 0)

        # 3) 上传 Google Flow 真动画 MP4 片段 -> 验证流式读取、自动备份至 L2 并绑定到第 1 幕
        clip_up = self.client.post(
            "/api/story/clips/upload?asset_key=shou_zhu_dai_tu/clip_s1_farming&upload_remote=true",
            content=b"\x00\x00\x00\x18ftypmp42FLOW_VEO_CLIP_DATA",
            headers={"Content-Type": "video/mp4"},
        )
        self.assertEqual(clip_up.status_code, 200)
        cdata = clip_up.json()
        self.assertEqual(cdata["kind"], "clip")
        self.assertEqual(self.remote.upload_count, 2)
        clip_get = self.client.get(cdata["asset_url"])
        self.assertEqual(clip_get.status_code, 200)
        self.assertEqual(clip_get.headers["content-type"], "video/mp4")
        self.assertIn(b"FLOW_VEO_CLIP_DATA", clip_get.content)

        # 4) 生成《守株待兔》分镜并绑定透明立绘 + Flow MP4 视频片段 + Mock TTS 音频
        sb_resp = self.client.post(
            "/api/story/storyboard",
            json={"story": "守株待兔", "aspect_ratio": "16:9", "bind_tts": True},
        )
        self.assertEqual(sb_resp.status_code, 200)
        sb_data = sb_resp.json()
        sb = sb_data["storyboard"]
        self.assertTrue(sb["scenes"][0]["video_clip_url"].startswith("/api/story/assets/clip/"))
        self.assertTrue(sb["scenes"][0]["has_full_scene_art"])
        self.assertTrue(sb["scenes"][0]["flow_prompt"])
        self.assertGreaterEqual(len(sb_data["manifest"]["scenes"]), 6)
        self.assertTrue(sb["scenes"][0]["characters"][0]["sprite_url"].startswith("/api/story/assets/character/"))
        audio_url = sb["scenes"][0]["audio_url"]
        self.assertTrue(audio_url.startswith("/api/audio/"))
        self.assertEqual(self.client.get(audio_url).status_code, 200)

        # 4) 飞书双向同步接口
        sync_resp = self.client.post("/api/story/assets/sync", json={})
        self.assertEqual(sync_resp.status_code, 200)
        self.assertTrue(sync_resp.json()["remote_enabled"])

        # 5) 同步与异步 MP4 导出 + 下载校验
        r_sync = self.client.post(
            "/api/story/render",
            json={"story": "守株待兔", "quality": "720p", "fps": 15, "sync": True},
        )
        self.assertEqual(r_sync.status_code, 200)
        sres = r_sync.json()
        mp4 = self.client.get(sres["download_mp4_url"])
        self.assertEqual(mp4.status_code, 200)
        self.assertIn(b"STORY_FAKE_MP4", mp4.content)
        srt = self.client.get(sres["download_srt_url"])
        self.assertEqual(srt.status_code, 200)
        self.assertIn("-->", srt.text)

        # 异步导出《灰姑娘》
        r_async = self.client.post(
            "/api/story/render",
            json={"story": "灰姑娘", "aspect_ratio": "9:16", "quality": "720p", "fps": 15, "sync": False},
        )
        self.assertEqual(r_async.status_code, 202)
        job_id = r_async.json()["job_id"]
        final = None
        for _ in range(30):
            jr = self.client.get(f"/api/story/jobs/{job_id}")
            self.assertEqual(jr.status_code, 200)
            final = jr.json()
            if final["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertIsNotNone(final)
        self.assertEqual(final["status"], "done")
        self.assertTrue(final["result"]["download_mp4_url"].startswith("/api/story/download/"))

    def test_render_returns_412_when_prerequisites_missing(self) -> None:
        raw_app = create_story_studio_app(
            assets_dir=self.tmp_dir / "raw_assets",
            tts=self.tts,
            enable_env_feishu=False,
        )
        with (
            TestClient(raw_app) as rc,
            mock.patch("langgraph_py.k12_tutor.video.exporter.resolve_ffmpeg_bin", return_value=""),
            mock.patch("langgraph_py.k12_tutor.video.exporter.importlib.util.find_spec", return_value=None),
        ):
            r = rc.post("/api/story/render", json={"story": "守株待兔", "sync": False})
            self.assertEqual(r.status_code, 412)
            self.assertIn("ffmpeg", r.json()["error"])


if __name__ == "__main__":
    unittest.main()
