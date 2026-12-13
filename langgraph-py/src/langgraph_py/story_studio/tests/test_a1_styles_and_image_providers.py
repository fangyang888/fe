"""A1 单元测试：视觉风格配方库（Style Recipes）+ GeminiImageProvider 降级链 + 主角透明定妆照自动补齐（全离线 0 费用）。"""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from PIL import Image
from starlette.testclient import TestClient

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache, K12TTSService, MockK12TTS
from langgraph_py.story_studio import (
    STYLE_RECIPES,
    BaseStoryImageProvider,
    FallbackImageProvider,
    GeminiImageProvider,
    MockImageProvider,
    StoryAspectRatio,
    StoryAssetManager,
    StoryStoryboardBuilder,
    StoryStyle,
    apply_recipe_to_flow_prompt,
    build_default_image_provider,
    create_story_studio_app,
    format_character_ref_prompt,
    get_style_recipe,
    list_style_recipes,
    prepare_character_references,
)


class _FakeHTTPResp:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload


class _FailingImageProvider(BaseStoryImageProvider):
    provider_name = "failing_img"

    def __init__(self, error_msg: str = "HTTP 429 RESOURCE_EXHAUSTED") -> None:
        self.error_msg = error_msg
        self.calls = 0

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        self.calls += 1
        raise RuntimeError(self.error_msg)


