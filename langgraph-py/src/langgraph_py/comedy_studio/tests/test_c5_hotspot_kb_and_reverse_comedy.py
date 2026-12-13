"""C5 单元测试：社会/财经热点（如石油巨头喊亏、中国汽车内卷）路由、反向思维公式、金牌语料库 Few-Shot 检索与 8094 API。"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.comedy_studio import (
    CLASSIC_HOTSPOT_SEEDS,
    COMEDY_ANGLES,
    ComedyKnowledgeBase,
    ComedyTrack,
    ComedyVideoExporter,
    ComedyWriter,
    ComplianceGuard,
    DuoPresetId,
    HostMotionLibrary,
    auto_select_duo_for_track,
    build_builtin_pet_satire_episode,
    create_comedy_web_app,
    infer_comedy_track,
)
from langgraph_py.k12_tutor.llm import BaseK12LLM, LLMResponse, ModelTier


class _CapturingComedyLLM(BaseK12LLM):
    def __init__(self) -> None:
        self.last_messages: list[dict[str, str]] = []

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.last_messages = list(messages)
        payload = {
            "title": "《萌宠脱口秀 · 油价与反向慈善》",
            "bgm_mood": "satire_funk",
            "douyin_copy": {
                "title": "每次加满油都在做公益？老柴大橘反向神吐槽😂",
                "description": "中石化都不赚钱？那我们车主每次加油是不是该领锦旗！",
                "hashtags": ["#脱口秀", "#搞笑动画", "#反向思维"],
                "cover_headline": "加油=做慈善?",
                "cover_subheadline": "老柴大橘反向算账",
                "comment_bait": "你每次加满一箱油现在要花多少？",
            },
            "beats": [
                {
                    "kind": "hook",
                    "speaker_id": "roaster",
                    "line": "好家伙，听说中石化都不赚钱，我瞬间心疼得想多加两箱95号！",
                    "highlight_words": ["都不赚钱", "多加两箱"],
                    "callout_card": "反向思维：车主公益计划",
                    "sfx": "vine_boom",
                    "sfx_timing": "end",
                    "motion_slot": "roast_zoom",
                    "camera_fx": "zoom_punch",
                    "action_en": "leaning toward mic with dramatic smirk",
                },
                {
                    "kind": "setup",
                    "speaker_id": "straight_man",
                    "line": "啊？油价这么贵还喊亏，那咱们每次加油图啥呀？",
                    "highlight_words": ["还喊亏"],
                    "callout_card": "",
                    "sfx": "none",
                    "sfx_timing": "end",
                    "motion_slot": "deadpan_shrug",
                    "camera_fx": "none",
                    "action_en": "confused wide eyes holding iced coffee",
                },
                {
                    "kind": "punchline",
                    "speaker_id": "roaster",
                    "line": "反向一想，咱们加的哪是汽油，是给巨头众筹渡难关的爱心善款！",
                    "highlight_words": ["爱心善款"],
                    "callout_card": "建议颁发：年度慈善车主奖",
                    "sfx": "rimshot",
                    "sfx_timing": "end",
                    "motion_slot": "roast_zoom",
                    "camera_fx": "shake",
                    "action_en": "pointing playfully at camera",
                },
                {
                    "kind": "callback",
                    "speaker_id": "roaster",
                    "line": "你还听过哪些让人笑出声的反向经济奇迹？评论区聊聊！",
                    "highlight_words": ["评论区"],
                    "callout_card": "评论区接龙",
                    "sfx": "laugh",
                    "sfx_timing": "end",
                    "motion_slot": "mic_drop_outro",
                    "camera_fx": "none",
                    "action_en": "playful wink",
                },
            ],
        }
        return LLMResponse(content=json.dumps(payload, ensure_ascii=False), model="gemini-3.5-flash")


class TestC5HotspotKBAndReverseComedy(unittest.TestCase):
    def test_finance_and_china_auto_routing_and_anonymization(self) -> None:
        for topic in ("中石化都不赚钱", "中国汽车卷到飞起：冰箱彩电大沙发全配齐"):
            tr = infer_comedy_track(topic)
            self.assertEqual(tr, ComedyTrack.FINANCE_INDUSTRY)
            duo = auto_select_duo_for_track(tr)
            self.assertEqual(duo.preset_id, DuoPresetId.PET_TALKSHOW_DUO)

        self.assertIn("reverse_thinking", COMEDY_ANGLES)
        self.assertGreaterEqual(len(CLASSIC_HOTSPOT_SEEDS), 6)

    def test_golden_kb_few_shot_injection_compliance_and_web_api(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            kb = ComedyKnowledgeBase(kb_dir=td_p / "kb")
            fake_llm = _CapturingComedyLLM()
            writer = ComedyWriter(llm=fake_llm, scripts_dir=td_p / "scripts", knowledge_base=kb)

            # 1) 先存一篇爆款金牌范例进训练库
            seed_ep = build_builtin_pet_satire_episode("油价反讽范本")
            seed_ep.track = ComedyTrack.FINANCE_INDUSTRY
            kb.save_golden_episode(seed_ep, angle="reverse_thinking", is_viral=True, rating_note="高完播")
            self.assertEqual(len(kb.list_golden_scripts()), 1)

            # 2) 用背景素材 + 反向思维生成新热点，校验 Prompt 中包含素材、反向公式与金牌范例，且自动匿名化“中石化”
            ep = writer.write_episode(
                "中石化都不赚钱",
                comedy_angle="reverse_thinking",
                background_material="网友热评：加一箱油相当于做公益慈善，建议发锦旗。",
                use_ai=True,
            )
            self.assertEqual(ep.track, ComedyTrack.FINANCE_INDUSTRY)
            self.assertEqual(ep.duo_preset_id, DuoPresetId.PET_TALKSHOW_DUO)
            self.assertTrue(ep.compliance.passed)
            self.assertEqual(ep.compliance.risk_level, "rewritten")
            self.assertNotIn("中石化", ep.beats[0].line)
            self.assertIn("某石油巨头", ep.beats[0].line)

            user_msg = fake_llm.last_messages[-1]["content"]
            self.assertIn("反向思维", user_msg)
            self.assertIn("加一箱油相当于做公益慈善", user_msg)
            self.assertIn("账号金牌高分范文参考", user_msg)
            self.assertIn("总而言之", user_msg)  # 去 AI 味黑名单已注入

            # 3) 校验 8094 Web API 热点与金牌库保存/查询接口
            lib = HostMotionLibrary(clips_root=td_p / "host_clips")
            exp = ComedyVideoExporter(host_library=lib, publish_root=td_p / "publish", mock_render=True)
            app = create_comedy_web_app(writer=writer, host_library=lib, exporter=exp, publish_root=td_p / "publish")
            client = TestClient(app)

            r_boot = client.get("/api/comedy/bootstrap")
            self.assertEqual(r_boot.status_code, 200)
            bjson = r_boot.json()
            self.assertEqual(bjson["golden_count"], 1)
            self.assertGreaterEqual(len(bjson["hotspots"]), 6)

            r_save = client.post(
                "/api/comedy/kb/save-golden",
                json={"episode": ep.model_dump(mode="json"), "angle": "reverse_thinking", "is_viral": True},
            )
            self.assertEqual(r_save.status_code, 200)
            self.assertEqual(r_save.json()["golden_count"], 2)

            r_list = client.get("/api/comedy/kb/golden")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(r_list.json()["count"], 2)

            # 4) 校验 4 套喜剧表演声线预设与 Gemini TTS 表演导演指令生效
            from langgraph_py.comedy_studio import VOICE_STYLE_PRESETS, apply_voice_style_to_episode
            from langgraph_py.k12_tutor.tts import GeminiTTSProvider

            self.assertIn("deadpan_host", VOICE_STYLE_PRESETS)
            self.assertIn("news_satire", VOICE_STYLE_PRESETS)
            self.assertIn("dongbei_sketch", VOICE_STYLE_PRESETS)
            self.assertIn("standup_duo", VOICE_STYLE_PRESETS)

            ep_db = apply_voice_style_to_episode(ep, "dongbei_sketch")
            self.assertEqual(ep_db.beats[0].tts_voice, "comedy_dongbei_uncle")
            self.assertEqual(ep_db.beats[1].tts_voice, "comedy_dongbei_auntie")

            p_dongbei = GeminiTTSProvider._build_prompt("好家伙，这也太离谱了！", rate=1.08, voice="comedy_dongbei_uncle")
            self.assertIn("Northeastern Chinese sitcom uncle", p_dongbei)
            p_anchor = GeminiTTSProvider._build_prompt("下面播报一条离谱新闻。", rate=1.08, voice="comedy_anchor_serious")
            self.assertIn("TV news anchor", p_anchor)
            p_k12 = GeminiTTSProvider._build_prompt("Hello class", rate=1.0, voice="teacher_bilingual")
            self.assertIn("naturally and clearly", p_k12)


if __name__ == "__main__":
    unittest.main()
