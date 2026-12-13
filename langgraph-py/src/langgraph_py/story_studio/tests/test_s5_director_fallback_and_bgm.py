"""S5 单元测试：Gemini 优先 → Qwen 兜底统一路由 + StoryDirector AI 编剧 + BGM 自动闪避混音 + 抖音发布包（全离线 0 费用）。"""

from __future__ import annotations

from collections.abc import Iterator
import io
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import wave

from starlette.testclient import TestClient

from langgraph_py.k12_tutor.llm import (
    FallbackK12LLM,
    MockK12LLM,
    ModelTier,
    build_default_llm,
)
from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.video.exporter import resolve_ffmpeg_bin
from langgraph_py.story_studio import (
    StoryAspectRatio,
    StoryAssetManager,
    StoryDirector,
    StoryStoryboardBuilder,
    StoryVideoExporter,
    create_story_studio_app,
    format_douyin_post_text,
    mix_narration_with_bgm,
    synthesize_procedural_bgm_wav,
)


def _sample_ai_script_json() -> str:
    payload = {
        "title": "成语寓言动画 · 《狐假虎威》",
        "category": "成语寓言",
        "style": "animated_3d",
        "bgm_mood": "guofeng_warm",
        "moral_summary": "不要借着别人的势力欺负弱小，真本事才最可靠！",
        "source_excerpt": "虎求百兽而食之，得狐。狐曰：子无敢食我也。",
        "characters": [
            {
                "character_id": "fox",
                "display_name": "机灵小狐狸",
                "role_desc": "聪明狡黠的红毛小狐狸，戴着绿色小围巾",
                "voice": "kid_boy",
                "english_appearance": "cute 3D Pixar-style fluffy orange-red fox wearing a small emerald green cloth scarf",
                "anchor_prompt": "3D 动画电影风，机灵红毛小狐狸，系翠绿小围巾，纯白无阴影背景 #FFFFFF",
            },
            {
                "character_id": "tiger",
                "display_name": "威风大老虎",
                "role_desc": "块头很大但有点糊涂的森林大老虎",
                "voice": "narrator_uk",
                "english_appearance": "large expressive 3D animated orange-and-black striped tiger",
                "anchor_prompt": "3D 动画电影风，大块头橘纹老虎，纯白无阴影背景 #FFFFFF",
            },
        ],
        "hanzi_cards": [
            {"char": "假", "pinyin": "jiǎ", "radical": "亻", "words": ["狐假虎威", "借助"], "tip": "在这里念 jiǎ，是“借用”的意思！"},
            {"char": "威", "pinyin": "wēi", "radical": "女", "words": ["威风", "威力"], "tip": "表示令人敬畏的气势。"},
        ],
        "scenes": [
            {
                "seq_no": 1,
                "title": "森林偶遇大老虎",
                "speaker": "绘本姐姐",
                "voice": "teacher_bilingual",
                "narration": "茂密的大森林里，一只威风凛凛的老虎抓住了机灵的小狐狸，正准备美餐一顿！",
                "subtitle_primary": "虎求百兽而食之，得狐。",
                "subtitle_secondary": "老虎在森林里觅食，抓住了一只小狐狸。",
                "camera": "zoom_in",
                "emotion": "surprised",
                "particles": "leaves",
                "flow_prompt": "Cinematic 3D animated forest shot, a large tiger corners a cute fluffy orange fox with a green scarf, slow dolly-in, golden sunbeams, NO spoken dialogue.",
                "hanzi": {"char": "假", "pinyin": "jiǎ", "radical": "亻", "words": ["狐假虎威", "假借"], "tip": "借用的意思"},
            },
            {
                "seq_no": 2,
                "title": "狐狸眼珠骨碌转",
                "speaker": "绘本姐姐",
                "voice": "teacher_bilingual",
                "narration": "小狐狸眼珠一转，挺起胸膛说：我是老天派来的百兽之王，你可不敢吃我！",
                "subtitle_primary": "天帝使我长百兽！",
                "subtitle_secondary": "小狐狸假装自己是老天派来的百兽首领。",
                "camera": "pan_right",
                "emotion": "thinking",
                "particles": "none",
                "flow_prompt": "3D animated close-up, the clever orange fox with a green scarf puffs its chest confidently while the big tiger blinks in confusion, NO spoken dialogue.",
            },
            {
                "seq_no": 3,
                "title": "大摇大摆走在前",
                "speaker": "机灵小狐狸",
                "voice": "kid_boy",
                "narration": "不信呀？那你跟在我后头走一趟，瞧瞧森林里的小动物见了我是不是吓得拔腿就跑！",
                "subtitle_primary": "“不信你就跟我走一趟！”",
                "subtitle_secondary": "狐狸大摇大摆走在最前面。",
                "camera": "pan_right",
                "emotion": "happy",
                "particles": "sparkles",
                "flow_prompt": "Dynamic 3D tracking shot, the orange fox with green scarf struts proudly along a sunlit forest trail while the huge tiger follows closely behind, NO spoken dialogue.",
                "dialogue_bubble": "快看，百兽见了我都要逃跑！",
            },
            {
                "seq_no": 4,
                "title": "百兽惊慌四处逃",
                "speaker": "绘本姐姐",
                "voice": "teacher_bilingual",
                "narration": "小鹿、野猪和小松鼠远远瞧见狐狸身后那只凶猛的大老虎，吓得全都转身逃进树林！",
                "subtitle_primary": "兽见之皆走。",
                "subtitle_secondary": "动物们看见老虎，全都吓得四散逃跑。",
                "camera": "zoom_out",
                "emotion": "surprised",
                "particles": "leaves",
                "flow_prompt": "3D animated wide forest shot, deer and squirrels spot the big tiger walking behind the tiny orange fox and dash away in comical panic, NO spoken dialogue.",
                "hanzi": {"char": "威", "pinyin": "wēi", "radical": "女", "words": ["威风", "狐假虎威"], "tip": "吓人的威风"},
            },
            {
                "seq_no": 5,
                "title": "互动思考小课堂",
                "speaker": "绘本姐姐",
                "voice": "teacher_bilingual",
                "narration": "糊涂的老虎以为动物们真怕狐狸，其实大家怕的是它自己！小朋友，你知道狐假虎威是什么意思吗？",
                "subtitle_primary": "虎不知兽畏己而走也。",
                "subtitle_secondary": "老虎没发现大家其实怕的是自己。",
                "camera": "static",
                "emotion": "thinking",
                "particles": "none",
                "flow_prompt": "Warm 3D animation, the tiger scratches its head thoughtfully in a sunlit glade while the little fox smiles mischievously, NO spoken dialogue.",
                "idiom_title": "狐假虎威",
                "idiom_pinyin": "hú jiǎ hǔ wēi",
                "idiom_meaning": "比喻依仗别人的势力欺压他人。",
                "idiom_example": "做人要靠自己的真本事，不能像狐假虎威那样虚张声势。",
                "checkpoint": {
                    "question_prompt": "森林里的小动物真正害怕的是谁？",
                    "options": ["A. 走在后面的大老虎", "B. 走在前面的小狐狸"],
                    "expected_answer": "A",
                    "explanation": "小动物怕的是老虎的威风，狐狸只是借用了老虎的威势。",
                },
            },
            {
                "seq_no": 6,
                "title": "古风卷轴悟道理",
                "speaker": "国学爷爷",
                "voice": "narrator_uk",
                "narration": "记住《战国策》里的这个智慧故事：借来的威风长久不了，踏实练就真本领，才能赢得大家的真心敬佩！",
                "subtitle_primary": "切莫狐假虎威，真本事才最闪亮！",
                "subtitle_secondary": "出自《战国策·楚策一》",
                "camera": "zoom_in",
                "emotion": "happy",
                "particles": "sparkles",
                "flow_prompt": "Uplifting 3D animated finale, golden forest sunrise with woodland animals smiling peacefully together, crane-up shot, NO spoken dialogue.",
            },
        ],
        "douyin_copy": {
            "title": "3D动画讲《狐假虎威》！小狐狸竟敢让大老虎当跟班？",
            "description": "用生动 3D 绘本动画带孩子秒懂《狐假虎威》与生字「假、威」！你还想看哪个成语故事？评论区告诉我！",
            "hashtags": ["#成语故事", "#狐假虎威", "#3D动画", "#小学语文", "#亲子共读"],
            "cover_headline": "狐假虎威",
            "cover_subheadline": "3D 语文成语动画课",
        },
    }
    return json.dumps(payload, ensure_ascii=False)


