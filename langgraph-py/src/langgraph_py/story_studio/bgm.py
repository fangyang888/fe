"""`story_studio.bgm` — 零版权风险内置背景纯音乐生成器与 FFmpeg 自动闪避（Auto-Ducking）混音器（P1）。

设计要点：
1. **免版权 0 成本开箱即用**：用纯 Python 标准库（`math` + `struct` + `wave`）合成柔和悦耳的五声古风（`guofeng_warm`）、
   童话八音盒星光（`fairy_magical`）、轻快儿童木琴（`playful_cheerful`）三种循环 BGM，缓存于 `data/story_studio_assets/bgm/`；
2. **支持用户自定义真乐曲**：只要把任意 `.mp3` 或 `.wav` 放进 `data/story_studio_assets/bgm/`（命名为
   `guofeng_warm.mp3` / `fairy_magical.wav` 等），自动优先使用用户放进去的音频文件；
3. **专业播客级自动闪避（Sidechain Ducking）**：导出 MP4 时优先用 FFmpeg `sidechaincompress` 将 BGM 柔和平铺在
   `-18dB ~ -22dB`，旁白说话时自动压低 BGM、幕间停顿自然回升，并自动首尾淡入淡出；无 FFmpeg 时自动退化为纯 Python PCM 混音。
"""

from __future__ import annotations

import array
import io
import math
from pathlib import Path
import subprocess
import wave

from pydantic import BaseModel, Field

from .assets import DEFAULT_STORY_ASSETS_DIR
from .schemas import StoryStoryboard

DEFAULT_BGM_DIR = DEFAULT_STORY_ASSETS_DIR / "bgm"

# 柔和温暖的五声音阶 / 童话音阶频率表（Hz）
_MOOD_PATTERNS: dict[str, dict[str, object]] = {
    "guofeng_warm": {
        # C 大调宫商角徵羽柔和拨弦感（C4 D4 E4 G4 A4 C5）
        "notes": [261.63, 329.63, 392.00, 440.00, 523.25, 440.00, 392.00, 329.63, 293.66, 392.00, 440.00, 329.63, 261.63, 293.66, 329.63, 261.63],
        "pad": [130.81, 196.00],  # C3 + G3 暖底垫
        "step_sec": 0.75,
        "decay": 2.4,
        "harmonic": 0.28,
    },
    "fairy_magical": {
        # 柔和八音盒 / 钢片琴上行梦幻琶音（F4 A4 C5 E5 F5）
        "notes": [349.23, 440.00, 523.25, 659.25, 698.46, 659.25, 523.25, 440.00, 392.00, 493.88, 587.33, 659.25, 523.25, 440.00, 392.00, 349.23],
        "pad": [174.61, 261.63],
        "step_sec": 0.60,
        "decay": 3.2,
        "harmonic": 0.18,
    },
    "playful_cheerful": {
        # 轻快明亮校园木琴节奏
        "notes": [261.63, 329.63, 392.00, 523.25, 392.00, 329.63, 293.66, 392.00, 329.63, 440.00, 392.00, 329.63, 293.66, 329.63, 261.63, 392.00],
        "pad": [130.81, 164.81],
        "step_sec": 0.50,
        "decay": 4.0,
        "harmonic": 0.22,
    },
}


