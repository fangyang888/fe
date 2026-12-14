"""`idiom_studio.sfx_pack` — 国风历史成语短视频程序化音效与 4 套五声调式 BGM 合成器（0 外部素材依赖，100% 无版权风险）。

包含：
- 7 种国风电影卡点音效（`war_drum` / `gavel_clap` / `blade_ring` / `scroll_unroll` / `brush_gong` / `guzheng_sweep` / `horse_gallop`）
- 4 套无缝循环国风 BGM（`epic_war_guzheng` / `jade_flute_scroll` / `court_pipa_stride` / `dawn_bamboo_rise`）
"""

from __future__ import annotations

import math
from pathlib import Path
import random
import struct
import wave

from .schemas import DEFAULT_IDIOM_BGM_DIR, DEFAULT_IDIOM_SFX_DIR, IdiomSfxTag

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


def _synth_war_drum(sr: int = SAMPLE_RATE) -> list[float]:
    """古战场浑厚双连击大鼓（咚—咚！）。"""
    dur = 1.15
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(1101)
    for i in range(n):
        t = i / sr
        s = 0.0
        for onset, amp, f0 in ((0.01, 0.72, 118.0), (0.24, 1.0, 96.0)):
            dt = t - onset
            if dt >= 0.0:
                env = min(1.0, dt / 0.010) * math.exp(-dt * 3.8)
                freq = f0 * math.exp(-dt * 2.8) + 42.0
                body = math.sin(2.0 * math.pi * freq * dt) + 0.35 * math.sin(2.0 * math.pi * freq * 1.5 * dt)
                skin = rng.uniform(-1.0, 1.0) * math.exp(-dt * 42.0) * 0.45
                s += amp * (body + skin) * env
        out.append(math.tanh(s * 1.35) * 0.9)
    return out


def _synth_gavel_clap(sr: int = SAMPLE_RATE) -> list[float]:
    """说书人紫檀惊堂木清脆拍案（啪！）。"""
    dur = 0.42
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(2202)
    for i in range(n):
        t = i / sr
        snap = rng.uniform(-1.0, 1.0) * math.exp(-t * 115.0) * 0.75
        wood = (
            0.70 * math.sin(2.0 * math.pi * 620.0 * t) * math.exp(-t * 28.0)
            + 0.55 * math.sin(2.0 * math.pi * 1380.0 * t) * math.exp(-t * 48.0)
            + 0.40 * math.sin(2.0 * math.pi * 2450.0 * t) * math.exp(-t * 68.0)
            + 0.50 * math.sin(2.0 * math.pi * 240.0 * t) * math.exp(-t * 16.0)
        )
        out.append(math.tanh((snap + wood) * 1.25) * 0.88)
    return out


def _synth_blade_ring(sr: int = SAMPLE_RATE) -> list[float]:
    """青铜古剑出鞘清亮鸣响。"""
    dur = 0.78
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(3303)
    prev = 0.0
    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.03) * math.exp(-t * 3.9)
        f1 = 1720.0 + 1850.0 * (t / dur)
        f2 = 2890.0 + 2400.0 * (t / dur)
        f3 = 4320.0 + 1100.0 * (t / dur)
        ring = (
            0.46 * math.sin(2.0 * math.pi * f1 * t)
            + 0.34 * math.sin(2.0 * math.pi * f2 * t)
            + 0.20 * math.sin(2.0 * math.pi * f3 * t)
        )
        w = rng.uniform(-1.0, 1.0)
        hp = w - 0.84 * prev
        prev = w
        out.append((ring * 0.74 + hp * 0.30) * env * 0.82)
    return out


def _synth_scroll_unroll(sr: int = SAMPLE_RATE) -> list[float]:
    """竹简与丝绢画卷舒展沙沙声。"""
    dur = 0.58
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(4404)
    lp = 0.0
    for i in range(n):
        t = i / sr
        env = math.sin(math.pi * min(1.0, t / dur)) ** 0.7
        noise = rng.uniform(-1.0, 1.0)
        lp = 0.78 * lp + 0.22 * noise
        clacks = 0.0
        for ct in (0.10, 0.20, 0.31, 0.42):
            dt = t - ct
            if 0.0 <= dt < 0.04:
                clacks += math.sin(2.0 * math.pi * 1240.0 * dt) * math.exp(-dt * 90.0) * 0.35
        out.append((lp * 0.72 + clacks) * env * 0.78)
    return out


