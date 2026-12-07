#!/usr/bin/env python3
"""
0 成本免费中文配音 & 字幕生成器（基于 Microsoft Edge Neural TTS）
用法:
    uv run --with edge-tts --with imageio-ffmpeg generate_tts.py
"""

import asyncio
import json
import re
import subprocess
from pathlib import Path

import edge_tts
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent
SHOTS_JSON = ROOT / "shots.json"
AUDIO_DIR = ROOT / "audio"
OUTPUT_DIR = ROOT / "output"


def get_audio_duration(ffmpeg_exe: str, audio_path: Path) -> float:
    """用 ffmpeg 解析音频精确时长（秒），不依赖外部 ffprobe。"""
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        raise RuntimeError(f"无法读取音频时长: {audio_path}\n{proc.stderr}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def format_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def generate_all() -> None:
    config = json.loads(SHOTS_JSON.read_text(encoding="utf-8"))
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    voices = config["voices"]
    timings = []
    srt_lines = []
    cursor = 0.0

    for idx, shot in enumerate(config["shots"], start=1):
        shot_id = shot["id"]
        speaker = voices[shot["speaker"]]
        out_mp3 = AUDIO_DIR / f"{shot_id}.mp3"

        print(f"[{shot_id}] 生成配音 ({speaker['label']} / {speaker['voice']})...")
        communicate = edge_tts.Communicate(
            text=shot["subtitle"],
            voice=speaker["voice"],
            rate=speaker.get("rate", "+0%"),
            pitch=speaker.get("pitch", "+0Hz"),
        )
        await communicate.save(str(out_mp3))

        audio_dur = get_audio_duration(ffmpeg_exe, out_mp3)
        pad_after = float(shot.get("pad_after", 0.25))
        shot_dur = round(audio_dur + pad_after, 3)

        start_t = cursor
        end_t = cursor + audio_dur
        cursor += shot_dur

        timings.append(
            {
                "id": shot_id,
                "speaker": shot["speaker"],
                "speaker_label": speaker["label"],
                "audio_file": str(out_mp3.relative_to(ROOT)),
                "audio_duration": round(audio_dur, 3),
                "shot_duration": shot_dur,
                "start": round(start_t, 3),
                "end": round(end_t, 3),
                "subtitle": shot["subtitle"],
            }
        )

        srt_lines.append(
            f"{idx}\n{format_srt_time(start_t)} --> {format_srt_time(end_t)}\n{shot['subtitle']}\n"
        )

    timings_path = AUDIO_DIR / "timings.json"
    timings_path.write_text(
        json.dumps({"total_duration": round(cursor, 3), "shots": timings}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    srt_path = OUTPUT_DIR / "ep01.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    print(f"\n✅ 全部 {len(timings)} 镜配音生成完毕！总时长约 {cursor:.2f} 秒")
    print(f"   - 时长配置: {timings_path}")
    print(f"   - 同步字幕: {srt_path}")


if __name__ == "__main__":
    asyncio.run(generate_all())
