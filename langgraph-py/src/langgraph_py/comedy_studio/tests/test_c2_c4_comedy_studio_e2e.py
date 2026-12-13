"""C2~C4 端到端测试：综艺音效合成 + 混音 + 主机动作库 + 舞台 HTML + LangGraph 流水线 + 8094 Web 控制台与抖音发布包。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import wave

from starlette.testclient import TestClient

from langgraph_py.comedy_studio import (
    ComedyPipelineRunner,
    ComedySfxTag,
    ComedyVideoExporter,
    ComedyWriter,
    DuoPresetId,
    HostMotionLibrary,
    MotionClipSlot,
    build_builtin_pet_satire_episode,
    build_builtin_workplace_episode,
    create_comedy_web_app,
    ensure_comedy_bgm_wav,
    ensure_comedy_sfx_wav,
    mix_comedy_audio_track,
)
from langgraph_py.comedy_studio.exporter import STAGE_HTML_PATH
from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin


class TestC2ToC4ComedyStudioE2E(unittest.TestCase):
    def test_variety_sfx_pack_bgm_and_ffmpeg_mix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            for tag in (
                ComedySfxTag.RIMSHOT,
                ComedySfxTag.VINE_BOOM,
                ComedySfxTag.CROW,
                ComedySfxTag.LAUGH,
                ComedySfxTag.RECORD_SCRATCH,
                ComedySfxTag.BLEEP,
                ComedySfxTag.DING,
                ComedySfxTag.WHOOSH,
            ):
                wav_p = ensure_comedy_sfx_wav(tag, sfx_dir=td_p / "sfx")
                self.assertIsNotNone(wav_p)
                assert wav_p is not None
                self.assertTrue(wav_p.exists() and wav_p.stat().st_size > 2000)
                with wave.open(str(wav_p), "rb") as wf:
                    self.assertGreater(wf.getnframes(), 1000)

            bgm_p = ensure_comedy_bgm_wav("office_quirky", duration_sec=6.0, bgm_dir=td_p / "bgm")
            self.assertIsNotNone(bgm_p)
            assert bgm_p is not None
            self.assertTrue(bgm_p.exists() and bgm_p.stat().st_size > 16000)

            ff = resolve_ffmpeg_bin()
            if ff:
                ep = build_builtin_workplace_episode()
                # 只取前 2 拍加速单测混音验证
                ep.beats = ep.beats[:2]
                out_mix = mix_comedy_audio_track(
                    ep,
                    td_p / "mix.wav",
                    ffmpeg_bin=ff,
                    sfx_dir=td_p / "sfx",
                    bgm_dir=td_p / "bgm",
                )
                self.assertIsNotNone(out_mix)
                assert out_mix is not None
                self.assertTrue(out_mix.exists() and out_mix.stat().st_size > 16000)

    def test_host_library_stage_pipeline_and_web_console_end_to_end(self) -> None:
        html = STAGE_HTML_PATH.read_text(encoding="utf-8")
        self.assertIn("__loadComedyEpisode", html)
        self.assertIn("__seekToMsAsync", html)
        self.assertIn("calloutCard", html)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            lib = HostMotionLibrary(clips_root=td_p / "host_clips")
            fake_mp4 = td_p / "sample.mp4"
            fake_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 5000)
            saved = lib.import_slot_clip(DuoPresetId.WORKPLACE_HUMAN_DUO, MotionClipSlot.ROAST_ZOOM, fake_mp4)
            self.assertTrue(saved.exists())
            self.assertEqual(lib.resolve_slot_clip("A", MotionClipSlot.ROAST_ZOOM), saved)

            writer = ComedyWriter(scripts_dir=td_p / "scripts")
            exporter = ComedyVideoExporter(
                host_library=lib,
                publish_root=td_p / "publish",
                mock_render=True,
            )
            runner = ComedyPipelineRunner(writer=writer, host_library=lib, exporter=exporter, publish_root=td_p / "publish")

            # 1) 职场题材自动走方案 A 并生成 4 件套发布包
            st_a = runner.run_episode("老板画大饼翻译器", use_ai=False, use_tts=False)
            self.assertEqual(st_a["status"], "completed")
            self.assertEqual(st_a["episode"]["duo_preset_id"], DuoPresetId.WORKPLACE_HUMAN_DUO.value)
            bdir_a = Path(st_a["export_result"]["bundle_dir"])
            self.assertTrue((bdir_a / "video.mp4").exists())
            self.assertTrue((bdir_a / "douyin_post.txt").exists())
            self.assertTrue((bdir_a / "subtitles.srt").exists())
            self.assertTrue((bdir_a / "cover.jpg").exists())

            # 2) 非职场题材自动走方案 B
            st_b = runner.run_episode("智能客服转不了人工", use_ai=False, use_tts=False)
            self.assertEqual(st_b["status"], "completed")
            self.assertEqual(st_b["episode"]["duo_preset_id"], DuoPresetId.PET_TALKSHOW_DUO.value)

            # 3) 8094 FastAPI 控制台接口全通 + 抖音发布包草稿 dry_run
            app = create_comedy_web_app(
                writer=writer,
                host_library=lib,
                exporter=exporter,
                publish_root=td_p / "publish",
            )
            client = TestClient(app)
            r_home = client.get("/")
            self.assertEqual(r_home.status_code, 200)
            self.assertIn("Comedy Studio", r_home.text)

            r_boot = client.get("/api/comedy/bootstrap")
            self.assertEqual(r_boot.status_code, 200)
            self.assertEqual(len(r_boot.json()["duos"]), 3)

            r_pub = client.get("/api/comedy/publish/list")
            self.assertEqual(r_pub.status_code, 200)
            self.assertGreaterEqual(len(r_pub.json()["bundles"]), 2)

            r_draft = client.post(
                "/api/comedy/publish/douyin-draft",
                json={"bundle_dir": str(bdir_a), "dry_run": True},
            )
            self.assertEqual(r_draft.status_code, 200)
            self.assertTrue(r_draft.json()["ok"])
            self.assertTrue(r_draft.json()["stopped_before_publish"])


if __name__ == "__main__":
    unittest.main()
