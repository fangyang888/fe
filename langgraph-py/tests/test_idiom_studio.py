"""`tests/test_idiom_studio.py` — `idiom_studio` 历史名人成语由来工坊端到端单元测试。"""

from __future__ import annotations

from pathlib import Path
import re
import tempfile
import unittest
import wave

from starlette.testclient import TestClient

from langgraph_py.idiom_studio.exporter import (
    build_idiom_srt,
    format_idiom_douyin_post_txt,
    mix_idiom_audio_track,
)
from langgraph_py.idiom_studio.host_library import IdiomHostLibrary
from langgraph_py.idiom_studio.pipeline import build_idiom_graph
from langgraph_py.idiom_studio.schemas import (
    IdiomCategory,
    IdiomDirectorStyle,
    IdiomHostActionSlot,
    IdiomHostPersonaId,
    IdiomSfxTag,
    IdiomVoicePreset,
    auto_select_idiom_host_persona,
)
from langgraph_py.idiom_studio.sfx_pack import ensure_idiom_bgm_wav, ensure_idiom_sfx_wav
from langgraph_py.idiom_studio.topics_bank import VIRAL_IDIOM_TOPICS, find_idiom_topic_meta, list_viral_idiom_topics
from langgraph_py.idiom_studio.web_app import create_idiom_studio_app
from langgraph_py.idiom_studio.writer import IdiomWriter, sanitize_idiom_flow_prompt_en
from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin
from langgraph_py.story_studio.douyin_helper import parse_douyin_post_txt

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class IdiomStudioTests(unittest.TestCase):
    def test_topics_bank_has_16_items_across_4_categories(self) -> None:
        self.assertEqual(len(VIRAL_IDIOM_TOPICS), 16)
        cats = {item["category"] for item in VIRAL_IDIOM_TOPICS}
        self.assertEqual(
            cats,
            {
                IdiomCategory.BATTLE_GLORY.value,
                IdiomCategory.WIT_STRATEGY.value,
                IdiomCategory.LITERARY_TALENT.value,
                IdiomCategory.GROWTH_VIRTUE.value,
            },
        )
        for cat in IdiomCategory:
            self.assertEqual(len(list_viral_idiom_topics(cat.value)), 4)

        meta = find_idiom_topic_meta("破釜沉舟")
        self.assertIsNotNone(meta)
        assert meta is not None
        self.assertEqual(meta["celebrity"], "项羽")
        self.assertGreaterEqual(len(meta["literal_breakdown"]), 2)

    def test_sanitize_flow_prompt_strips_all_cjk(self) -> None:
        out = sanitize_idiom_flow_prompt_en(
            "项羽在漳河边砸锅沉船 ancient general smashing iron cauldrons beside stormy river",
            IdiomDirectorStyle.EPIC_CRIMSON_GOLD,
        )
        self.assertIsNone(_CJK_RE.search(out))
        self.assertIn("Strictly NO text, NO Chinese characters", out)

    def test_writer_offline_pofuchenzhou_and_wangmeizhike_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wr = IdiomWriter(episodes_dir=tmp, use_llm=False)

            ep1 = wr.write(
                "项羽·破釜沉舟：25岁刚过河就砸锅沉船，凭什么一战打垮大秦主力？",
                category=IdiomCategory.BATTLE_GLORY,
                director_style=IdiomDirectorStyle.EPIC_CRIMSON_GOLD,
                voice_preset=IdiomVoicePreset.EPIC_STORYTELLER,
            )
            self.assertEqual(ep1.idiom, "破釜沉舟")
            self.assertEqual(ep1.celebrity, "项羽")
            self.assertEqual(ep1.scenes[0].phase, "hook")
            self.assertEqual(ep1.scenes[-2].phase, "decode")
            self.assertEqual(ep1.scenes[-1].phase, "card_outro")
            self.assertGreaterEqual(len(ep1.idiom_card.literal_breakdown), 2)
            for sc in ep1.scenes:
                self.assertIsNone(_CJK_RE.search(sc.visual_prompt_en))

            loaded = wr.load_episode(ep1.episode_id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.episode_id, ep1.episode_id)

            ep2 = wr.write(
                "曹操·望梅止渴",
                category=IdiomCategory.WIT_STRATEGY,
                director_style=IdiomDirectorStyle.WARM_COURT_DRAMA,
                voice_preset=IdiomVoicePreset.WITTY_SCHOLAR,
            )
            self.assertEqual(ep2.idiom, "望梅止渴")
            self.assertEqual(ep2.celebrity, "曹操")

            ep3 = wr.write(
                "王羲之·东床快婿",
                category=IdiomCategory.LITERARY_TALENT,
                director_style=IdiomDirectorStyle.INK_JADE_SCROLL,
            )
            self.assertEqual(ep3.idiom, "东床快婿")
            self.assertEqual(ep3.celebrity, "王羲之")

    def test_sfx_and_bgm_synthesis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sfx_dir = Path(tmp) / "sfx"
            bgm_dir = Path(tmp) / "bgm"
            for tag in IdiomSfxTag:
                p = ensure_idiom_sfx_wav(tag, sfx_dir=sfx_dir)
                if tag == IdiomSfxTag.NONE:
                    self.assertIsNone(p)
                else:
                    assert p is not None
                    self.assertTrue(p.exists())
                    with wave.open(str(p), "rb") as wf:
                        self.assertGreater(wf.getnframes(), 1000)

            for style in ("epic_war_guzheng", "jade_flute_scroll", "court_pipa_stride", "dawn_bamboo_rise"):
                bp = ensure_idiom_bgm_wav(style, bgm_dir=bgm_dir, duration_sec=4.0)
                self.assertTrue(bp.exists())
                with wave.open(str(bp), "rb") as wf:
                    self.assertGreater(wf.getnframes(), 48000)

    def test_douyin_post_txt_and_srt_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wr = IdiomWriter(episodes_dir=tmp, use_llm=False)
            ep = wr.write("项羽·破釜沉舟")
            txt = format_idiom_douyin_post_txt(ep.douyin_copy)
            p = Path(tmp) / "douyin_post.txt"
            p.write_text(txt, encoding="utf-8")
            parsed = parse_douyin_post_txt(p)
            self.assertEqual(parsed["title"], ep.douyin_copy.title)
            self.assertGreaterEqual(len(parsed["hashtags"]), 3)
            self.assertEqual(parsed["cover_headline"], ep.douyin_copy.cover_headline)

            srt = build_idiom_srt(ep)
            self.assertIn("00:00:00,000 -->", srt)

    def test_audio_mix_end_to_end(self) -> None:
        ff = resolve_ffmpeg_bin()
        if not ff:
            self.skipTest("ffmpeg not available")
        with tempfile.TemporaryDirectory() as tmp:
            wr = IdiomWriter(episodes_dir=tmp, use_llm=False)
            ep = wr.write("项羽·破釜沉舟")
            for sc in ep.scenes:
                sc.duration_ms = 1600
            out_wav = Path(tmp) / "mixed.wav"
            mix_idiom_audio_track(
                ep,
                out_wav=out_wav,
                ffmpeg_bin=ff,
                sfx_dir=Path(tmp) / "sfx",
                bgm_dir=Path(tmp) / "bgm",
            )
            self.assertTrue(out_wav.exists())
            self.assertGreater(out_wav.stat().st_size, 32000)

    def test_host_persona_routing_and_flow_prompts(self) -> None:
        self.assertEqual(auto_select_idiom_host_persona(IdiomCategory.BATTLE_GLORY), IdiomHostPersonaId.STORYTELLER_ZHU)
        self.assertEqual(auto_select_idiom_host_persona(IdiomCategory.LITERARY_TALENT), IdiomHostPersonaId.CURATOR_DANQING)
        self.assertEqual(auto_select_idiom_host_persona(IdiomCategory.WIT_STRATEGY), IdiomHostPersonaId.SCHOLAR_QING)
        self.assertEqual(auto_select_idiom_host_persona(IdiomCategory.GROWTH_VIRTUE), IdiomHostPersonaId.SCHOLAR_QING)

        with tempfile.TemporaryDirectory() as tmp:
            lib = IdiomHostLibrary(hosts_dir=Path(tmp) / "hosts", host_clips_dir=Path(tmp) / "hc")
            for pid in IdiomHostPersonaId:
                for slot in IdiomHostActionSlot:
                    prompt = lib.build_slot_flow_prompt(pid, slot)
                    self.assertIsNone(_CJK_RE.search(prompt))
                    self.assertIn("Strictly NO text, NO Chinese characters", prompt)

    def test_web_app_routes_and_scene_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_idiom_studio_app(assets_dir=tmp, use_llm=False)
            client = TestClient(app)

            r_idx = client.get("/")
            self.assertEqual(r_idx.status_code, 200)
            self.assertIn("历史名人成语由来", r_idx.text)

            r_stage = client.get("/stage.html")
            self.assertEqual(r_stage.status_code, 200)
            self.assertIn("__IDIOM_STAGE__", r_stage.text)

            r_boot = client.get("/api/bootstrap")
            self.assertEqual(r_boot.status_code, 200)
            payload = r_boot.json()
            self.assertEqual(len(payload["topics"]), 16)
            self.assertEqual(len(payload["personas"]), 3)
            self.assertIsNotNone(payload["sample_episode"])

            r_write = client.post(
                "/api/write_script",
                json={
                    "topic": "曹操·望梅止渴",
                    "category": IdiomCategory.WIT_STRATEGY.value,
                    "use_tts": False,
                },
            )
            self.assertEqual(r_write.status_code, 200)
            ep = r_write.json()["episode"]
            self.assertEqual(ep["idiom"], "望梅止渴")

            r_upd = client.post(
                "/api/update_scene",
                json={
                    "episode_id": ep["episode_id"],
                    "scene_id": "s1",
                    "narration": "更新后的曹操望梅止渴开场旁白",
                },
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertEqual(r_upd.json()["episode"]["scenes"][0]["narration"], "更新后的曹操望梅止渴开场旁白")

            r_bundles = client.get("/api/bundles")
            self.assertEqual(r_bundles.status_code, 200)
            self.assertEqual(r_bundles.json()["bundles"], [])

    def test_langgraph_compiles_cleanly(self) -> None:
        g = build_idiom_graph()
        self.assertIsNotNone(g)


if __name__ == "__main__":
    unittest.main()
