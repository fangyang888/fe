"""`comedy_studio.host_library` — 固定双人主持 IP 舞台动作库（一次生成，日更 0 积分复用）。

核心省积分机制：
- 方案 A（职场双人组：小王 × 老张）与方案 B（萌宠双人组：老柴 × 大橘）各自拥有 5 个通用舞台动作槽位：
  1. `idle_banter`：双人对口自然铺垫
  2. `roast_zoom`：逗哏凑近镜头挑眉甩包袱
  3. `deadpan_shrug`：捧哏懵圈摊手接梗
  4. `awkward_freeze`：冷场石化/翻白眼特写
  5. `mic_drop_outro`：反转金句帅气收尾
- **无需先花积分也能立即出片**：未导入 Flow 动作 MP4 时，舞台自动用高质量定妆图（`duo_workplace_a.jpg` / `duo_pets_b.jpg`）
  配合智能左右说话焦点缩放、震屏/弹跳镜头与声波动态渲染，**0 Flow 积分即可出 1080P 成片**；
- 一旦你一键通过本机 Chrome Google Flow 补齐这 5 个通用动作（仅花 1 次 60 积分永久缓存），
  以后每天生产 10 条脱口秀全自动复用这 5 个真 3D 动作视频 = **永久 0 积分日更！**
"""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any, Callable

from ..story_studio.schemas import StoryAspectRatio, StoryScene
from ..story_studio.video_providers import ChromeFlowClipProvider
from .schemas import (
    DEFAULT_COMEDY_ASSETS_DIR,
    DuoPresetId,
    HostDuoPreset,
    MotionClipSlot,
    get_host_duo_preset,
)

DEFAULT_HOST_CLIPS_DIR = DEFAULT_COMEDY_ASSETS_DIR / "host_clips"

SLOT_DESCRIPTIONS: dict[MotionClipSlot, tuple[str, str]] = {
    MotionClipSlot.IDLE_BANTER: (
        "双人手舞足蹈热聊铺垫",
        "Both hosts are super lively and animated at their microphones: the left host waves both hands/paws expressively while chatting with big animated eyebrows and rhythmic head nods, while the right co-host reacts with exaggerated nods and animated gestures, energetic stand-up comedy talk-show stage loop",
    ),
    MotionClipSlot.ROAST_ZOOM: (
        "逗哏拍桌指镜头疯狂吐槽",
        "The left sarcastic roaster gets wildly animated: leaning far forward toward the microphone, slapping the desk and waving hands/paws excitedly, pointing dramatically at the camera with raised eyebrows and a hilarious cheeky smirk, punchy dynamic camera push-in",
    ),
    MotionClipSlot.DEADPAN_SHRUG: (
        "捧哏大惊失色摊手懵圈",
        "The right deadpan co-host reacts with huge exaggerated cartoon body language: eyes popping wide open in comical shock, throwing both hands/paws up in a big helpless shrug, wobbling their head while holding their coffee/prop, hilarious slapstick comedy timing",
    ),
    MotionClipSlot.AWKWARD_FREEZE: (
        "翻白眼仰天无语+石化特写",
        "The left roaster dramatically rolls eyes upward, throws hands/paws up in exasperation then freezes staring deadpan straight into the camera while the right co-host giggles awkwardly and waves nervously, comedic reaction shot",
    ),
    MotionClipSlot.MIC_DROP_OUTRO: (
        "拍桌爆笑+指镜头帅气收尾",
        "Both hosts burst into lively animated laughter, slapping the desk and waving hands/paws joyfully, then the left roaster winks playfully and points both hands/paws toward the camera for an upbeat talk-show outro under warm stage spotlights",
    ),
}


