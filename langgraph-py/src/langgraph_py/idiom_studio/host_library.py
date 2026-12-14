"""`idiom_studio.host_library` — 国风历史主讲人 IP 定妆管理 + 4 个通用可复用 Flow 电影动作库。

核心省钱与一致性设计：
1. 三套全年龄向主讲人 IP（方案 A 青衫讲史先生 / 方案 B 朱袍说书名家 / 方案 C 丹青藏书阁主）均绑定 9:16 定妆参考图；
2. 只需用 Google Flow 一次性生成 4 个通用国风动作片段（抛钩开场 / 娓娓道来 / 高潮点题 / 结尾点单），全程传参考图锁死五官服饰；
3. 后续所有同 IP 成语剧集在主讲人出镜幕自动 **0 积分复用** 通用动作库或高清定妆图，大幅降低单条视频成本。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..story_studio.schemas import StoryAspectRatio, StoryScene, StoryStyle
from ..story_studio.styles import StyleRecipe
from ..story_studio.video_providers import ChromeFlowClipProvider
from .schemas import (
    DEFAULT_IDIOM_HOST_CLIPS_DIR,
    DEFAULT_IDIOM_HOSTS_DIR,
    IDIOM_HOST_PERSONA_SPECS,
    IdiomEpisode,
    IdiomHostActionSlot,
    IdiomHostPersonaId,
    get_idiom_director_style_spec,
    get_idiom_host_persona_spec,
)
from .writer import sanitize_idiom_flow_prompt_en

HostProgressCb = Callable[[int, int, str], None]

IDIOM_HOST_SLOT_DESCRIPTIONS: dict[IdiomHostActionSlot, tuple[str, str]] = {
    IdiomHostActionSlot.HOOK_OPEN: (
        "0-4s 抛钩开场（醒木/展卷直视镜头）",
        "smooth cinematic push-in close-up, the Chinese historical host raises bright expressive eyes directly to the camera with an engaging confident smile and crisp opening hand gesture, warm golden sunbeams and drifting ink-gold dust",
    ),
    IdiomHostActionSlot.STORY_TELL: (
        "娓娓道来讲述（温润手势自然代入）",
        "steady prestige medium close-up, the host narrating vividly with graceful natural hand movement and poised calm posture, sunlit classical scrolls and soft floating light motes in the background",
    ),
    IdiomHostActionSlot.CLIMAX_ACCENT: (
        "高潮点题转折（眼神骤亮挥扇强调）",
        "dynamic subtle dramatic push-in, the host pauses with sudden intensity then makes a decisive crisp gesture with bright focused gaze, warm amber lighting accent sweeping across the study hall",
    ),
    IdiomHostActionSlot.OUTRO_INVITE: (
        "结尾点单互动（微笑拱手引导收藏）",
        "graceful slow pull-back shot, the host smiles warmly toward the audience with a polite traditional Chinese salute gesture inviting viewers to leave a comment, luminous serene classical atmosphere",
    ),
}

PHASE_TO_IDIOM_HOST_SLOT: dict[str, IdiomHostActionSlot] = {
    "hook": IdiomHostActionSlot.HOOK_OPEN,
    "setting": IdiomHostActionSlot.STORY_TELL,
    "climax": IdiomHostActionSlot.CLIMAX_ACCENT,
    "turning": IdiomHostActionSlot.CLIMAX_ACCENT,
    "decode": IdiomHostActionSlot.CLIMAX_ACCENT,
    "card_outro": IdiomHostActionSlot.OUTRO_INVITE,
}


class IdiomHostLibrary:
    def __init__(
        self,
        *,
        hosts_dir: Path | str = DEFAULT_IDIOM_HOSTS_DIR,
        host_clips_dir: Path | str = DEFAULT_IDIOM_HOST_CLIPS_DIR,
    ) -> None:
        self.hosts_dir = Path(hosts_dir)
        self.host_clips_dir = Path(host_clips_dir)
        self.hosts_dir.mkdir(parents=True, exist_ok=True)
        self.host_clips_dir.mkdir(parents=True, exist_ok=True)

    def portrait_path(self, persona_id: IdiomHostPersonaId | str) -> Path:
        spec = get_idiom_host_persona_spec(persona_id)
        return self.hosts_dir / spec["portrait_file"]

    def slot_clip_path(self, persona_id: IdiomHostPersonaId | str, slot: IdiomHostActionSlot | str) -> Path:
        pid = persona_id.value if isinstance(persona_id, IdiomHostPersonaId) else str(persona_id)
        skey = slot.value if isinstance(slot, IdiomHostActionSlot) else str(slot)
        return self.host_clips_dir / pid / f"{skey}.mp4"

    def is_clip_ready(self, path: Path) -> bool:
        return path.exists() and path.stat().st_size > 8192

    def list_personas(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for pid in IdiomHostPersonaId:
            spec = IDIOM_HOST_PERSONA_SPECS[pid.value]
            portrait = self.portrait_path(pid)
            ready_slots: list[str] = []
            slot_details: list[dict[str, Any]] = []
            for slot in IdiomHostActionSlot:
                cp = self.slot_clip_path(pid, slot)
                ok = self.is_clip_ready(cp)
                if ok:
                    ready_slots.append(slot.value)
                label, _ = IDIOM_HOST_SLOT_DESCRIPTIONS[slot]
                slot_details.append(
                    {
                        "slot": slot.value,
                        "label": label,
                        "ready": ok,
                        "clip_url": f"/idiom_assets/host_clips/{pid.value}/{slot.value}.mp4" if ok else "",
                    }
                )
            rows.append(
                {
                    "id": pid.value,
                    "code": spec["code"],
                    "name": spec["name"],
                    "tagline": spec["tagline"],
                    "recommended_style": spec["recommended_style"],
                    "recommended_voice": spec["recommended_voice"],
                    "portrait_ready": portrait.exists() and portrait.stat().st_size > 2048,
                    "portrait_url": f"/idiom_assets/hosts/{spec['portrait_file']}" if portrait.exists() else "",
                    "ready_slots": ready_slots,
                    "ready_count": len(ready_slots),
                    "total_slots": len(IdiomHostActionSlot),
                    "slots": slot_details,
                }
            )
        return rows

    def find_usable_host_clip(
        self,
        persona_id: IdiomHostPersonaId | str,
        preferred_slot: IdiomHostActionSlot | str,
    ) -> tuple[Path, str] | None:
        pid = persona_id.value if isinstance(persona_id, IdiomHostPersonaId) else str(persona_id)
        pref = preferred_slot.value if isinstance(preferred_slot, IdiomHostActionSlot) else str(preferred_slot)
        order = [pref] + [s.value for s in IdiomHostActionSlot if s.value != pref]
        for skey in order:
            p = self.slot_clip_path(pid, skey)
            if self.is_clip_ready(p):
                return p, f"/idiom_assets/host_clips/{pid}/{skey}.mp4"
        return None

    def bind_host_visuals_fallback(self, ep: IdiomEpisode) -> IdiomEpisode:
        """为尚未生成单幕专属 Flow MP4 的分镜智能挂载：优先主讲人通用 Flow 动作库，其次主讲人高清定妆图。"""
        updated = ep.model_copy(deep=True)
        pid = updated.host_persona
        portrait = self.portrait_path(pid)
        portrait_ok = portrait.exists() and portrait.stat().st_size > 2048
        portrait_url = f"/idiom_assets/hosts/{get_idiom_host_persona_spec(pid)['portrait_file']}"

        for sc in updated.scenes:
            if sc.clip_path and Path(sc.clip_path).exists():
                sc.visual_source = sc.visual_source or "scene_flow"
                continue
            slot = sc.host_slot or PHASE_TO_IDIOM_HOST_SLOT.get(sc.phase, IdiomHostActionSlot.STORY_TELL)
            if sc.use_host_camera:
                reused = self.find_usable_host_clip(pid, slot)
                if reused is not None:
                    clip_p, clip_u = reused
                    sc.clip_path = str(clip_p)
                    sc.clip_url = clip_u
                    sc.image_path = ""
                    sc.image_url = ""
                    sc.visual_source = "host_flow"
                    continue
                if portrait_ok:
                    sc.clip_path = ""
                    sc.clip_url = ""
                    sc.image_path = str(portrait)
                    sc.image_url = portrait_url
                    sc.visual_source = "host_portrait"
                    continue
            sc.visual_source = "scroll_canvas"
        return updated

    def build_slot_flow_prompt(
        self,
        persona_id: IdiomHostPersonaId | str,
        slot: IdiomHostActionSlot,
    ) -> str:
        spec = get_idiom_host_persona_spec(persona_id)
        _, action_en = IDIOM_HOST_SLOT_DESCRIPTIONS[slot]
        raw = (
            f"Keep the exact same face, clothing, hairstyle and classical study setting of the character in the reference image. "
            f"Subject: {spec['visual_desc_en']}. "
            f"Action & Camera: {action_en}. "
            "Proceed immediately to generate the 9:16 vertical cinematic video now without asking follow-up questions."
        )
        return sanitize_idiom_flow_prompt_en(raw, spec["recommended_style"])

    def generate_host_action_clips(
        self,
        persona_id: IdiomHostPersonaId | str,
        *,
        slots: list[str] | None = None,
        overwrite: bool = False,
        cdp_url: str | None = None,
        progress_cb: HostProgressCb | None = None,
    ) -> dict[str, Any]:
        """一次性用本机 Chrome Google Flow 为选定国风主讲人生成 4 个通用可复用电影动作库。"""
        pid = IdiomHostPersonaId(persona_id) if not isinstance(persona_id, IdiomHostPersonaId) else persona_id
        spec = get_idiom_host_persona_spec(pid)
        portrait = self.portrait_path(pid)
        if not portrait.exists():
            raise FileNotFoundError(
                f"找不到主讲人「{spec['name']}」的定妆参考图：{portrait}，请先将 9:16 定妆图放入 {self.hosts_dir}"
            )

        target_slots = (
            [IdiomHostActionSlot(s) for s in slots]
            if slots
            else list(IdiomHostActionSlot)
        )
        provider = ChromeFlowClipProvider(cdp_url=cdp_url)
        style_spec = get_idiom_director_style_spec(spec["recommended_style"])
        recipe = StyleRecipe(
            recipe_id="idiom_classical_cinema",
            name="Idiom Classical Cinema",
            summary="Prestige Chinese historical cultural cinema",
            story_style=StoryStyle.CHINESE_INK,
            bgm_mood=style_spec["bgm_style"],
            prompt_prefix_en=style_spec["visual_prompt_prefix_en"],
            lighting_and_camera_en="luminous classical golden light, rich authentic historical fabric texture, 35mm cinema lens, smooth natural motion",
            character_sheet_prompt_en="",
            stopmotion_grid_hint_en="",
        )

        generated: list[str] = []
        cached: list[str] = []
        failed: list[dict[str, str]] = []
        total = len(target_slots)

        for idx, slot in enumerate(target_slots, start=1):
            label, _ = IDIOM_HOST_SLOT_DESCRIPTIONS[slot]
            dst = self.slot_clip_path(pid, slot)
            if not overwrite and self.is_clip_ready(dst):
                cached.append(slot.value)
                if progress_cb:
                    progress_cb(idx, total, f"♻️ [{idx}/{total}] {spec['name']}·{label} 已有动作库缓存，0 积分跳过")
                continue

            dst.parent.mkdir(parents=True, exist_ok=True)
            prompt_en = self.build_slot_flow_prompt(pid, slot)
            if progress_cb:
                progress_cb(idx, total, f"🎬 [{idx}/{total}] 正在用 Google Flow 生成「{spec['name']}」通用动作：{label}（锁脸参考图）…")

            fake_scene = StoryScene(
                scene_id=f"{pid.value}_{slot.value}",
                seq_no=idx,
                title=label,
                narration=label,
                subtitle_text=label,
                flow_prompt=prompt_en,
                visual_prompt=prompt_en,
            )
            try:
                provider.generate_clip(
                    fake_scene,
                    output_path=dst,
                    aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
                    style_recipe=recipe,
                    reference_images=[portrait],
                )
                if self.is_clip_ready(dst):
                    generated.append(slot.value)
                    if progress_cb:
                        mb = dst.stat().st_size / 1024 / 1024
                        progress_cb(idx, total, f"✅ [{idx}/{total}] {label} 生成完成（{mb:.1f} MB），后续同 IP 全剧集 0 积分永久复用！")
                else:
                    raise RuntimeError("生成的动作视频为空")
            except Exception as exc:
                failed.append({"slot": slot.value, "error": str(exc)})
                if progress_cb:
                    progress_cb(idx, total, f"⚠️ [{idx}/{total}] {label} 失败：{exc}")

        return {
            "ok": len(failed) == 0,
            "persona_id": pid.value,
            "generated": generated,
            "cached": cached,
            "failed": failed,
        }
