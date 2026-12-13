"""A2 单元测试：三引擎动画自动生成队列（Flow CDP 诊断 + 0 积分 2×2 定格切片真编码 MP4 + 百炼 Wan 异步 + 缓存保护与单幕热修）。"""

from __future__ import annotations

import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image, ImageDraw

from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache
from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin
from langgraph_py.story_studio import (
    BailianWanVideoProvider,
    BaseStoryImageProvider,
    ChromeFlowClipProvider,
    MockImageProvider,
    MockVideoClipProvider,
    StopMotionSpriteProvider,
    StoryAspectRatio,
    StoryAssetManager,
    StoryStoryboardBuilder,
    build_chrome_cdp_launch_command,
    build_video_clip_provider,
    generate_story_clips,
    slice_sprite_sheet_2x2,
)


class _QuadrantSheetImageProvider(BaseStoryImageProvider):
    """生成 4 象限纯色不同的 2×2 网格图，精确校验切片顺序与边框裁切。"""

    provider_name = "mock_quadrant_sheet"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "background",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        self.calls.append({"prompt": prompt, "ref": str(reference_image_path) if reference_image_path else ""})
        im = Image.new("RGB", (512, 512), (255, 255, 255))
        d = ImageDraw.Draw(im)
        # 左上红、右上绿、左下蓝、右下黄，中间留 6px 黑分割线
        d.rectangle([0, 0, 252, 252], fill=(220, 40, 40))
        d.rectangle([260, 0, 512, 252], fill=(40, 200, 60))
        d.rectangle([0, 260, 252, 512], fill=(40, 80, 220))
        d.rectangle([260, 260, 512, 512], fill=(235, 205, 40))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