class TestA1StylesAndImageProviders(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_style_recipes_lookup_and_prompt_formatting(self) -> None:
        recipes = list_style_recipes()
        self.assertEqual(len(recipes), 4)
        self.assertEqual(set(STYLE_RECIPES.keys()), {"pixar_3d_warm", "clay_stopmotion", "ink_papercut", "fairy_watercolor"})

        clay = get_style_recipe("clay_stopmotion")
        self.assertEqual(clay.recommended_video_provider, "stopmotion")
        self.assertIn("claymation", clay.prompt_prefix_en.lower())

        # 兼容旧 StoryStyle 枚举映射
        ink = get_style_recipe(StoryStyle.CHINESE_INK)
        self.assertEqual(ink.recipe_id, "ink_papercut")

        sb = StoryStoryboardBuilder().build_story(
            "shou_zhu_dai_tu",
            aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
            style_recipe="clay_stopmotion",
        )
        self.assertEqual(sb.style_recipe, "clay_stopmotion")
        char_prompt = format_character_ref_prompt(sb.characters[0], clay)
        self.assertIn("#FFFFFF", char_prompt)
        self.assertIn("claymation", char_prompt.lower())

        flow_p = apply_recipe_to_flow_prompt("Fox walking in forest", clay, aspect_ratio=StoryAspectRatio.PORTRAIT_9_16)
        self.assertIn("9:16", flow_p)
        self.assertIn("no spoken dialogue", flow_p.lower())

    def test_gemini_image_provider_multimodal_and_fallback_cooldown(self) -> None:
        sample_png = MockImageProvider().generate_image("hero", kind="character", size="256*256")
        ref_file = self.tmp_dir / "ref.png"
        ref_file.write_bytes(sample_png)
        seen_payloads: list[dict] = []

        def fake_post(url: str, *, params: dict, json: dict, timeout: float):
            seen_payloads.append(json)
            return _FakeHTTPResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "image/png",
                                            "data": base64.b64encode(sample_png).decode("ascii"),
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        gem = GeminiImageProvider(api_key="fake-key", http_post=fake_post)
        out = gem.generate_image("clay fox", kind="character", reference_image_path=ref_file)
        self.assertTrue(out.startswith(b"\x89PNG"))
        # 确认参考图作为 inlineData 传入了多模态内容
        parts = seen_payloads[0]["contents"][0]["parts"]
        self.assertEqual(len(parts), 2)
        self.assertIn("inlineData", parts[0])

        # FallbackImageProvider：429 冷却后第二次直接跳过失败引擎
        f429 = _FailingImageProvider("HTTP 429 RESOURCE_EXHAUSTED")
        mock_ok = MockImageProvider()
        router = FallbackImageProvider([("gemini_image", f429), ("mock_offline", mock_ok)], cooldown_sec=60.0)
        b1 = router.generate_image("p1")
        self.assertTrue(b1.startswith(b"\x89PNG"))
        self.assertEqual(router.last_used_provider, "mock_offline")
        self.assertEqual(router.fallback_count, 1)
        self.assertEqual(f429.calls, 1)

        # 冷却期内直接走 mock_offline，不重复撞 429
        router.generate_image("p2")
        self.assertEqual(f429.calls, 1)
        self.assertEqual(mock_ok.call_count, 2)

        # build_default_image_provider 默认不静默启用付费百炼
        with (
            mock.patch("langgraph_py.story_studio.image_providers.load_dotenv"),
            mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gk", "DASHSCOPE_API_KEY": "dk"}, clear=True),
        ):
            p_free = build_default_image_provider(allow_paid_bailian=False, allow_mock_fallback=False)
            self.assertIsInstance(p_free, GeminiImageProvider)

            p_paid = build_default_image_provider(allow_paid_bailian=True, allow_mock_fallback=True)
            self.assertIsInstance(p_paid, FallbackImageProvider)
            assert isinstance(p_paid, FallbackImageProvider)
            self.assertEqual(p_paid.provider_names, ["gemini_image", "bailian_wan", "mock_offline"])

    def test_prepare_character_references_generates_cutouts_and_caches(self) -> None:
        remote = InMemoryRemoteAudioCache()
        mgr = StoryAssetManager(assets_dir=self.tmp_dir / "assets", remote_cache=remote)
        sb = StoryStoryboardBuilder().build_story("shou_zhu_dai_tu", style_recipe="pixar_3d_warm")
        mock_prov = MockImageProvider()
        try:
            # 首次运行：生成 2 个主角（农夫+野兔）并自动抠图透明 + 备份 L2
            rep1 = prepare_character_references(
                sb,
                mgr,
                recipe="pixar_3d_warm",
                image_provider=mock_prov,
                max_characters=2,
                upload_remote=True,
            )
            self.assertEqual(rep1.generated_count, 2)
            self.assertEqual(rep1.cached_count, 0)
            self.assertEqual(len(rep1.reference_paths), 2)
            self.assertEqual(mock_prov.call_count, 2)
            self.assertEqual(remote.upload_count, 2)

            # 校验生成结果已抠出透明背景（左上角 Alpha == 0）
            with Image.open(rep1.reference_paths[0]) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getpixel((0, 0))[3], 0)

            # 第二次运行：100% 命中缓存，0 次生图调用
            rep2 = prepare_character_references(
                sb,
                mgr,
                recipe="pixar_3d_warm",
                image_provider=mock_prov,
                max_characters=2,
            )
            self.assertEqual(rep2.generated_count, 0)
            self.assertEqual(rep2.cached_count, 2)
            self.assertEqual(mock_prov.call_count, 2)
        finally:
            mgr.close()

    def test_web_presets_exposes_style_recipes(self) -> None:
        store = K12StudyStore(self.tmp_dir / "study.db")
        tts = K12TTSService(provider=MockK12TTS(), cache_dir=self.tmp_dir / "audio", store=store)
        app = create_story_studio_app(
            assets_dir=self.tmp_dir / "web_assets",
            tts=tts,
            enable_env_feishu=False,
        )
        try:
            with TestClient(app) as client:
                pr = client.get("/api/story/presets").json()
                self.assertEqual(len(pr["style_recipes"]), 4)
                sb = client.post(
                    "/api/story/storyboard",
                    json={"story": "shou_zhu_dai_tu", "style_recipe": "ink_papercut", "aspect_ratio": "9:16"},
                ).json()["storyboard"]
                self.assertEqual(sb["style_recipe"], "ink_papercut")
        finally:
            tts.close()
            store.close()


if __name__ == "__main__":
    unittest.main()
