"""`mystery_studio.sfx_pack` — 暗黑历史电影级程序化音效与悬疑 BGM 合成器（0 外部素材依赖，100% 无版权风险）。

包含：
- 7 种悬疑反转卡点音效（`sub_boom` / `go_stone` / `blade_unsheathe` / `heartbeat_pulse` / `scroll_burn` / `eerie_chime` / `thunder_crack`）
- 3 种暗黑电影循环氛围 BGM（`dark_guqin_drone` / `court_tension` / `midnight_mist`）
"""

from __future__ import annotations

import math
from pathlib import Path
import random
import struct
import wave

from .schemas import DEFAULT_MYSTERY_BGM_DIR, DEFAULT_MYSTERY_SFX_DIR, MysterySfxTag

SAMPLE_RATE = 24000


def _write_mono_wav(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0)
    scale = 0.92 / peak if peak > 0.92 else 1.0
    buf = bytearray()
    for s in samples:
        v = max(-1.0, min(1.0, s * scale))
        buf.extend(struct.pack("<h", int(round(v * 32767))))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return path


def _synth_sub_boom(sr: int = SAMPLE_RATE) -> list[float]:
    """电影预告片式重低音冲击波（BWAAAM / Sub Drop）。"""
    dur = 1.25
    n = int(sr * dur)
    out: list[float] = []
    phase = 0.0
    rng = random.Random(101)
    for i in range(n):
        t = i / sr
        freq = 128.0 * math.exp(-t * 3.1) + 34.0
        phase += 2.0 * math.pi * freq / sr
        env = min(1.0, t / 0.012) * math.exp(-t * 2.4)
        sub = math.sin(phase) + 0.42 * math.sin(phase * 2.0) + 0.18 * math.sin(phase * 0.5)
        punch = (rng.uniform(-1.0, 1.0) * math.exp(-t * 32.0)) * 0.45
        out.append(math.tanh((sub * 0.95 + punch) * 1.45) * env * 0.9)
    return out


def _synth_go_stone(sr: int = SAMPLE_RATE) -> list[float]:
    """玉石围棋子重重落在木质棋盘上的清脆回响。"""
    dur = 0.45
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(202)
    for i in range(n):
        t = i / sr
        click = (
            math.sin(2.0 * math.pi * 1950.0 * t) * math.exp(-t * 58.0)
            + 0.7 * math.sin(2.0 * math.pi * 3120.0 * t) * math.exp(-t * 72.0)
            + 0.55 * math.sin(2.0 * math.pi * 410.0 * t) * math.exp(-t * 22.0)
        )
        wood = math.sin(2.0 * math.pi * 185.0 * t) * math.exp(-t * 14.0) * 0.65
        snap = rng.uniform(-1.0, 1.0) * math.exp(-t * 140.0) * 0.5
        out.append((click * 0.6 + wood + snap) * 0.85)
    return out


def _synth_blade_unsheathe(sr: int = SAMPLE_RATE) -> list[float]:
    """寒铁长剑出鞘的锐利金属划鸣。"""
    dur = 0.72
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(303)
    prev = 0.0
    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.04) * math.exp(-t * 4.2)
        f1 = 1850.0 + 1950.0 * (t / dur)
        f2 = 2980.0 + 2600.0 * (t / dur)
        f3 = 4420.0 + 1400.0 * (t / dur)
        metallic = (
            0.45 * math.sin(2.0 * math.pi * f1 * t)
            + 0.32 * math.sin(2.0 * math.pi * f2 * t)
            + 0.22 * math.sin(2.0 * math.pi * f3 * t)
        )
        w = rng.uniform(-1.0, 1.0)
        hp = w - 0.85 * prev
        prev = w
        out.append((metallic * 0.7 + hp * 0.35) * env * 0.8)
    return out


def _synth_heartbeat_pulse(sr: int = SAMPLE_RATE) -> list[float]:
    """悬疑电影双拍低沉心跳（Lub-Dub）。"""
    dur = 0.95
    n = int(sr * dur)
    out: list[float] = []
    for i in range(n):
        t = i / sr
        s = 0.0
        for onset, amp, f0 in ((0.02, 0.95, 62.0), (0.28, 0.72, 54.0)):
            dt = t - onset
            if dt >= 0.0:
                env = min(1.0, dt / 0.015) * math.exp(-dt * 12.5)
                s += amp * math.sin(2.0 * math.pi * (f0 * math.exp(-dt * 2.2)) * dt) * env
        out.append(math.tanh(s * 1.4) * 0.88)
    return out


def _synth_scroll_burn(sr: int = SAMPLE_RATE) -> list[float]:
    """竹简古卷急速翻动伴暗火呼啸。"""
    dur = 0.65
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(505)
    lp = 0.0
    for i in range(n):
        t = i / sr
        env = math.sin(math.pi * min(1.0, t / dur)) ** 0.75
        noise = rng.uniform(-1.0, 1.0)
        lp = 0.82 * lp + 0.18 * noise
        crackle = (rng.uniform(-1.0, 1.0) if rng.random() < 0.015 else 0.0) * 0.75
        whoosh = math.sin(2.0 * math.pi * (210.0 + 380.0 * (t / dur)) * t) * 0.2
        out.append((lp * 0.85 + crackle + whoosh) * env * 0.75)
    return out


