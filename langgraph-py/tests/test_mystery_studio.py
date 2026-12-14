"""`tests/test_mystery_studio.py` — `mystery_studio` 独立工作台端到端单元测试。"""

from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
import unittest
import wave

from starlette.testclient import TestClient

from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin
from langgraph_py.mystery_studio.exporter import (
    build_mystery_srt,
    format_mystery_douyin_post_txt,
    mix_mystery_audio_track,
)
from langgraph_py.mystery_studio.host_library import MysteryHostLibrary
from langgraph_py.mystery_studio.schemas import (
    DirectorStyle,
    HostActionSlot,
    HostPersonaId,
    MysteryCategory,
    MysterySfxTag,
    MysteryVoicePreset,
    auto_select_host_persona,
)
from langgraph_py.mystery_studio.sfx_pack import ensure_mystery_bgm_wav, ensure_mystery_sfx_wav
from langgraph_py.mystery_studio.topics_bank import VIRAL_MYSTERY_TOPICS, list_viral_topics
from langgraph_py.mystery_studio.web_app import create_mystery_studio_app
from langgraph_py.mystery_studio.writer import MysteryWriter, sanitize_flow_prompt_en
from langgraph_py.story_studio.douyin_helper import parse_douyin_post_txt

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class MysteryStudioTests(unittest.TestCase):
    def test_topics_bank_has_16_items_across_4_categories(self) -> None:
        self.assertEqual(len(VIRAL_MYSTERY_TOPICS), 16)
        cats = {item["category"] for item in VIRAL_MYSTERY_TOPICS}
        self.assertEqual(
            cats,
            {
                MysteryCategory.YANGMOU.value,
                MysteryCategory.EERIE_TRIVIA.value,
                MysteryCategory.IDIOM_TRUTH.value,
                MysteryCategory.ANCIENT_WEIRD.value,
            },
        )
        self.assertGreaterEqual(len(list_viral_topics(MysteryCategory.YANGMOU.value)), 6)

    def test_sanitize_flow_prompt_strips_all_cjk(self) -> None:
        out = sanitize_flow_prompt_en(
            "汉武帝在黑暗大殿里展开竹简 ancient emperor holding bamboo scroll",
            DirectorStyle.CANDLELIGHT_COURT,
        )
        self.assertIsNone(_CJK_RE.search(out))
        self.assertIn("Strictly NO text, NO Chinese characters", out)

    def test_writer_offline_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wr = MysteryWriter(episodes_dir=tmp, use_llm=False)
            ep = wr.write(
                "汉武帝推恩令：30字圣旨没死一兵一卒，让诸侯王抢着把自己拆死",
                category=MysteryCategory.YANGMOU,
                director_style=DirectorStyle.CANDLELIGHT_COURT,
                voice_preset=MysteryVoicePreset.DEEP_STORYTELLER,
            )
            self.assertEqual(len(ep.scenes), 6)
            self.assertEqual(ep.scenes[0].phase, "hook")
            self.assertEqual(ep.scenes[-1].phase, "bait")
            for sc in ep.scenes:
                self.assertIsNone(_CJK_RE.search(sc.visual_prompt_en))

            loaded = wr.load_episode(ep.episode_id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.episode_id, ep.episode_id)

    def test_sfx_and_bgm_synthesis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sfx_dir = Path(tmp) / "sfx"
            bgm_dir = Path(tmp) / "bgm"
            for tag in MysterySfxTag:
                p = ensure_mystery_sfx_wav(tag, sfx_dir=sfx_dir)
                if tag == MysterySfxTag.NONE:
                    self.assertIsNone(p)
                else:
                    assert p is not None
                    self.assertTrue(p.exists())
                    with wave.open(str(p), "rb") as wf:
                        self.assertGreater(wf.getnframes(), 1000)

            for style in ("dark_guqin_drone", "court_tension", "midnight_mist"):
                bp = ensure_mystery_bgm_wav(style, bgm_dir=bgm_dir, duration_sec=4.0)
                self.assertTrue(bp.exists())
                with wave.open(str(bp), "rb") as wf:
                    self.assertGreater(wf.getnframes(), 48000)

    def test_douyin_post_txt_compatible_with_douyin_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wr = MysteryWriter(episodes_dir=tmp, use_llm=False)
            ep = wr.write("汉武帝推恩令")
            txt = format_mystery_douyin_post_txt(ep.douyin_copy)
            p = Path(tmp) / "douyin_post.txt"
            p.write_text(txt, encoding="utf-8")
            parsed = parse_douyin_post_txt(p)
            self.assertEqual(parsed["title"], ep.douyin_copy.title)
            self.assertTrue(len(parsed["hashtags"]) >= 3)
            self.assertEqual(parsed["cover_headline"], ep.douyin_copy.cover_headline)

            srt = build_mystery_srt(ep)
            self.assertIn("00:00:00,000 -->", srt)

    def test_audio_mix_end_to_end(self) -> None:
        ff = resolve_ffmpeg_bin()
        if not ff:
            self.skipTest("ffmpeg not available")
        with tempfile.TemporaryDirectory() as tmp:
            wr = MysteryWriter(episodes_dir=tmp, use_llm=False)
            ep = wr.write("汉武帝推恩令")
            # 缩短每幕时长加速单测
            for sc in ep.scenes:
                sc.duration_ms = 1600
            out_wav = Path(tmp) / "mixed.wav"
            mix_mystery_audio_track(
                ep,
                out_wav=out_wav,
                ffmpeg_bin=ff,
                sfx_dir=Path(tmp) / "sfx",
                bgm_dir=Path(tmp) / "bgm",
            )
            self.assertTrue(out_wav.exists())
            self.assertGreater(out_wav.stat().st_size, 32000)

    def test_web_app_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_mystery_studio_app(assets_dir=tmp)
            client = TestClient(app)

            r_idx = client.get("/")
            self.assertEqual(r_idx.status_code, 200)
            self.assertIn("暗黑历史阳谋", r_idx.text)

            r_stage = client.get("/stage.html")
            self.assertEqual(r_stage.status_code, 200)
            self.assertIn("__MYSTERY_STAGE__", r_stage.text)

            r_boot = client.get("/api/bootstrap")
            self.assertEqual(r_boot.status_code, 200)
            payload = r_boot.json()
            self.assertEqual(len(payload["topics"]), 16)
            self.assertEqual(len(payload["personas"]), 3)
            self.assertIn("sample_episode", payload)

            r_bundles = client.get("/api/bundles")
            self.assertEqual(r_bundles.status_code, 200)
            self.assertEqual(r_bundles.json()["bundles"], [])

    def test_host_persona_routing_and_flow_prompts(self) -> None:
        self.assertEqual(auto_select_host_persona(MysteryCategory.YANGMOU), HostPersonaId.STRATEGIST_A)
        self.assertEqual(auto_select_host_persona(MysteryCategory.EERIE_TRIVIA), HostPersonaId.ARCHIVIST_C)
        self.assertEqual(auto_select_host_persona(MysteryCategory.IDIOM_TRUTH), HostPersonaId.ARCHIVIST_C)

        with tempfile.TemporaryDirectory() as tmp:
            lib = MysteryHostLibrary(hosts_dir=Path(tmp) / "hosts", host_clips_dir=Path(tmp) / "hc")
            for pid in HostPersonaId:
                for slot in HostActionSlot:
                    prompt = lib.build_slot_flow_prompt(pid, slot)
                    self.assertIsNone(_CJK_RE.search(prompt))
                    self.assertIn("Strictly NO text, NO Chinese characters", prompt)


if __name__ == "__main__":
    unittest.main()
