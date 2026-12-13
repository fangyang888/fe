"""`comedy_studio.sfx_pack` — 脱口秀/综艺灵魂音效与轻快喜剧 BGM 零版权程序化合成器。

全部采用纯 Python PCM WAV 程序化生成（零外部版权风险、零下载依赖）：
- 8 种综艺高频卡点音效：`rimshot`（咚哧）、`vine_boom`（震惊重低音）、`crow`（乌鸦冷场）、
  `laugh`（观众笑声掌声）、`record_scratch`（唱片急刹）、`bleep`（哔声消音）、`ding`（叮）、`whoosh`（切镜）；
- 3 种喜剧 BGM：`comedy_jazzy`（脱口秀小剧场爵士）、`office_quirky`（职场幽默拨弦）、`satire_funk`（动感吐槽放克）。
"""

from __future__ import annotations

import math
from pathlib import Path
import random
import struct
import wave

from .schemas import DEFAULT_COMEDY_ASSETS_DIR, ComedySfxTag

DEFAULT_COMEDY_SFX_DIR = DEFAULT_COMEDY_ASSETS_DIR / "sfx"
DEFAULT_COMEDY_BGM_DIR = DEFAULT_COMEDY_ASSETS_DIR / "bgm"

SAMPLE_RATE = 24000