def _synth_eerie_chime(sr: int = SAMPLE_RATE) -> list[float]:
    """远古青铜冷钟余韵（细思极恐落点）。"""
    dur = 1.65
    n = int(sr * dur)
    out: list[float] = []
    partials = [(293.66, 0.55, 1.5), (587.33, 0.35, 2.2), (831.0, 0.28, 2.8), (1244.5, 0.18, 3.6)]
    for i in range(n):
        t = i / sr
        attack = min(1.0, t / 0.008)
        v = 0.0
        for freq, amp, decay in partials:
            v += amp * math.sin(2.0 * math.pi * freq * t) * math.exp(-t * decay)
        out.append(v * attack * 0.82)
    return out


def _synth_thunder_crack(sr: int = SAMPLE_RATE) -> list[float]:
    """远雷破空 + 闷雷滚滚（降维打击金句落点）。"""
    dur = 1.4
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(707)
    lp = 0.0
    for i in range(n):
        t = i / sr
        noise = rng.uniform(-1.0, 1.0)
        lp = 0.92 * lp + 0.08 * noise
        crack = noise * math.exp(-t * 28.0) * 0.6
        rumble = lp * (0.85 + 0.35 * math.sin(2.0 * math.pi * 4.5 * t)) * math.exp(-t * 1.65)
        sub = math.sin(2.0 * math.pi * 46.0 * t) * math.exp(-t * 2.1) * 0.45
        out.append(math.tanh((crack + rumble * 1.4 + sub) * 1.2) * 0.86)
    return out


def ensure_mystery_sfx_wav(
    tag: MysterySfxTag | str,
    *,
    sfx_dir: Path | str = DEFAULT_MYSTERY_SFX_DIR,
) -> Path | None:
    key = tag.value if isinstance(tag, MysterySfxTag) else str(tag or "none")
    if key == MysterySfxTag.NONE.value:
        return None
    out_path = Path(sfx_dir) / f"{key}.wav"
    if out_path.exists() and out_path.stat().st_size > 1024:
        return out_path
    builders = {
        MysterySfxTag.SUB_BOOM.value: _synth_sub_boom,
        MysterySfxTag.GO_STONE.value: _synth_go_stone,
        MysterySfxTag.BLADE_UNSHEATHE.value: _synth_blade_unsheathe,
        MysterySfxTag.HEARTBEAT_PULSE.value: _synth_heartbeat_pulse,
        MysterySfxTag.SCROLL_BURN.value: _synth_scroll_burn,
        MysterySfxTag.EERIE_CHIME.value: _synth_eerie_chime,
        MysterySfxTag.THUNDER_CRACK.value: _synth_thunder_crack,
    }
    fn = builders.get(key)
    if fn is None:
        return None
    return _write_mono_wav(out_path, fn())


def ensure_mystery_bgm_wav(
    bgm_style: str = "dark_guqin_drone",
    *,
    bgm_dir: Path | str = DEFAULT_MYSTERY_BGM_DIR,
    duration_sec: float = 24.0,
) -> Path:
    """合成 24 秒无缝可循环暗黑悬疑电影氛围 BGM。"""
    clean = (bgm_style or "dark_guqin_drone").strip()
    if clean not in ("dark_guqin_drone", "court_tension", "midnight_mist"):
        clean = "dark_guqin_drone"
    out_path = Path(bgm_dir) / f"{clean}.wav"
    if out_path.exists() and out_path.stat().st_size > 8192:
        return out_path

    sr = SAMPLE_RATE
    n = int(sr * duration_sec)
    # 中国暗黑五声/小调频率（D2 / A2 / D3 / F3 / G3 / A3 / C4）
    if clean == "court_tension":
        root = 65.41  # C2
        melody = [196.0, 233.08, 261.63, 196.0, 174.61, 155.56, 196.0, 130.81]
        pulse_hz = 1.5
    elif clean == "midnight_mist":
        root = 55.0   # A1
        melody = [220.0, 261.63, 246.94, 196.0, 164.81, 220.0, 196.0, 164.81]
        pulse_hz = 1.0
    else:
        root = 73.42  # D2
        melody = [146.83, 174.61, 220.0, 196.0, 146.83, 130.81, 174.61, 146.83]
        pulse_hz = 1.25

    out: list[float] = []
    step_sec = duration_sec / len(melody)
    for i in range(n):
        t = i / sr
        # 低频大提琴/古琴暗黑长音底噪 + 缓慢呼吸起伏
        swell = 0.65 + 0.35 * math.sin(2.0 * math.pi * (t / 6.0))
        drone = (
            0.34 * math.sin(2.0 * math.pi * root * t)
            + 0.22 * math.sin(2.0 * math.pi * (root * 1.5) * t)
            + 0.12 * math.sin(2.0 * math.pi * (root * 2.0) * t)
        ) * swell

        # 暗黑心跳脉冲底鼓
        beat_phase = (t * pulse_hz) % 1.0
        pulse = math.sin(2.0 * math.pi * 52.0 * beat_phase) * math.exp(-beat_phase * 14.0) * 0.24

        # 稀疏古琴拨弦泛音
        idx = min(len(melody) - 1, int(t / step_sec))
        local_t = t - idx * step_sec
        note_f = melody[idx]
        pluck = (
            0.22 * math.sin(2.0 * math.pi * note_f * local_t)
            + 0.09 * math.sin(2.0 * math.pi * (note_f * 2.0) * local_t)
        ) * math.exp(-local_t * 1.45)

        # 首尾 0.25s 淡入淡出确保循环无缝
        fade = 1.0
        if t < 0.25:
            fade = t / 0.25
        elif t > duration_sec - 0.25:
            fade = max(0.0, (duration_sec - t) / 0.25)

        out.append((drone + pulse + pluck) * fade * 0.48)

    return _write_mono_wav(out_path, out, sr)