class HostMotionLibrary:
    """管理每套双人主持 IP 的 5 个可无限复用 9:16 舞台循环动作 MP4。"""

    def __init__(self, clips_root: Path | str = DEFAULT_HOST_CLIPS_DIR) -> None:
        self.clips_root = Path(clips_root)

    def slot_path(self, preset_id: DuoPresetId | str, slot: MotionClipSlot | str) -> Path:
        duo = get_host_duo_preset(preset_id)
        slot_enum = slot if isinstance(slot, MotionClipSlot) else MotionClipSlot(str(slot))
        return self.clips_root / duo.preset_id.value / f"{slot_enum.value}.mp4"

    def resolve_slot_clip(self, preset_id: DuoPresetId | str, slot: MotionClipSlot | str) -> Path | None:
        p = self.slot_path(preset_id, slot)
        if p.exists() and p.stat().st_size > 4096:
            return p
        # 若指定槽位尚无 MP4，优先降级复用 idle_banter，其次复用该 IP 目录下任意已就绪的动作 MP4（绝不白白退回静态图）
        fallback = self.slot_path(preset_id, MotionClipSlot.IDLE_BANTER)
        if fallback.exists() and fallback.stat().st_size > 4096:
            return fallback
        duo = get_host_duo_preset(preset_id)
        folder = self.clips_root / duo.preset_id.value
        if folder.exists():
            for cand in sorted(folder.glob("*.mp4")):
                if cand.stat().st_size > 4096:
                    return cand
        return None

    def build_slot_flow_prompt(self, preset_id: DuoPresetId | str, slot: MotionClipSlot | str) -> str:
        duo = get_host_duo_preset(preset_id)
        slot_enum = slot if isinstance(slot, MotionClipSlot) else MotionClipSlot(str(slot))
        _, action_en = SLOT_DESCRIPTIONS[slot_enum]
        # 严禁在英文视频提示词里夹杂中文字，否则 Google Flow 会在画面顶部强行渲染乱码中文字幕！
        return (
            f"Visual Lock: {duo.visual_style_prefix_en}. "
            f"Setting: {duo.stage_backdrop_en}. "
            f"Left co-host: {duo.roaster.visual_desc_en}. "
            f"Right co-host: {duo.straight_man.visual_desc_en}. "
            f"Action: {action_en}. "
            "Pure clean video frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO titles, NO subtitles, NO watermark, NO logos."
        )

    def list_slot_status(self, preset_id: DuoPresetId | str) -> list[dict[str, Any]]:
        duo = get_host_duo_preset(preset_id)
        rows: list[dict[str, Any]] = []
        for slot in MotionClipSlot:
            p = self.slot_path(duo.preset_id, slot)
            label, _ = SLOT_DESCRIPTIONS[slot]
            ready = p.exists() and p.stat().st_size > 4096
            rows.append(
                {
                    "preset_id": duo.preset_id.value,
                    "slot": slot.value,
                    "label": label,
                    "ready": ready,
                    "path": str(p) if ready else "",
                    "size_mb": round(p.stat().st_size / 1024 / 1024, 2) if ready else 0.0,
                    "flow_prompt": self.build_slot_flow_prompt(duo.preset_id, slot),
                }
            )
        return rows

    def import_slot_clip(self, preset_id: DuoPresetId | str, slot: MotionClipSlot | str, src_path: Path | str) -> Path:
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"未找到要导入的动作视频：{src}")
        head = src.read_bytes()[:64]
        if b"ftyp" not in head:
            raise ValueError(f"文件不是合法 MP4（缺少 ftyp 头）：{src.name}")
        dst = self.slot_path(preset_id, slot)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return dst

    def generate_missing_slots_via_flow(
        self,
        preset_id: DuoPresetId | str,
        *,
        slots: list[MotionClipSlot] | None = None,
        overwrite: bool = False,
        cdp_url: str | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, Any]:
        """一键复用本机 Chrome Google Flow 为指定双人 IP 生成缺失的通用舞台动作（带定妆参考图锁定一致性）。"""
        duo: HostDuoPreset = get_host_duo_preset(preset_id)
        target_slots = list(slots or list(MotionClipSlot))
        provider = ChromeFlowClipProvider(cdp_url=cdp_url)
        ref_path = Path(duo.reference_image_path)
        refs = [ref_path] if ref_path.exists() else None

        generated: list[str] = []
        cached: list[str] = []
        failed: list[dict[str, str]] = []
        total = len(target_slots)

        for idx, slot in enumerate(target_slots, start=1):
            dst = self.slot_path(duo.preset_id, slot)
            label, _ = SLOT_DESCRIPTIONS[slot]
            if not overwrite and dst.exists() and dst.stat().st_size > 4096:
                cached.append(slot.value)
                if progress_cb:
                    progress_cb(idx, total, f"♻️ [{idx}/{total}] {label} 已有缓存，0 积分跳过")
                continue

            if progress_cb:
                progress_cb(idx, total, f"🎬 [{idx}/{total}] 正在用 Google Flow 生成通用动作「{label}」...")
            prompt = self.build_slot_flow_prompt(duo.preset_id, slot)
            fake_scene = StoryScene(
                scene_id=f"slot_{slot.value}",
                seq_no=idx,
                title=label,
                narration=label,
                subtitle_text=label,
                flow_prompt=prompt,
                visual_prompt=prompt,
            )
            try:
                provider.generate_clip(
                    fake_scene,
                    output_path=dst,
                    aspect_ratio=StoryAspectRatio.PORTRAIT_9_16,
                    reference_images=refs,
                )
                generated.append(slot.value)
                if progress_cb:
                    progress_cb(idx, total, f"✅ [{idx}/{total}] 动作「{label}」已入库，永久 0 积分复用")
            except Exception as exc:
                failed.append({"slot": slot.value, "error": str(exc)})
                if progress_cb:
                    progress_cb(idx, total, f"⚠️ [{idx}/{total}] 动作「{label}」失败：{exc}")

        return {
            "preset_id": duo.preset_id.value,
            "duo_name": duo.name,
            "generated": generated,
            "cached": cached,
            "failed": failed,
            "slots": self.list_slot_status(duo.preset_id),
        }