class _FakeHTTPResp:
    def __init__(self, status_code: int, payload: dict | None = None, content: bytes = b"", text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.content = content
        self.text = text

    def json(self) -> dict:
        return self._payload


class TestA2VideoProviders(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_stopmotion_2x2_slicing_and_real_mp4_encoding(self) -> None:
        sheet_prov = _QuadrantSheetImageProvider()
        raw_sheet = sheet_prov.generate_image("test 2x2")
        frames = slice_sprite_sheet_2x2(raw_sheet)
        self.assertEqual(len(frames), 4)
        # 验证象限颜色严格按 左上(红) -> 右上(绿) -> 左下(蓝) -> 右下(黄)
        c0 = frames[0].getpixel((frames[0].width // 2, frames[0].height // 2))
        c1 = frames[1].getpixel((frames[1].width // 2, frames[1].height // 2))
        c2 = frames[2].getpixel((frames[2].width // 2, frames[2].height // 2))
        c3 = frames[3].getpixel((frames[3].width // 2, frames[3].height // 2))
        self.assertGreater(c0[0], 180)
        self.assertGreater(c1[1], 160)
        self.assertGreater(c2[2], 180)
        self.assertGreater(c3[0], 180)
        self.assertGreater(c3[1], 160)

        ff = resolve_ffmpeg_bin()
        if ff:
            sb = StoryStoryboardBuilder().build_story("shou_zhu_dai_tu", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
            ref_img = self.tmp_dir / "hero.png"
            ref_img.write_bytes(MockImageProvider().generate_image("hero", size="256*256"))

            stop_prov = StopMotionSpriteProvider(
                image_provider=sheet_prov,
                duration_sec=1.5,
                hold_fps=4,
                quality="720p",
            )
            out_mp4 = self.tmp_dir / "stop_s1.mp4"
            res_path, used_prompt = stop_prov.generate_clip(
                sb.scenes[0],
                output_path=out_mp4,
                aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
                style_recipe="clay_stopmotion",
                reference_images=[ref_img],
                review_note="make it brighter",
            )
            self.assertTrue(res_path.exists() and res_path.stat().st_size > 2000)
            self.assertIn("2x2", used_prompt.lower())
            self.assertIn("make it brighter", used_prompt)
            self.assertEqual(stop_prov.credits_per_clip, 0)

            # 用 ffmpeg 校验产物为合法 720x1280 竖屏 H.264 视频
            probe = subprocess.run([ff, "-i", str(res_path)], capture_output=True, text=True)
            self.assertIn("720x1280", probe.stderr)
            self.assertIn("h264", probe.stderr.lower())

    def test_batch_queue_cache_protection_retry_and_single_scene_hotfix(self) -> None:
        remote = InMemoryRemoteAudioCache()
        mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", remote_cache=remote)
        sb = StoryStoryboardBuilder().build_story("shou_zhu_dai_tu", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        try:
            # 模拟第 2 幕首次失败、第 2 次重试成功
            mock_prov = MockVideoClipProvider(fail_times_by_seq={2: 1})
            mock_prov.credits_per_clip = 12
            events: list[tuple[int, str]] = []
            rep1 = generate_story_clips(
                sb,
                mgr,
                mock_prov,
                style_recipe="pixar_3d_warm",
                max_retries=2,
                upload_remote=True,
                progress_cb=lambda cur, tot, st, msg: events.append((cur, st)),
            )
            self.assertEqual(rep1.generated_count, 6)
            self.assertEqual(rep1.cached_count, 0)
            self.assertEqual(rep1.failed_count, 0)
            self.assertEqual(rep1.estimated_credits_used, 72)
            self.assertEqual(remote.upload_count, 6)
            # 第 2 幕经历了 2 次尝试
            s2_item = next(it for it in rep1.items if it.seq_no == 2)
            self.assertEqual(s2_item.attempts, 2)
            self.assertTrue(events)

            # 第二次全量跑：6/6 命中缓存，0 调用、0 积分消耗（防浪费保护）
            calls_after_r1 = len(mock_prov.calls)
            rep2 = generate_story_clips(sb, mgr, mock_prov, style_recipe="pixar_3d_warm")
            self.assertEqual(rep2.cached_count, 6)
            self.assertEqual(rep2.generated_count, 0)
            self.assertEqual(rep2.estimated_credits_used, 0)
            self.assertEqual(len(mock_prov.calls), calls_after_r1)

            # 单幕批注热修：仅重绘第 4 幕并附带导演修改意见，其余 5 幕 0 成本复用缓存
            rep3 = generate_story_clips(
                sb,
                mgr,
                mock_prov,
                style_recipe="pixar_3d_warm",
                regenerate_scenes=[4],
                review_notes={4: "autumn wind stronger, sadder expression"},
            )
            self.assertEqual(rep3.generated_count, 1)
            self.assertEqual(rep3.cached_count, 5)
            self.assertEqual(rep3.estimated_credits_used, 12)
            self.assertEqual(len(mock_prov.calls), calls_after_r1 + 1)
            self.assertIn("autumn wind stronger", mock_prov.calls[-1]["prompt"])
        finally:
            mgr.close()

    def test_bailian_wan_async_i2v_and_flow_cdp_diagnostics(self) -> None:
        sb = StoryStoryboardBuilder().build_story("shou_zhu_dai_tu", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        ref_img = self.tmp_dir / "farmer.png"
        ref_img.write_bytes(MockImageProvider().generate_image("farmer", size="128*128"))
        submitted_bodies: list[dict] = []
        poll_count = {"n": 0}

        def fake_post(url: str, *, headers: dict, json: dict, timeout: float):
            submitted_bodies.append(json)
            return _FakeHTTPResp(200, {"output": {"task_id": "wan_task_99"}})

        def fake_get(url: str, *, headers: dict | None = None, timeout: float = 20.0):
            if "tasks/wan_task_99" in url:
                poll_count["n"] += 1
                if poll_count["n"] == 1:
                    return _FakeHTTPResp(200, {"output": {"task_status": "RUNNING"}})
                return _FakeHTTPResp(
                    200,
                    {"output": {"task_status": "SUCCEEDED", "video_url": "https://cdn.example.com/wan_99.mp4"}},
                )
            return _FakeHTTPResp(200, content=b"\x00\x00\x00\x18ftypmp42WAN_VIDEO_BYTES")

        wan = BailianWanVideoProvider(
            api_key="fake-ds-key",
            poll_interval_sec=0.01,
            http_post=fake_post,
            http_get=fake_get,
        )
        out_mp4 = self.tmp_dir / "wan_s1.mp4"
        res_p, _ = wan.generate_clip(
            sb.scenes[0],
            output_path=out_mp4,
            aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
            reference_images=[ref_img],
        )
        self.assertIn(b"WAN_VIDEO_BYTES", res_p.read_bytes())
        self.assertEqual(submitted_bodies[0]["model"], "wan2.6-i2v")
        self.assertEqual(submitted_bodies[0]["parameters"]["size"], "720*1280")
        self.assertTrue(submitted_bodies[0]["input"]["img_url"].startswith("data:image/png;base64,"))

        # Flow CDP 工厂与友好启动命令提示校验
        cmd_hint = build_chrome_cdp_launch_command(port=9222)
        self.assertIn("--remote-debugging-port=9222", cmd_hint)
        self.assertIsInstance(build_video_clip_provider("mock"), MockVideoClipProvider)
        self.assertIsInstance(build_video_clip_provider("stopmotion", image_provider=MockImageProvider()), StopMotionSpriteProvider)
        self.assertIsInstance(build_video_clip_provider("flow"), ChromeFlowClipProvider)

        # Flow 缩略图与视频流 URL 归一化及下载候选 URL 校验
        thumb = "https://flow.google.com/asb/TOKEN_ABC?authuser=1"
        stream = "https://flow.google.com/asb/TOKEN_ABC=mm,22,15?authuser=1"
        self.assertEqual(
            ChromeFlowClipProvider._normalize_flow_media_key(thumb),
            ChromeFlowClipProvider._normalize_flow_media_key(stream),
        )
        cands = ChromeFlowClipProvider._build_flow_video_download_urls(thumb)
        self.assertEqual(
            cands[:2],
            [
                "https://flow.google.com/asb/TOKEN_ABC=dv?authuser=1",
                "https://flow.google.com/asb/TOKEN_ABC=mm,22,15?authuser=1",
            ],
        )

        # 未开启的端口应给出中文可复制启动提示而非崩溃
        closed_flow = ChromeFlowClipProvider(cdp_url="http://127.0.0.1:19999")
        with self.assertRaises(RuntimeError) as ctx:
            closed_flow.generate_clip(sb.scenes[0], output_path=self.tmp_dir / "x.mp4")
        self.assertIn("--remote-debugging-port=19999", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
