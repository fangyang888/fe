"""Synthesize a calm, warm, Anthropic-style felt-piano & ambient pad soundtrack (20.0s stereo WAV)."""
import math
import os
import wave
import numpy as np


SR = 44100
DURATION = 20.0


def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def add_felt_piano_note(buf_l, buf_r, t_start, midi_note, dur=3.2, vel=0.35, pan=0.0):
    i0 = int(t_start * SR)
    n = int(dur * SR)
    if i0 >= len(buf_l):
        return
    n = min(n, len(buf_l) - i0)
    t = np.arange(n, dtype=np.float64) / SR
    f = midi_to_hz(midi_note)

    # Warm felt-piano harmonic profile (soft upper partials, slightly detuned unison string)
    sig = (
        1.00 * np.sin(2 * np.pi * f * t) * np.exp(-1.15 * t)
        + 0.42 * np.sin(2 * np.pi * (f * 1.0012) * t + 0.4) * np.exp(-1.30 * t)
        + 0.24 * np.sin(2 * np.pi * (2.0 * f) * t) * np.exp(-2.6 * t)
        + 0.08 * np.sin(2 * np.pi * (3.0 * f) * t) * np.exp(-4.8 * t)
        + 0.025 * np.sin(2 * np.pi * (4.0 * f) * t) * np.exp(-7.5 * t)
    )
    # Soft felt hammer attack (18ms smooth rise)
    atk = np.clip(t / 0.018, 0.0, 1.0) ** 1.6
    # Gentle tail fade
    rel = np.clip((dur - t) / 0.35, 0.0, 1.0)
    sig *= atk * rel * vel

    gain_l = math.cos((pan + 1.0) * math.pi / 4.0)
    gain_r = math.sin((pan + 1.0) * math.pi / 4.0)
    buf_l[i0 : i0 + n] += sig * gain_l
    buf_r[i0 : i0 + n] += sig * gain_r


def add_warm_pad(buf_l, buf_r, t_start, t_end, midi_notes, amp=0.075):
    i0 = int(t_start * SR)
    i1 = min(len(buf_l), int(t_end * SR))
    n = i1 - i0
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float64) / SR
    dur = n / SR
    # Smooth breath envelope
    env = np.sin(np.pi * np.clip(t / dur, 0.0, 1.0)) ** 0.85
    # Soft swell
    lfo = 0.90 + 0.10 * np.sin(2 * np.pi * 0.28 * t)

    pad_l = np.zeros(n, dtype=np.float64)
    pad_r = np.zeros(n, dtype=np.float64)
    for idx, m in enumerate(midi_notes):
        f = midi_to_hz(m)
        det = 0.0022 * (1 if idx % 2 == 0 else -1)
        s_l = np.sin(2 * np.pi * f * (1.0 + det) * t) + 0.16 * np.sin(2 * np.pi * 2 * f * t)
        s_r = np.sin(2 * np.pi * f * (1.0 - det) * t + 0.7) + 0.16 * np.sin(2 * np.pi * 2 * f * t + 0.5)
        pad_l += s_l
        pad_r += s_r

    scale = amp / max(1, len(midi_notes))
    buf_l[i0:i1] += pad_l * env * lfo * scale
    buf_r[i0:i1] += pad_r * env * lfo * scale


def add_subtle_reverb(sig_l, sig_r):
    """Simple lush studio multi-tap stereo reverb."""
    out_l = sig_l.copy()
    out_r = sig_r.copy()
    taps = [
        (0.067, 0.24, 0.14),
        (0.113, 0.18, 0.22),
        (0.179, 0.14, 0.16),
        (0.263, 0.11, 0.12),
        (0.389, 0.08, 0.09),
        (0.541, 0.05, 0.06),
    ]
    for delay_s, gl, gr in taps:
        d = int(delay_s * SR)
        if d < len(sig_l):
            out_l[d:] += sig_l[:-d] * gl + sig_r[:-d] * (gr * 0.45)
            out_r[d:] += sig_r[:-d] * gr + sig_l[:-d] * (gl * 0.45)
    return out_l, out_r