def _synth_brush_gong(sr: int = SAMPLE_RATE) -> list[float]:
    """毛笔疾书挥毫 + 浑厚青铜大锣定音（成语四字砸屏专用）。"""
    dur = 1.55
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(5505)
    lp = 0.0
    gong_partials = [(196.0, 0.58, 1.45), (392.0, 0.36, 2.0), (548.0, 0.26, 2.7), (812.0, 0.18, 3.6)]
    for i in range(n):
        t = i / sr
        # 前 0.22s 毛笔挥毫风声
        brush = 0.0
        if t < 0.28:
            noise = rng.uniform(-1.0, 1.0)
            lp = 0.74 * lp + 0.26 * noise
            brush = lp * math.sin(math.pi * (t / 0.28)) * 0.55
        # 0.18s 铜锣定音
        gong = 0.0
        gt = t - 0.16
        if gt >= 0.0:
            att = min(1.0, gt / 0.012)
            for freq, amp, decay in gong_partials:
                gong += amp * math.sin(2.0 * math.pi * freq * gt) * math.exp(-gt * decay)
            gong *= att
        out.append(math.tanh((brush + gong * 1.15) * 1.1) * 0.86)
    return out


def _synth_guzheng_sweep(sr: int = SAMPLE_RATE) -> list[float]:
    """清亮中国五声古筝上行刮奏（片尾档案卡/风雅转场）。"""
    dur = 1.10
    n = int(sr * dur)
    notes = [293.66, 329.63, 392.00, 440.00, 523.25, 587.33, 659.25, 783.99]  # D 五声上行
    out: list[float] = [0.0] * n
    for idx, freq in enumerate(notes):
        onset = 0.02 + idx * 0.068
        start_i = int(onset * sr)
        for i in range(start_i, n):
            dt = (i - start_i) / sr
            env = min(1.0, dt / 0.005) * math.exp(-dt * 4.2)
            sig = (
                0.55 * math.sin(2.0 * math.pi * freq * dt)
                + 0.26 * math.sin(2.0 * math.pi * (freq * 2.0) * dt) * math.exp(-dt * 2.5)
                + 0.12 * math.sin(2.0 * math.pi * (freq * 3.0) * dt) * math.exp(-dt * 4.0)
            )
            out[i] += sig * env * 0.38
    return [math.tanh(v * 1.1) * 0.85 for v in out]


def _synth_horse_gallop(sr: int = SAMPLE_RATE) -> list[float]:
    """古战场急促马蹄四连踏响（得得得哒）。"""
    dur = 0.92
    n = int(sr * dur)
    out: list[float] = []
    rng = random.Random(7707)
    beats = (0.04, 0.15, 0.25, 0.44, 0.55, 0.65)
    for i in range(n):
        t = i / sr
        s = 0.0
        for idx, b in enumerate(beats):
            dt = t - b
            if 0.0 <= dt < 0.12:
                env = min(1.0, dt / 0.004) * math.exp(-dt * 38.0)
                f0 = 145.0 if idx % 3 == 2 else 190.0
                hoof = math.sin(2.0 * math.pi * f0 * dt) * 0.65 + rng.uniform(-1.0, 1.0) * math.exp(-dt * 65.0) * 0.45
                s += hoof * env
        out.append(math.tanh(s * 1.3) * 0.84)
    return out


