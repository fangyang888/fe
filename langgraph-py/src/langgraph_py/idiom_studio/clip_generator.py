"""`idiom_studio.clip_generator` — Chrome 直连 Google Flow 国风历史名场面分镜视频生成器。

核心特性：
1. 复用 `story_studio.video_providers.ChromeFlowClipProvider`；
2. 主讲人出镜分镜自动注入 `host_persona` 定妆照锁脸，并优先 0 积分复用 4 个通用动作库；
3. 历史名场面分镜按需生成 9:16 竖屏电影镜头，已缓存分镜自动 0 积分跳过，并支持手工导入 MP4。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import shutil
from typing import Any

from ..story_studio.schemas import StoryAspectRatio, StoryScene, StoryStyle
from ..story_studio.styles import StyleRecipe
from ..story_studio.video_providers import ChromeFlowClipProvider
from .host_library import IdiomHostLibrary
from .schemas import (
    DEFAULT_IDIOM_CLIPS_DIR,
    DEFAULT_IDIOM_HOST_CLIPS_DIR,
    DEFAULT_IDIOM_HOSTS_DIR,
    IdiomEpisode,
    IdiomScene,
    get_idiom_director_style_spec,
    get_idiom_host_persona_spec,
)
from .writer import sanitize_idiom_flow_prompt_en

ClipProgressCb = Callable[[int, int, str], None]


class IdiomClipManager:
    def __init__(
        self,
        clips_dir: Path | str = DEFAULT_IDIOM_CLIPS_DIR,
        *,
        host_library: IdiomHostLibrary | None = None,
    ) -> None:
        self.clips_dir = Path(clips_dir)
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.host_library = host_library or IdiomHostLibrary(
            hosts_dir=DEFAULT_IDIOM_HOSTS_DIR,
            host_clips_dir=DEFAULT_IDIOM_HOST_CLIPS_DIR,
        )

    def scene_clip_path(self, episode_id: str, scene_id: str) -> Path:
        return self.clips_dir / episode_id / f"{scene_id}.mp4"

    def is_clip_ready(self, path: Path) -> bool:
        return path.exists() and path.stat().st_size > 8192

    def bind_existing_clips(self, ep: IdiomEpisode) -> IdiomEpisode:
        """先挂载单幕专属 Flow MP4，再对缺失幕自动回退绑定主讲人通用动作库或高清定妆图。"""
        updated = ep.model_copy(deep=True)
        for sc in updated.scenes:
            p = self.scene_clip_path(updated.episode_id, sc.scene_id)
            if self.is_clip_ready(p):
                sc.clip_path = str(p)
                sc.clip_url = f"/idiom_assets/clips/{updated.episode_id}/{sc.scene_id}.mp4"
                sc.image_path = ""
                sc.image_url = ""
                sc.visual_source = "scene_flow"
            else:
                sc.clip_path = ""
                sc.clip_url = ""
                sc.image_path = ""
                sc.image_url = ""
                sc.visual_source = ""
        return self.host_library.bind_host_visuals_fallback(updated)

    def import_scene_clip(self, episode_id: str, scene_id: str, src_path: Path | str) -> Path:
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"找不到视频文件：{src}")
        head = src.read_bytes()[:64]
        if b"ftyp" not in head:
            raise ValueError(f"文件不是合法 MP4：{src.name}")
        dst = self.scene_clip_path(episode_id, scene_id)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return dst

    def generate_clips_via_flow(
        self,
        ep: IdiomEpisode,
        *,
        scene_ids: list[str] | None = None,
        overwrite: bool = False,
        cdp_url: str | None = None,
        progress_cb: ClipProgressCb | None = None,
    ) -> dict[str, Any]:
        """用本机已登录 Chrome 的 Google Flow 逐幕生成 9:16 国风历史名场面镜头。"""
        target_ids = set(scene_ids) if scene_ids else None
        targets: list[IdiomScene] = [
            sc for sc in ep.scenes if target_ids is None or sc.scene_id in target_ids
        ]
        provider = ChromeFlowClipProvider(cdp_url=cdp_url)
        host_ref = self.host_library.portrait_path(ep.host_persona)
        host_spec = get_idiom_host_persona_spec(ep.host_persona)

        generated: list[str] = []
        cached: list[str] = []
        failed: list[dict[str, str]] = []
        total = len(targets)

        for idx, sc in enumerate(targets, start=1):
            dst = self.scene_clip_path(ep.episode_id, sc.scene_id)
            if not overwrite and self.is_clip_ready(dst):
                cached.append(sc.scene_id)
                if progress_cb:
                    progress_cb(idx, total, f"♻️ [{idx}/{total}] 第 {sc.seq_no} 幕已有电影镜头缓存，0 积分跳过")
                continue

            # 整集跑时，若本幕为主讲人幕且通用动作库已就绪，直接 0 积分复用
            if target_ids is None and not overwrite and sc.use_host_camera:
                reused = self.host_library.find_usable_host_clip(ep.host_persona, sc.host_slot)
                if reused is not None:
                    cached.append(sc.scene_id)
                    if progress_cb:
                        progress_cb(idx, total, f"♻️ [{idx}/{total}] 第 {sc.seq_no} 幕直接 0 积分复用国风主讲人通用动作库！")
                    continue

            dst.parent.mkdir(parents=True, exist_ok=True)
            if sc.use_host_camera and host_ref.exists():
                refs: list[Path] | None = [host_ref]
                prompt_en = sanitize_idiom_flow_prompt_en(
                    f"Subject: {host_spec['visual_desc_en']}. "
                    f"{sc.visual_prompt_en}. "
                    "Proceed immediately to generate the 9:16 vertical video now without asking follow-up questions.",
                    ep.director_style,
                )
            else:
                refs = None
                prompt_en = sanitize_idiom_flow_prompt_en(
                    f"{sc.visual_prompt_en}. Proceed immediately to generate the 9:16 vertical video now without asking follow-up questions.",
                    ep.director_style,
                )

            if progress_cb:
                lock_hint = "（已带主讲人定妆图锁脸）" if refs else ""
                progress_cb(idx, total, f"🎬 [{idx}/{total}] 正在用 Google Flow 生成第 {sc.seq_no} 幕国风镜头{lock_hint}…")

            fake_scene = StoryScene(
                scene_id=f"{ep.episode_id}_{sc.scene_id}",
                seq_no=sc.seq_no,
                title=f"第{sc.seq_no}幕",
                narration=sc.narration,
                subtitle_text=sc.narration,
                flow_prompt=prompt_en,
                visual_prompt=prompt_en,
            )
            style_spec = get_idiom_director_style_spec(ep.director_style)
            recipe = StyleRecipe(
                recipe_id="idiom_classical_cinema",
                name="Idiom Classical Cinema",
                summary="Prestige Chinese historical cultural cinema",
                story_style=StoryStyle.CHINESE_INK,
                bgm_mood=style_spec["bgm_style"],
                prompt_prefix_en=style_spec["visual_prompt_prefix_en"],
                lighting_and_camera_en="epic golden sunlight and atmospheric mist, 35mm anamorphic cinema depth, authentic historical costumes and props, smooth filmic motion",
                character_sheet_prompt_en="",
                stopmotion_grid_hint_en="",
            )
            try:
                provider.generate_clip(
                    fake_scene,
                    output_path=dst,
                    aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
                    style_recipe=recipe,
                    reference_images=refs,
                )
                if self.is_clip_ready(dst):
                    generated.append(sc.scene_id)
                    if progress_cb:
                        mb = dst.stat().st_size / 1024 / 1024
                        progress_cb(idx, total, f"✅ [{idx}/{total}] 第 {sc.seq_no} 幕国风镜头完成（{mb:.1f} MB）")
                else:
                    raise RuntimeError("生成的视频文件为空或损坏")
            except Exception as exc:
                failed.append({"scene_id": sc.scene_id, "error": str(exc)})
                if progress_cb:
                    progress_cb(idx, total, f"⚠️ [{idx}/{total}] 第 {sc.seq_no} 幕生成失败：{exc}")

        return {
            "ok": len(failed) == 0,
            "episode_id": ep.episode_id,
            "generated": generated,
            "cached": cached,
            "failed": failed,
        }
