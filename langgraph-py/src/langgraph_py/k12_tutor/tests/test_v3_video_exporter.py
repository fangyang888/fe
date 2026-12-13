"""V3 单元测试：确定性逐帧 MP4 导出器 `video/exporter.py`（100% 离线 0 费用，不依赖本机 ffmpeg/playwright）。"""

from __future__ import annotations

from collections.abc import Iterator
import io
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import wave

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.video import (
    ExportPrerequisiteError,
    K12VideoExporter,
    StoryboardGenerator,
    VideoAspectRatio,
    build_ffmpeg_command,
    check_export_prerequisites,
    compute_storyboard_cache_key,
    merge_storyboard_audio_wav,
    resolve_resolution,
)


def _make_sine_wav(duration_ms: int, *, sample_rate: int = 16000, freq: float = 440.0) -> bytes:
    n_samples = max(1, int(sample_rate * duration_ms / 1000))
    samples = [int(12000 * math.sin(2 * math.pi * freq * i / sample_rate)) for i in range(n_samples)]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{n_samples}h", *samples))
    return buf.getvalue()


class TestV3VideoExporter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = K12StudyStore(self.tmp_dir / "study.db")
        self.tts = K12TTSService(
            provider=MockK12TTS(),
            cache_dir=self.tmp_dir / "audio",
            store=self.store,
        )
        self.gen = StoryboardGenerator(
            kb_dir=self.tmp_dir / "empty_kb",
            store=self.store,
            tts=self.tts,
        )

    def tearDown(self) -> None:
        self.tts.close()
        self.store.close()
        self._tmp.cleanup()

    def test_resolution_and_cache_key_determinism(self) -> None:
        self.assertEqual(resolve_resolution(VideoAspectRatio.LANDSCAPE_16_9, quality="1080p"), (1920, 1080))
        self.assertEqual(resolve_resolution(VideoAspectRatio.LANDSCAPE_16_9, quality="720p"), (1280, 720))
        self.assertEqual(resolve_resolution(VideoAspectRatio.PORTRAIT_9_16, quality="1080p"), (1080, 1920))
        self.assertEqual(resolve_resolution(VideoAspectRatio.PORTRAIT_9_16, quality="720p"), (720, 1280))

        sb = self.gen.generate_math_storyboard(topic="08_分数加减法", bind_tts=False)
        k1 = compute_storyboard_cache_key(sb, width=1920, height=1080, fps=30)
        k2 = compute_storyboard_cache_key(sb, width=1920, height=1080, fps=30)
        k_720 = compute_storyboard_cache_key(sb, width=1280, height=720, fps=30)
        self.assertEqual(k1, k2)
        self.assertEqual(len(k1), 24)
        self.assertNotEqual(k1, k_720)

    def test_merge_storyboard_audio_wav_resamples_and_matches_total_duration(self) -> None:
        sb = self.gen.generate_math_storyboard(topic="02_加法和减法", bind_tts=False)
        self.assertEqual(len(sb.scenes), 2)

        # 第一幕用 16kHz 真波形 WAV，第二幕留空走等长静音兜底，验证自动重采样到 24kHz 且总时长精确对齐
        wav1_path = self.tmp_dir / "scene1_16k.wav"
        wav1_path.write_bytes(_make_sine_wav(1000, sample_rate=16000))
        sb.scenes[0].audio_file_path = str(wav1_path)
        sb.scenes[0].duration_ms = 1000
        sb.scenes[0].pause_after_ms = 300
        sb.scenes[1].audio_file_path = ""
        sb.scenes[1].duration_ms = 800
        sb.scenes[1].pause_after_ms = 400
        expected_total_ms = sb.recompute_total_duration_ms()
        self.assertEqual(expected_total_ms, 1000 + 300 + 800 + 400)

        out_wav = self.tmp_dir / "master.wav"
        merged = merge_storyboard_audio_wav(sb, out_wav, sample_rate=24000)
        self.assertTrue(out_wav.exists())
        self.assertTrue(merged.startswith(b"RIFF"))

        with wave.open(io.BytesIO(merged), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 24000)
            actual_ms = int(round(wf.getnframes() * 1000.0 / wf.getframerate()))
            self.assertAlmostEqual(actual_ms, expected_total_ms, delta=5)

    def test_build_ffmpeg_command_with_and_without_audio(self) -> None:
        out = self.tmp_dir / "demo.mp4"
        wav = self.tmp_dir / "master.wav"
        cmd_with = build_ffmpeg_command(width=1920, height=1080, fps=30, output_mp4=out, audio_wav=wav)
        self.assertIn("image2pipe", cmd_with)
        self.assertIn("libx264", cmd_with)
        self.assertIn("yuv420p", cmd_with)
        self.assertIn("+faststart", cmd_with)
        self.assertIn("aac", cmd_with)
        self.assertIn(str(wav), cmd_with)

        cmd_no = build_ffmpeg_command(width=1080, height=1920, fps=30, output_mp4=out, audio_wav=None)
        self.assertIn("-an", cmd_no)
        self.assertNotIn("aac", cmd_no)

    def test_exporter_pipeline_writes_mp4_srt_and_hits_cache(self) -> None:
        sb = self.gen.generate_math_storyboard(topic="02_加法和减法", fps=15, bind_tts=True)
        # 缩短每幕时长加速单测迭代
        for sc in sb.scenes:
            sc.duration_ms = 400
            sc.pause_after_ms = 100
        sb.recompute_total_duration_ms()

        render_calls = {"frames": 0, "runs": 0, "captured_cmd": []}

        def fake_frame_gen(
            storyboard,
            width: int,
            height: int,
            fps: int,
            progress_cb,
        ) -> Iterator[bytes]:
            total = max(1, int(math.ceil(storyboard.total_duration_ms * fps / 1000.0)))
            for i in range(total):
                render_calls["frames"] += 1
                if progress_cb:
                    progress_cb(i + 1, total, "mock")
                yield b"\xff\xd8\xff\xd9"  # 最小合法 JPEG 占位字节

        def fake_ffmpeg_runner(cmd: list[str], frames: Iterator[bytes]) -> None:
            render_calls["runs"] += 1
            render_calls["captured_cmd"] = cmd
            received = list(frames)
            self.assertGreater(len(received), 0)
            out_path = Path(cmd[-1])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

        exporter = K12VideoExporter(
            cache_dir=self.tmp_dir / "videos",
            frame_generator=fake_frame_gen,
            ffmpeg_runner=fake_ffmpeg_runner,
        )

        # 第一次导出：执行渲染并落盘缓存 + SRT
        res1 = exporter.export_mp4(sb, quality="720p")
        self.assertFalse(res1.from_cache)
        self.assertEqual(render_calls["runs"], 1)
        self.assertEqual(render_calls["frames"], res1.total_frames)
        self.assertTrue(Path(res1.mp4_path).exists())
        self.assertTrue(Path(res1.srt_path).exists())
        self.assertIn("-->", Path(res1.srt_path).read_text(encoding="utf-8"))
        self.assertEqual((res1.width, res1.height), (1280, 720))

        # 第二次导出到自定义目标路径：命中缓存，不重复渲染
        custom_out = self.tmp_dir / "exports" / "my_math.mp4"
        res2 = exporter.export_mp4(sb, output_path=custom_out, quality="720p")
        self.assertTrue(res2.from_cache)
        self.assertEqual(render_calls["runs"], 1)
        self.assertTrue(custom_out.exists())
        self.assertTrue(custom_out.with_suffix(".srt").exists())

    def test_missing_prerequisites_raises_friendly_error(self) -> None:
        sb = self.gen.generate_math_storyboard(topic="02_加法和减法", bind_tts=False)
        exporter = K12VideoExporter(cache_dir=self.tmp_dir / "videos_missing")
        with (
            mock.patch("langgraph_py.k12_tutor.video.exporter.resolve_ffmpeg_bin", return_value=""),
            mock.patch("langgraph_py.k12_tutor.video.exporter.importlib.util.find_spec", return_value=None),
        ):
            prereq = check_export_prerequisites()
            self.assertFalse(prereq.ready)
            self.assertIn("ffmpeg", prereq.missing)
            self.assertIn("playwright", prereq.missing)
            self.assertIn("imageio-ffmpeg", prereq.install_hint)
            with self.assertRaises(ExportPrerequisiteError) as ctx:
                exporter.export_mp4(sb)
            self.assertIn("ffmpeg", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
