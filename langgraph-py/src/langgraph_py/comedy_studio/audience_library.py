"""`comedy_studio.audience_library` — 台下观众席电影级反打切镜库（Gemini Flow 一次生成 48 积分，永久 0 积分复用）。

4 大高频喜剧观众反应切镜：
1. `laugh`：全场皮克斯 3D 观众拍大腿爆笑仰倒（接 `laugh` / `rimshot` 大包袱）
2. `shock`：全场目瞪口呆、有人冰美式差点笑喷（接 `vine_boom` 扎心暴击）
3. `confused`：全场齐刷刷眨眼、满头问号冷场（接 `crow` / `record_scratch`）
4. `cheer`：全场起立鼓掌、挥荧光棒竖大拇指欢呼（接结尾 `callback` 金句收尾）

提示词严格 100% 纯英文、无任何文字指令，彻底杜绝 Flow 画面乱码。
"""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any, Callable

from ..story_studio.schemas import StoryAspectRatio, StoryScene
from ..story_studio.video_providers import ChromeFlowClipProvider
from .schemas import DEFAULT_COMEDY_ASSETS_DIR, AudienceReactionType, BeatKind, ComedySfxTag

DEFAULT_AUDIENCE_CLIPS_DIR = DEFAULT_COMEDY_ASSETS_DIR / "audience_clips"

AUDIENCE_REACTION_SPECS: dict[AudienceReactionType, tuple[str, str, list[str]]] = {
    AudienceReactionType.LAUGH: (
        "😂 全场爆笑拍大腿",
        (
            "High-end Pixar and Disney 3D CGI animated film cutaway shot, vertical 9:16 portrait composition. "
            "Inside a cozy warm-lit brick-wall comedy club audience seating, a lively crowd of adorable 3D cartoon office workers, "
            "a chubby tabby cat, and a cute Shiba Inu sitting in the audience burst into uncontrollable laughter, "
            "slapping their knees, leaning back laughing hysterically with tears of joy, clapping hands wildly. "
            "Warm amber bokeh club lights, cinematic shallow depth of field, energetic camera shake. "
            "Pure clean video frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO subtitles, NO watermark, NO logos."
        ),
        ["哈哈哈太真实了！", "笑不活了拍大腿😂", "这梗太绝了！"],
    ),
    AudienceReactionType.SHOCK: (
        "😱 全场震惊/差点喷奶茶",
        (
            "High-end Pixar and Disney 3D CGI animated film cutaway shot, vertical 9:16 portrait composition. "
            "Inside a cozy warm-lit comedy club audience seating, a crowd of expressive 3D cartoon young workers and cute anthropomorphic pets "
            "react in hilarious dramatic shock: eyes popping wide open, jaws dropping in disbelief, one audience member nearly spitting out iced coffee, "
            "covering mouths with hands in comical amazement. Warm theatrical rim lighting, snappy punch-in camera zoom. "
            "Pure clean video frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO subtitles, NO watermark, NO logos."
        ),
        ["卧槽太扎心了😱", "刚喝的冰美式差点喷出来", "话糙理不糙！"],
    ),
    AudienceReactionType.CONFUSED: (
        "❓ 全场安静眨眼满头问号",
        (
            "High-end Pixar and Disney 3D CGI animated film cutaway shot, vertical 9:16 portrait composition. "
            "Inside a cozy warm-lit comedy club audience seating, a crowd of adorable 3D cartoon workers and cute cartoon animals "
            "sit in deadpan awkward silence, blinking simultaneously in hilarious confusion, tilting their heads sideways and scratching their heads "
            "with puzzled expressions. Moody warm club spotlight, slow comedic pan across confused faces. "
            "Pure clean video frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO subtitles, NO watermark, NO logos."
        ),
        ["？？？？", "空气突然安静🐦", "离谱但好像又有点道理"],
    ),
    AudienceReactionType.CHEER: (
        "👏 全场鼓掌欢呼竖大拇指",
        (
            "High-end Pixar and Disney 3D CGI animated film cutaway shot, vertical 9:16 portrait composition. "
            "Inside a glowing warm-lit comedy club audience seating, an enthusiastic crowd of adorable 3D cartoon office workers and cute pets "
            "rise up clapping energetically, cheering joyfully, waving small glowing light sticks and giving enthusiastic thumbs-up toward the stage. "
            "Golden festive bokeh lights, uplifting camera sweep. "
            "Pure clean video frame ONLY. Strictly NO text, NO Chinese characters, NO letters, NO subtitles, NO watermark, NO logos."
        ),
        ["说得太好了👏", "已三连！下期安排！", "必须点个关注🔥"],
    ),
}