def _make_voice_wav(path: Path, *, duration_ms: int = 1200, sample_rate: int = 24000) -> Path:
    n = int(sample_rate * duration_ms / 1000)
    samples = [int(9000 * math.sin(2 * math.pi * 440.0 * i / sample_rate)) for i in range(n)]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{n}h", *samples))
    return path


class TestS5DirectorFallbackAndBGM(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fallback_llm_gemini_first_then_qwen(self) -> None:
        # 1) 主引擎 Gemini 正常时，不调用 Qwen
        gem_ok = MockK12LLM(responses=['{"ok": true}'])
        qwen_unused = MockK12LLM(responses=['{"ok": false}'])
        router_ok = FallbackK12LLM([("gemini", gem_ok), ("qwen", qwen_unused)])
        r1 = router_ok.complete([{"role": "user", "content": "hi"}], tier=ModelTier.FAST)
        self.assertEqual(r1.provider, "gemini")
        self.assertEqual(router_ok.last_used_provider, "gemini")
        self.assertEqual(router_ok.fallback_count, 0)
        self.assertEqual(len(qwen_unused.calls), 0)

        # 2) Gemini 异常（429/超时）时，自动无缝兜底到 Qwen
        gem_fail = MockK12LLM(responses=[RuntimeError("429 quota exceeded")])
        qwen_ok = MockK12LLM(responses=['{"fallback": "qwen"}'])
        router_fb = FallbackK12LLM([("gemini", gem_fail), ("qwen", qwen_ok)])
        r2 = router_fb.complete([{"role": "user", "content": "hi"}], tier=ModelTier.STRONG)
        self.assertEqual(r2.provider, "qwen")
        self.assertEqual(router_fb.last_used_provider, "qwen")
        self.assertEqual(router_fb.fallback_count, 1)
        self.assertIn("429", router_fb.last_error)

        # 3) build_default_llm 按 .env 自动装配 Gemini 优先 → Qwen 兜底链路
        fake_env = {
            "GEMINI_API_KEY": "fake-gemini-key",
            "DASHSCOPE_API_KEY": "fake-dashscope-key",
            "OPENAI_API_KEY": "",
        }
        with (
            mock.patch("langgraph_py.k12_tutor.llm.load_dotenv"),
            mock.patch.dict(os.environ, fake_env, clear=True),
        ):
            built = build_default_llm(allow_none=False)
            self.assertIsInstance(built, FallbackK12LLM)
            assert isinstance(built, FallbackK12LLM)
            self.assertEqual(built.provider_names, ["gemini", "qwen"])
            self.assertIn("gemini", built.describe())
            self.assertIn("qwen", built.describe())

    def test_story_director_ai_6_scenes_cache_and_fallback(self) -> None:
        gem_fail = MockK12LLM(responses=[RuntimeError("network timeout")])
        qwen_script = MockK12LLM(responses=[_sample_ai_script_json()])
        router = FallbackK12LLM([("gemini", gem_fail), ("qwen", qwen_script)])

        director = StoryDirector(llm=router, scripts_dir=self.tmp_dir / "scripts")
        builder = StoryStoryboardBuilder(director=director)

        sb1 = builder.build_story("狐假虎威", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        self.assertEqual(len(sb1.scenes), 6)
        self.assertEqual(sb1.generated_by, "qwen")
        self.assertEqual(sb1.bgm_mood, "guofeng_warm")
        self.assertEqual(router.fallback_count, 1)
        # 多角色分音色校验
        voices = {sc.voice for sc in sb1.scenes}
        self.assertGreaterEqual(len(voices), 3)
        self.assertIn("kid_boy", voices)
        self.assertIn("narrator_uk", voices)
        # 每幕都有英文 Flow 提示词且不含口播对话
        self.assertTrue(all("no spoken dialogue" in sc.flow_prompt.lower() for sc in sb1.scenes))
        # 抖音文案包
        self.assertIsNotNone(sb1.douyin_copy)
        post_txt = format_douyin_post_text(sb1)
        self.assertIn("狐假虎威", post_txt)
        self.assertIn("#成语故事", post_txt)

        # 二次加载命中本地剧本缓存，不再调用 LLM
        calls_before = len(qwen_script.calls)
        sb2 = builder.build_story("狐假虎威", aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        self.assertEqual(len(sb2.scenes), 6)
        self.assertEqual(len(qwen_script.calls), calls_before)

    def test_procedural_bgm_mix_and_douyin_export_bundle(self) -> None:
        # 1) 合成 3 种免版权氛围纯音乐 WAV
        for mood in ("guofeng_warm", "fairy_magical", "playful_cheerful"):
            wav_bytes = synthesize_procedural_bgm_wav(mood, duration_sec=2.0)
            self.assertTrue(wav_bytes.startswith(b"RIFF"))
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                self.assertEqual(wf.getframerate(), 24000)
                self.assertGreater(wf.getnframes(), 40000)

        # 2) 纯 Python 混音 + FFmpeg sidechain 混音（如本机有 ffmpeg）
        narr = _make_voice_wav(self.tmp_dir / "narr.wav", duration_ms=1000)
        mixed_py = mix_narration_with_bgm(
            narr,
            self.tmp_dir / "mixed_py.wav",
            mood="guofeng_warm",
            bgm_dir=self.tmp_dir / "bgm",
            ffmpeg_bin="",
        )
        self.assertTrue(mixed_py.exists() and mixed_py.stat().st_size > 1000)

        ff = resolve_ffmpeg_bin()
        if ff:
            mixed_ff = mix_narration_with_bgm(
                narr,
                self.tmp_dir / "mixed_ff.wav",
                mood="fairy_magical",
                bgm_dir=self.tmp_dir / "bgm",
                ffmpeg_bin=ff,
            )
            self.assertTrue(mixed_ff.exists() and mixed_ff.stat().st_size > 1000)

        # 3) Web 端导出同时产出 MP4 + SRT + 抖音发布文案 txt 下载接口
        store = K12StudyStore(self.tmp_dir / "study.db")
        tts = K12TTSService(provider=MockK12TTS(), cache_dir=self.tmp_dir / "audio", store=store)
        mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", enable_env_feishu=False)

        def fake_frames(sb, width: int, height: int, fps: int, cb) -> Iterator[bytes]:
            yield b"\xff\xd8\xff\xd9"

        def fake_ffmpeg(cmd: list[str], frames: Iterator[bytes]) -> None:
            list(frames)
            out = Path(cmd[-1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"\x00\x00\x00\x18ftypmp42DOUYIN_BUNDLE_MP4")

        exporter = StoryVideoExporter(
            cache_dir=self.tmp_dir / "videos",
            asset_manager=mgr,
            frame_generator=fake_frames,
            ffmpeg_runner=fake_ffmpeg,
        )
        director = StoryDirector(llm=MockK12LLM(responses=[_sample_ai_script_json()]), scripts_dir=self.tmp_dir / "scripts2")
        app = create_story_studio_app(
            assets_dir=self.tmp_dir / "assets",
            asset_manager=mgr,
            video_exporter=exporter,
            director=director,
            tts=tts,
            enable_env_feishu=False,
        )
        try:
            with TestClient(app) as client:
                pr = client.get("/api/story/presets").json()
                self.assertTrue(pr["llm_enabled"])

                sb_resp = client.post(
                    "/api/story/storyboard",
                    json={"story": "狐假虎威", "aspect_ratio": "9:16", "bind_tts": True},
                )
                self.assertEqual(sb_resp.status_code, 200)
                sbd = sb_resp.json()
                self.assertEqual(len(sbd["storyboard"]["scenes"]), 6)
                self.assertIn("狐假虎威", sbd["douyin_post_text"])

                rr = client.post(
                    "/api/story/render",
                    json={"storyboard": sbd["storyboard"], "quality": "720p", "bgm_mood": "guofeng_warm", "sync": True},
                )
                self.assertEqual(rr.status_code, 200)
                rd = rr.json()
                txt_resp = client.get(rd["download_txt_url"])
                self.assertEqual(txt_resp.status_code, 200)
                self.assertIn("【视频标题】", txt_resp.text)
                self.assertIn("#狐假虎威", txt_resp.text)
        finally:
            mgr.close()
            tts.close()
            store.close()


if __name__ == "__main__":
    unittest.main()
