"""C1 单元测试：双人一捧一逗 IP 路由（职场→方案A，其他→方案B）、合规脱敏门禁与脱口秀编剧 Agent。"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from langgraph_py.comedy_studio import (
    ComedyTrack,
    ComedyWriter,
    ComplianceGuard,
    DuoPresetId,
    auto_select_duo_for_track,
    build_builtin_pet_satire_episode,
    build_builtin_workplace_episode,
    get_host_duo_preset,
    infer_comedy_track,
)
from langgraph_py.k12_tutor.llm import BaseK12LLM, LLMResponse, ModelTier


class _FakeComedyLLM(BaseK12LLM):
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls = 0

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.calls += 1
        return LLMResponse(
            content=f"```json\n{json.dumps(self.payload, ensure_ascii=False)}\n```",
            model="gemini-3.5-flash",
        )


class TestC1ComedyWriterAndCompliance(unittest.TestCase):
    def test_track_inference_and_duo_routing_workplace_a_others_b(self) -> None:
        # 职场主题 -> 方案 A（小王 × 老张）
        t_work = infer_comedy_track("周五下班前老板画大饼让加班")
        self.assertEqual(t_work, ComedyTrack.WORKPLACE)
        duo_work = auto_select_duo_for_track(t_work)
        self.assertEqual(duo_work.preset_id, DuoPresetId.WORKPLACE_HUMAN_DUO)
        self.assertEqual(duo_work.short_code, "A")
        self.assertTrue(Path(duo_work.reference_image_path).exists())

        # 其他赛道（AI/消费/育儿/社交/日常）-> 全部默认方案 B（老柴 × 大橘）
        for topic, expected_track in (
            ("智能客服永远转不了人工", ComedyTrack.TECH_AI),
            ("38块钱冰美式里全是冰块", ComedyTrack.CONSUMER),
            ("家长群花式接龙夸夸大赛", ComedyTrack.PARENTING),
            ("相亲简历暗语翻译器", ComedyTrack.SOCIAL),
            ("办健身卡只去洗过两次澡", ComedyTrack.DAILY_LIFE),
        ):
            tr = infer_comedy_track(topic)
            self.assertEqual(tr, expected_track)
            duo = auto_select_duo_for_track(tr)
            self.assertEqual(duo.preset_id, DuoPresetId.PET_TALKSHOW_DUO)
            self.assertEqual(duo.short_code, "B")
            self.assertTrue(Path(duo.reference_image_path).exists())

        # 方案 C 扩展皮肤图亦已落盘
        duo_c = get_host_duo_preset("C")
        self.assertEqual(duo_c.preset_id, DuoPresetId.VINYL_CAT_CAPYBARA_DUO)
        self.assertTrue(Path(duo_c.reference_image_path).exists())

    def test_compliance_guard_anonymizes_brands_softens_profanity_and_blocks_hard_risks(self) -> None:
        guard = ComplianceGuard()
        ep = build_builtin_pet_satire_episode("吐槽咖啡冰块")
        ep.beats[0].line = "我去星巴克和阿里巴巴楼下买了杯咖啡，妈的全是冰块！"
        ep.douyin_copy.title = "星巴克冰块刺客太离谱"

        cleaned = guard.review_and_sanitize(ep)
        self.assertTrue(cleaned.compliance.passed)
        self.assertEqual(cleaned.compliance.risk_level, "rewritten")
        self.assertNotIn("星巴克", cleaned.beats[0].line)
        self.assertNotIn("阿里巴巴", cleaned.beats[0].line)
        self.assertNotIn("妈的", cleaned.beats[0].line)
        self.assertIn("某绿色连锁咖啡", cleaned.beats[0].line)
        self.assertIn("某知名互联网大厂", cleaned.beats[0].line)
        self.assertGreaterEqual(cleaned.compliance.rewritten_count, 2)

        # 硬红线词应被拦截
        ep_bad = build_builtin_workplace_episode()
        ep_bad.beats[1].line = "这里触发地域黑高敏红线词"
        blocked = guard.review_and_sanitize(ep_bad)
        self.assertFalse(blocked.compliance.passed)
        self.assertEqual(blocked.compliance.risk_level, "blocked")

    def test_comedy_writer_ai_generation_cache_and_offline_presets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_payload = {
                "title": "《职场脱口秀 · 周五五点五十五开会》",
                "bgm_mood": "office_quirky",
                "douyin_copy": {
                    "title": "周五5点55分拉会？打工人直接原地裂开😂",
                    "description": "小王和老张还原周五下班前经典一幕，太真实了！",
                    "hashtags": ["#职场脱口秀", "#打工人", "#搞笑动画"],
                    "cover_headline": "周五5点55开会",
                    "cover_subheadline": "小王当场破防",
                    "comment_bait": "你周五最晚几点被拉过会？",
                },
                "beats": [
                    {
                        "kind": "hook",
                        "speaker_id": "roaster",
                        "line": "周五五点五十五，我背包拉链刚拉上，经理消息就弹出来了！",
                        "highlight_words": ["五点五十五", "拉链刚拉上"],
                        "callout_card": "高危时刻：周五 17:55",
                        "sfx": "vine_boom",
                        "sfx_timing": "end",
                        "motion_slot": "roast_zoom",
                        "camera_fx": "zoom_punch",
                        "action_en": "wide-eyed shock holding backpack strap",
                    },
                    {
                        "kind": "setup",
                        "speaker_id": "straight_man",
                        "line": "小王别急着走，咱们就花两分钟对齐一下下周的大方向！",
                        "highlight_words": ["就花两分钟", "对齐大方向"],
                        "callout_card": "",
                        "sfx": "none",
                        "sfx_timing": "end",
                        "motion_slot": "idle_banter",
                        "camera_fx": "none",
                        "action_en": "smiling innocently holding up two fingers",
                    },
                    {
                        "kind": "punchline",
                        "speaker_id": "roaster",
                        "line": "老板的两分钟跟爱因斯坦相对论一样，等散会外卖小哥都下班了！",
                        "highlight_words": ["相对论", "外卖小哥下班"],
                        "callout_card": "翻译：两分钟 = 两小时起步",
                        "sfx": "rimshot",
                        "sfx_timing": "end",
                        "motion_slot": "awkward_freeze",
                        "camera_fx": "shake",
                        "action_en": "deadpan exhausted stare into camera",
                    },
                    {
                        "kind": "callback",
                        "speaker_id": "roaster",
                        "line": "你周五最晚几点被老板叫去对齐颗粒度？评论区抱团取暖！",
                        "highlight_words": ["对齐颗粒度", "评论区"],
                        "callout_card": "评论区晒出你的最晚散会时间",
                        "sfx": "laugh",
                        "sfx_timing": "end",
                        "motion_slot": "mic_drop_outro",
                        "camera_fx": "none",
                        "action_en": "playful wink pointing at camera",
                    },
                ],
            }
            fake_llm = _FakeComedyLLM(fake_payload)
            writer = ComedyWriter(llm=fake_llm, scripts_dir=Path(td) / "scripts")

            ep1 = writer.write_episode("周五五点五十五分通知开会")
            self.assertEqual(ep1.track, ComedyTrack.WORKPLACE)
            self.assertEqual(ep1.duo_preset_id, DuoPresetId.WORKPLACE_HUMAN_DUO)
            self.assertEqual(len(ep1.beats), 4)
            self.assertEqual(ep1.beats[0].speaker_name, "打工人小王")
            self.assertEqual(ep1.beats[1].speaker_name, "画饼经理老张")
            self.assertEqual(fake_llm.calls, 1)

            # 第二次命中缓存，不再调用 LLM
            ep2 = writer.write_episode("周五五点五十五分通知开会")
            self.assertEqual(ep2.episode_id, ep1.episode_id)
            self.assertEqual(fake_llm.calls, 1)

            # 离线模式测试非职场自动走方案 B
            ep_pet = writer.write_episode("扫码点餐强制关注", use_ai=False)
            self.assertEqual(ep_pet.track, ComedyTrack.TECH_AI)
            self.assertEqual(ep_pet.duo_preset_id, DuoPresetId.PET_TALKSHOW_DUO)
            self.assertEqual(ep_pet.beats[0].speaker_name, "毒舌老柴")
            self.assertEqual(ep_pet.beats[1].speaker_name, "懵圈大橘")


if __name__ == "__main__":
    unittest.main()
