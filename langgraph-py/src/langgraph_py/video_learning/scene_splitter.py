"""本地视频镜头切分、关键帧抽取与音频能量分析（零外部 CLI 依赖，内置 imageio-ffmpeg + OpenCV）。"""

from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from langgraph_py.doc_chunking import compute_file_sha256

from .schemas import ShotSegment, VideoMetadata


def _extract_dominant_hex(bgr_img: np.ndarray, k: int = 4) -> list[str]:
    """快速提取画面主色调 HEX（低成本量化，不依赖 sklearn）。"""
    small = cv2.resize(bgr_img, (96, 54), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    k_eff = min(k, len(rgb))
    _, labels, centers = cv2.kmeans(rgb, k_eff, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k_eff)
    order = np.argsort(-counts)
    colors: list[str] = []
    for idx in order:
        r, g, b = (int(np.clip(c, 0, 255)) for c in centers[idx])
        colors.append(f"#{r:02X}{g:02X}{b:02X}")
    return colors


def _extract_audio_rms_series(video_path: Path, tmp_wav: Path, duration_sec: float) -> tuple[bool, np.ndarray, int]:
    """调用内置 imageio-ffmpeg 提取单声道 16kHz 音频用于计算每个镜头的响度曲线。"""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg, "-y", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16",
        str(tmp_wav),
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if res.returncode != 0 or not tmp_wav.exists() or tmp_wav.stat().st_size < 64:
        return False, np.zeros(0, dtype=np.float32), 16000
    try:
        with wave.open(str(tmp_wav), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return True, arr, sr
    except Exception:
        return False, np.zeros(0, dtype=np.float32), 16000


def _segment_rms_db(audio: np.ndarray, sr: int, start_sec: float, end_sec: float) -> float:
    if audio.size == 0:
        return -60.0
    i0 = max(0, int(start_sec * sr))
    i1 = min(audio.size, int(end_sec * sr))
    if i1 <= i0:
        return -60.0
    rms = float(np.sqrt(np.mean(audio[i0:i1] ** 2)))
    if rms < 1e-6:
        return -60.0
    return round(20.0 * math.log10(rms), 1)


def split_video_into_shots(
    video_path: str | Path,
    assets_dir: str | Path,
    *,
    cut_threshold: float = 0.42,
    min_shot_sec: float = 1.6,
    max_shot_sec: float = 7.5,
    max_shots: int = 24,
) -> tuple[VideoMetadata, list[ShotSegment]]:
    """对本地参考视频进行镜头切分、首/中/尾关键帧抽帧、三联缩略图拼接与主色调/音轨提取。

    设计细节：
    - 使用 HSV 直方图差异 + 灰度帧差双指标识别硬切与显著转场；
    - 对超长一镜到底（> max_shot_sec）自动按节拍细分，确保每个运镜变化都能被独立学习；
    - 每个镜头输出 3 张清晰关键帧（15% / 50% / 85%）+ 1 张 3 拼缩略图（供 VLM 高性价比拉片）。
    """
    vpath = Path(video_path).resolve()
    if not vpath.exists():
        raise FileNotFoundError(f"找不到视频文件: {vpath}")

    out_dir = Path(assets_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(vpath))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV 无法打开视频文件: {vpath}")

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration_sec = round(total_frames / max(1e-3, fps), 2)

    # 按约 4fps 抽样扫描转场，兼顾速度与精度
    sample_step = max(1, int(round(fps / 4.0)))
    cut_frames: list[int] = [0]
    motion_samples: list[tuple[int, float]] = []

    prev_hist = None
    prev_gray = None
    last_cut_frame = 0
    min_shot_frames = max(1, int(round(min_shot_sec * fps)))

    fi = 0
    while fi < total_frames:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, frame = cap.read()
        if not ok:
            break
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)

        if prev_hist is not None and prev_gray is not None:
            hist_diff = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
            pixel_diff = float(np.mean(np.abs(gray - prev_gray)) / 255.0)
            combined = 0.65 * hist_diff + 0.35 * min(1.0, pixel_diff * 3.2)
            motion_samples.append((fi, min(10.0, pixel_diff * 45.0)))
            if combined >= cut_threshold and (fi - last_cut_frame) >= min_shot_frames:
                cut_frames.append(fi)
                last_cut_frame = fi

        prev_hist = hist
        prev_gray = gray
        fi += sample_step

    if total_frames > 0 and (total_frames - cut_frames[-1]) >= max(4, int(0.4 * fps)):
        cut_frames.append(total_frames)
    elif len(cut_frames) == 1:
        cut_frames.append(max(1, total_frames))

    # 对超过 max_shot_sec 的长镜头（如一镜到底 / 连续航拍）均匀切分，方便拆解中段运镜演变
    refined_ranges: list[tuple[int, int]] = []
    max_shot_frames = max(min_shot_frames + 1, int(round(max_shot_sec * fps)))
    for a, b in zip(cut_frames[:-1], cut_frames[1:]):
        span = b - a
        if span <= 0:
            continue
        if span > max_shot_frames:
            n_sub = max(2, int(math.ceil(span / float(max_shot_frames))))
            for k in range(n_sub):
                sa = a + int(round(k * span / n_sub))
                sb = a + int(round((k + 1) * span / n_sub))
                if sb > sa:
                    refined_ranges.append((sa, sb))
        else:
            refined_ranges.append((a, b))

    # 超长参考片防止切出过多冗余碎片
    if len(refined_ranges) > max_shots:
        idxs = np.linspace(0, len(refined_ranges) - 1, max_shots, dtype=int)
        refined_ranges = [refined_ranges[i] for i in idxs]

    # 提取音轨能量曲线
    tmp_wav = out_dir / "_tmp_audio.wav"
    has_audio, audio_arr, audio_sr = _extract_audio_rms_series(vpath, tmp_wav, duration_sec)
    if tmp_wav.exists():
        tmp_wav.unlink(missing_ok=True)

    shots: list[ShotSegment] = []
    all_mid_frames: list[np.ndarray] = []

    for idx, (f_start, f_end) in enumerate(refined_ranges, start=1):
        s_sec = round(f_start / max(1e-3, fps), 2)
        e_sec = round(f_end / max(1e-3, fps), 2)
        dur = round(max(0.05, e_sec - s_sec), 2)

        span = max(1, f_end - f_start)
        kf_indices = {
            "start": min(total_frames - 1, f_start + int(span * 0.15)),
            "mid": min(total_frames - 1, f_start + int(span * 0.50)),
            "end": min(total_frames - 1, f_start + int(span * 0.85)),
        }
        kf_paths: dict[str, str] = {}
        kf_imgs: list[np.ndarray] = []

        for tag in ("start", "mid", "end"):
            cap.set(cv2.CAP_PROP_POS_FRAMES, kf_indices[tag])
            ok, img = cap.read()
            if not ok:
                continue
            # 保存清晰但体积友好的 1280px 宽度关键帧
            h0, w0 = img.shape[:2]
            if w0 > 1280:
                nh = int(round(h0 * 1280.0 / w0))
                save_img = cv2.resize(img, (1280, nh), interpolation=cv2.INTER_AREA)
            else:
                save_img = img
            p = out_dir / f"shot_{idx:02d}_{tag}.jpg"
            cv2.imwrite(str(p), save_img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            kf_paths[tag] = str(p)
            kf_imgs.append(save_img)
            if tag == "mid":
                all_mid_frames.append(save_img)

        # 生成单张 3 联拼图（start | mid | end），方便 VLM 一次看懂整个镜头的运镜与转场演变！
        strip_path = ""
        if kf_imgs:
            tw = 480
            th = int(round(kf_imgs[0].shape[0] * tw / max(1, kf_imgs[0].shape[1])))
            tiles = [cv2.resize(im, (tw, th), interpolation=cv2.INTER_AREA) for im in kf_imgs]
            strip = np.concatenate(tiles, axis=1)
            sp = out_dir / f"shot_{idx:02d}_strip.jpg"
            cv2.imwrite(str(sp), strip, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
            strip_path = str(sp)

        seg_motions = [m for f_m, m in motion_samples if f_start <= f_m <= f_end]
        motion_score = round(float(np.mean(seg_motions)), 2) if seg_motions else 0.0
        dom_colors = _extract_dominant_hex(kf_imgs[min(1, len(kf_imgs) - 1)], k=4) if kf_imgs else []

        shots.append(
            ShotSegment(
                shot_index=idx,
                start_sec=s_sec,
                end_sec=e_sec,
                duration_sec=dur,
                start_frame=f_start,
                end_frame=f_end,
                keyframe_start=kf_paths.get("start", ""),
                keyframe_mid=kf_paths.get("mid", ""),
                keyframe_end=kf_paths.get("end", ""),
                contact_strip=strip_path,
                motion_score=motion_score,
                audio_rms_db=_segment_rms_db(audio_arr, audio_sr, s_sec, e_sec),
                dominant_colors=dom_colors,
            )
        )

    cap.release()

    global_colors: list[str] = []
    if all_mid_frames:
        thumbs = [cv2.resize(im, (160, 90), interpolation=cv2.INTER_AREA) for im in all_mid_frames[:8]]
        mosaic = np.concatenate(thumbs, axis=1)
        global_colors = _extract_dominant_hex(mosaic, k=5)

    meta = VideoMetadata(
        video_path=str(vpath),
        file_name=vpath.name,
        file_sha256=compute_file_sha256(vpath),
        width=width,
        height=height,
        fps=round(fps, 3),
        duration_sec=duration_sec,
        has_audio=has_audio,
        dominant_colors=global_colors,
    )
    return meta, shots