def infer_audience_reaction(kind: BeatKind, sfx: ComedySfxTag) -> AudienceReactionType:
    """根据节拍类型与卡点音效自动推断最契合的台下观众互动反应。"""
    if sfx in (ComedySfxTag.LAUGH, ComedySfxTag.RIMSHOT):
        return AudienceReactionType.LAUGH
    if sfx == ComedySfxTag.VINE_BOOM:
        return AudienceReactionType.SHOCK
    if sfx in (ComedySfxTag.CROW, ComedySfxTag.RECORD_SCRATCH):
        return AudienceReactionType.CONFUSED
    if kind == BeatKind.CALLBACK:
        return AudienceReactionType.CHEER
    if kind == BeatKind.PUNCHLINE:
        return AudienceReactionType.LAUGH
    return AudienceReactionType.NONE


def default_danmaku_for_reaction(reaction: AudienceReactionType) -> list[str]:
    spec = AUDIENCE_REACTION_SPECS.get(reaction)
    return list(spec[2]) if spec else []


class AudienceReactionLibrary:
    """管理 4 个可永久 0 积分复用的 Gemini Flow 电影级台下观众反打 MP4。"""

    def __init__(self, clips_root: Path | str = DEFAULT_AUDIENCE_CLIPS_DIR) -> None:
        self.clips_root = Path(clips_root)

    def clip_path(self, reaction: AudienceReactionType | str) -> Path:
        r = reaction if isinstance(reaction, AudienceReactionType) else AudienceReactionType(str(reaction).strip().lower())
        return self.clips_root / f"audience_{r.value}.mp4"

    def resolve_clip(self, reaction: AudienceReactionType | str) -> Path | None:
        try:
            r = reaction if isinstance(reaction, AudienceReactionType) else AudienceReactionType(str(reaction).strip().lower())
        except ValueError:
            return None
        if r == AudienceReactionType.NONE:
            return None
        p = self.clip_path(r)
        if p.exists() and p.stat().st_size > 4096:
            return p
        return None

    def list_status(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for r, (label, prompt, _) in AUDIENCE_REACTION_SPECS.items():
            p = self.clip_path(r)
            ready = p.exists() and p.stat().st_size > 4096
            rows.append(
                {
                    "reaction": r.value,
                    "label": label,
                    "ready": ready,
                    "path": str(p) if ready else "",
                    "size_mb": round(p.stat().st_size / 1024 / 1024, 2) if ready else 0.0,
                    "flow_prompt": prompt,
                }
            )
        return rows

    def import_clip(self, reaction: AudienceReactionType | str, src_path: Path | str) -> Path:
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"未找到观众反打视频：{src}")
        if b"ftyp" not in src.read_bytes()[:64]:
            raise ValueError(f"文件不是合法 MP4：{src.name}")
        dst = self.clip_path(reaction)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return dst

    def generate_missing_via_flow(
        self,
        *,
        overwrite: bool = False,
        cdp_url: str | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, Any]:
        """一键用已登录 Chrome Google Flow 补齐 4 个皮克斯 3D 电影级台下观众反应镜头（仅需 1 次 48 积分，永久 0 积分复用）。"""
        provider = ChromeFlowClipProvider(cdp_url=cdp_url)
        targets = list(AUDIENCE_REACTION_SPECS.keys())
        total = len(targets)
        generated: list[str] = []
        cached: list[str] = []
        failed: list[dict[str, str]] = []

        for idx, r in enumerate(targets, start=1):
            label, prompt, _ = AUDIENCE_REACTION_SPECS[r]
            dst = self.clip_path(r)
            if not overwrite and dst.exists() and dst.stat().st_size > 4096:
                cached.append(r.value)
                if progress_cb:
                    progress_cb(idx, total, f"♻️ [{idx}/{total}] 观众镜头「{label}」已有缓存，0 积分跳过")
                continue

            if progress_cb:
                progress_cb(idx, total, f"🎬 [{idx}/{total}] 正在用 Google Flow 生成观众反打镜头「{label}」...")
            fake_scene = StoryScene(
                scene_id=f"audience_{r.value}",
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
                    reference_images=None,
                )
                generated.append(r.value)
                if progress_cb:
                    progress_cb(idx, total, f"✅ [{idx}/{total}] 观众镜头「{label}」已入库，永久 0 积分复用")
            except Exception as exc:
                failed.append({"reaction": r.value, "error": str(exc)})
                if progress_cb:
                    progress_cb(idx, total, f"⚠️ [{idx}/{total}] 观众镜头「{label}」失败：{exc}")

        return {
            "generated": generated,
            "cached": cached,
            "failed": failed,
            "reactions": self.list_status(),
        }