def ensure_idiom_sfx_wav(
    tag: IdiomSfxTag | str,
    *,
    sfx_dir: Path | str = DEFAULT_IDIOM_SFX_DIR,
) -> Path | None:
    key = tag.value if isinstance(tag, IdiomSfxTag) else str(tag or "none")
    if key == IdiomSfxTag.NONE.value:
        return None
    out_path = Path(sfx_dir) / f"{key}.wav"
    if out_path.exists() and out_path.stat().st_size > 1024:
        return out_path
    builders = {
        IdiomSfxTag.WAR_DRUM.value: _synth_war_drum,
        IdiomSfxTag.GAVEL_CLAP.value: _synth_gavel_clap,
        IdiomSfxTag.BLADE_RING.value: _synth_blade_ring,
        IdiomSfxTag.SCROLL_UNROLL.value: _synth_scroll_unroll,
        IdiomSfxTag.BRUSH_GONG.value: _synth_brush_gong,
        IdiomSfxTag.GUZHENG_SWEEP.value: _synth_guzheng_sweep,
        IdiomSfxTag.HORSE_GALLOP.value: _synth_horse_gallop,
    }
    fn = builders.get(key)
    if fn is None:
        return None
    return _write_mono_wav(out_path, fn())


def ensure_idiom_bgm_wav(
    bgm_style: str = "epic_war_guzheng",
    *,
    bgm_dir: Path | str = DEFAULT_IDIOM_BGM_DIR,
    duration_sec: float = 24.0,
) -> Path:
    """合成 24 秒无缝可循环国风五声调式电影 BGM。"""
    clean = (bgm_style or "epic_war_guzheng").strip()
    valid = ("epic_war_guzheng", "jade_flute_scroll", "court_pipa_stride", "dawn_bamboo_rise")
    if clean not in valid:
        clean = "epic_war_guzheng"
    out_path = Path(bgm_dir) / f"{clean}.wav"
    if out_path.exists() and out_path.stat().st_size > 8192:
        return out_path

    sr = SAMPLE_RATE
    n = int(sr * duration_sec)
    if clean == "jade_flute_scroll":
        root = 146.83  # D3 清雅青绿五声
        melody = [293.66, 329.63, 440.00, 392.00, 329.63, 293.66, 392.00, 440.00]
        pulse_hz = 0.75
        drum_gain = 0.06
    elif clean == "court_pipa_stride":
        root = 130.81  # C3 明快历史剧节拍
        melody = [261.63, 293.66, 329.63, 392.00, 440.00, 392.00, 329.63, 293.66]
        pulse_hz = 1.65
        drum_gain = 0.14
    elif clean == "dawn_bamboo_rise":
        root = 110.00  # A2 昂扬励志五声
        melody = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00, 392.00, 329.63]
        pulse_hz = 1.25
        drum_gain = 0.12
    else:
        # epic_war_guzheng: 壮阔楚汉战鼓 + 五声古筝
        root = 98.00  # G2
        melody = [196.00, 220.00, 293.66, 261.63, 196.00, 293.66, 329.63, 293.66]
        pulse_hz = 1.50
        drum_gain = 0.22

    out: list[float] = []
    step_sec = duration_sec / len(melody)
    for i in range(n):
        t = i / sr
        swell = 0.72 + 0.28 * math.sin(2.0 * math.pi * (t / 6.0))
        pad = (
            0.28 * math.sin(2.0 * math.pi * root * t)
            + 0.18 * math.sin(2.0 * math.pi * (root * 1.5) * t)
            + 0.10 * math.sin(2.0 * math.pi * (root * 2.0) * t)
        ) * swell

        beat_phase = (t * pulse_hz) % 1.0
        drum = math.sin(2.0 * math.pi * 64.0 * beat_phase) * math.exp(-beat_phase * 13.0) * drum_gain

        idx = min(len(melody) - 1, int(t / step_sec))
        local_t = t - idx * step_sec
        note_f = melody[idx]
        pluck = (
            0.24 * math.sin(2.0 * math.pi * note_f * local_t)
            + 0.11 * math.sin(2.0 * math.pi * (note_f * 2.0) * local_t)
        ) * math.exp(-local_t * 1.6)

        fade = 1.0
        if t < 0.25:
            fade = t / 0.25
        elif t > duration_sec - 0.25:
            fade = max(0.0, (duration_sec - t) / 0.25)

        out.append((pad + drum + pluck) * fade * 0.45)

    return _write_mono_wav(out_path, out, sr)