def generate_soundtrack(out_path: str):
    n_samples = int(DURATION * SR)
    buf_l = np.zeros(n_samples, dtype=np.float64)
    buf_r = np.zeros(n_samples, dtype=np.float64)

    # 5-Act Warm Pentatonic Progression (D major pentatonic: D E F# A B — editorial & subtly Minnan!)
    # Act 1 (0–4s): Dmaj9 — serene opening breath
    add_warm_pad(buf_l, buf_r, 0.0, 4.8, [50, 57, 62, 66, 64], amp=0.14)
    # Act 2 (4–8s): Bm9 — Tulou earthy grounded resonance
    add_warm_pad(buf_l, buf_r, 3.6, 8.8, [47, 54, 59, 62, 66], amp=0.15)
    # Act 3 (8–12s): Gmaj7(9) — Ancient City golden afternoon warmth
    add_warm_pad(buf_l, buf_r, 7.6, 12.8, [43, 55, 59, 62, 66], amp=0.15)
    # Act 4 (12–16s): A6sus4 — Dongshan sea openness & blooming Narcissus
    add_warm_pad(buf_l, buf_r, 11.6, 16.8, [45, 52, 57, 62, 66], amp=0.15)
    # Act 5 (16–20s): Dmaj9 — Gongfu tea resolution & peaceful closing
    add_warm_pad(buf_l, buf_r, 15.6, 20.0, [50, 57, 62, 64, 69], amp=0.14)

    # Delicate Felt-Piano Motif across all 5 Acts (unhurried, thoughtful Anthropic pacing)
    notes = [
        # Act 1 (0.2s - 3.8s): Opening spark
        (0.25, 62, 3.6, 0.24, -0.20),
        (0.85, 66, 3.2, 0.22, 0.15),
        (1.50, 69, 3.2, 0.25, -0.10),
        (2.35, 74, 3.5, 0.21, 0.22),
        (3.15, 73, 2.8, 0.16, -0.05),
        # Act 2 (4.0s - 7.9s): Tulou rings rising
        (4.05, 59, 3.8, 0.26, -0.25),
        (4.55, 66, 3.2, 0.22, 0.18),
        (5.15, 71, 3.4, 0.24, -0.12),
        (5.85, 74, 3.0, 0.21, 0.24),
        (6.65, 69, 3.2, 0.22, -0.18),
        (7.35, 66, 2.8, 0.18, 0.10),
        # Act 3 (8.0s - 11.9s): Ancient City lantern warmth
        (8.05, 55, 3.9, 0.26, -0.20),
        (8.60, 62, 3.4, 0.22, 0.16),
        (9.20, 66, 3.2, 0.24, -0.14),
        (9.90, 71, 3.4, 0.23, 0.20),
        (10.75, 69, 3.2, 0.20, -0.08),
        (11.35, 64, 2.8, 0.18, 0.14),
        # Act 4 (12.0s - 15.9s): Narcissus unfurling & coastal breeze
        (12.05, 57, 3.9, 0.25, -0.22),
        (12.60, 64, 3.2, 0.22, 0.15),
        (13.20, 69, 3.4, 0.24, -0.10),
        (13.85, 76, 3.6, 0.22, 0.25),
        (14.55, 74, 3.4, 0.20, -0.16),
        (15.25, 71, 3.0, 0.18, 0.12),
        # Act 5 (16.0s - 19.8s): Gongfu tea calm resolution
        (16.05, 50, 4.0, 0.26, -0.15),
        (16.65, 62, 3.4, 0.22, 0.10),
        (17.25, 66, 3.0, 0.20, -0.08),
        (17.95, 69, 2.5, 0.21, 0.12),
        (18.55, 74, 2.0, 0.17, 0.0),
    ]
    for t0, m, dur, vel, pan in notes:
        add_felt_piano_note(buf_l, buf_r, t0, m, dur=dur, vel=vel, pan=pan)

    # Whisper-soft coastal air shimmer during Act 4 (12.0s - 16.0s)
    rng = np.random.default_rng(2026)
    i4_0, i4_1 = int(11.8 * SR), int(16.4 * SR)
    n4 = i4_1 - i4_0
    white = rng.standard_normal(n4)
    # Simple warm lowpass moving average for gentle ocean breath
    kernel = np.ones(48) / 48.0
    ocean = np.convolve(white, kernel, mode="same")
    t4 = np.arange(n4, dtype=np.float64) / SR
    env4 = (np.sin(np.pi * t4 / (n4 / SR)) ** 1.4) * (0.65 + 0.35 * np.sin(2 * np.pi * 0.25 * t4))
    buf_l[i4_0:i4_1] += ocean * env4 * 0.028
    buf_r[i4_0:i4_1] += np.roll(ocean, 600) * env4 * 0.028

    # Studio stereo reverb
    buf_l, buf_r = add_subtle_reverb(buf_l, buf_r)

    # Global smooth fade-in (0.35s) and fade-out (1.4s)
    t_all = np.arange(n_samples, dtype=np.float64) / SR
    fade_in = np.clip(t_all / 0.35, 0.0, 1.0)
    fade_out = np.clip((DURATION - t_all) / 1.4, 0.0, 1.0) ** 1.3
    buf_l *= fade_in * fade_out
    buf_r *= fade_in * fade_out

    # Soft normalize to -1.5 dBFS
    peak = max(np.max(np.abs(buf_l)), np.max(np.abs(buf_r)), 1e-6)
    target = 0.82
    buf_l = np.tanh(buf_l / peak * target * 1.1) / 1.1
    buf_r = np.tanh(buf_r / peak * target * 1.1) / 1.1

    interleaved = np.empty(n_samples * 2, dtype=np.int16)
    interleaved[0::2] = np.clip(buf_l * 32767.0, -32768, 32767).astype(np.int16)
    interleaved[1::2] = np.clip(buf_r * 32767.0, -32768, 32767).astype(np.int16)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(interleaved.tobytes())
    print(f"Generated soundtrack: {out_path} ({DURATION:.1f}s)")


if __name__ == "__main__":
    generate_soundtrack("/Users/yang/fe/fe/langgraph-py/zhangzhou_promo/renders/soundtrack.wav")
