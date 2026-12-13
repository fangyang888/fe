"""A3 单元测试：Foley 拟音 SFX + -14 LUFS 混音 + 自动 QA 黑帧质检 + LangGraph SQLite 断点续传与单幕热修（全离线 0 费用）。"""

from __future__ import annotations

from collections.abc import Iterator
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import wave

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache, K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin
from langgraph_py.story_studio import (
    MockImageProvider,
    MockVideoClipProvider,
    StoryAssetManager,
    StoryDirector,
    StoryPipelineRunner,
    StoryStoryboardBuilder,
    StoryVideoExporter,
    infer_sfx_events_from_storyboard,
    mix_narration_with_bgm,
    overlay_sfx_on_wav,
    synthesize_sfx_pcm,
    verify_exported_video,
)


def _write_tone_wav(path: Path, *, duration_ms: int = 1600, sample_rate: int = 24000) -> Path:
    n = int(sample_rate * duration_ms / 1000)
    samples = [int(7000 * math.sin(2 * math.pi * 330.0 * i / sample_rate)) for i in range(n)]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{n}h", *samples))
    return path


class _FakeWebhookResp:
    status_code = 200


class TestA3PipelineSfxAndQA(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_foley_sfx_synthesis_inference_and_loudnorm_mix(self) -> None:
        for eff in ("thud", "chime", "page_turn", "pop"):
            pcm = synthesize_sfx_pcm(eff, sample_rate=24000)
            self.assertGreater(len(pcm), 1000)

        sb = StoryStoryboardBuilder().build_story("shou_zhu_dai_tu")
        events = infer_sfx_events_from_storyboard(sb)
        eff_types = {e.effect for e in events}
        self.assertIn("thud", eff_types)
        self.assertIn("page_turn", eff_types)
        self.assertIn("chime", eff_types)
        self.assertIn("pop", eff_types)

        narr = _write_tone_wav(self.tmp_dir / "narr.wav", duration_ms=1500)
        out_sfx = overlay_sfx_on_wav(narr, self.tmp_dir / "with_sfx.wav", events[:3])
        self.assertTrue(out_sfx.exists() and out_sfx.stat().st_size > 1000)

        ff = resolve_ffmpeg_bin()
        mixed = mix_narration_with_bgm(
            narr,
            self.tmp_dir / "master_loud.wav",
            mood="guofeng_warm",
            bgm_dir=self.tmp_dir / "bgm",
            sfx_events=events[:2],
            normalize_loudness=True,
            ffmpeg_bin=ff,
        )
        self.assertTrue(mixed.exists() and mixed.stat().st_size > 1000)

    def test_qa_verify_passes_bright_video_and_flags_black_cover(self) -> None:
        ff = resolve_ffmpeg_bin()
        if not ff:
            self.skipTest("ffmpeg 不可用，跳过真流 QA 探测测试")

        # 1) 明亮画面 + 音轨 -> QA 全绿通过
        bright_mp4 = self.tmp_dir / "bright.mp4"
        subprocess.run(
            [
                ff, "-y",
                "-f", "lavfi", "-i", "color=c=orange:s=360x640:d=1.0:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(bright_mp4),
            ],
            check=True,
            capture_output=True,
        )
        qa_ok = verify_exported_video(bright_mp4, expected_duration_ms=1000, require_audio=True, ffmpeg_bin=ff)
        self.assertTrue(qa_ok.passed, f"Unexpected QA issues: {qa_ok.issues}")
        self.assertEqual(qa_ok.resolution, "360x640")
        self.assertTrue(qa_ok.has_audio)
        self.assertEqual(qa_ok.black_frame_hits, 0)
        self.assertGreater(qa_ok.frame1_luma, 50.0)

        # 2) 纯黑画面且无音轨 -> QA 精准捕获黑帧 + 缺音轨 + 暗封面
        black_mp4 = self.tmp_dir / "black.mp4"
        subprocess.run(
            [
                ff, "-y",
                "-f", "lavfi", "-i", "color=c=black:s=360x640:d=1.0:r=24",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
                str(black_mp4),
            ],
            check=True,
            capture_output=True,
        )
        qa_bad = verify_exported_video(black_mp4, expected_duration_ms=1000, require_audio=True, ffmpeg_bin=ff)
        self.assertFalse(qa_bad.passed)
        self.assertGreaterEqual(qa_bad.black_frame_hits, 1)
        self.assertFalse(qa_bad.has_audio)
        self.assertLess(qa_bad.frame1_luma, 20.0)

    def test_langgraph_sqlite_pipeline_end_to_end_resume_hotfix_and_batch(self) -> None:
        store = K12StudyStore(self.tmp_dir / "study.db")
        tts = K12TTSService(provider=MockK12TTS(), cache_dir=self.tmp_dir / "audio", store=store)
        remote = InMemoryRemoteAudioCache()
        mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", remote_cache=remote)

        def fake_frames(sb, width: int, height: int, fps: int, cb) -> Iterator[bytes]:
            yield b"\xff\xd8\xff\xd9"

        def fake_ffmpeg(cmd: list[str], frames: Iterator[bytes]) -> None:
            list(frames)
            out = Path(cmd[-1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"\x00\x00\x00\x18ftypmp42PIPELINE_TEST_MP4")

        exporter = StoryVideoExporter(
            cache_dir=self.tmp_dir / "assets" / "videos",
            asset_manager=mgr,
            frame_generator=fake_frames,
            ffmpeg_runner=fake_ffmpeg,
        )
        img_prov = MockImageProvider()
        clip_prov = MockVideoClipProvider()
        webhook_calls: list[dict] = []

        def fake_webhook(url: str, *, json: dict, timeout: float):
            webhook_calls.append({"url": url, "json": json})
            return _FakeWebhookResp()

        runner = StoryPipelineRunner(
            asset_manager=mgr,
            director=StoryDirector(use_env_llm=False, scripts_dir=self.tmp_dir / "scripts"),
            tts=tts,
            image_provider=img_prov,
            video_provider_factory=lambda _kind: clip_prov,
            video_exporter=exporter,
            checkpoint_db_path=self.tmp_dir / "pipeline.db",
            publish_root=self.tmp_dir / "publish",
            webhook_url="https://open.feishu.cn/open-apis/bot/v2/hook/test",
            webhook_post=fake_webhook,
        )
        try:
            # 1) 一键全自动跑通《守株待兔》（9:16 竖屏）
            steps_seen: list[str] = []
            st1 = runner.run_story(
                "守株待兔",
                aspect_ratio="9:16",
                style_recipe="clay_stopmotion",
                video_provider="mock",
                quality="720p",
                step_cb=lambda node, _msg: steps_seen.append(node),
            )
            self.assertEqual(st1["status"], "done")
            self.assertEqual(
                list(dict.fromkeys(steps_seen)),
                [
                    "direct_script",
                    "prepare_char_refs",
                    "generate_video_clips",
                    "synthesize_audio",
                    "export_and_mix",
                    "qa_verify",
                    "archive_and_publish",
                ],
            )
            bundle = st1["publish_bundle"]
            self.assertTrue(bundle["qa_passed"])
            self.assertTrue(bundle["feishu_synced"])
            self.assertTrue(bundle["webhook_notified"])
            self.assertTrue(Path(bundle["video_mp4"]).exists())
            self.assertTrue(Path(bundle["subtitles_srt"]).exists())
            self.assertTrue(Path(bundle["douyin_post_txt"]).exists())
            self.assertTrue(Path(bundle["qa_report_json"]).exists())
            self.assertEqual(len(clip_prov.calls), 6)
            self.assertEqual(len(webhook_calls), 1)

            # 2) SQLite 跨调用断点恢复 + 单幕批注热修（仅重绘第 4 幕，其余 5 幕 0 成本复用缓存）
            tid = st1["thread_id"]
            st2 = runner.resume_story(
                tid,
                regenerate_scenes=[4],
                review_notes={4: "make autumn leaves dramatic"},
            )
            self.assertEqual(st2["status"], "done")
            self.assertEqual(st2["clips_report"]["generated_count"], 1)
            self.assertEqual(st2["clips_report"]["cached_count"], 5)
            self.assertEqual(len(clip_prov.calls), 7)
            self.assertIn("make autumn leaves dramatic", clip_prov.calls[-1]["prompt"])

            # 3) 批量队列生产（2 部故事顺序出片）
            batch_res = runner.run_batch(
                ["守株待兔", "灰姑娘"],
                aspect_ratio="9:16",
                video_provider="mock",
                quality="720p",
            )
            self.assertEqual(len(batch_res), 2)
            self.assertTrue(all(r["status"] == "done" for r in batch_res))
            self.assertTrue(Path(batch_res[1]["publish_bundle"]["video_mp4"]).exists())
            # 确认 qa_report.json 可合法读取
            qa_disk = json.loads(Path(batch_res[1]["publish_bundle"]["qa_report_json"]).read_text(encoding="utf-8"))
            self.assertTrue(qa_disk["passed"])
        finally:
            mgr.close()
            tts.close()
            store.close()


if __name__ == "__main__":
    unittest.main()