def synthesize_procedural_bgm_wav(
    mood: str = "guofeng_warm",
    *,
    duration_sec: float = 12.0,
    sample_rate: int = 24000,
) -> bytes:
    """用纯标准库合成一段柔和温暖、可无缝循环的免版权纯音乐 WAV（16-bit mono）。"""
    cfg = _MOOD_PATTERNS.get(mood) or _MOOD_PATTERNS["guofeng_warm"]
    notes: list[float] = list(cfg["notes"])  # type: ignore[arg-type]
    pad_freqs: list[float] = list(cfg["pad"])  # type: ignore[arg-type]
    step_sec = float(cfg["step_sec"])  # type: ignore[arg-type]
    decay = float(cfg["decay"])  # type: ignore[arg-type]
    harmonic = float(cfg["harmonic"])  # type: ignore[arg-type]

    loop_sec = max(duration_sec, len(notes) * step_sec)
    total_samples = max(1, int(round(loop_sec * sample_rate)))
    step_samples = max(1, int(round(step_sec * sample_rate)))
    two_pi = 2.0 * math.pi
    inv_sr = 1.0 / sample_rate
    fade_samples = min(total_samples // 10, int(0.18 * sample_rate))

    pcm = array.array("h", [0]) * total_samples
    for i in range(total_samples):
        t = i * inv_sr
        note_idx = (i // step_samples) % len(notes)
        local_t = (i % step_samples) * inv_sr
        freq = notes[note_idx]

        # 柔和拨弦包络（起音无爆音 + 指数自然衰减）
        attack = min(1.0, local_t / 0.025)
        env = attack * math.exp(-decay * local_t)
        melody = (
            math.sin(two_pi * freq * t)
            + harmonic * math.sin(two_pi * (freq * 2.0) * t)
            + 0.08 * math.sin(two_pi * (freq * 3.0) * t)
        ) * env * 0.42

        # 极轻柔温暖和弦底垫
        pad_val = sum(math.sin(two_pi * pf * t) for pf in pad_freqs) * (0.11 / max(1, len(pad_freqs)))
        val = melody + pad_val

        # 循环首尾轻微淡入淡出，避免拼接咔哒声
        if i < fade_samples:
            val *= i / max(1, fade_samples)
        elif i > total_samples - fade_samples:
            val *= (total_samples - i) / max(1, fade_samples)

        sample = int(max(-32767, min(32767, val * 16500.0)))
        pcm[i] = sample

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def ensure_bgm_track(
    mood: str = "guofeng_warm",
    *,
    bgm_dir: str | Path = DEFAULT_BGM_DIR,
    sample_rate: int = 24000,
) -> Path | None:
    """获取或生成指定氛围的 BGM 文件（优先采用用户放入 `bgm_dir` 的自定义 mp3/wav）。"""
    clean_mood = (mood or "none").strip().lower()
    if clean_mood in ("", "none", "off"):
        return None

    target_dir = Path(bgm_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # 优先使用用户自定义的真音乐文件（如 guofeng_warm.mp3 / guofeng_warm.m4a / guofeng_warm.wav）
    for ext in (".mp3", ".m4a", ".wav"):
        candidate = target_dir / f"{clean_mood}{ext}"
        if candidate.exists() and candidate.stat().st_size > 1024:
            return candidate

    wav_path = target_dir / f"{clean_mood}.wav"
    wav_bytes = synthesize_procedural_bgm_wav(clean_mood, sample_rate=sample_rate)
    wav_path.write_bytes(wav_bytes)
    return wav_path


def _mix_wav_python_fallback(
    narration_wav: Path,
    bgm_wav: Path,
    output_wav: Path,
    *,
    bgm_volume: float = 0.14,
) -> Path:
    """纯标准库 WAV 混音兜底（含简易人声包络闪避，无需 ffmpeg 也能工作）。"""
    with wave.open(str(narration_wav), "rb") as nf:
        n_rate = nf.getframerate()
        n_frames = nf.getnframes()
        n_pcm = array.array("h")
        n_pcm.frombytes(nf.readframes(n_frames))

    with wave.open(str(bgm_wav), "rb") as bf:
        b_pcm = array.array("h")
        b_pcm.frombytes(bf.readframes(bf.getnframes()))

    if not b_pcm:
        output_wav.write_bytes(narration_wav.read_bytes())
        return output_wav

    out = array.array("h", [0]) * len(n_pcm)
    b_len = len(b_pcm)
    fade_out = min(len(n_pcm) // 6, int(n_rate * 1.2))
    gain = max(0.02, min(0.45, float(bgm_volume)))

    # 简易 50ms 窗口检测人声能量，说话时把 BGM 压到 55%
    win = max(1, int(n_rate * 0.05))
    for start in range(0, len(n_pcm), win):
        end = min(len(n_pcm), start + win)
        chunk_peak = max((abs(n_pcm[j]) for j in range(start, end)), default=0)
        duck = 0.55 if chunk_peak > 750 else 1.0
        eff_gain = gain * duck
        for j in range(start, end):
            b_val = b_pcm[j % b_len] * eff_gain
            if j > len(n_pcm) - fade_out:
                b_val *= (len(n_pcm) - j) / max(1, fade_out)
            mixed = int(n_pcm[j] + b_val)
            out[j] = max(-32767, min(32767, mixed))

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(n_rate)
        wf.writeframes(out.tobytes())
    return output_wav


def mix_narration_with_bgm(
    narration_wav: str | Path,
    output_wav: str | Path,
    *,
    mood: str = "guofeng_warm",
    bgm_dir: str | Path = DEFAULT_BGM_DIR,
    bgm_volume: float = 0.14,
    sfx_events: list["SFXEvent"] | None = None,
    normalize_loudness: bool = True,
    ffmpeg_bin: str = "",
) -> Path:
    """将主旁白 WAV 与柔和 BGM + Foley 拟音音效混音（有 FFmpeg 时启用 sidechain 自动闪避 + 抖音 -14 LUFS 响度标准化）。"""
    narr_path = Path(narration_wav)
    out_path = Path(output_wav)
    bgm_path = ensure_bgm_track(mood, bgm_dir=bgm_dir)

    # 若存在 Foley 音效事件，先以零损失纯 PCM 叠加到旁白副本上，确保离线/在线均精准对齐毫秒时间点
    working_narr = narr_path
    if sfx_events:
        sfx_path = out_path.with_name(f"{out_path.stem}_with_sfx.wav")
        working_narr = overlay_sfx_on_wav(narr_path, sfx_path, sfx_events)

    if bgm_path is None:
        if ffmpeg_bin and normalize_loudness:
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(working_narr),
                    "-af",
                    "loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    str(out_path),
                ],
                capture_output=True,
                check=False,
            )
            if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 100:
                if working_narr != narr_path and working_narr.exists():
                    working_narr.unlink(missing_ok=True)
                return out_path
        if working_narr.resolve() != out_path.resolve():
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(working_narr.read_bytes())
        if working_narr != narr_path and working_narr.exists():
            working_narr.unlink(missing_ok=True)
        return out_path

    # 读取旁白精确时长用于 BGM 尾端淡出
    duration_sec = 10.0
    try:
        with wave.open(str(working_narr), "rb") as wf:
            duration_sec = max(0.5, wf.getnframes() / float(wf.getframerate() or 24000))
    except Exception:
        pass

    fade_out_start = max(0.0, duration_sec - 1.5)
    vol = max(0.03, min(0.45, float(bgm_volume)))

    if ffmpeg_bin:
        loud_tail = ",loudnorm=I=-14:TP=-1.5:LRA=11" if normalize_loudness else ""
        filter_complex = (
            f"[0:a]asplit=2[voice][voice_sc];"
            f"[1:a]volume={vol:.3f},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_start:.2f}:d=1.5[bgm_lvl];"
            f"[bgm_lvl][voice_sc]sidechaincompress=threshold=0.02:ratio=5:attack=40:release=320[bgm_ducked];"
            f"[voice][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2:normalize=0{loud_tail}[outa]"
        )
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(working_narr),
            "-stream_loop",
            "-1",
            "-i",
            str(bgm_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[outa]",
            "-ac",
            "1",
            "-ar",
            "24000",
            str(out_path),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, check=False)
            if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 100:
                if working_narr != narr_path and working_narr.exists():
                    working_narr.unlink(missing_ok=True)
                return out_path
        except Exception:
            pass

    # 若 FFmpeg 不可用或用户提供了 WAV BGM，回落纯 Python 混音兜底
    try:
        if bgm_path.suffix.lower() == ".wav":
            return _mix_wav_python_fallback(working_narr, bgm_path, out_path, bgm_volume=vol)
        if working_narr.resolve() != out_path.resolve():
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(working_narr.read_bytes())
        return out_path
    finally:
        if working_narr != narr_path and working_narr.exists():
            working_narr.unlink(missing_ok=True)


# =============================================================================
# 2. 零版权 Foley 拟音音效（SFX，借鉴 lemo-animi：撞击 / 翻页 / 魔法星光 / 气泡弹出）
# =============================================================================
class SFXEvent(BaseModel):
    """时间轴上的单个拟音音效触发事件。"""

    timestamp_ms: int = Field(ge=0)
    effect: str = Field(description="thud | chime | page_turn | pop")
    volume: float = Field(default=0.22, ge=0.02, le=0.8)


def synthesize_sfx_pcm(effect: str, *, sample_rate: int = 24000) -> array.array:
    """用纯标准库合成轻巧自然的拟音 SFX（16-bit mono PCM），零版权零外部依赖。"""
    kind = (effect or "pop").strip().lower()
    two_pi = 2.0 * math.pi
    inv_sr = 1.0 / sample_rate

    if kind == "thud":
        # 轻喜剧木头撞击「咚」：145Hz -> 46Hz 快速下扫
        n = int(sample_rate * 0.24)
        pcm = array.array("h", [0]) * n
        phase = 0.0
        for i in range(n):
            t = i * inv_sr
            freq = 46.0 + 99.0 * math.exp(-t * 18.0)
            phase += two_pi * freq * inv_sr
            env = min(1.0, t / 0.006) * math.exp(-t * 14.0)
            val = math.sin(phase) * env
            pcm[i] = int(max(-32767, min(32767, val * 24000.0)))
        return pcm

    if kind == "chime":
        # 魔法星光 / 古风卷轴展开：清脆五声铃音琶音
        n = int(sample_rate * 0.65)
        pcm = array.array("h", [0]) * n
        freqs = [(0.0, 880.0), (0.09, 1174.66), (0.18, 1567.98)]
        for i in range(n):
            t = i * inv_sr
            val = 0.0
            for onset, f in freqs:
                if t >= onset:
                    lt = t - onset
                    env = min(1.0, lt / 0.01) * math.exp(-lt * 5.2)
                    val += (math.sin(two_pi * f * lt) + 0.25 * math.sin(two_pi * f * 2.0 * lt)) * env * 0.36
            pcm[i] = int(max(-32767, min(32767, val * 21000.0)))
        return pcm

    if kind == "page_turn":
        # 绘本温柔翻页声（确定性伪随机沙沙包络，无外部依赖）
        n = int(sample_rate * 0.22)
        pcm = array.array("h", [0]) * n
        seed = 1234567
        prev = 0.0
        for i in range(n):
            t = i * inv_sr
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            white = (seed / 0x3FFFFFFF) - 1.0
            # 简易低通平滑，避免刺耳白噪
            smooth = prev * 0.72 + white * 0.28
            prev = smooth
            env = math.sin(math.pi * min(1.0, t / 0.22)) * math.exp(-t * 4.0)
            pcm[i] = int(max(-32767, min(32767, smooth * env * 13000.0)))
        return pcm

    # 默认 pop（生字田字格 / 对话气泡轻快弹出声）
    n = int(sample_rate * 0.14)
    pcm = array.array("h", [0]) * n
    phase = 0.0
    for i in range(n):
        t = i * inv_sr
        freq = 420.0 + 360.0 * min(1.0, t / 0.06)
        phase += two_pi * freq * inv_sr
        env = min(1.0, t / 0.008) * math.exp(-t * 22.0)
        pcm[i] = int(max(-32767, min(32767, math.sin(phase) * env * 19000.0)))
    return pcm


def infer_sfx_events_from_storyboard(storyboard: StoryStoryboard) -> list[SFXEvent]:
    """根据分镜幕切换与语文浮层动作自动排布 Foley 拟音音效时间点。"""
    events: list[SFXEvent] = []
    timings = storyboard.scene_timings()
    for idx, (sc, tm) in enumerate(zip(storyboard.scenes, timings)):
        start_ms = int(tm["start_ms"])
        dur_ms = max(300, int(tm["duration_ms"]))

        # 幕间轻柔翻页转场声（第 2 幕起）
        if idx > 0:
            events.append(SFXEvent(timestamp_ms=max(0, start_ms - 80), effect="page_turn", volume=0.18))

        for act in sc.overlay_actions:
            at_ms = start_ms + int(round(dur_ms * float(act.start_f)))
            atype = (act.action_type or "").lower()
            if atype == "prop_anim":
                prop_name = str((act.params or {}).get("prop") or "").lower()
                eff = "thud" if any(k in prop_name for k in ("bump", "stump", "hit", "drop")) else "chime"
                events.append(SFXEvent(timestamp_ms=at_ms, effect=eff, volume=0.28))
            elif atype == "moral_scroll":
                events.append(SFXEvent(timestamp_ms=at_ms, effect="chime", volume=0.20))
            elif atype in ("hanzi_card", "idiom_card"):
                events.append(SFXEvent(timestamp_ms=at_ms, effect="pop", volume=0.16))
    return events


def overlay_sfx_on_wav(
    input_wav: str | Path,
    output_wav: str | Path,
    events: list[SFXEvent],
) -> Path:
    """将多条 Foley SFX 精准叠加到主旁白 WAV 上（纯标准库 PCM 混音，零爆音钳制）。"""
    in_path = Path(input_wav)
    out_path = Path(output_wav)
    with wave.open(str(in_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        pcm = array.array("h")
        pcm.frombytes(wf.readframes(wf.getnframes()))

    if ch == 1 and sw == 2 and events and pcm:
        sfx_cache: dict[str, array.array] = {}
        total_len = len(pcm)
        for ev in events:
            if ev.effect not in sfx_cache:
                sfx_cache[ev.effect] = synthesize_sfx_pcm(ev.effect, sample_rate=sr)
            s_pcm = sfx_cache[ev.effect]
            offset = int(round(ev.timestamp_ms * sr / 1000.0))
            if offset >= total_len:
                continue
            vol = float(ev.volume)
            end = min(total_len, offset + len(s_pcm))
            for i in range(offset, end):
                mixed = int(pcm[i] + s_pcm[i - offset] * vol)
                pcm[i] = max(-32767, min(32767, mixed))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(sw)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_path
