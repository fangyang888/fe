"""S2 单元测试：纯 Pillow 外边界透明抠图、L1 本地资产库与 L2 飞书云盘双向同步（全离线 0 费用）。"""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw

from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache
from langgraph_py.story_studio import (
    MockImageProvider,
    StoryAssetManager,
    StoryStoryboardBuilder,
    parse_remote_filename,
    remote_filename_for,
    remove_white_background,
)


def _make_character_with_white_eyes(size: int = 240) -> Image.Image:
    """构造带纯白外背景 + 深色轮廓 + 内部纯白眼白的测试角色图，验证外边界泛洪抠图绝不抠穿眼白。"""
    img = Image.new("RGB", (size, size), (255, 255, 255))
    d = ImageDraw.Draw(img)
    # 角色实心头与躯干
    d.ellipse([60, 40, 180, 160], fill=(220, 160, 110), outline=(90, 50, 30), width=4)
    d.rectangle([78, 155, 162, 215], fill=(60, 130, 190))
    # 人物内部两块纯白眼白（位于 (96, 95) 与 (144, 95)）
    d.ellipse([86, 85, 108, 107], fill=(255, 255, 255))
    d.ellipse([132, 85, 154, 107], fill=(255, 255, 255))
    return img


class TestS2AssetsAndMatting(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_remove_white_background_preserves_internal_white_eyes(self) -> None:
        raw = _make_character_with_white_eyes(240)
        cutout = remove_white_background(raw, trim_transparent=False)
        self.assertEqual(cutout.mode, "RGBA")
        self.assertEqual(cutout.size, (240, 240))

        # 四角外背景必须完全透明
        for pt in ((2, 2), (237, 2), (2, 237), (237, 237)):
            self.assertEqual(cutout.getpixel(pt)[3], 0, f"外背景点 {pt} 应透明")

        # 内部纯白眼白必须保持 100% 不透明！
        self.assertEqual(cutout.getpixel((96, 95))[3], 255, "左眼白不应被抠穿")
        self.assertEqual(cutout.getpixel((144, 95))[3], 255, "右眼白不应被抠穿")
        # 躯干中心不透明
        self.assertEqual(cutout.getpixel((120, 185))[3], 255)

        # 开启自动裁切后尺寸应明显紧凑于原画布
        trimmed = remove_white_background(raw, trim_transparent=True, trim_padding=8)
        self.assertLess(trimmed.width, 240)
        self.assertLess(trimmed.height, 240)

    def test_l1_import_l2_feishu_sync_cross_device_pull_and_failure_tolerance(self) -> None:
        remote = InMemoryRemoteAudioCache()
        mgr1 = StoryAssetManager(assets_dir=self.tmp_dir / "dev1", remote_cache=remote)

        raw_char = self.tmp_dir / "farmer_raw.jpg"
        _make_character_with_white_eyes(240).save(raw_char, format="JPEG", quality=95)
        raw_bg = self.tmp_dir / "field_bg.png"
        Image.new("RGB", (320, 180), (140, 200, 160)).save(raw_bg, format="PNG")

        # 1) 设备 A 导入角色（自动抠图）+ 背景，自动上传备份到 L2
        r_char = mgr1.import_character_sprite(raw_char, "shou_zhu_dai_tu/farmer_happy", cutout=True, upload_remote=True)
        r_bg = mgr1.import_background(raw_bg, "shou_zhu_dai_tu/bg_field_sunny", upload_remote=True)
        self.assertTrue(Path(r_char.local_path).exists())
        self.assertTrue(r_char.has_alpha)
        self.assertTrue(r_char.remote_token)
        self.assertTrue(r_bg.remote_token)
        self.assertEqual(remote.upload_count, 2)

        # 文件名双向编解码一致性
        rname = remote_filename_for("character", "shou_zhu_dai_tu/farmer_happy")
        self.assertEqual(parse_remote_filename(rname), ("character", "shou_zhu_dai_tu/farmer_happy"))

        # 2) 设备 B 全新空目录：解析资产自动从 L2 云盘拉回本地！
        mgr2 = StoryAssetManager(assets_dir=self.tmp_dir / "dev2", remote_cache=remote)
        pulled_char = mgr2.resolve_asset("shou_zhu_dai_tu/farmer_happy", kind="character", pull_remote=True)
        self.assertIsNotNone(pulled_char)
        self.assertTrue(pulled_char.exists())
        self.assertEqual(remote.download_count, 1)

        # 3) 双向增量同步把剩余背景也拉回设备 B
        sync_rep = mgr2.sync_remote()
        self.assertTrue(sync_rep.remote_enabled)
        self.assertEqual(sync_rep.downloaded, 1)
        self.assertEqual(sync_rep.failed, [])

        # 4) 绑定到《守株待兔》剧本：单张农夫图自动回退复用到其他未单独绘制的表情幕！
        sb = StoryStoryboardBuilder().build_story("守株待兔")
        bound = mgr2.bind_assets_to_storyboard(sb)
        farmer_cues = [c for sc in bound.scenes for c in sc.characters if c.character_id == "farmer"]
        self.assertTrue(all(c.sprite_url.startswith("/api/story/assets/character/") for c in farmer_cues))
        self.assertTrue(bound.scenes[0].background_url.startswith("/api/story/assets/background/"))

        # 5) 模拟飞书上传权限不足失败：本地 L1 入库依然 100% 成功不抛异常
        failing_remote = InMemoryRemoteAudioCache(fail_upload=True)
        mgr3 = StoryAssetManager(assets_dir=self.tmp_dir / "dev3", remote_cache=failing_remote)
        rec_ok = mgr3.import_character_sprite(raw_char, "cinderella/cinderella_magical", upload_remote=True)
        self.assertTrue(Path(rec_ok.local_path).exists())
        self.assertEqual(rec_ok.remote_token, "")
        self.assertIn("本地已保存", rec_ok.note)

    def test_optional_mock_image_provider_caches_and_reuses(self) -> None:
        mock_gen = MockImageProvider()
        mgr = StoryAssetManager(assets_dir=self.tmp_dir / "gen_cache", image_provider=mock_gen, enable_env_feishu=False)

        rec1 = mgr.generate_and_cache_asset("shou_zhu_dai_tu/rabbit_run", "cute rabbit", kind="character")
        self.assertEqual(rec1.source_layer, "generated")
        self.assertTrue(rec1.has_alpha)
        self.assertEqual(mock_gen.call_count, 1)

        # 第二次相同 key 直接命中 L1 缓存，不重复生图
        rec2 = mgr.generate_and_cache_asset("shou_zhu_dai_tu/rabbit_run", "cute rabbit", kind="character")
        self.assertEqual(rec2.source_layer, "l1")
        self.assertEqual(mock_gen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