def _write_mono_wav(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0)
    scale = 0.88 / peak if peak > 0.88 else 1.0
    pcm = bytearray()
    for s in samples:
        v = max(-1.0, min(1.0, s * scale))
        pcm.extend(struct.pack("<h", int(v * 32767)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return path


def _synth_rimshot(sr: int = SAMPLE_RATE) -> list[float]:
    """经典脱口秀「咚-咚-哧！」(ba-dum-tss)。"""
    rng = random.Random(101)
    n = int(sr * 0.95)
    out = [0.0] * n
    # 两次鼓击 (0.0s, 0.17s)
    for start_s, f0 in ((0.0, 170.0), (0.17, 135.0)):
        i0 = int(start_s * sr)
        dur = int(0.14 * sr)
        for k in range(dur):
            if i0 + k >= n:
                break
            t = k / sr
            freq = f0 * math.exp(-t * 14.0) + 55.0
            env = math.exp(-t * 24.0)
            noise = (rng.random() * 2 - 1) * 0.35 * math.exp(-t * 40.0)
            out[i0 + k] += (math.sin(2 * math.pi * freq * t) * 0.75 + noise) * env
    # 金属镲片「哧——」 (0.34s)
    i_cym = int(0.34 * sr)
    for k in range(int(0.58 * sr)):
        if i_cym + k >= n:
            break
        t = k / sr
        env = math.exp(-t * 6.5) * min(1.0, t / 0.008)
        shimmer = (
            (rng.random() * 2 - 1) * 0.55
            + 0.22 * math.sin(2 * math.pi * 4280 * t)
            + 0.18 * math.sin(2 * math.pi * 6310 * t)
        )
        out[i_cym + k] += shimmer * env * 0.75
    return out


def _synth_vine_boom(sr: int = SAMPLE_RATE) -> list[float]:
    """抖音爆款「震惊重低音冲击波」(Vine Boom)。"""
    n = int(sr * 0.85)
    out: list[float] = []
    phase = 0.0
    for k in range(n):
        t = k / sr
        freq = 42.0 + 115.0 * math.exp(-t * 18.0)
        phase += 2 * math.pi * freq / sr
        env = min(1.0, t / 0.006) * math.exp(-t * 4.2)
        raw = math.sin(phase) + 0.35 * math.sin(phase * 2.0)
        # 轻度饱和失真增加低音炮冲击力
        sat = math.tanh(raw * 1.9) * env * 0.92
        out.append(sat)
    return out


def _synth_crow(sr: int = SAMPLE_RATE) -> list[float]:
    """冷场无语「乌鸦飞过：嘎—嘎—嘎」。"""
    rng = random.Random(202)
    n = int(sr * 1.15)
    out = [0.0] * n
    for start_s in (0.04, 0.40, 0.76):
        i0 = int(start_s * sr)
        dur = int(0.26 * sr)
        for k in range(dur):
            if i0 + k >= n:
                break
            t = k / sr
            f = 640.0 - 150.0 * (t / 0.26)
            env = math.sin(math.pi * (t / 0.26)) ** 0.7
            # 鼻音锯齿感谐波 + 沙哑噪声
            tone = (
                0.5 * math.sin(2 * math.pi * f * t)
                + 0.35 * math.sin(2 * math.pi * f * 2.02 * t)
                + 0.22 * math.sin(2 * math.pi * f * 3.05 * t)
                + 0.12 * (rng.random() * 2 - 1)
            )
            out[i0 + k] += tone * env * 0.62
    return out


def _synth_laugh(sr: int = SAMPLE_RATE) -> list[float]:
    """观众席轻快笑声/掌声氛围（无刺耳白噪，温暖有节奏）。"""
    rng = random.Random(303)
    n = int(sr * 1.35)
    out = [0.0] * n
    # 模拟多拍欢快掌声脉冲 + 暖色和弦烘托
    for clap_idx in range(18):
        start_s = 0.03 + clap_idx * 0.068 + (rng.random() * 0.015)
        i0 = int(start_s * sr)
        dur = int(0.065 * sr)
        amp = 0.32 + 0.25 * math.sin(math.pi * clap_idx / 17.0)
        for k in range(dur):
            if i0 + k >= n:
                break
            t = k / sr
            env = math.exp(-t * 48.0)
            # 轻柔中频噪声团
            s = (rng.random() * 2 - 1) * 0.65 + 0.35 * math.sin(2 * math.pi * (950 + clap_idx * 18) * t)
            out[i0 + k] += s * env * amp
    # 叠加轻快“哈哈哈”起伏韵律音色
    for k in range(n):
        t = k / sr
        pulse = 0.5 + 0.5 * math.sin(2 * math.pi * 5.2 * t)
        env = min(1.0, t / 0.12) * math.exp(-max(0.0, t - 0.65) * 3.0)
        warm = (
            0.14 * math.sin(2 * math.pi * 523.25 * t)
            + 0.11 * math.sin(2 * math.pi * 659.25 * t)
            + 0.09 * math.sin(2 * math.pi * 783.99 * t)
        )
        out[k] += warm * pulse * env
    return out


def _synth_record_scratch(sr: int = SAMPLE_RATE) -> list[float]:
    """经典反转「唱片急刹车打断」音效。"""
    n = int(sr * 0.52)
    out: list[float] = []
    phase = 0.0
    for k in range(n):
        t = k / sr
        if t < 0.20:
            freq = 320.0 + 1900.0 * (t / 0.20)
        else:
            freq = 2220.0 - 1850.0 * ((t - 0.20) / 0.32)
        phase += 2 * math.pi * max(90.0, freq) / sr
        env = min(1.0, t / 0.01) * math.exp(-max(0.0, t - 0.32) * 12.0)
        out.append(math.tanh(math.sin(phase) * 2.2) * env * 0.72)
    return out


def _synth_bleep(sr: int = SAMPLE_RATE) -> list[float]:
    """综艺搞笑「哔——」消音提示音。"""
    n = int(sr * 0.38)
    out: list[float] = []
    for k in range(n):
        t = k / sr
        env = min(1.0, t / 0.008) * min(1.0, max(0.0, (0.38 - t) / 0.015))
        out.append(math.sin(2 * math.pi * 1000.0 * t) * env * 0.68)
    return out


def _synth_ding(sr: int = SAMPLE_RATE) -> list[float]:
    """清脆「叮！」灵光一现/翻译器出结果提示音。"""
    n = int(sr * 0.55)
    out: list[float] = []
    for k in range(n):
        t = k / sr
        env = min(1.0, t / 0.004) * math.exp(-t * 7.5)
        s = 0.65 * math.sin(2 * math.pi * 1568.0 * t) + 0.35 * math.sin(2 * math.pi * 3136.0 * t)
        out.append(s * env * 0.75)
    return out


def _synth_whoosh(sr: int = SAMPLE_RATE) -> list[float]:
    """快节奏切镜转场「嗖！」音效。"""
    rng = random.Random(404)
    n = int(sr * 0.32)
    out: list[float] = []
    prev = 0.0
    for k in range(n):
        t = k / sr
        env = math.sin(math.pi * (t / 0.32)) ** 1.2
        alpha = 0.08 + 0.45 * env
        raw = rng.random() * 2 - 1
        prev = prev + alpha * (raw - prev)
        out.append(prev * env * 0.78)
    return out


_SFX_BUILDERS = {
    ComedySfxTag.RIMSHOT: _synth_rimshot,
    ComedySfxTag.VINE_BOOM: _synth_vine_boom,
    ComedySfxTag.CROW: _synth_crow,
    ComedySfxTag.LAUGH: _synth_laugh,
    ComedySfxTag.RECORD_SCRATCH: _synth_record_scratch,
    ComedySfxTag.BLEEP: _synth_bleep,
    ComedySfxTag.DING: _synth_ding,
    ComedySfxTag.WHOOSH: _synth_whoosh,
}


def ensure_comedy_sfx_wav(
    tag: ComedySfxTag | str,
    *,
    sfx_dir: Path | str = DEFAULT_COMEDY_SFX_DIR,
) -> Path | None:
    """获取或按需合成指定综艺卡点音效 WAV（本地缓存复用）。"""
    try:
        sfx_enum = tag if isinstance(tag, ComedySfxTag) else ComedySfxTag(str(tag).strip().lower())
    except ValueError:
        return None
    if sfx_enum == ComedySfxTag.NONE:
        return None
    builder = _SFX_BUILDERS.get(sfx_enum)
    if builder is None:
        return None
    out_path = Path(sfx_dir) / f"{sfx_enum.value}.wav"
    if not out_path.exists() or out_path.stat().st_size < 1000:
        _write_mono_wav(out_path, builder())
    return out_path


def _synth_crowd_cheer(sr: int = SAMPLE_RATE) -> list[float]:
    """台下观众席热烈的齐声鼓掌与起哄欢呼（结尾金句/神反转用）。"""
    rng = random.Random(505)
    n = int(sr * 1.55)
    out = [0.0] * n
    for idx in range(28):
        start_s = 0.02 + idx * 0.052 + rng.random() * 0.012
        i0 = int(start_s * sr)
        dur = int(0.055 * sr)
        amp = 0.28 + 0.30 * math.sin(math.pi * idx / 27.0)
        for k in range(dur):
            if i0 + k >= n:
                break
            t = k / sr
            env = math.exp(-t * 42.0)
            s = (rng.random() * 2 - 1) * 0.7 + 0.3 * math.sin(2 * math.pi * (880 + idx * 14) * t)
            out[i0 + k] += s * env * amp
    for k in range(n):
        t = k / sr
        env = min(1.0, t / 0.15) * math.exp(-max(0.0, t - 0.8) * 2.5)
        chord = (
            0.12 * math.sin(2 * math.pi * 587.33 * t)
            + 0.10 * math.sin(2 * math.pi * 739.99 * t)
            + 0.09 * math.sin(2 * math.pi * 880.0 * t)
        )
        out[k] += chord * env
    return out


def _synth_crowd_gasp(sr: int = SAMPLE_RATE) -> list[float]:
    """台下观众集体倒吸凉气/起哄『喔——！』声效。"""
    rng = random.Random(606)
    n = int(sr * 0.95)
    out: list[float] = []
    for k in range(n):
        t = k / sr
        env = min(1.0, t / 0.10) * math.exp(-max(0.0, t - 0.28) * 3.8)
        f = 340.0 - 95.0 * (t / 0.95)
        tone = (
            0.42 * math.sin(2 * math.pi * f * t)
            + 0.24 * math.sin(2 * math.pi * f * 1.5 * t)
            + 0.18 * (rng.random() * 2 - 1)
        )
        out.append(tone * env * 0.65)
    return out


def ensure_audience_crowd_wav(
    reaction: str,
    *,
    sfx_dir: Path | str = DEFAULT_COMEDY_SFX_DIR,
) -> Path | None:
    """获取指定台下观众反应对应的现场氛围音轨（爆笑 / 倒吸气起哄 / 鼓掌欢呼）。"""
    key = (reaction or "").strip().lower()
    if key == "laugh":
        return ensure_comedy_sfx_wav(ComedySfxTag.LAUGH, sfx_dir=sfx_dir)
    if key == "confused":
        return ensure_comedy_sfx_wav(ComedySfxTag.CROW, sfx_dir=sfx_dir)
    if key == "cheer":
        p = Path(sfx_dir) / "audience_cheer.wav"
        if not p.exists() or p.stat().st_size < 1000:
            _write_mono_wav(p, _synth_crowd_cheer())
        return p
    if key == "shock":
        p = Path(sfx_dir) / "audience_gasp.wav"
        if not p.exists() or p.stat().st_size < 1000:
            _write_mono_wav(p, _synth_crowd_gasp())
        return p
    return None


def ensure_comedy_bgm_wav(
    mood: str = "comedy_jazzy",
    *,
    duration_sec: float = 20.0,
    bgm_dir: Path | str = DEFAULT_COMEDY_BGM_DIR,
) -> Path | None:
    """合成脱口秀轻快背景 BGM（爵士/职场幽默/吐槽放克），供 FFmpeg 循环铺底与闪避。"""
    key = (mood or "comedy_jazzy").strip().lower()
    if key == "none":
        return None
    if key not in ("comedy_jazzy", "office_quirky", "satire_funk"):
        key = "comedy_jazzy"
    out_path = Path(bgm_dir) / f"{key}_{int(round(duration_sec))}s.wav"
    if out_path.exists() and out_path.stat().st_size > 16000:
        return out_path

    sr = SAMPLE_RATE
    total = int(sr * max(6.0, duration_sec))
    out = [0.0] * total

    # 轻快四拍喜剧小调/爵士行进贝斯 + 俏皮拨弦旋律
    presets = {
        "comedy_jazzy": (118.0, [130.81, 164.81, 196.0, 220.0, 146.83, 174.61, 196.0, 164.81], [523.25, 659.25, 587.33, 493.88, 523.25, 783.99, 659.25, 587.33]),
        "office_quirky": (126.0, [146.83, 146.83, 174.61, 196.0, 130.81, 164.81, 174.61, 196.0], [587.33, 698.46, 659.25, 523.25, 587.33, 440.0, 523.25, 587.33]),
        "satire_funk": (112.0, [110.0, 130.81, 146.83, 164.81, 110.0, 146.83, 164.81, 196.0], [440.0, 523.25, 659.25, 587.33, 523.25, 440.0, 392.0, 440.0]),
    }
    bpm, bass_notes, lead_notes = presets[key]
    beat_sec = 60.0 / bpm
    step_samples = int(beat_sec * sr)
    steps = (total // step_samples) + 1

    for idx in range(steps):
        i0 = idx * step_samples
        bf = bass_notes[idx % len(bass_notes)]
        lf = lead_notes[idx % len(lead_notes)]
        play_lead = (idx % 2 == 0) or (idx % 4 == 3)
        for k in range(step_samples):
            pos = i0 + k
            if pos >= total:
                break
            t = k / sr
            b_env = math.exp(-t * 5.2)
            sample = 0.24 * math.sin(2 * math.pi * bf * t) * b_env
            if play_lead:
                l_env = math.exp(-t * 9.0) * min(1.0, t / 0.006)
                sample += (
                    0.13 * math.sin(2 * math.pi * lf * t)
                    + 0.05 * math.sin(2 * math.pi * lf * 2.0 * t)
                ) * l_env
            out[pos] += sample

    return _write_mono_wav(out_path, out, sample_rate=sr)
