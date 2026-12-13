"""`story_studio.image_providers` — 主角定妆照自动生图插件与多引擎降级链（A1）。

设计要点：
1. **`GeminiImageProvider`**：复用 `.env` 里的 `GEMINI_API_KEY`，支持 `gemini-3.1-flash-image` /
   `gemini-2.5-flash-image` 文生图与带参考图的多模态一致性编辑（适合未来付费层或 AI Studio 开通计费后直连）；
2. **`FallbackImageProvider`**：多引擎主备自动降级 + 429 冷却熔断：
   - 优先尝试 `GeminiImageProvider`；
   - 若 AI Studio 免费层返回 `429`（生图配额为 0），可按配置自动降级至 `BailianImageProvider`（仅在显式
     `allow_paid_bailian=True` 时启用，约 ¥0.18~0.20/张，每部故事仅需 1 张主角定妆照）或 `MockImageProvider`；
3. **`prepare_character_references()`**：一键为任意故事分镜补齐主角透明定妆照（L1/L2 命中缓存直接 0 秒复用，
   缺失项按 `StyleRecipe` 自动生图 → Pillow 自动去白底抠图 → 飞书云盘备份），返回可直接喂给 A2 Google Flow
   Ingredients 的本地 PNG 路径清单。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import threading
import time
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from ..k12_tutor.tts import resolve_dashscope_api_key, resolve_gemini_api_key
from .assets import (
    DEFAULT_STORY_ASSETS_DIR,
    BailianImageProvider,
    BaseStoryImageProvider,
    MockImageProvider,
    StoryAssetManager,
)
from .schemas import CharacterProfile, StoryAspectRatio, StoryStoryboard
from .styles import StyleRecipe, format_character_ref_prompt, get_style_recipe

DEFAULT_GEMINI_IMAGE_MODEL = "gemini-3.1-flash-image"
FALLBACK_GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"


def _mime_for_image_path(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    return "image/png"


class GeminiImageProvider(BaseStoryImageProvider):
    """Google Gemini 原生图像生成/参考图一致性编辑提供方（复用 `GEMINI_API_KEY`）。"""

    provider_name = "gemini_image"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        fallback_model: str | None = None,
        timeout_sec: float = 45.0,
        http_post: Any | None = None,
    ) -> None:
        self.api_key = resolve_gemini_api_key(api_key)
        if not self.api_key:
            raise ValueError("未检测到 Gemini API Key：请在 .env 中配置 GEMINI_API_KEY。")
        self.model_name = (model or os.getenv("GEMINI_IMAGE_MODEL") or DEFAULT_GEMINI_IMAGE_MODEL).strip()
        self.fallback_model = (
            fallback_model
            if fallback_model is not None
            else (os.getenv("GEMINI_IMAGE_FALLBACK_MODEL") or FALLBACK_GEMINI_IMAGE_MODEL).strip()
        )
        self.timeout_sec = float(timeout_sec)
        self._http_post = http_post

    def _call_model(
        self,
        model_name: str,
        prompt: str,
        *,
        reference_image_path: Path | None = None,
    ) -> bytes:
        import httpx

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        parts: list[dict[str, Any]] = []
        if reference_image_path is not None and reference_image_path.exists():
            ref_b64 = base64.b64encode(reference_image_path.read_bytes()).decode("ascii")
            parts.append(
                {
                    "inlineData": {
                        "mimeType": _mime_for_image_path(reference_image_path),
                        "data": ref_b64,
                    }
                }
            )
        parts.append({"text": prompt})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        post_fn = self._http_post or httpx.post
        resp = post_fn(
            url,
            params={"key": self.api_key},
            json=payload,
            timeout=self.timeout_sec,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini Image ({model_name}) HTTP {resp.status_code}: {resp.text[:240]}")

        data = resp.json()
        candidates = data.get("candidates") or []
        resp_parts = (((candidates[0] if candidates else {}) or {}).get("content") or {}).get("parts") or []
        for p in resp_parts:
            if isinstance(p, dict) and isinstance(p.get("inlineData"), dict):
                b64_img = str(p["inlineData"].get("data") or "").strip()
                if b64_img:
                    raw = base64.b64decode(b64_img)
                    if raw:
                        return raw
        raise RuntimeError(f"Gemini Image ({model_name}) 未返回图像字节：{str(data)[:200]}")

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        try:
            return self._call_model(self.model_name, prompt, reference_image_path=reference_image_path)
        except Exception as primary_exc:
            err_low = str(primary_exc).lower()
            # 遇到 401/403 或明确免费层配额为 0 的 429 时直接交由外层 FallbackImageProvider 切百炼，避免重复等
            if (
                self.fallback_model
                and self.fallback_model != self.model_name
                and "401" not in err_low
                and "403" not in err_low
                and "429" not in err_low
            ):
                return self._call_model(self.fallback_model, prompt, reference_image_path=reference_image_path)
            raise


class FallbackImageProvider(BaseStoryImageProvider):
    """多图像引擎主备路由器（默认：Gemini Image 优先 → 可选百炼 Wan/Qwen 兜底 → 可选离线 Mock 兜底）。"""

    def __init__(
        self,
        providers: list[tuple[str, BaseStoryImageProvider]],
        *,
        cooldown_sec: float = 60.0,
    ) -> None:
        if not providers:
            raise ValueError("FallbackImageProvider 至少需要一个可用图像 provider")
        self.providers = list(providers)
        self.cooldown_sec = max(0.0, float(cooldown_sec))
        self.provider_name = self.providers[0][1].provider_name
        self.last_used_provider: str = ""
        self.last_error: str = ""
        self.fallback_count: int = 0
        self._cooldown_until: dict[str, float] = {}
        self._lock = threading.RLock()

    @property
    def provider_names(self) -> list[str]:
        return [name for name, _ in self.providers]

    def describe(self) -> str:
        return " → 兜底 ".join(self.provider_names)

    def generate_image(
        self,
        prompt: str,
        *,
        kind: str = "character",
        size: str = "1024*1024",
        reference_image_path: Path | None = None,
    ) -> bytes:
        now = time.monotonic()
        errors: list[str] = []
        skipped: list[tuple[int, str, BaseStoryImageProvider]] = []

        for idx, (name, prov) in enumerate(self.providers):
            with self._lock:
                cool_until = self._cooldown_until.get(name, 0.0)
            if cool_until > now and idx < len(self.providers) - 1:
                skipped.append((idx, name, prov))
                continue
            try:
                raw = prov.generate_image(
                    prompt,
                    kind=kind,
                    size=size,
                    reference_image_path=reference_image_path,
                )
                with self._lock:
                    self.last_used_provider = name
                    self._cooldown_until.pop(name, None)
                    if idx > 0:
                        self.fallback_count += 1
                return raw
            except Exception as exc:
                msg = f"{name}: {exc}"
                errors.append(msg)
                low = str(exc).lower()
                with self._lock:
                    self.last_error = msg
                    if self.cooldown_sec > 0 and ("429" in low or "quota" in low or "resource_exhausted" in low):
                        self._cooldown_until[name] = time.monotonic() + self.cooldown_sec

        for _idx, name, prov in skipped:
            try:
                raw = prov.generate_image(
                    prompt,
                    kind=kind,
                    size=size,
                    reference_image_path=reference_image_path,
                )
                with self._lock:
                    self.last_used_provider = name
                    self._cooldown_until.pop(name, None)
                return raw
            except Exception as exc:
                errors.append(f"{name}: {exc}")

        raise RuntimeError("所有图像生成引擎均调用失败：" + " | ".join(errors))


def build_default_image_provider(
    *,
    prefer_gemini: bool = True,
    allow_paid_bailian: bool = False,
    allow_mock_fallback: bool = False,
) -> BaseStoryImageProvider | None:
    """按 `.env` 与成本策略构造默认生图引擎（默认绝不静默扣费，需显式开启 `allow_paid_bailian=True` 才启用百炼兜底）。"""
    load_dotenv(override=False)
    chain: list[tuple[str, BaseStoryImageProvider]] = []

    if prefer_gemini and resolve_gemini_api_key():
        chain.append(("gemini_image", GeminiImageProvider()))
    if allow_paid_bailian and resolve_dashscope_api_key():
        chain.append(("bailian_wan", BailianImageProvider()))
    if allow_mock_fallback:
        chain.append(("mock_offline", MockImageProvider()))

    if not chain:
        return None
    if len(chain) == 1:
        return chain[0][1]
    return FallbackImageProvider(chain)


class CharacterRefItem(BaseModel):
    """单个主角定妆照的准备结果。"""

    character_id: str
    display_name: str
    asset_key: str
    local_path: str = ""
    status: str = Field(description="cached | generated | skipped | failed")
    provider: str = ""
    prompt: str = ""
    error: str = ""


class CharacterRefReport(BaseModel):
    """整部故事主角定妆照准备汇总（可直接将 `reference_paths` 传给 A2 Google Flow Ingredients）。"""

    story_id: str
    style_recipe: str
    items: list[CharacterRefItem] = Field(default_factory=list)
    reference_paths: list[str] = Field(default_factory=list)
    generated_count: int = 0
    cached_count: int = 0
    failed_count: int = 0


def _primary_asset_key_for_character(story_id: str, ch: CharacterProfile) -> str:
    if ch.sprite_assets:
        for pref in ("happy", "magical", "neutral"):
            if ch.sprite_assets.get(pref):
                return ch.sprite_assets[pref]
        return next(iter(ch.sprite_assets.values()))
    return f"{story_id}/{ch.character_id}_happy"


def prepare_character_references(
    storyboard: StoryStoryboard,
    asset_manager: StoryAssetManager,
    *,
    recipe: StyleRecipe | str | None = None,
    image_provider: BaseStoryImageProvider | None = None,
    max_characters: int = 2,
    size: str = "1024*1024",
    upload_remote: bool = True,
    overwrite: bool = False,
) -> CharacterRefReport:
    """按 Style Recipe 为故事的核心角色补齐纯白底透明抠图定妆照（L1/L2 命中缓存直接 0 秒跳过）。"""
    active_recipe = recipe if isinstance(recipe, StyleRecipe) else get_style_recipe(recipe or storyboard.style_recipe or storyboard.style)
    active_provider = image_provider or asset_manager.image_provider

    # 筛选出有立绘或定妆提示词的非纯旁白角色
    targets = [
        c
        for c in storyboard.characters
        if (c.sprite_assets or c.anchor_prompt) and c.character_id.lower() not in ("narrator",)
    ][: max(1, int(max_characters))]

    report = CharacterRefReport(
        story_id=storyboard.story_id,
        style_recipe=active_recipe.recipe_id,
    )

    for ch in targets:
        asset_key = _primary_asset_key_for_character(storyboard.story_id, ch)
        prompt = format_character_ref_prompt(ch, active_recipe)

        # 1) 优先命中 L1 本地 / L2 飞书云盘缓存（0 费用秒复用）
        if not overwrite:
            existing = asset_manager.resolve_asset(asset_key, kind="character", pull_remote=True)
            if existing is not None and existing.exists():
                report.items.append(
                    CharacterRefItem(
                        character_id=ch.character_id,
                        display_name=ch.display_name,
                        asset_key=asset_key,
                        local_path=str(existing),
                        status="cached",
                        provider="cache",
                        prompt=prompt,
                    )
                )
                report.reference_paths.append(str(existing))
                report.cached_count += 1
                continue

        # 2) 未配置生图提供方时优雅跳过，保留完整 Prompt 供对话生图或手工导入
        if active_provider is None:
            report.items.append(
                CharacterRefItem(
                    character_id=ch.character_id,
                    display_name=ch.display_name,
                    asset_key=asset_key,
                    status="skipped",
                    prompt=prompt,
                    error="未启用生图引擎（可在对话中生成后导入，或开启 --allow-bailian / 配置付费 Gemini 生图）",
                )
            )
            continue

        # 3) 自动调用生图引擎 + Pillow 去白底抠图 + 飞书备份
        try:
            raw_bytes = active_provider.generate_image(prompt, kind="character", size=size)
            dest = asset_manager.local_path_for("character", asset_key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_raw = dest.with_name(f"{dest.stem}_a1_tmp.png")
            tmp_raw.write_bytes(raw_bytes)
            try:
                rec = asset_manager.import_character_sprite(
                    tmp_raw,
                    asset_key,
                    cutout=True,
                    upload_remote=upload_remote,
                )
            finally:
                if tmp_raw.exists():
                    tmp_raw.unlink()

            used_name = (
                active_provider.last_used_provider
                if isinstance(active_provider, FallbackImageProvider) and active_provider.last_used_provider
                else active_provider.provider_name
            )
            report.items.append(
                CharacterRefItem(
                    character_id=ch.character_id,
                    display_name=ch.display_name,
                    asset_key=rec.asset_key,
                    local_path=rec.local_path,
                    status="generated",
                    provider=used_name,
                    prompt=prompt,
                )
            )
            report.reference_paths.append(rec.local_path)
            report.generated_count += 1
        except Exception as exc:
            report.items.append(
                CharacterRefItem(
                    character_id=ch.character_id,
                    display_name=ch.display_name,
                    asset_key=asset_key,
                    status="failed",
                    provider=active_provider.provider_name,
                    prompt=prompt,
                    error=str(exc),
                )
            )
            report.failed_count += 1

    return report


def _cli() -> None:
    from .director import StoryDirector
    from .storyboard import StoryStoryboardBuilder

    parser = argparse.ArgumentParser(description="Story Studio A1：按 Style Recipe 为故事自动准备主角透明定妆照")
    parser.add_argument("--story", default="守株待兔", help="故事名（如 守株待兔 / 狐假虎威）")
    parser.add_argument("--style", default="pixar_3d_warm", help="风格配方 ID（pixar_3d_warm / clay_stopmotion / ink_papercut / fairy_watercolor）")
    parser.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"], help="画幅比例")
    parser.add_argument("--allow-bailian", action="store_true", help="允许 Gemini 生图 429 时自动兜底百炼（约 ¥0.20/张）")
    parser.add_argument("--mock", action="store_true", help="使用 0 费用离线 Mock 占位图测试流程")
    parser.add_argument("--overwrite", action="store_true", help="忽略已有缓存强制重绘")
    parser.add_argument("--no-feishu", action="store_true", help="关闭飞书云盘同步")
    args = parser.parse_args()

    recipe = get_style_recipe(args.style)
    aspect = StoryAspectRatio(args.aspect)
    director = StoryDirector(use_env_llm=True)
    sb = StoryStoryboardBuilder(director=director).build_story(
        args.story,
        aspect_ratio=aspect,
        style=recipe.story_style,
    )
    provider: BaseStoryImageProvider | None = (
        MockImageProvider()
        if args.mock
        else build_default_image_provider(allow_paid_bailian=args.allow_bailian)
    )
    mgr = StoryAssetManager(assets_dir=DEFAULT_STORY_ASSETS_DIR, enable_env_feishu=not args.no_feishu)
    try:
        rep = prepare_character_references(
            sb,
            mgr,
            recipe=recipe,
            image_provider=provider,
            upload_remote=not args.no_feishu,
            overwrite=args.overwrite,
        )
        print(json.dumps(rep.model_dump(mode="json"), ensure_ascii=False, indent=2))
    finally:
        mgr.close()


if __name__ == "__main__":
    _cli()
