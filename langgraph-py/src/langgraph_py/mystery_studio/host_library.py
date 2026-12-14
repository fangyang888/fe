"""`mystery_studio.host_library` — 暗黑历史主讲人 IP 定妆管理 + 4 个通用可复用 Flow 电影动作库。

核心省钱与一致性设计：
1. 每位主讲人（方案 A 执棋谋士 / 方案 B 提灯说书人 / 方案 C 锦衣密档官）均绑定高清 9:16 定妆参考图；
2. 只需用 Google Flow 一次性为选定主讲人生成 **4 个通用暗黑电影动作片段**（开场暴击、沉稳拆解、反转震慑、结尾发问），
   全程传入定妆参考图锁死五官与服饰一致；
3. 以后每一集暗黑历史视频都会自动 **0 积分复用** 这 4 个通用主讲人动态镜头（即使某集未单独生空镜，也有高清定妆动效/通用视频撑场，彻底告别空白黑底）。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..story_studio.schemas import StoryAspectRatio, StoryScene, StoryStyle
from ..story_studio.styles import StyleRecipe
from ..story_studio.video_providers import ChromeFlowClipProvider
from .schemas import (
    DEFAULT_MYSTERY_HOST_CLIPS_DIR,
    DEFAULT_MYSTERY_HOSTS_DIR,
    HOST_PERSONA_SPECS,
    HostActionSlot,
    HostPersonaId,
    MysteryEpisode,
    get_director_style_spec,
    get_host_persona_spec,
)

HostProgressCb = Callable[[int, int, str], None]

HOST_SLOT_DESCRIPTIONS: dict[HostActionSlot, tuple[str, str]] = {
    HostActionSlot.HOOK_INTRO: (
        "0-3s 暴击开场（落子/举灯/展卷）",
        "slow dramatic push-in close-up, the host raises sharp piercing eyes directly toward the camera with subtle confident head tilt and poised hand motion, flickering warm candlelight and drifting golden dust motes",
    ),
    HostActionSlot.CALM_ANALYSIS: (
        "沉稳布局拆解（娓娓道来）",
        "steady cinematic medium close-up, the host speaking calmly with subtle expressive hand gesture and composed solemn breathing, soft curling incense smoke and living candle glow in the background",
    ),
    HostActionSlot.SHARP_TWIST: (
        "核心反转震慑（压迫感拉满）",
        "tense subtle whip push-in, the host pauses dramatically then makes a decisive crisp motion with intense narrowing gaze, sudden flickering firelight shadow sweep across the face, ominous suspenseful energy",
    ),
    HostActionSlot.OUTRO_BAIT: (
        "结尾军师发问（凝视留白）",
        "slow graceful pull-back shot, the host leans back slightly with a faint enigmatic knowing half-smile, holding direct gaze at the viewer as drifting mist and warm embers rise slowly in the dark hall",
    ),
}

PHASE_TO_HOST_SLOT: dict[str, HostActionSlot] = {
    "hook": HostActionSlot.HOOK_INTRO,
    "deadlock": HostActionSlot.CALM_ANALYSIS,
    "twist": HostActionSlot.SHARP_TWIST,
    "verdict": HostActionSlot.SHARP_TWIST,
    "bait": HostActionSlot.OUTRO_BAIT,
}


class MysteryHostLibrary:
    def __init__(
        self,
        *,
        hosts_dir: Path | str = DEFAULT_MYSTERY_HOSTS_DIR,
        host_clips_dir: Path | str = DEFAULT_MYSTERY_HOST_CLIPS_DIR,
    ) -> None:
        self.hosts_dir = Path(hosts_dir)
        self.host_clips_dir = Path(host_clips_dir)
        self.hosts_dir.mkdir(parents=True, exist_ok=True)
        self.host_clips_dir.mkdir(parents=True, exist_ok=True)

    def portrait_path(self, persona_id: HostPersonaId | str) -> Path:
        spec = get_host_persona_spec(persona_id)
        return self.hosts_dir / spec["portrait_file"]

    def portrait_url(self, persona_id: HostPersonaId | str) -> str:
        spec = get_host_persona_spec(persona_id)
        p = self.hosts_dir / spec["portrait_file"]
        return f"/mystery_assets/hosts/{spec['portrait_file']}" if p.exists() else ""

    def slot_path(self, persona_id: HostPersonaId | str, slot: HostActionSlot | str) -> Path:
        pid = persona_id.value if isinstance(persona_id, HostPersonaId) else str(persona_id)
        sid = slot.value if isinstance(slot, HostActionSlot) else str(slot)
        return self.host_clips_dir / pid / f"{sid}.mp4"

    def is_slot_ready(self, persona_id: HostPersonaId | str, slot: HostActionSlot | str) -> bool:
        p = self.slot_path(persona_id, slot)
        return p.exists() and p.stat().st_size > 8192

    def find_usable_host_clip(self, persona_id: HostPersonaId | str, preferred: HostActionSlot) -> Path | None:
        p = self.slot_path(persona_id, preferred)
        if p.exists() and p.stat().st_size > 8192:
            return p
        # 智能回退：只要该主讲人已有任一就绪 Flow 动作，先复用保证人物真会动
        for slot in HostActionSlot:
            cand = self.slot_path(persona_id, slot)
            if cand.exists() and cand.stat().st_size > 8192:
                return cand
        return None

    def build_slot_flow_prompt(self, persona_id: HostPersonaId | str, slot: HostActionSlot | str) -> str:
        spec = get_host_persona_spec(persona_id)
        style_spec = get_director_style_spec(spec["recommended_style"])
        slot_enum = slot if isinstance(slot, HostActionSlot) else HostActionSlot(str(slot))
        _, action_en = HOST_SLOT_DESCRIPTIONS[slot_enum]
        # 100% 纯英文，严禁任何中文字，防止 Google Flow 渲染乱码字幕
        return (
            f"Visual Lock: {style_spec['visual_prompt_prefix_en']}. "
            f"Subject: {spec['visual_desc_en']}. "
            f"Action & Camera: {action_en}. "
            "Vertical 9:16 prestige historical cinema shot. "
            "Proceed immediately to generate the video now without asking follow-up questions. "
            "Pure clean film frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO subtitles, NO watermark, NO logos."
        )

    def list_personas_summary(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for pid, spec in HOST_PERSONA_SPECS.items():
            p = self.portrait_path(pid)
            slots: list[dict[str, Any]] = []
            ready_cnt = 0
            for slot in HostActionSlot:
                sp = self.slot_path(pid, slot)
                ok = sp.exists() and sp.stat().st_size > 8192
                if ok:
                    ready_cnt += 1
                slots.append(
                    {
                        "slot": slot.value,
                        "label": HOST_SLOT_DESCRIPTIONS[slot][0],
                        "ready": ok,
                        "size_mb": round(sp.stat().st_size / 1024 / 1024, 2) if ok else 0.0,
                    }
                )
            rows.append(
                {
                    "id": pid,
                    "code": spec["code"],
                    "name": spec["name"],
                    "tagline": spec["tagline"],
                    "recommended_style": spec["recommended_style"],
                    "recommended_voice": spec["recommended_voice"],
                    "portrait_ready": p.exists(),
                    "portrait_url": self.portrait_url(pid),
                    "ready_slots": ready_cnt,
                    "total_slots": len(HostActionSlot),
                    "slots": slots,
                }
            )
        return rows

    def bind_host_visuals_fallback(self, ep: MysteryEpisode) -> MysteryEpisode:
        """为缺少单幕专属 Flow 镜头的分镜，智能绑定该集主讲人的通用 Flow 动作库或高清定妆图。"""
        updated = ep.model_copy(deep=True)
        pid = updated.host_persona
        p_path = self.portrait_path(pid)
        p_url = self.portrait_url(pid)

        for sc in updated.scenes:
            if sc.clip_path and Path(sc.clip_path).exists():
                sc.visual_source = "scene_flow"
                continue
            slot = sc.host_slot or PHASE_TO_HOST_SLOT.get(sc.phase, HostActionSlot.CALM_ANALYSIS)
            host_mp4 = self.find_usable_host_clip(pid, slot)
            if host_mp4 is not None:
                sc.clip_path = str(host_mp4)
                sc.clip_url = f"/mystery_assets/host_clips/{pid.value}/{host_mp4.name}"
                sc.visual_source = "host_flow"
            elif p_path.exists():
                sc.image_path = str(p_path)
                sc.image_url = p_url
                sc.visual_source = "host_portrait"
            else:
                sc.visual_source = "dark_canvas"
        return updated

    def generate_missing_slots_via_flow(
        self,
        persona_id: HostPersonaId | str,
        *,
        slots: list[HostActionSlot] | None = None,
        overwrite: bool = False,
        cdp_url: str | None = None,
        progress_cb: HostProgressCb | None = None,
    ) -> dict[str, Any]:
        """一键直连本机 Chrome Google Flow，带主讲人高清定妆参考图生成 4 个通用暗黑动作片段。"""
        pid = persona_id if isinstance(persona_id, HostPersonaId) else HostPersonaId(str(persona_id))
        target_slots = list(slots or list(HostActionSlot))
        provider = ChromeFlowClipProvider(cdp_url=cdp_url)
        ref = self.portrait_path(pid)
        refs = [ref] if ref.exists() else None

        generated: list[str] = []
        cached: list[str] = []
        failed: list[dict[str, str]] = []
        total = len(target_slots)

        for idx, slot in enumerate(target_slots, start=1):
            dst = self.slot_path(pid, slot)
            label, _ = HOST_SLOT_DESCRIPTIONS[slot]
            if not overwrite and dst.exists() and dst.stat().st_size > 8192:
                cached.append(slot.value)
                if progress_cb:
                    progress_cb(idx, total, f"♻️ [{idx}/{total}] {label} 已有缓存，0 积分跳过")
                continue

            dst.parent.mkdir(parents=True, exist_ok=True)
            prompt_en = self.build_slot_flow_prompt(pid, slot)
            if progress_cb:
                progress_cb(idx, total, f"🎬 [{idx}/{total}] 正在带定妆图锁脸生成主讲人动作：{label}…")
            fake_scene = StoryScene(
                scene_id=f"mystery_host_{slot.value}",
                seq_no=idx,
                title=label,
                narration=label,
                subtitle_text=label,
                flow_prompt=prompt_en,
                visual_prompt=prompt_en,
            )
            style_spec = get_director_style_spec(get_host_persona_spec(pid)["recommended_style"])
            dark_recipe = StyleRecipe(
                recipe_id="dark_historical_cinema",
                name="Dark Historical Cinema",
                summary="Prestige dark historical Chinese cinema",
                story_style=StoryStyle.CHINESE_INK,
                bgm_mood="dark_guqin_drone",
                prompt_prefix_en=style_spec["visual_prompt_prefix_en"],
                lighting_and_camera_en="chiaroscuro candlelight and cold moonlit rim light, 35mm anamorphic shallow depth of field, smooth ominous filmic motion",
                character_sheet_prompt_en="",
                stopmotion_grid_hint_en="",
            )
            try:
                provider.generate_clip(
                    fake_scene,
                    output_path=dst,
                    aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
                    style_recipe=dark_recipe,
                    reference_images=refs,
                )
                if dst.exists() and dst.stat().st_size > 8192:
                    generated.append(slot.value)
                    if progress_cb:
                        mb = dst.stat().st_size / 1024 / 1024
                        progress_cb(idx, total, f"✅ [{idx}/{total}] {label} 生成完成（{mb:.1f} MB）")
                else:
                    raise RuntimeError("生成的视频为空或损坏")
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
