"""`story_studio.assets` — 语文绘本美术资产库托管、自动透明抠图与飞书云盘 L2 双向同步（S2）。

核心架构（0 元生图为主力 + 飞书免费 100GB 云盘防丢）：
1. **L1 本地资产库**（`data/story_studio_assets/`）：
   - `characters/<story_slug>/<sprite_name>.png`（带透明 Alpha 通道的角色立绘）
   - `backgrounds/<story_slug>/<bg_name>.png`（绘本高清背景图）
   - 若用户直接把对话生成的 `*_raw.jpg` / `*_raw.png` 放进目录，首次解析会自动执行边缘去白底抠图！
2. **纯 Pillow C 加速边缘去白底透明抠图**（`remove_white_background`）：
   - 采用外边界泛洪算法（`ImageDraw.floodfill`），**精准保护人物眼白、牙齿与衣领高光不被抠穿**；
   - 自动消除 1px 白边毛刺并按非透明边界留白裁切，让角色立绘站位对齐。
3. **L2 飞书云盘双向同步**（复用 `k12_tutor.tts.FeishuDriveAudioCache`）：
   - 读取 `FEISHU_STORY_FOLDER_TOKEN`（可选回退 `FEISHU_AUDIO_FOLDER_TOKEN`）；
   - 本地缺失时自动从飞书云盘拉取，导入新图时尽力备份到云盘（上传失败绝不阻塞本地创作）。
4. **可选百炼生图插件**（`BailianImageProvider`，默认不调用）：
   - 仅在显式调用时才通过 HTTPS `MultiModalConversation` 调用 `qwen-image-3.0` / `wan2.7-image` / `wan2.7-image-pro`；
   - 测试与离线调试一律使用 0 费用 `MockImageProvider`。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import argparse
import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from dotenv import load_dotenv
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from pydantic import BaseModel, Field

from ..k12_tutor.tts import (
    FeishuDriveAudioCache,
    InMemoryRemoteAudioCache,
    RemoteAudioCacheBackend,
)
from .schemas import StoryStoryboard

DEFAULT_STORY_ASSETS_DIR = Path("data/story_studio_assets")
DEFAULT_STORY_BG_MODEL = "qwen-image-3.0"
DEFAULT_STORY_CHAR_MODEL = "wan2.7-image"
DEFAULT_STORY_EDIT_MODEL = "wan2.7-image-pro"


class StoryAssetRecord(BaseModel):
    """单张美术资产（透明角色立绘或绘本背景）的入库记录。"""

    asset_key: str
    kind: str = Field(description="character | background")
    local_path: str
    width: int = 0
    height: int = 0
    has_alpha: bool = False
    remote_filename: str = ""
    remote_token: str = ""
    source_layer: str = Field(default="l1", description="l1 | l2 | imported | generated")
    note: str = ""


class StoryAssetSyncReport(BaseModel):
    """L1 本地 <-> L2 飞书云盘美术资产双向同步汇总报告。"""

    remote_enabled: bool = False
    remote_provider: str = ""
    uploaded: int = 0
    downloaded: int = 0
    skipped: int = 0
    failed: list[str] = Field(default_factory=list)


def normalize_asset_key(asset_key: str) -> str:
    """规范化逻辑资产键（如 `shou_zhu_dai_tu/farmer_happy`），杜绝路径穿越。"""
    clean = (asset_key or "").strip().replace("\\", "/").strip("/")
    clean = re.sub(r"\.(png|jpg|jpeg|webp|mp4|webm|mov)$", "", clean, flags=re.IGNORECASE)
    parts = [p for p in clean.split("/") if p and p not in (".", "..")]
    safe_parts = [re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "_", p) for p in parts]
    return "/".join(safe_parts) or "untitled"


def remote_filename_for(kind: str, asset_key: str) -> str:
    """将逻辑资产键映射为飞书云盘平铺目录中的确定性文件名（支持角色 PNG / 背景 PNG / 视频片段 MP4）。"""
    flat = normalize_asset_key(asset_key).replace("/", "__")
    if kind == "clip":
        return f"clip__{flat}.mp4"
    prefix = "bg" if kind == "background" else "char"
    return f"{prefix}__{flat}.png"


def parse_remote_filename(filename: str) -> tuple[str, str] | None:
    """将飞书云盘文件名还原为 `(kind, asset_key)`；非 story_studio 命名返回 None。"""
    m = re.match(r"^(char|bg|clip)__([a-zA-Z0-9_\-\u4e00-\u9fff]+)\.(png|mp4)$", filename.strip())
    if not m:
        return None
    tag = m.group(1)
    kind = "clip" if tag == "clip" else ("background" if tag == "bg" else "character")
    asset_key = m.group(2).replace("__", "/")
    return kind, asset_key


def remove_white_background(
    image_or_path: Image.Image | str | Path,
    *,
    white_threshold: int = 236,
    chroma_tolerance: int = 26,
    feather_radius: float = 0.7,
    trim_transparent: bool = True,
    trim_padding: int = 16,
) -> Image.Image:
    """纯 Pillow C 加速外边界泛洪去白底透明抠图（完整保护人物眼白、牙齿与衣领高光）。

    原理：
    1. 计算每像素到纯白的距离与饱和度，标记候选近白像素；
    2. 在外围补 1px 白框后，用 Pillow C 实现的 `ImageDraw.floodfill` 从 `(0, 0)` 泛洪标记外背景；
       仅与画布外边缘连通的白底变为透明，人物内部白色区域（眼白/牙齿/白色礼服内衬）100% 保留不透明；
    3. 对边界 1px 过渡带做轻微高斯羽化去白边毛刺；
    4. 可选按非透明最小包围盒裁切并保留统一边距，让角色脚底站位整齐一致。
    """
    if isinstance(image_or_path, (str, Path)):
        with Image.open(image_or_path) as raw_img:
            rgba = ImageOps.exif_transpose(raw_img).convert("RGBA")
    else:
        rgba = ImageOps.exif_transpose(image_or_path).convert("RGBA")
    w, h = rgba.size
    if w == 0 or h == 0:
        return rgba

    r_band, g_band, b_band, a_band = rgba.split()
    # min_rgb >= white_threshold 且 (max_rgb - min_rgb) <= chroma_tolerance 视为候选近白像素
    min_rgb = ImageChops.darker(ImageChops.darker(r_band, g_band), b_band)
    max_rgb = ImageChops.lighter(ImageChops.lighter(r_band, g_band), b_band)
    chroma = ImageChops.subtract(max_rgb, min_rgb)

    bright_mask = min_rgb.point(lambda v: 255 if v >= white_threshold else 0, mode="L")
    neutral_mask = chroma.point(lambda v: 255 if v <= chroma_tolerance else 0, mode="L")
    cand_bg = ImageChops.darker(bright_mask, neutral_mask)

    # 补 1px 白色外框确保四个角任意被角色局部碰边也能从外部完整绕行连通
    padded = Image.new("L", (w + 2, h + 2), 255)
    padded.paste(cand_bg, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128, thresh=0)
    flooded = padded.crop((1, 1, w + 1, h + 1))

    # 128 -> 外背景透明(0)；其余 -> 保留原不透明度(255)
    fg_alpha = flooded.point(lambda v: 0 if v == 128 else 255, mode="L")

    # 仅对前景最外缘做柔和羽化，消除 JPEG 压缩留下的白边毛刺
    if feather_radius > 0:
        eroded = fg_alpha.filter(ImageFilter.MinFilter(3))
        softened = eroded.filter(ImageFilter.GaussianBlur(radius=feather_radius))
        # 内部核心区域（eroded=255）保持完全不透明，只柔化外缘 1px 过渡带
        fg_alpha = ImageChops.lighter(eroded, ImageChops.darker(fg_alpha, softened))

    final_alpha = ImageChops.darker(a_band, fg_alpha)
    out = Image.merge("RGBA", (r_band, g_band, b_band, final_alpha))

    if trim_transparent:
        bbox = final_alpha.getbbox()
        if bbox is not None:
            left = max(0, bbox[0] - trim_padding)
            top = max(0, bbox[1] - trim_padding)
            right = min(w, bbox[2] + trim_padding)
            bottom = min(h, bbox[3] + trim_padding)
            out = out.crop((left, top, right, bottom))

    return out


# =============================================================================
# 可选图像生成提供方插件（默认不调用，仅显式触发时才使用）
# =============================================================================
class BaseStoryImageProvider(ABC):
    """故事图像生成插件抽象接口（支持离线 Mock 或按需接入阿里云百炼最新图像模型）。"""

    provider_name: str = "base"

    @abstractmethod
    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        """返回生成的 PNG/JPEG 图像字节流。"""


class MockImageProvider(BaseStoryImageProvider):
    """0 费用离线占位图生成器（纯 Pillow 绘出干净测试立绘/背景图，供单测与离线调试）。"""

    provider_name = "mock_offline"

    def __init__(self) -> None:
        self.call_count = 0

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        self.call_count += 1
        w, h = 512, 512
        if "*" in size:
            try:
                p0, p1 = size.split("*", 1)
                w, h = max(128, min(1024, int(p0))), max(128, min(1024, int(p1)))
            except Exception:
                pass
        if kind == "character":
            img = Image.new("RGB", (w, h), (255, 255, 255))
            draw = ImageDraw.Draw(img)
            cx, cy = w // 2, h // 2
            # 身体 + 头部 + 白色眼白（验证抠图绝不抠穿眼白！）
            draw.rounded_rectangle([cx - 75, cy - 10, cx + 75, cy + 145], radius=32, fill=(184, 128, 72))
            draw.ellipse([cx - 65, cy - 140, cx + 65, cy - 10], fill=(248, 210, 178), outline=(120, 72, 48), width=4)
            # 眼白与瞳孔
            draw.ellipse([cx - 34, cy - 92, cx - 10, cy - 68], fill=(255, 255, 255))
            draw.ellipse([cx + 10, cy - 92, cx + 34, cy - 68], fill=(255, 255, 255))
            draw.ellipse([cx - 26, cy - 86, cx - 16, cy - 74], fill=(25, 25, 35))
            draw.ellipse([cx + 16, cy - 86, cx + 26, cy - 74], fill=(25, 25, 35))
        else:
            img = Image.new("RGB", (w, h), (218, 238, 245))
            draw = ImageDraw.Draw(img)
            draw.rectangle([0, int(h * 0.65), w, h], fill=(134, 198, 124))
            draw.ellipse([w - 130, 35, w - 45, 120], fill=(253, 224, 71))

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


class BailianImageProvider(BaseStoryImageProvider):
    """阿里云百炼最新图像生成/一致性编辑插件（默认关闭，按需单张补图时才触发）。

    复用 `.env` 中已有的 `DASHSCOPE_API_KEY`，通过 HTTPS `MultiModalConversation.call` 调用：
    - 背景图默认 `qwen-image-3.0`（约 ¥0.18/张）
    - 主角定妆默认 `wan2.7-image`（约 ¥0.20/张）
    - 传入参考图一致性换表情/换装默认 `wan2.7-image-pro`（约 ¥0.50/张）
    """

    provider_name = "bailian_dashscope"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        bg_model: str | None = None,
        char_model: str | None = None,
        edit_model: str | None = None,
    ) -> None:
        load_dotenv(override=False)
        self.api_key = (api_key or os.getenv("DASHSCOPE_API_KEY") or "").strip()
        if not self.api_key:
            raise ValueError("未配置 DASHSCOPE_API_KEY，无法调用百炼生图插件。")
        self.bg_model = (bg_model or os.getenv("STORY_IMAGE_BG_MODEL") or DEFAULT_STORY_BG_MODEL).strip()
        self.char_model = (char_model or os.getenv("STORY_IMAGE_CHAR_MODEL") or DEFAULT_STORY_CHAR_MODEL).strip()
        self.edit_model = (edit_model or os.getenv("STORY_IMAGE_EDIT_MODEL") or DEFAULT_STORY_EDIT_MODEL).strip()

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        import dashscope
        import httpx

        dashscope.api_key = self.api_key
        content: list[dict[str, str]] = []
        if reference_image_path is not None and reference_image_path.exists():
            raw = reference_image_path.read_bytes()
            ext = reference_image_path.suffix.lower().lstrip(".") or "png"
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            b64 = base64.b64encode(raw).decode("ascii")
            content.append({"image": f"data:{mime};base64,{b64}"})
            model = self.edit_model
        else:
            model = self.bg_model if kind == "background" else self.char_model

        content.append({"text": prompt})
        resp = dashscope.MultiModalConversation.call(
            model=model,
            messages=[{"role": "user", "content": content}],
            parameters={"size": size, "prompt_extend": True},
        )
        if getattr(resp, "status_code", 0) != 200:
            raise RuntimeError(f"百炼生图失败（model={model}, code={getattr(resp, 'code', '')}）：{getattr(resp, 'message', '')}")

        choices = (resp.output or {}).get("choices") or []
        img_url = ""
        for ch in choices:
            for item in (ch.get("message") or {}).get("content") or []:
                if isinstance(item, dict) and item.get("image"):
                    img_url = str(item["image"])
                    break
            if img_url:
                break
        if not img_url:
            raise RuntimeError(f"百炼生图未返回图像 URL（model={model}）。")

        with httpx.Client(timeout=60.0, follow_redirects=True) as hc:
            r = hc.get(img_url)
            r.raise_for_status()
            return r.content


# =============================================================================
# 统一资产库管理器（L1 本地 + L2 飞书云盘 + 自动抠图 + 剧本绑定）
# =============================================================================
class StoryAssetManager:
    """管理故事角色透明立绘与绘本背景的 L1 本地存储、自动抠图与 L2 飞书云盘同步。"""

    def __init__(
        self,
        *,
        assets_dir: str | Path = DEFAULT_STORY_ASSETS_DIR,
        remote_cache: RemoteAudioCacheBackend | None = None,
        enable_env_feishu: bool = True,
        image_provider: BaseStoryImageProvider | None = None,
    ) -> None:
        self.assets_dir = Path(assets_dir)
        self.characters_dir = self.assets_dir / "characters"
        self.backgrounds_dir = self.assets_dir / "backgrounds"
        self.clips_dir = self.assets_dir / "clips"
        self.characters_dir.mkdir(parents=True, exist_ok=True)
        self.backgrounds_dir.mkdir(parents=True, exist_ok=True)
        self.clips_dir.mkdir(parents=True, exist_ok=True)

        self.image_provider = image_provider
        self._owns_remote = False
        self.remote_cache: RemoteAudioCacheBackend | None = remote_cache
        if self.remote_cache is None and enable_env_feishu:
            load_dotenv(override=False)
            folder_token = (
                os.getenv("FEISHU_STORY_FOLDER_TOKEN")
                or os.getenv("FEISHU_AUDIO_FOLDER_TOKEN")
                or ""
            ).strip()
            if folder_token:
                try:
                    self.remote_cache = FeishuDriveAudioCache(folder_token=folder_token)
                    self._owns_remote = True
                except Exception:
                    self.remote_cache = None

    def close(self) -> None:
        if self._owns_remote and self.remote_cache and hasattr(self.remote_cache, "close"):
            try:
                self.remote_cache.close()
            except Exception:
                pass

    def local_path_for(self, kind: str, asset_key: str) -> Path:
        norm = normalize_asset_key(asset_key)
        if kind == "clip":
            return self.clips_dir / f"{norm}.mp4"
        base = self.backgrounds_dir if kind == "background" else self.characters_dir
        return base / f"{norm}.png"

    def _try_upload_remote(self, local_path: Path, kind: str, asset_key: str) -> tuple[str, str]:
        if self.remote_cache is None:
            return "", ""
        rname = remote_filename_for(kind, asset_key)
        try:
            tok = self.remote_cache.upload_file(local_path, rname)
            return tok, f"已同步备份至 {self.remote_cache.remote_provider}（{rname}）"
        except Exception as exc:
            return "", f"L2 云盘上传跳过（本地已保存）：{exc}"

    def import_character_sprite(
        self,
        source_path: str | Path,
        asset_key: str,
        *,
        cutout: bool = True,
        white_threshold: int = 236,
        upload_remote: bool = True,
    ) -> StoryAssetRecord:
        """导入本地角色原图，自动执行边缘去白底透明抠图并存入 L1（可选备份飞书 L2）。"""
        src = Path(source_path)
        if not src.exists():
            raise FileNotFoundError(f"角色原图不存在: {src}")
        dest = self.local_path_for("character", asset_key)
        dest.parent.mkdir(parents=True, exist_ok=True)

        if cutout:
            out_img = remove_white_background(src, white_threshold=white_threshold)
        else:
            with Image.open(src) as raw_img:
                out_img = ImageOps.exif_transpose(raw_img).convert("RGBA")
        out_img.save(dest, format="PNG", optimize=True)

        remote_tok, note = self._try_upload_remote(dest, "character", asset_key) if upload_remote else ("", "")
        return StoryAssetRecord(
            asset_key=normalize_asset_key(asset_key),
            kind="character",
            local_path=str(dest),
            width=out_img.width,
            height=out_img.height,
            has_alpha=(out_img.mode == "RGBA"),
            remote_filename=remote_filename_for("character", asset_key),
            remote_token=remote_tok,
            source_layer="imported",
            note=note or "✅ 已完成自动去白底透明抠图并写入本地 L1",
        )

    def import_background(
        self,
        source_path: str | Path,
        asset_key: str,
        *,
        upload_remote: bool = True,
    ) -> StoryAssetRecord:
        """导入绘本场景背景图并规范化为 PNG 存入 L1（可选备份飞书 L2）。"""
        src = Path(source_path)
        if not src.exists():
            raise FileNotFoundError(f"背景原图不存在: {src}")
        dest = self.local_path_for("background", asset_key)
        dest.parent.mkdir(parents=True, exist_ok=True)

        with Image.open(src) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
        img.save(dest, format="PNG", optimize=True)

        remote_tok, note = self._try_upload_remote(dest, "background", asset_key) if upload_remote else ("", "")
        return StoryAssetRecord(
            asset_key=normalize_asset_key(asset_key),
            kind="background",
            local_path=str(dest),
            width=img.width,
            height=img.height,
            has_alpha=False,
            remote_filename=remote_filename_for("background", asset_key),
            remote_token=remote_tok,
            source_layer="imported",
            note=note or "✅ 背景图已入库本地 L1",
        )

    def import_video_clip(
        self,
        source_path: str | Path,
        asset_key: str,
        *,
        upload_remote: bool = True,
    ) -> StoryAssetRecord:
        """导入单幕真 3D 动画视频片段（如 Google Flow / Veo 导出的 .mp4）存入 L1 并自动尝试备份飞书 L2。"""
        src = Path(source_path)
        if not src.exists() or src.stat().st_size == 0:
            raise FileNotFoundError(f"视频片段不存在或为空: {src}")
        dest = self.local_path_for("clip", asset_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)

        remote_tok, note = self._try_upload_remote(dest, "clip", asset_key) if upload_remote else ("", "")
        return StoryAssetRecord(
            asset_key=normalize_asset_key(asset_key),
            kind="clip",
            local_path=str(dest),
            has_alpha=False,
            remote_filename=remote_filename_for("clip", asset_key),
            remote_token=remote_tok,
            source_layer="imported",
            note=note or "✅ 真动画 MP4 片段已入库本地 L1",
        )

    def _find_raw_candidate(self, kind: str, asset_key: str) -> Path | None:
        """支持用户把 `*_raw.jpg` / `*_raw.png` / `.jpg` 直接拖进目录后自动发现并转换。"""
        target = self.local_path_for(kind, asset_key)
        stem = target.stem
        parent = target.parent
        if not parent.exists():
            return None
        for cand_name in (
            f"{stem}_raw.png",
            f"{stem}_raw.jpg",
            f"{stem}_raw.jpeg",
            f"{stem}_3d_raw.jpg",
            f"{stem}.jpg",
            f"{stem}.jpeg",
            f"{stem}.webp",
        ):
            p = parent / cand_name
            if p.exists() and p.is_file():
                return p
        return None

    def resolve_asset(
        self,
        asset_key: str,
        *,
        kind: str = "character",
        pull_remote: bool = True,
    ) -> Path | None:
        """按 L1 本地 -> 同目录 raw 自动抠图 -> L2 飞书云盘拉取 的顺序解析资产文件。"""
        if not asset_key:
            return None
        dest = self.local_path_for(kind, asset_key)
        if dest.exists() and dest.stat().st_size > 0:
            return dest

        # 检查是否已有用户拖入的 *_raw.jpg / .jpg，自动就地转换入库
        if kind != "clip":
            raw_cand = self._find_raw_candidate(kind, asset_key)
            if raw_cand is not None:
                if kind == "character":
                    self.import_character_sprite(raw_cand, asset_key, cutout=True, upload_remote=False)
                else:
                    self.import_background(raw_cand, asset_key, upload_remote=False)
                if dest.exists():
                    return dest

        # 本地缺失时，尝试从飞书云盘 L2 拉回
        if pull_remote and self.remote_cache is not None:
            rname = remote_filename_for(kind, asset_key)
            try:
                tok = self.remote_cache.find_file_token(rname)
                if tok:
                    self.remote_cache.download_file(tok, dest)
                    if dest.exists() and dest.stat().st_size > 0:
                        return dest
            except Exception:
                return None
        return None

    def generate_and_cache_asset(
        self,
        asset_key: str,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_asset_key: str | None = None,
        cutout: bool = True,
        upload_remote: bool = True,
        overwrite: bool = False,
    ) -> StoryAssetRecord:
        """显式触发可选生图插件（Mock 或百炼）生成单张资产并写入 L1/L2（命中缓存时不重复调用）。"""
        if not overwrite:
            existing = self.resolve_asset(asset_key, kind=kind, pull_remote=True)
            if existing is not None:
                with Image.open(existing) as im:
                    w, h, mode = im.width, im.height, im.mode
                return StoryAssetRecord(
                    asset_key=normalize_asset_key(asset_key),
                    kind=kind,
                    local_path=str(existing),
                    width=w,
                    height=h,
                    has_alpha=(mode == "RGBA"),
                    remote_filename=remote_filename_for(kind, asset_key),
                    source_layer="l1",
                    note="✅ 命中已有缓存，未重复调用生图",
                )

        if self.image_provider is None:
            raise RuntimeError("未配置 image_provider（当前为 0 费用本地导入模式）。")

        ref_path = (
            self.resolve_asset(reference_asset_key, kind=kind, pull_remote=True)
            if reference_asset_key
            else None
        )
        raw_bytes = self.image_provider.generate_image(
            prompt,
            kind=kind,
            size=size,
            reference_image_path=ref_path,
        )
        dest = self.local_path_for(kind, asset_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_raw = dest.with_name(f"{dest.stem}_gen_tmp.png")
        tmp_raw.write_bytes(raw_bytes)
        try:
            if kind == "character":
                rec = self.import_character_sprite(
                    tmp_raw, asset_key, cutout=cutout, upload_remote=upload_remote
                )
            else:
                rec = self.import_background(tmp_raw, asset_key, upload_remote=upload_remote)
            return rec.model_copy(update={"source_layer": "generated"})
        finally:
            if tmp_raw.exists():
                tmp_raw.unlink()

    def bind_assets_to_storyboard(
        self,
        storyboard: StoryStoryboard,
        *,
        url_prefix: str = "/api/story/assets",
        pull_remote: bool = True,
        prefer_local_file_uri: bool = False,
    ) -> StoryStoryboard:
        """为剧本中的每一幕回填已解析的透明立绘 URL 与背景图 URL（缺失项留空由舞台平滑降级）。"""
        char_map = {c.character_id: c for c in storyboard.characters}
        bg_map = {b.background_id: b for b in storyboard.backgrounds}

        def _format_url(kind: str, key: str, local_p: Path) -> str:
            if prefer_local_file_uri:
                return local_p.resolve().as_uri()
            return f"{url_prefix.rstrip('/')}/{kind}/{normalize_asset_key(key)}"

        new_scenes = []
        for sc in storyboard.scenes:
            clip_url = sc.video_clip_url
            has_full_art = bool(sc.has_full_scene_art)

            # 1) 优先绑定本幕真 3D 动画 MP4 视频片段（如 Google Flow / Veo 导出）
            if sc.clip_asset_key:
                cp_clip = self.resolve_asset(sc.clip_asset_key, kind="clip", pull_remote=pull_remote)
                if cp_clip is not None:
                    clip_url = _format_url("clip", sc.clip_asset_key, cp_clip)
                    has_full_art = True

            # 2) 次优先绑定本幕专属 3D 情景全画幅关键帧（自带角色在场景内演戏，自动隐藏冗余静态贴纸）
            bg_url = sc.background_url
            if sc.scene_image_asset_key:
                sp_img = self.resolve_asset(sc.scene_image_asset_key, kind="background", pull_remote=pull_remote)
                if sp_img is not None:
                    bg_url = _format_url("background", sc.scene_image_asset_key, sp_img)
                    has_full_art = True

            # 3) 若无专属情景关键帧，回退通用背景
            if not bg_url:
                bg_prof = bg_map.get(sc.background_id)
                if bg_prof and bg_prof.asset_key:
                    bp = self.resolve_asset(bg_prof.asset_key, kind="background", pull_remote=pull_remote)
                    if bp is not None:
                        bg_url = _format_url("background", bg_prof.asset_key, bp)

            new_cues = []
            for cue in sc.characters:
                s_url = cue.sprite_url
                cp = char_map.get(cue.character_id)
                if cp and cp.sprite_assets:
                    # 优先匹配精确表情，未命中则回退 happy / neutral / 任意已有立绘（实现一图多用！）
                    cand_keys: list[str] = []
                    for emo_key in (cue.emotion.value, "happy", "neutral", "magical"):
                        ak = cp.sprite_assets.get(emo_key)
                        if ak and ak not in cand_keys:
                            cand_keys.append(ak)
                    for ak in cp.sprite_assets.values():
                        if ak not in cand_keys:
                            cand_keys.append(ak)

                    for ak in cand_keys:
                        lp = self.resolve_asset(ak, kind="character", pull_remote=pull_remote)
                        if lp is not None:
                            s_url = _format_url("character", ak, lp)
                            break
                new_cues.append(cue.model_copy(update={"sprite_url": s_url}))

            new_scenes.append(
                sc.model_copy(
                    update={
                        "background_url": bg_url,
                        "video_clip_url": clip_url,
                        "has_full_scene_art": has_full_art,
                        "characters": new_cues,
                    }
                )
            )

        return storyboard.model_copy(update={"scenes": new_scenes})

    def list_local_assets(self) -> list[dict[str, Any]]:
        """列出本地 L1 目录中所有已入库的透明立绘、绘本背景与真动画视频片段。"""
        out: list[dict[str, Any]] = []
        for kind, root, glob_pat in (
            ("character", self.characters_dir, "*.png"),
            ("background", self.backgrounds_dir, "*.png"),
            ("clip", self.clips_dir, "*.mp4"),
        ):
            if not root.exists():
                continue
            for p in sorted(root.rglob(glob_pat)):
                if p.stem.endswith("_raw") or p.stem.endswith("_gen_tmp"):
                    continue
                rel = p.relative_to(root).with_suffix("").as_posix()
                out.append(
                    {
                        "kind": kind,
                        "asset_key": rel,
                        "local_path": str(p),
                        "size_bytes": p.stat().st_size,
                        "remote_filename": remote_filename_for(kind, rel),
                    }
                )
        return out

    def sync_remote(self) -> StoryAssetSyncReport:
        """L1 本地 <-> L2 飞书云盘双向增量同步（上传本地新增、拉取云端已有）。"""
        if self.remote_cache is None:
            return StoryAssetSyncReport(remote_enabled=False, remote_provider="")

        rep = StoryAssetSyncReport(
            remote_enabled=True,
            remote_provider=self.remote_cache.remote_provider,
        )
        try:
            remote_files = self.remote_cache.list_remote_files(refresh=True)
        except Exception as exc:
            rep.failed.append(f"列出远端目录失败: {exc}")
            return rep

        # 1) 本地有、远端无 -> 上传备份
        local_items = self.list_local_assets()
        local_rnames = {it["remote_filename"] for it in local_items}
        for it in local_items:
            rname = it["remote_filename"]
            if rname in remote_files:
                rep.skipped += 1
                continue
            try:
                self.remote_cache.upload_file(Path(it["local_path"]), rname)
                rep.uploaded += 1
            except Exception as exc:
                rep.failed.append(f"上传 {rname} 失败: {exc}")

        # 2) 远端有、本地无 -> 自动拉取回填
        for rname, tok in remote_files.items():
            if rname in local_rnames:
                continue
            parsed = parse_remote_filename(rname)
            if parsed is None:
                continue
            kind, asset_key = parsed
            dest = self.local_path_for(kind, asset_key)
            try:
                self.remote_cache.download_file(tok, dest)
                rep.downloaded += 1
            except Exception as exc:
                rep.failed.append(f"下载 {rname} 失败: {exc}")

        return rep


def main() -> None:
    parser = argparse.ArgumentParser(description="story_studio 语文绘本资产导入、透明抠图与飞书同步工具")
    parser.add_argument("--assets-dir", default=str(DEFAULT_STORY_ASSETS_DIR), help="本地 L1 资产根目录")
    parser.add_argument("--import-char", default="", help="导入本地角色原图并自动透明抠图")
    parser.add_argument("--import-bg", default="", help="导入本地绘本背景图")
    parser.add_argument("--key", default="", help="逻辑资产键（如 shou_zhu_dai_tu/farmer_happy）")
    parser.add_argument("--no-cutout", action="store_true", help="导入角色时跳过自动去白底抠图")
    parser.add_argument("--feishu", action="store_true", help="（兼容参数，现已默认自动开启飞书云盘 L2 同步）")
    parser.add_argument("--no-feishu", action="store_true", help="关闭默认飞书云盘 L2 自动同步，仅使用本地目录")
    parser.add_argument("--sync", action="store_true", help="手动立即执行一次本地 L1 <-> 飞书 L2 双向增量同步")
    parser.add_argument("--list", action="store_true", help="列出当前本地已入库资产")
    args = parser.parse_args()

    use_feishu = not args.no_feishu
    mgr = StoryAssetManager(assets_dir=args.assets_dir, enable_env_feishu=use_feishu)
    try:
        if args.import_char:
            if not args.key:
                raise SystemExit("❌ 请通过 --key 指定逻辑资产键，例如 --key shou_zhu_dai_tu/farmer_happy")
            rec = mgr.import_character_sprite(
                args.import_char,
                args.key,
                cutout=not args.no_cutout,
                upload_remote=use_feishu,
            )
            print(json.dumps(rec.model_dump(mode="json"), ensure_ascii=False, indent=2))
        elif args.import_bg:
            if not args.key:
                raise SystemExit("❌ 请通过 --key 指定逻辑资产键，例如 --key shou_zhu_dai_tu/bg_field_sunny")
            rec = mgr.import_background(args.import_bg, args.key, upload_remote=use_feishu)
            print(json.dumps(rec.model_dump(mode="json"), ensure_ascii=False, indent=2))
        elif args.sync:
            rep = mgr.sync_remote()
            print(json.dumps(rep.model_dump(mode="json"), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(mgr.list_local_assets(), ensure_ascii=False, indent=2))
    finally:
        mgr.close()


if __name__ == "__main__":
    main()
