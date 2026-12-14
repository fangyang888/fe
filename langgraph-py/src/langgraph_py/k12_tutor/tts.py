"""k12_tutor 英语语音合成引擎与 L1/L2 二级缓存（tts.py）。

核心设计：
1. 三级 TTS 引擎与自动降级：
   - 主引擎：`DashScopeCosyVoiceTTS`（阿里云百炼 CosyVoice，默认 `cosyvoice-v3-flash` 开箱即用预置中英音色，
     支持通过 `DASHSCOPE_TTS_MODEL` 切换至 `cosyvoice-v3.5-flash` + 自定义复刻/设计音色）；
   - 离线兜底：`MacOSSayFallbackTTS`（本机 `/usr/bin/say` + `/usr/bin/afconvert`，断网不崩溃）；
   - 离线单测：`MockK12TTS`（0 API 费用，生成合法静音 WAV 供全部单测注入）。
2. 二级持久化音频缓存（Local-First + Cloud-Sync）：
   - L1 本地磁盘：`data/k12_audio/<hash[:2]>/<hash>.<fmt>` + `data/k12_study.db` 的 `audio_cache` 索引表；
   - L2 飞书云盘：`FeishuDriveAudioCache`（复用免费 100GB 云盘 + 100万次/月 API 额度），
     L1 缺失时自动跨设备回拉（0 TTS 费用），新合成音频异步上传备份，未配置或断网静默退化为纯 L1。
3. 教学友好能力：
   - 支持慢速跟读（`0.75`）/ 原速（`1.0`）/ 进阶（`1.15`）；
   - 支持多角色课文对话分句合成（供前端逐句高亮与角色静音配音）及零 `ffmpeg` 依赖的纯标准库 WAV 合并。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from concurrent.futures import Future, ThreadPoolExecutor
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any
import wave

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .store import K12StudyStore

DEFAULT_AUDIO_CACHE_DIR = Path("data/k12_audio")
DEFAULT_TTS_MODEL = "qwen3-tts-flash"
DEFAULT_COSYVOICE_MODEL = "cosyvoice-v3-flash"
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
FALLBACK_GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
# 参考单价：0.8 元 / 万字符（Qwen3-TTS-Flash / CosyVoice Flash 档位，仅用于统计估算；Gemini 免费层为 0 元）
ESTIMATED_RMB_PER_10K_CHARS = 0.8

# 逻辑教学角色 -> Gemini TTS 预置拟人音色（支持中英双语自然混读）
GEMINI_TTS_VOICE_PRESETS: dict[str, str] = {
    "teacher_bilingual": "Kore",   # 温柔清晰双语女声（讲课 / 听写 / 绘本姐姐）
    "kid_girl": "Aoede",           # 清甜活泼女声（Sarah / Chen Jie / 小女孩）
    "kid_boy": "Puck",             # 阳光活泼男声（Mike / Wu Binbin / 农夫 / 小男孩）
    "narrator_us": "Zephyr",       # 自然美音/柔和叙述女声
    "narrator_uk": "Fenrir",       # 沉稳清晰男声（古文 / 长辈旁白）
    # --- 脱口秀/小品/访谈表演腔调音色（仅模拟表演风格，绝不冒充真实名人声纹） ---
    "comedy_deadpan_host": "Charon",       # 冷面幽默名嘴反讽男声（慢条斯理、松弛冷幽默）
    "comedy_deadpan_sidekick": "Puck",     # 机灵接梗搭档
    "comedy_anchor_serious": "Orus",       # 庄重权威播音腔（一本正经胡说八道反差感）
    "comedy_anchor_sidekick": "Kore",      # 清脆电视女搭档惊叹接梗
    "comedy_dongbei_uncle": "Fenrir",      # 东北喜剧小品大爷唠嗑腔（厚实豪爽带笑意）
    "comedy_dongbei_auntie": "Aoede",      # 东北爽朗大姐捧哏唠嗑腔（利索泼辣反问）
    "comedy_roaster_fast": "Puck",         # 毒舌脱口秀/相声逗哏（语速轻快带坏笑）
    "comedy_shrug_sidekick": "Fenrir",     # 憨萌相声捧哏（无辜懵圈拉长音）
    # --- 暗黑历史阳谋 / 细思极恐冷知识 悬疑说书人音色 ---
    "mystery_narrator_deep": "Charon",     # 低沉厚重权谋说书人（深沉压迫感、收放自如）
    "mystery_narrator_cold": "Orus",       # 冷静犀利悬疑档案官（字字锋利、纪录片质感）
    "mystery_narrator_whisper": "Fenrir",  # 深夜冷雾讲古人（微哑神秘、反转落地有冲击）
    # --- 历史名人成语由来 全年龄国风演播音色 ---
    "idiom_narrator_warm": "Orus",         # 温润博物讲史先生（清晰大气、全年龄通吃）
    "idiom_narrator_epic": "Charon",       # 激昂史诗说书名家（铿锵有力、战争燃向主力）
    "idiom_narrator_witty": "Puck",        # 轻快风趣名士讲古（生动有反差、逸事趣闻主力）
}

# 脱口秀专属表演指令（仅对 comedy_* 音色生效，0 元激活 Gemini Native Audio 表演力）
GEMINI_TTS_STYLE_PROMPTS: dict[str, str] = {
    "comedy_deadpan_host": (
        "Perform the following Chinese talk-show satire line in a crisp, dryly humorous interview-host style: "
        "natural brisk short-video comedy rhythm with one brief ironic pause before the punchline, wry amused undertone, never dragging or slow. "
        "Speak ONLY the line below:"
    ),
    "comedy_deadpan_sidekick": (
        "Perform the following Chinese comedy co-host line with genuine playful curiosity, slight innocent bewilderment, "
        "natural lively conversational inflection and comic timing. Speak ONLY the line below:"
    ),
    "comedy_anchor_serious": (
        "Perform the following Chinese satirical line in a super formal, authoritative, dead-serious TV news anchor broadcast tone, "
        "crisp diction and grave solemn cadence to create hilarious deadpan contrast with the absurd content. Speak ONLY the line below:"
    ),
    "comedy_anchor_sidekick": (
        "Perform the following Chinese TV co-anchor reaction line in a crisp, bright broadcast voice mixed with sudden comical surprise "
        "and expressive upward inflection. Speak ONLY the line below:"
    ),
    "comedy_dongbei_uncle": (
        "Perform the following Chinese comedy sketch line like a charismatic, witty Northeastern Chinese sitcom uncle chatting warmly on stage: "
        "relaxed earthy storytelling rhythm, mischievous chuckle, expressive stress on punchline words, humorous pauses and playful sarcasm. "
        "Speak ONLY the line below:"
    ),
    "comedy_dongbei_auntie": (
        "Perform the following Chinese comedy sketch line like a lively, outspoken, warm-hearted Northeastern Chinese sitcom auntie bantering on stage: "
        "punchy energetic cadence, hilarious rhetorical-question intonation, crisp comedic timing and hearty amusement. "
        "Speak ONLY the line below:"
    ),
    "comedy_roaster_fast": (
        "Perform the following Chinese stand-up comedy roast line in a fast, cheeky, expressive comedian voice: "
        "punchy rhythm, playful smirk in the voice, crisp comedic emphasis on the twist. Speak ONLY the line below:"
    ),
    "comedy_shrug_sidekick": (
        "Perform the following Chinese comedy straight-man line in an innocent, hilariously puzzled, bemused everyday buddy voice "
        "with natural comedic pauses and playful disbelief. Speak ONLY the line below:"
    ),
    "mystery_narrator_deep": (
        "Narrate the following Chinese historical intrigue and dark strategy line in a deep, magnetic, cinematic storyteller voice: "
        "brisk suspenseful short-video pacing, commanding calm weight, crisp dramatic pause right before the chilling revelation, "
        "dark theatrical gravitas without sounding slow or robotic. Speak ONLY the line below:"
    ),
    "mystery_narrator_cold": (
        "Narrate the following Chinese mystery documentary line in a razor-sharp, composed, chillingly calm investigative voice: "
        "crisp articulation, subtle ominous undertone, authoritative short-video rhythm that pulls listeners into a secret truth. "
        "Speak ONLY the line below:"
    ),
    "mystery_narrator_whisper": (
        "Narrate the following Chinese eerie trivia line like a late-night folklore storyteller sharing a spine-tingling secret: "
        "intimate low husky tone, gripping suspenseful cadence, sharp vocal drop on the unsettling twist. Speak ONLY the line below:"
    ),
    "idiom_narrator_warm": (
        "Narrate the following Chinese historical idiom origin line in a warm, clear, charismatic cultural storyteller voice "
        "suitable for both adults and students: crisp diction, vivid imagery, engaging short-video rhythm with natural breathing "
        "and clear emphasis on the key historical turning point. Speak ONLY the line below:"
    ),
    "idiom_narrator_epic": (
        "Narrate the following Chinese historical battle and hero idiom line in a bold, resonant, heroic cinema-trailer storyteller voice: "
        "commanding presence, brisk dramatic momentum, crisp punch on decisive actions and iconic quotes. Speak ONLY the line below:"
    ),
    "idiom_narrator_witty": (
        "Narrate the following Chinese historical celebrity anecdote and idiom line in a lively, witty, expressive storyteller voice: "
        "playful spark, brisk engaging short-video pacing, vivid contrast on surprising twists and clever moments. Speak ONLY the line below:"
    ),
}

# 逻辑教学角色 -> 阿里云百炼 Qwen3-TTS-Flash 预置中英音色（HTTPS 稳定直连，原生 WAV）
QWEN_TTS_VOICE_PRESETS: dict[str, str] = {
    "teacher_bilingual": "Cherry",    # 亲和中英双语女老师（讲课/听写播报）
    "kid_girl": "Serena",             # 清甜活泼女声（Sarah / Chen Jie）
    "kid_boy": "Ethan",               # 阳光清晰男声（Mike / Wu Binbin）
    "narrator_us": "Jennifer",        # 标准美音女声朗读
    "narrator_uk": "Ryan",            # 沉稳清晰男声朗读
    "comedy_deadpan_host": "Ryan",
    "comedy_deadpan_sidekick": "Ethan",
    "comedy_anchor_serious": "Ryan",
    "comedy_anchor_sidekick": "Cherry",
    "comedy_dongbei_uncle": "Ryan",
    "comedy_dongbei_auntie": "Serena",
    "comedy_roaster_fast": "Ethan",
    "comedy_shrug_sidekick": "Ryan",
    "mystery_narrator_deep": "Ryan",
    "mystery_narrator_cold": "Ryan",
    "mystery_narrator_whisper": "Ryan",
    "idiom_narrator_warm": "Ryan",
    "idiom_narrator_epic": "Ryan",
    "idiom_narrator_witty": "Ethan",
}

# 逻辑教学角色 -> 阿里云百炼 CosyVoice 预置中英双语音色（支持直接传入原始音色 ID 透传）
VOICE_PRESETS: dict[str, str] = {
    "teacher_bilingual": "longanhuan",  # 亲和中英女老师（讲课/听写播报）
    "kid_girl": "longhuhu",             # 天真童声女童（Sarah / Chen Jie）
    "kid_boy": "longanyang",            # 阳光男声（Mike / Wu Binbin）
    "narrator_us": "longanyang",        # 标准美音/男声朗读
    "narrator_uk": "longanhuan",        # 清晰女声朗读
}

# macOS 本地兜底音色映射
_MACOS_VOICE_MAP: dict[str, str] = {
    "teacher_bilingual": "Samantha",
    "kid_girl": "Samantha",
    "kid_boy": "Daniel",
    "narrator_us": "Samantha",
    "narrator_uk": "Daniel",
}


class AudioAsset(BaseModel):
    """单条音频合成/缓存元数据。"""

    cache_key: str
    text: str
    provider: str
    model: str = ""
    voice: str
    rate: float = 1.0
    fmt: str = "mp3"
    mime_type: str = "audio/mpeg"
    file_path: str
    file_size: int = 0
    duration_ms: int = 0
    char_count: int = 0
    cached: bool = False
    cache_layer: str = Field(default="synthesized", description="l1 | l2 | synthesized | fallback")
    remote_token: str = ""


class DialogueTurn(BaseModel):
    """课文/听力多角色对话中的单句台词。"""

    speaker: str = Field(description="角色名，如 Sarah / Mike / Teacher")
    text: str = Field(description="英文或中英双语台词文本")
    voice: str = Field(default="", description="逻辑角色或具体音色 ID；留空按 speaker 自动分配")
    pause_after_ms: int = Field(default=550, ge=0, le=5000)


class DialogueAudioBundle(BaseModel):
    """多角色对话合成结果（包含逐句分片与可选整段合并音频）。"""

    turns: list[DialogueTurn] = Field(default_factory=list)
    items: list[AudioAsset] = Field(default_factory=list)
    merged_audio: AudioAsset | None = None
    total_duration_ms: int = 0


class AudioCacheStats(BaseModel):
    """音频缓存命中率与费用估算统计。"""

    total_entries: int = 0
    total_chars: int = 0
    total_hits: int = 0
    total_bytes: int = 0
    synced_remote_count: int = 0
    estimated_cost_rmb: float = 0.0
    remote_enabled: bool = False
    remote_provider: str = ""


class AudioSyncReport(BaseModel):
    """L1 本地 <-> L2 远端云盘双向增量同步汇总报告。"""

    remote_provider: str = ""
    uploaded: int = 0
    downloaded: int = 0
    skipped: int = 0
    failed: list[str] = Field(default_factory=list)


def normalize_tts_text(text: str) -> str:
    """归一化待合成文本（折叠多余空白，保证相同句子命中同一缓存键）。"""
    return re.sub(r"\s+", " ", (text or "").strip())


def resolve_cosyvoice_voice(voice: str, *, model: str = DEFAULT_TTS_MODEL) -> str:
    """将教学逻辑角色名映射为百炼具体音色 ID（传入自定义音色 ID 时原样透传）。"""
    clean = (voice or "teacher_bilingual").strip()
    if (model or "").lower().startswith("qwen"):
        return QWEN_TTS_VOICE_PRESETS.get(clean, clean)
    return VOICE_PRESETS.get(clean, clean)


def resolve_gemini_tts_voice(voice: str) -> str:
    """将教学逻辑角色名映射为 Gemini TTS 预置音色名（传入原始 Gemini 音色名时原样透传）。"""
    clean = (voice or "teacher_bilingual").strip()
    return GEMINI_TTS_VOICE_PRESETS.get(clean, clean)


def pcm_to_wav_bytes(
    pcm_bytes: bytes,
    *,
    sample_rate: int = 24000,
    channels: int = 1,
    sample_width: int = 2,
) -> bytes:
    """将原始 Linear-16 PCM 字节流封装为标准 WAV（供 Gemini `audio/L16` 响应复用）。"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def infer_voice_for_speaker(speaker: str) -> str:
    """根据 PEP 课本常见人物名自动分配合理教学音色。"""
    low = (speaker or "").strip().lower()
    if any(k in low for k in ("teacher", "miss", "mr", "mrs", "ms", "老师")):
        return "teacher_bilingual"
    if any(k in low for k in ("sarah", "chen jie", "amy", "zip", "girl", "mum", "mom", "mother", "sister")):
        return "kid_girl"
    if any(k in low for k in ("mike", "wu binbin", "john", "oliver", "zoom", "zhang peng", "boy", "dad", "father", "brother")):
        return "kid_boy"
    return "narrator_us"


def compute_audio_cache_key(
    text: str,
    *,
    provider: str,
    model: str,
    voice: str,
    rate: float = 1.0,
    fmt: str = "mp3",
    repeat: int = 1,
) -> str:
    """计算稳定的 SHA-256 音频缓存键（截断为 32 位十六进制，足够抗碰撞且文件名简洁）。"""
    norm_text = normalize_tts_text(text)
    payload = f"{provider}|{model}|{voice}|{float(rate):.2f}|{fmt.lower()}|r{int(repeat)}|{norm_text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def mime_type_for_format(fmt: str) -> str:
    low = (fmt or "mp3").lower().lstrip(".")
    return {
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "m4a": "audio/mp4",
        "ogg": "audio/ogg",
        "opus": "audio/opus",
    }.get(low, "application/octet-stream")


def repair_streaming_wav_header(wav_bytes: bytes) -> bytes:
    """修复云端流式接口（如百炼 Qwen3-TTS）返回的 WAV 头中 0xFFFFFFFF 占位长度，确保浏览器与标准库精确读取时长。"""
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        return wav_bytes
    riff_size = struct.unpack_from("<I", wav_bytes, 4)[0]
    data_idx = wav_bytes.find(b"data", 12)
    if data_idx == -1 or data_idx + 8 > len(wav_bytes):
        return wav_bytes
    data_size = struct.unpack_from("<I", wav_bytes, data_idx + 4)[0]
    actual_data_size = len(wav_bytes) - (data_idx + 8)
    actual_riff_size = len(wav_bytes) - 8
    if riff_size == actual_riff_size and data_size == actual_data_size:
        return wav_bytes
    buf = bytearray(wav_bytes)
    struct.pack_into("<I", buf, 4, actual_riff_size)
    struct.pack_into("<I", buf, data_idx + 4, actual_data_size)
    return bytes(buf)


def estimate_duration_ms(text: str, *, rate: float = 1.0, wav_bytes: bytes | None = None) -> int:
    """优先从 WAV 头精确读取时长（自动兼容流式占位头）；MP3 等压缩格式按语速做稳健估算。"""
    if wav_bytes and wav_bytes[:4] == b"RIFF":
        try:
            fixed = repair_streaming_wav_header(wav_bytes)
            with wave.open(io.BytesIO(fixed), "rb") as wf:
                frames = wf.getnframes()
                fr = wf.getframerate()
                ch = max(1, wf.getnchannels())
                sw = max(1, wf.getsampwidth())
                if fr > 0:
                    max_possible_frames = max(1, (len(fixed) - 44) // (ch * sw))
                    if frames <= 0 or frames > max_possible_frames * 2:
                        frames = max_possible_frames
                    return int(round(frames * 1000.0 / fr))
        except Exception:
            pass
    norm = normalize_tts_text(text)
    words = max(1, len(re.findall(r"[A-Za-z0-9']+", norm)) + len(re.findall(r"[\u4e00-\u9fff]", norm)))
    base_ms = int(words * 420 / max(0.5, float(rate)))
    return max(500, base_ms)


def make_silence_wav_bytes(duration_ms: int, *, sample_rate: int = 16000) -> bytes:
    """生成合法的 16-bit 单声道 PCM 静音 WAV 字节流（零第三方依赖）。"""
    n_frames = max(160, int(sample_rate * max(50, duration_ms) / 1000))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


def concat_wav_segments(segments: list[tuple[bytes, int]]) -> bytes:
    """使用标准库 `wave` 将多段 WAV 音频与句间静音精确拼接为单个 WAV（无需 `ffmpeg`）。"""
    valid = [(b, p) for b, p in segments if b and b[:4] == b"RIFF"]
    if not valid:
        return make_silence_wav_bytes(300)

    out_buf = io.BytesIO()
    base_params: tuple[int, int, int] | None = None
    pcm_chunks: list[bytes] = []

    for idx, (raw_wav, pause_ms) in enumerate(valid):
        with wave.open(io.BytesIO(raw_wav), "rb") as wf:
            params = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            if base_params is None:
                base_params = params
            frames = wf.readframes(wf.getnframes())
            pcm_chunks.append(frames)
        if idx < len(valid) - 1 and pause_ms > 0 and base_params is not None:
            ch, sw, sr = base_params
            silence_frames = int(sr * pause_ms / 1000)
            pcm_chunks.append(b"\x00" * (silence_frames * ch * sw))

    assert base_params is not None
    ch, sw, sr = base_params
    with wave.open(out_buf, "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(sw)
        wf.setframerate(sr)
        wf.writeframes(b"".join(pcm_chunks))
    return out_buf.getvalue()


# =============================================================================
# 1. TTS 合成提供方抽象层（CosyVoice / macOS 本地兜底 / Mock）
# =============================================================================
class BaseK12TTS(ABC):
    """k12_tutor 语音合成底层提供方抽象基类。"""

    provider_name: str = "base"
    model_name: str = ""

    @abstractmethod
    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "mp3",
    ) -> tuple[bytes, str]:
        """将单段文本合成为音频字节流，返回 `(audio_bytes, actual_fmt)`。"""


class MockK12TTS(BaseK12TTS):
    """离线单测与零费用演示专用 Mock TTS（返回合法 WAV，支持记录调用次数验证缓存命中）。"""

    provider_name = "mock"
    model_name = "mock-wav-v1"

    def __init__(self, *, fail_on_substring: str | None = None) -> None:
        self.call_count: int = 0
        self.calls: list[dict[str, Any]] = []
        self.fail_on_substring = fail_on_substring

    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "mp3",
    ) -> tuple[bytes, str]:
        self.call_count += 1
        self.calls.append({"text": text, "voice": voice, "rate": rate, "fmt": fmt})
        if self.fail_on_substring and self.fail_on_substring in text:
            raise RuntimeError(f"MockK12TTS simulated failure for text={text!r}")
        dur = estimate_duration_ms(text, rate=rate)
        # 在离线 Mock 模式下返回极小合法 WAV（将时长钳制在 300~1500ms 避免单测磁盘膨胀）
        actual_dur = min(max(300, dur // 3), 1500)
        return make_silence_wav_bytes(actual_dur), "wav"


class MacOSSayFallbackTTS(BaseK12TTS):
    """macOS 本机离线兜底 TTS（依赖系统自带 `/usr/bin/say` + `/usr/bin/afconvert`）。"""

    provider_name = "macos_say"
    model_name = "macos-system"

    @classmethod
    def is_available(cls) -> bool:
        return shutil.which("say") is not None and shutil.which("afconvert") is not None

    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "wav",
    ) -> tuple[bytes, str]:
        if not self.is_available():
            raise RuntimeError("当前环境未检测到 macOS `/usr/bin/say` 或 `/usr/bin/afconvert`。")

        sys_voice = _MACOS_VOICE_MAP.get(voice, "Samantha")
        wpm = max(90, min(320, int(round(175 * float(rate)))))
        with tempfile.TemporaryDirectory(prefix="k12_say_") as tmp_dir:
            aiff_path = Path(tmp_dir) / "out.aiff"
            wav_path = Path(tmp_dir) / "out.wav"
            cmd_say = ["say", "-v", sys_voice, "-r", str(wpm), "-o", str(aiff_path), text]
            res = subprocess.run(cmd_say, capture_output=True, text=True, timeout=30)
            if res.returncode != 0:
                # 若指定音色在当前系统未安装，退回系统默认音色重试一次
                res2 = subprocess.run(
                    ["say", "-r", str(wpm), "-o", str(aiff_path), text],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if res2.returncode != 0:
                    raise RuntimeError(f"macOS say 合成失败：{res2.stderr.strip()}")
            conv = subprocess.run(
                ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff_path), str(wav_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if conv.returncode != 0 or not wav_path.exists():
                raise RuntimeError(f"afconvert 转换 WAV 失败：{conv.stderr.strip()}")
            return wav_path.read_bytes(), "wav"


def resolve_gemini_api_key(explicit_key: str | None = None) -> str:
    """按优先级解析 Google AI Studio Gemini API Key（支持 `GEMINI_API_KEY` / `GOOGLE_API_KEY`）。"""
    load_dotenv(override=False)
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


class GeminiTTSProvider(BaseK12TTS):
    """Google Gemini 原生语音合成引擎（免费层可用，默认 `gemini-3.8-flash-lite-tts`，原生中英双语 WAV）。"""

    provider_name = "gemini_tts"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        fallback_model: str | None = None,
        timeout_sec: float = 25.0,
        http_post: Any | None = None,
    ) -> None:
        self.api_key = resolve_gemini_api_key(api_key)
        if not self.api_key:
            raise ValueError("未检测到 Gemini API Key：请在 .env 中配置 GEMINI_API_KEY。")
        self.model_name = (model or os.getenv("GEMINI_TTS_MODEL") or DEFAULT_GEMINI_TTS_MODEL).strip()
        self.fallback_model = (
            fallback_model
            if fallback_model is not None
            else (os.getenv("GEMINI_TTS_FALLBACK_MODEL") or FALLBACK_GEMINI_TTS_MODEL).strip()
        )
        self.timeout_sec = float(timeout_sec)
        self._http_post = http_post

    @staticmethod
    def _build_prompt(text: str, *, rate: float, voice: str = "") -> str:
        clean = normalize_tts_text(text)
        style_dir = GEMINI_TTS_STYLE_PROMPTS.get((voice or "").strip())
        if style_dir:
            return f"{style_dir}\n{clean}"
        if rate <= 0.8:
            return f"Read the following text slowly and clearly for primary school students:\n{clean}"
        if rate >= 1.15:
            return f"Read the following text in a lively, brisk tone:\n{clean}"
        return f"Read the following text naturally and clearly:\n{clean}"

    @staticmethod
    def _parse_sample_rate(mime_type: str, default: int = 24000) -> int:
        m = re.search(r"rate=(\d+)", mime_type or "")
        if m:
            try:
                return max(8000, min(96000, int(m.group(1))))
            except ValueError:
                pass
        return default

    def _call_model(self, model_name: str, text: str, *, voice: str, rate: float) -> tuple[bytes, str]:
        import httpx

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        resolved_voice = resolve_gemini_tts_voice(voice)
        payload = {
            "contents": [{"parts": [{"text": self._build_prompt(text, rate=rate, voice=voice)}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": resolved_voice},
                    }
                },
            },
        }
        post_fn = self._http_post or httpx.post
        resp = post_fn(
            url,
            params={"key": self.api_key},
            json=payload,
            timeout=self.timeout_sec,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini TTS ({model_name}) HTTP {resp.status_code}: {resp.text[:240]}")

        data = resp.json()
        candidates = data.get("candidates") or []
        parts = (((candidates[0] if candidates else {}) or {}).get("content") or {}).get("parts") or []
        inline: dict[str, Any] = {}
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("inlineData"), dict):
                inline = part["inlineData"]
                break
        b64_data = str(inline.get("data") or "").strip()
        if not b64_data:
            raise RuntimeError(f"Gemini TTS ({model_name}) 未返回音频数据：{str(data)[:200]}")

        raw = base64.b64decode(b64_data)
        if not raw:
            raise RuntimeError(f"Gemini TTS ({model_name}) 返回空音频字节。")
        mime = str(inline.get("mimeType") or "").lower()
        if raw[:4] == b"RIFF":
            return repair_streaming_wav_header(raw), "wav"
        if "mpeg" in mime or "mp3" in mime:
            return raw, "mp3"
        sr = self._parse_sample_rate(mime, default=24000)
        return pcm_to_wav_bytes(raw, sample_rate=sr), "wav"

    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "wav",
    ) -> tuple[bytes, str]:
        try:
            return self._call_model(self.model_name, text, voice=voice, rate=rate)
        except Exception as primary_exc:
            if self.fallback_model and self.fallback_model != self.model_name:
                # 仅在非明显鉴权/限流错误或模型临时不可用时尝试次级 Gemini TTS 模型
                err_low = str(primary_exc).lower()
                if "401" not in err_low and "403" not in err_low:
                    return self._call_model(self.fallback_model, text, voice=voice, rate=rate)
            raise


class FallbackTTSProvider(BaseK12TTS):
    """多云端 TTS 主备自动路由器（默认：Gemini TTS 免费优先 → 阿里云百炼 Qwen3-TTS 兜底）。

    内置 429 限流短冷却（默认 45 秒），批量听写/多幕配音触发 Gemini 免费层限流时自动直连百炼不卡顿，
    冷却结束后自动恢复探测免费 Gemini。
    """

    def __init__(
        self,
        providers: list[tuple[str, BaseK12TTS]],
        *,
        cooldown_sec: float = 45.0,
    ) -> None:
        if not providers:
            raise ValueError("FallbackTTSProvider 至少需要一个可用 TTS provider")
        self.providers = list(providers)
        self.cooldown_sec = max(0.0, float(cooldown_sec))
        self.provider_name = self.providers[0][1].provider_name
        self.model_name = self.providers[0][1].model_name
        self.last_used_provider: str = ""
        self.last_used_model: str = ""
        self.last_error: str = ""
        self.fallback_count: int = 0
        self._cooldown_until: dict[str, float] = {}
        self._lock = threading.RLock()

    @property
    def provider_names(self) -> list[str]:
        return [name for name, _ in self.providers]

    def describe(self) -> str:
        parts: list[str] = []
        for name, prov in self.providers:
            parts.append(f"{name}({prov.model_name})")
        return " → 兜底 ".join(parts)

    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "wav",
    ) -> tuple[bytes, str]:
        now = time.monotonic()
        errors: list[str] = []
        skipped_cooled: list[tuple[int, str, BaseK12TTS]] = []

        for idx, (name, prov) in enumerate(self.providers):
            with self._lock:
                cool_until = self._cooldown_until.get(name, 0.0)
            if cool_until > now and idx < len(self.providers) - 1:
                skipped_cooled.append((idx, name, prov))
                continue
            try:
                raw, actual_fmt = prov.synthesize_raw(text, voice=voice, rate=rate, fmt=fmt)
                with self._lock:
                    self.last_used_provider = name
                    self.last_used_model = prov.model_name
                    self._cooldown_until.pop(name, None)
                    if idx > 0:
                        self.fallback_count += 1
                return raw, actual_fmt
            except Exception as exc:
                msg = f"{name}: {exc}"
                errors.append(msg)
                low = str(exc).lower()
                with self._lock:
                    self.last_error = msg
                    if self.cooldown_sec > 0 and ("429" in low or "quota" in low or "resource_exhausted" in low):
                        self._cooldown_until[name] = time.monotonic() + self.cooldown_sec

        # 如果所有非冷却引擎都失败了，再给冷却中的引擎最后一次机会
        for idx, name, prov in skipped_cooled:
            try:
                raw, actual_fmt = prov.synthesize_raw(text, voice=voice, rate=rate, fmt=fmt)
                with self._lock:
                    self.last_used_provider = name
                    self.last_used_model = prov.model_name
                    self._cooldown_until.pop(name, None)
                return raw, actual_fmt
            except Exception as exc:
                errors.append(f"{name}: {exc}")

        raise RuntimeError("所有云端 TTS 引擎均合成失败：" + " | ".join(errors))


def is_live_tts_provider(provider: BaseK12TTS | None) -> bool:
    """判断当前 TTS 主引擎是否为真实云端引擎（Gemini TTS / 百炼 TTS / 主备路由）。"""
    return isinstance(provider, (GeminiTTSProvider, DashScopeCosyVoiceTTS, FallbackTTSProvider))


def describe_tts_provider(provider: BaseK12TTS | None) -> str:
    """返回面向 Web 顶部状态栏的简洁中文 TTS 引擎描述。"""
    if isinstance(provider, FallbackTTSProvider):
        return f"智能语音：{provider.describe()}"
    if isinstance(provider, GeminiTTSProvider):
        return f"Gemini 免费配音（{provider.model_name}）"
    if isinstance(provider, DashScopeCosyVoiceTTS):
        return f"阿里云百炼（{provider.model_name}）"
    if provider is not None:
        return f"离线模式（{provider.provider_name}）"
    return "未启用 TTS"


def resolve_dashscope_api_key(explicit_key: str | None = None) -> str:
    """按优先级解析阿里云百炼 DashScope API Key（支持自动复用百炼 EDU_EMBED_API_KEY）。"""
    load_dotenv(override=False)
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    direct = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    if direct:
        return direct
    embed_url = (os.getenv("EDU_EMBED_BASE_URL") or "").lower()
    embed_key = (os.getenv("EDU_EMBED_API_KEY") or "").strip()
    if embed_key and "dashscope" in embed_url:
        return embed_key
    return ""


class DashScopeCosyVoiceTTS(BaseK12TTS):
    """阿里云百炼语音合成引擎（同时支持 `qwen3-tts-flash` HTTPS 直连 [默认] 与 `cosyvoice-*` WebSocket）。"""

    provider_name = "dashscope_tts"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_millis: int = 30000,
    ) -> None:
        self.api_key = resolve_dashscope_api_key(api_key)
        if not self.api_key:
            raise ValueError(
                "未检测到阿里云百炼 API Key：请在 .env 中配置 DASHSCOPE_API_KEY"
                "（或将百炼 Key 配到 EDU_EMBED_API_KEY 且 EDU_EMBED_BASE_URL 指向 dashscope）。"
            )
        self.model_name = (model or os.getenv("DASHSCOPE_TTS_MODEL") or DEFAULT_TTS_MODEL).strip()
        self.timeout_millis = int(timeout_millis)

    def _synthesize_qwen_http(self, text: str, *, voice: str) -> tuple[bytes, str]:
        import dashscope
        import httpx

        dashscope.api_key = self.api_key
        resolved_voice = resolve_cosyvoice_voice(voice, model=self.model_name)
        resp = dashscope.MultiModalConversation.call(
            model=self.model_name,
            text=text,
            voice=resolved_voice,
            language_type="Auto",
        )
        if getattr(resp, "status_code", 0) != 200:
            raise RuntimeError(
                f"百炼 {self.model_name} 合成失败：status={getattr(resp, 'status_code', None)} "
                f"code={getattr(resp, 'code', '')} msg={getattr(resp, 'message', '')}"
            )
        output = getattr(resp, "output", None) or {}
        audio_info = output.get("audio") if isinstance(output, dict) else None
        audio_url = (audio_info or {}).get("url") if isinstance(audio_info, dict) else None
        if not audio_url:
            raise RuntimeError(f"百炼 {self.model_name} 未返回音频下载链接：{output}")

        timeout_sec = max(5.0, self.timeout_millis / 1000.0)
        dl = httpx.get(audio_url, timeout=timeout_sec, follow_redirects=True)
        dl.raise_for_status()
        raw = dl.content
        if not raw:
            raise RuntimeError(f"下载百炼音频为空：{audio_url}")
        actual_fmt = "wav" if raw[:4] == b"RIFF" else "mp3"
        if actual_fmt == "wav":
            raw = repair_streaming_wav_header(raw)
        return raw, actual_fmt

    def _synthesize_cosyvoice_ws(
        self,
        text: str,
        *,
        voice: str,
        rate: float,
        fmt: str,
    ) -> tuple[bytes, str]:
        import dashscope
        from dashscope.audio.tts_v2 import AudioFormat, SpeechSynthesizer

        dashscope.api_key = self.api_key
        resolved_voice = resolve_cosyvoice_voice(voice, model=self.model_name)
        low_fmt = (fmt or "mp3").lower().lstrip(".")
        if low_fmt == "wav":
            audio_fmt = AudioFormat.WAV_16000HZ_MONO_16BIT
            actual_fmt = "wav"
        else:
            audio_fmt = AudioFormat.MP3_22050HZ_MONO_256KBPS
            actual_fmt = "mp3"

        clamped_rate = max(0.5, min(2.0, float(rate)))
        synthesizer = SpeechSynthesizer(
            model=self.model_name,
            voice=resolved_voice,
            format=audio_fmt,
            speech_rate=clamped_rate,
        )
        audio_bytes = synthesizer.call(text, timeout_millis=self.timeout_millis)
        if not isinstance(audio_bytes, (bytes, bytearray)) or len(audio_bytes) == 0:
            raise RuntimeError(
                f"CosyVoice 未返回有效音频字节流（model={self.model_name}, voice={resolved_voice}）。"
            )
        return bytes(audio_bytes), actual_fmt

    def synthesize_raw(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "mp3",
    ) -> tuple[bytes, str]:
        if self.model_name.lower().startswith("qwen"):
            return self._synthesize_qwen_http(text, voice=voice)
        return self._synthesize_cosyvoice_ws(text, voice=voice, rate=rate, fmt=fmt)


# =============================================================================
# 2. L2 远端云盘缓存抽象层（飞书云盘 Drive / 内存测试实现 / 预留 OSS）
# =============================================================================
class RemoteAudioCacheBackend(ABC):
    """L2 云端音频缓存抽象接口（可插拔飞书云盘、阿里云 OSS 或单测内存后端）。"""

    remote_provider: str = "remote"

    @abstractmethod
    def list_remote_files(self, *, refresh: bool = False) -> dict[str, str]:
        """返回远端目录 `{filename: remote_token}` 映射。"""

    @abstractmethod
    def find_file_token(self, filename: str) -> str | None:
        """按文件名查询远端 token；不存在返回 None。"""

    @abstractmethod
    def upload_file(self, local_path: Path, filename: str) -> str:
        """上传本地音频至云端，返回 `remote_token`。"""

    @abstractmethod
    def download_file(self, remote_token: str, dest_path: Path) -> Path:
        """从云端拉取音频到本地 `dest_path`。"""


class InMemoryRemoteAudioCache(RemoteAudioCacheBackend):
    """单测专用内存 L2 云端缓存（0 网络开销，精确验证跨设备回拉与双写逻辑）。"""

    remote_provider = "memory_mock"

    def __init__(self, *, fail_upload: bool = False) -> None:
        self._lock = threading.RLock()
        self._files: dict[str, bytes] = {}
        self._name_to_token: dict[str, str] = {}
        self.fail_upload = fail_upload
        self.upload_count = 0
        self.download_count = 0

    def list_remote_files(self, *, refresh: bool = False) -> dict[str, str]:
        with self._lock:
            return dict(self._name_to_token)

    def find_file_token(self, filename: str) -> str | None:
        with self._lock:
            return self._name_to_token.get(filename)

    def upload_file(self, local_path: Path, filename: str) -> str:
        if self.fail_upload:
            raise RuntimeError("Simulated L2 remote upload failure")
        data = local_path.read_bytes()
        with self._lock:
            token = f"mem_tok_{len(self._name_to_token) + 1}_{filename}"
            self._name_to_token[filename] = token
            self._files[token] = data
            self.upload_count += 1
            return token

    def download_file(self, remote_token: str, dest_path: Path) -> Path:
        with self._lock:
            if remote_token not in self._files:
                raise FileNotFoundError(f"Remote token not found: {remote_token}")
            data = self._files[remote_token]
            self.download_count += 1
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(data)
        return dest_path


class FeishuDriveAudioCache(RemoteAudioCacheBackend):
    """基于飞书云盘（免费 100GB / 100万次月额度）的 L2 音频缓存后端。

    复用项目已有的轻量 `FeishuClient`（基于 `httpx`，零重型 SDK）：
    - 在飞书云盘建一个专属目录（如 `k12_audio_cache`），把自建应用加为「可编辑」；
    - 在 `.env` 中配置 `FEISHU_AUDIO_FOLDER_TOKEN=<folder_token>` 即可自动启用。
    """

    remote_provider = "feishu_drive"

    def __init__(
        self,
        folder_token: str | None = None,
        *,
        client: Any | None = None,
    ) -> None:
        load_dotenv(override=False)
        self.folder_token = (folder_token or os.getenv("FEISHU_AUDIO_FOLDER_TOKEN") or "").strip()
        if not self.folder_token:
            raise ValueError("未配置飞书音频云盘目录：请设置 FEISHU_AUDIO_FOLDER_TOKEN。")
        if client is None:
            from langgraph_py.doc_chunking.parsers.feishu_parser import FeishuClient

            self._client = FeishuClient()
            self._owns_client = True
        else:
            self._client = client
            self._owns_client = False
        self._lock = threading.RLock()
        self._index: dict[str, str] | None = None

    def close(self) -> None:
        if self._owns_client and hasattr(self._client, "close"):
            self._client.close()

    def list_remote_files(self, *, refresh: bool = False) -> dict[str, str]:
        with self._lock:
            if self._index is not None and not refresh:
                return dict(self._index)
            files = self._client.list_drive_folder_files(self.folder_token)
            mapping: dict[str, str] = {}
            for item in files:
                name = str(item.get("name") or "").strip()
                tok = str(item.get("token") or item.get("file_token") or "").strip()
                if name and tok:
                    mapping[name] = tok
            self._index = mapping
            return dict(mapping)

    def find_file_token(self, filename: str) -> str | None:
        idx = self.list_remote_files(refresh=False)
        tok = idx.get(filename)
        if tok:
            return tok
        # 若本地内存索引未命中，刷新一次远端列表以防另一台设备刚上传
        refreshed = self.list_remote_files(refresh=True)
        return refreshed.get(filename)

    def upload_file(self, local_path: Path, filename: str) -> str:
        # 避免云盘里重复上传同名文件
        existing = self.list_remote_files(refresh=False).get(filename)
        if existing:
            return existing
        data = self._client.upload_drive_file(
            local_path,
            self.folder_token,
            file_name=filename,
        )
        token = str(data.get("file_token") or data.get("token") or "").strip()
        if not token:
            raise RuntimeError(f"飞书云盘上传未返回 file_token：{data}")
        with self._lock:
            if self._index is None:
                self._index = {}
            self._index[filename] = token
        return token

    def download_file(self, remote_token: str, dest_path: Path) -> Path:
        return Path(self._client.download_drive_file(remote_token, dest_path))


# =============================================================================
# 3. 统一语音合成与二级缓存服务（K12TTSService）
# =============================================================================
class K12TTSService:
    """面向 K12 英语教学的一站式语音服务（L1 本地缓存 + L2 飞书云盘 + 自动降级 + 对话拼接）。"""

    def __init__(
        self,
        provider: BaseK12TTS,
        *,
        cache_dir: str | Path = DEFAULT_AUDIO_CACHE_DIR,
        store: K12StudyStore | None = None,
        remote_cache: RemoteAudioCacheBackend | None = None,
        fallback_provider: BaseK12TTS | None = None,
        async_remote_upload: bool = True,
    ) -> None:
        self.provider = provider
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.store = store
        self.remote_cache = remote_cache
        self.fallback_provider = fallback_provider
        self.async_remote_upload = async_remote_upload

        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="k12_tts_l2")
        self._pending_uploads: list[Future[Any]] = []
        self._closed = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.wait_for_uploads(timeout=10.0)
        self._executor.shutdown(wait=False)
        if self.remote_cache and hasattr(self.remote_cache, "close"):
            try:
                self.remote_cache.close()
            except Exception:
                pass

    def __enter__(self) -> "K12TTSService":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def wait_for_uploads(self, timeout: float = 10.0) -> None:
        """等待所有后台 L2 云端上传任务结束（便于测试或进程优雅退出）。"""
        with self._lock:
            futs = list(self._pending_uploads)
            self._pending_uploads.clear()
        for fut in futs:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass

    def _local_path_for(self, cache_key: str, fmt: str) -> Path:
        clean_fmt = (fmt or "mp3").lower().lstrip(".")
        sub = self.cache_dir / cache_key[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{cache_key}.{clean_fmt}"

    def _find_existing_local_file(self, cache_key: str, preferred_fmt: str) -> tuple[Path, str] | None:
        candidates = [preferred_fmt.lower().lstrip("."), "mp3", "wav", "m4a"]
        seen: set[str] = set()
        for ext in candidates:
            if not ext or ext in seen:
                continue
            seen.add(ext)
            p = self.cache_dir / cache_key[:2] / f"{cache_key}.{ext}"
            if p.exists() and p.is_file() and p.stat().st_size > 0:
                return p, ext
        return None

    def _schedule_remote_upload(self, cache_key: str, local_path: Path, filename: str) -> str:
        if self.remote_cache is None:
            return ""

        def _do_upload() -> str:
            assert self.remote_cache is not None
            try:
                token = self.remote_cache.upload_file(local_path, filename)
                if token and self.store is not None:
                    self.store.update_audio_remote_token(
                        cache_key,
                        remote_token=token,
                        remote_provider=self.remote_cache.remote_provider,
                    )
                return token
            except Exception:
                # L2 备份失败绝不中断本地播放体验
                return ""

        if not self.async_remote_upload:
            return _do_upload()

        with self._lock:
            fut = self._executor.submit(_do_upload)
            self._pending_uploads.append(fut)
            # 清理已完成任务引用
            self._pending_uploads = [f for f in self._pending_uploads if not f.done()]
        return ""

    def synthesize(
        self,
        text: str,
        *,
        voice: str = "teacher_bilingual",
        rate: float = 1.0,
        fmt: str = "mp3",
        repeat: int = 1,
        repeat_pause_ms: int = 1200,
    ) -> AudioAsset:
        """合成单段英语/双语教学音频（自动走 L1 本地 -> L2 云盘 -> 主引擎 -> 降级兜底）。"""
        norm_text = normalize_tts_text(text)
        if not norm_text:
            raise ValueError("待合成文本不能为空。")

        repeat = max(1, min(3, int(repeat)))
        # 当需要自动播两遍且希望精确插入静音间隔时，优先使用 wav 以便纯标准库拼接
        target_fmt = "wav" if repeat > 1 else (fmt or "mp3").lower().lstrip(".")
        cache_key = compute_audio_cache_key(
            norm_text,
            provider=self.provider.provider_name,
            model=self.provider.model_name,
            voice=voice,
            rate=rate,
            fmt=target_fmt,
            repeat=repeat,
        )
        char_count = len(norm_text)

        # 1) 查 L1 本地磁盘缓存
        hit_local = self._find_existing_local_file(cache_key, target_fmt)
        if hit_local is not None:
            local_path, actual_fmt = hit_local
            meta = self.store.get_audio_cache(cache_key) if self.store else None
            if self.store:
                self.store.record_audio_cache_hit(cache_key)
            raw_size = local_path.stat().st_size
            dur = int(meta["duration_ms"]) if meta and meta.get("duration_ms") else estimate_duration_ms(
                norm_text,
                rate=rate,
                wav_bytes=local_path.read_bytes() if actual_fmt == "wav" else None,
            )
            return AudioAsset(
                cache_key=cache_key,
                text=norm_text,
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                voice=voice,
                rate=float(rate),
                fmt=actual_fmt,
                mime_type=mime_type_for_format(actual_fmt),
                file_path=str(local_path),
                file_size=raw_size,
                duration_ms=dur,
                char_count=char_count,
                cached=True,
                cache_layer="l1",
                remote_token=str(meta.get("remote_token", "")) if meta else "",
            )

        # 2) L1 未命中 -> 查 L2 远端云盘（换电脑/清空本地后自动回拉，0 TTS 费用）
        if self.remote_cache is not None:
            meta = self.store.get_audio_cache(cache_key) if self.store else None
            remote_token = str(meta.get("remote_token", "")) if meta else ""
            pulled_fmt = str(meta.get("fmt", target_fmt)) if meta else target_fmt
            if not remote_token:
                for cand_fmt in dict.fromkeys([target_fmt, "mp3", "wav"]):
                    cand_name = f"{cache_key}.{cand_fmt}"
                    try:
                        found = self.remote_cache.find_file_token(cand_name)
                    except Exception:
                        found = None
                    if found:
                        remote_token = found
                        pulled_fmt = cand_fmt
                        break

            if remote_token:
                dest_path = self._local_path_for(cache_key, pulled_fmt)
                try:
                    self.remote_cache.download_file(remote_token, dest_path)
                    if dest_path.exists() and dest_path.stat().st_size > 0:
                        raw_bytes = dest_path.read_bytes()
                        dur = estimate_duration_ms(
                            norm_text,
                            rate=rate,
                            wav_bytes=raw_bytes if pulled_fmt == "wav" else None,
                        )
                        if self.store:
                            self.store.upsert_audio_cache(
                                cache_key=cache_key,
                                provider=self.provider.provider_name,
                                model=self.provider.model_name,
                                voice=voice,
                                rate=rate,
                                fmt=pulled_fmt,
                                text=norm_text,
                                char_count=char_count,
                                file_path=str(dest_path),
                                file_size=len(raw_bytes),
                                duration_ms=dur,
                                remote_token=remote_token,
                                remote_provider=self.remote_cache.remote_provider,
                            )
                            self.store.record_audio_cache_hit(cache_key)
                        return AudioAsset(
                            cache_key=cache_key,
                            text=norm_text,
                            provider=self.provider.provider_name,
                            model=self.provider.model_name,
                            voice=voice,
                            rate=float(rate),
                            fmt=pulled_fmt,
                            mime_type=mime_type_for_format(pulled_fmt),
                            file_path=str(dest_path),
                            file_size=len(raw_bytes),
                            duration_ms=dur,
                            char_count=char_count,
                            cached=True,
                            cache_layer="l2",
                            remote_token=remote_token,
                        )
                except Exception:
                    # 云盘拉取异常时优雅降级为本地重新合成
                    pass

        # 3) 调主 TTS 合成（失败时自动切降级兜底引擎）
        used_provider = self.provider
        cache_layer = "synthesized"
        try:
            raw_bytes, actual_fmt = self.provider.synthesize_raw(
                norm_text,
                voice=voice,
                rate=rate,
                fmt=target_fmt,
            )
        except Exception:
            if self.fallback_provider is None:
                raise
            used_provider = self.fallback_provider
            cache_layer = "fallback"
            raw_bytes, actual_fmt = self.fallback_provider.synthesize_raw(
                norm_text,
                voice=voice,
                rate=rate,
                fmt="wav",
            )

        # 若为听写重复播报模式且格式为 WAV，直接用标准库精确拼接静音重复（不重复调 API）
        if repeat > 1 and actual_fmt == "wav":
            raw_bytes = concat_wav_segments([(raw_bytes, repeat_pause_ms) for _ in range(repeat)])

        local_path = self._local_path_for(cache_key, actual_fmt)
        local_path.write_bytes(raw_bytes)
        dur = estimate_duration_ms(
            norm_text,
            rate=rate,
            wav_bytes=raw_bytes if actual_fmt == "wav" else None,
        )
        if repeat > 1 and actual_fmt != "wav":
            dur = dur * repeat + repeat_pause_ms * (repeat - 1)

        actual_provider_name = (
            used_provider.last_used_provider
            if isinstance(used_provider, FallbackTTSProvider) and used_provider.last_used_provider
            else used_provider.provider_name
        )
        actual_model_name = (
            used_provider.last_used_model
            if isinstance(used_provider, FallbackTTSProvider) and used_provider.last_used_model
            else used_provider.model_name
        )

        if self.store:
            self.store.upsert_audio_cache(
                cache_key=cache_key,
                provider=actual_provider_name,
                model=actual_model_name,
                voice=voice,
                rate=rate,
                fmt=actual_fmt,
                text=norm_text,
                char_count=char_count,
                file_path=str(local_path),
                file_size=len(raw_bytes),
                duration_ms=dur,
            )

        # 仅对主引擎产物执行 L2 云盘备份（避免把本机机械降级音污染云端）
        remote_tok = ""
        if cache_layer == "synthesized" and self.remote_cache is not None:
            remote_tok = self._schedule_remote_upload(
                cache_key,
                local_path,
                f"{cache_key}.{actual_fmt}",
            )

        return AudioAsset(
            cache_key=cache_key,
            text=norm_text,
            provider=actual_provider_name,
            model=actual_model_name,
            voice=voice,
            rate=float(rate),
            fmt=actual_fmt,
            mime_type=mime_type_for_format(actual_fmt),
            file_path=str(local_path),
            file_size=len(raw_bytes),
            duration_ms=dur,
            char_count=char_count,
            cached=False,
            cache_layer=cache_layer,
            remote_token=remote_tok,
        )

    def synthesize_dialogue(
        self,
        turns: list[DialogueTurn],
        *,
        rate: float = 1.0,
        fmt: str = "mp3",
        merge_wav: bool = False,
    ) -> DialogueAudioBundle:
        """合成多角色课文对话：返回每句独立 AudioAsset（支持逐句点读/高亮/静音配音）及可选整段合并 WAV。"""
        if not turns:
            return DialogueAudioBundle()

        resolved_turns: list[DialogueTurn] = []
        items: list[AudioAsset] = []
        turn_fmt = "wav" if merge_wav else fmt

        for turn in turns:
            voice = turn.voice.strip() if turn.voice else infer_voice_for_speaker(turn.speaker)
            resolved = turn.model_copy(update={"voice": voice})
            resolved_turns.append(resolved)
            asset = self.synthesize(
                resolved.text,
                voice=voice,
                rate=rate,
                fmt=turn_fmt,
            )
            items.append(asset)

        total_dur = sum(a.duration_ms for a in items) + sum(t.pause_after_ms for t in resolved_turns[:-1])
        merged_asset: AudioAsset | None = None

        if merge_wav and items and all(a.fmt == "wav" for a in items):
            merged_script = "\n".join(f"{t.speaker}({t.voice}): {t.text}" for t in resolved_turns)
            merged_key = compute_audio_cache_key(
                merged_script,
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                voice="dialogue_merged",
                rate=rate,
                fmt="wav",
            )
            merged_path = self._local_path_for(merged_key, "wav")
            if merged_path.exists() and merged_path.stat().st_size > 0:
                merged_bytes = merged_path.read_bytes()
                was_cached = True
                layer = "l1"
            else:
                segs = [
                    (Path(asset.file_path).read_bytes(), turn.pause_after_ms)
                    for asset, turn in zip(items, resolved_turns, strict=True)
                ]
                merged_bytes = concat_wav_segments(segs)
                merged_path.write_bytes(merged_bytes)
                was_cached = False
                layer = "synthesized"

            merged_dur = estimate_duration_ms(merged_script, rate=rate, wav_bytes=merged_bytes)
            merged_asset = AudioAsset(
                cache_key=merged_key,
                text=merged_script,
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                voice="dialogue_merged",
                rate=float(rate),
                fmt="wav",
                mime_type="audio/wav",
                file_path=str(merged_path),
                file_size=len(merged_bytes),
                duration_ms=merged_dur,
                char_count=sum(a.char_count for a in items),
                cached=was_cached,
                cache_layer=layer,
            )

        return DialogueAudioBundle(
            turns=resolved_turns,
            items=items,
            merged_audio=merged_asset,
            total_duration_ms=total_dur,
        )

    def get_cached_audio_path(self, cache_key: str) -> tuple[Path, str] | None:
        """按 `cache_key` 获取本地音频文件路径；若 L1 缺失但 L2 云盘存在则自动回拉。"""
        clean_key = re.sub(r"[^a-fA-F0-9_-]", "", (cache_key or "").strip())
        if not clean_key:
            return None

        hit = self._find_existing_local_file(clean_key, "mp3")
        if hit is not None:
            return hit

        if self.remote_cache is None:
            return None

        meta = self.store.get_audio_cache(clean_key) if self.store else None
        tok = str(meta.get("remote_token", "")) if meta else ""
        fmt = str(meta.get("fmt", "mp3")) if meta else "mp3"
        if not tok:
            for cand_fmt in ("mp3", "wav", "m4a"):
                found = self.remote_cache.find_file_token(f"{clean_key}.{cand_fmt}")
                if found:
                    tok = found
                    fmt = cand_fmt
                    break
        if not tok:
            return None

        dest = self._local_path_for(clean_key, fmt)
        try:
            self.remote_cache.download_file(tok, dest)
            if dest.exists() and dest.stat().st_size > 0:
                return dest, fmt
        except Exception:
            return None
        return None

    def get_stats(self) -> AudioCacheStats:
        """返回音频缓存命中统计与估算 TTS 费用。"""
        if self.store is not None:
            raw = self.store.get_audio_cache_stats()
        else:
            files = [p for p in self.cache_dir.rglob("*") if p.is_file()]
            raw = {
                "total_entries": len(files),
                "total_chars": 0,
                "total_hits": 0,
                "total_bytes": sum(p.stat().st_size for p in files),
                "synced_remote_count": 0,
            }
        est_rmb = round(raw["total_chars"] / 10000.0 * ESTIMATED_RMB_PER_10K_CHARS, 4)
        return AudioCacheStats(
            total_entries=raw["total_entries"],
            total_chars=raw["total_chars"],
            total_hits=raw["total_hits"],
            total_bytes=raw["total_bytes"],
            synced_remote_count=raw["synced_remote_count"],
            estimated_cost_rmb=est_rmb,
            remote_enabled=self.remote_cache is not None,
            remote_provider=self.remote_cache.remote_provider if self.remote_cache else "",
        )

    def sync_remote(self) -> AudioSyncReport:
        """执行 L1 本地磁盘 <-> L2 远端云盘的双向增量同步（上传未同步文件 + 回拉本地缺失文件）。"""
        if self.remote_cache is None:
            return AudioSyncReport(remote_provider="disabled")

        report = AudioSyncReport(remote_provider=self.remote_cache.remote_provider)
        remote_files = self.remote_cache.list_remote_files(refresh=True)

        # 1) 上传本地已有但云端没有的音频
        for local_file in sorted(self.cache_dir.rglob("*")):
            if not local_file.is_file() or local_file.suffix.lower() not in (".mp3", ".wav", ".m4a"):
                continue
            fname = local_file.name
            ckey = local_file.stem
            if fname in remote_files:
                if self.store:
                    self.store.update_audio_remote_token(
                        ckey,
                        remote_token=remote_files[fname],
                        remote_provider=self.remote_cache.remote_provider,
                    )
                report.skipped += 1
                continue
            try:
                tok = self.remote_cache.upload_file(local_file, fname)
                if self.store:
                    self.store.update_audio_remote_token(
                        ckey,
                        remote_token=tok,
                        remote_provider=self.remote_cache.remote_provider,
                    )
                report.uploaded += 1
            except Exception as exc:
                report.failed.append(f"upload {fname}: {exc}")

        # 2) 回拉云端已有但本地缺失的音频
        for fname, tok in remote_files.items():
            ext = Path(fname).suffix.lower().lstrip(".")
            ckey = Path(fname).stem
            if ext not in ("mp3", "wav", "m4a") or len(ckey) < 8:
                continue
            dest = self._local_path_for(ckey, ext)
            if dest.exists() and dest.stat().st_size > 0:
                continue
            try:
                self.remote_cache.download_file(tok, dest)
                report.downloaded += 1
            except Exception as exc:
                report.failed.append(f"download {fname}: {exc}")

        return report


def build_default_tts(
    *,
    use_env_tts: bool = False,
    use_feishu_cache: bool = True,
    cache_dir: str | Path = DEFAULT_AUDIO_CACHE_DIR,
    store: K12StudyStore | None = None,
    model: str | None = None,
    prefer_gemini: bool | None = None,
) -> K12TTSService:
    """按运行模式构造默认 `K12TTSService`。

    - `use_env_tts=False`：离线 Mock/本机兜底（0 API 费用，供单测和离线预览）；
    - `use_env_tts=True`：自动装配三级云端语音路由：
      默认 **Gemini TTS 免费优先（`gemini-3.8-flash-lite-tts`）→ 阿里云百炼兜底（`qwen3-tts-flash`）→ macOS 本地兜底**；
      可通过 `.env` 的 `K12_TTS_PRIMARY=bailian` 反转优先顺序。
    """
    load_dotenv(override=False)
    fallback: BaseK12TTS | None = MacOSSayFallbackTTS() if MacOSSayFallbackTTS.is_available() else MockK12TTS()

    provider: BaseK12TTS
    if use_env_tts:
        region = (os.getenv("K12_DEPLOY_REGION") or "global").strip().lower()
        allow_gemini_cn = (os.getenv("K12_ALLOW_GEMINI_IN_CN") or "false").strip().lower() in ("1", "true", "yes")
        primary_env = (os.getenv("K12_TTS_PRIMARY") or ("bailian" if region == "cn" else "gemini")).strip().lower()
        use_gemini_first = (primary_env not in ("bailian", "dashscope", "qwen")) if prefer_gemini is None else prefer_gemini
        cloud_providers: list[tuple[str, BaseK12TTS]] = []

        gemini_key = resolve_gemini_api_key()
        dashscope_key = resolve_dashscope_api_key()

        gemini_prov: BaseK12TTS | None = (
            GeminiTTSProvider(api_key=gemini_key, model=model if (model and "gemini" in model.lower()) else None)
            if (gemini_key and (region != "cn" or allow_gemini_cn))
            else None
        )
        dashscope_prov: BaseK12TTS | None = (
            DashScopeCosyVoiceTTS(api_key=dashscope_key, model=model if (model and "gemini" not in model.lower()) else None)
            if dashscope_key
            else None
        )

        if use_gemini_first:
            if gemini_prov is not None:
                cloud_providers.append(("gemini", gemini_prov))
            if dashscope_prov is not None:
                cloud_providers.append(("dashscope", dashscope_prov))
        else:
            if dashscope_prov is not None:
                cloud_providers.append(("dashscope", dashscope_prov))
            if gemini_prov is not None:
                cloud_providers.append(("gemini", gemini_prov))

        if len(cloud_providers) >= 2:
            provider = FallbackTTSProvider(cloud_providers)
        elif len(cloud_providers) == 1:
            provider = cloud_providers[0][1]
        else:
            provider = MockK12TTS()
    else:
        provider = MockK12TTS()

    remote_cache: RemoteAudioCacheBackend | None = None
    if use_feishu_cache and (os.getenv("FEISHU_AUDIO_FOLDER_TOKEN") or "").strip():
        try:
            remote_cache = FeishuDriveAudioCache()
        except Exception:
            remote_cache = None

    return K12TTSService(
        provider=provider,
        cache_dir=cache_dir,
        store=store,
        remote_cache=remote_cache,
        fallback_provider=fallback,
    )


def _cli() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="k12_tutor 英语 TTS 与 L1/L2 缓存快速试听工具")
    parser.add_argument("--text", default="Hello! I'm Sarah. Nice to meet you!", help="待合成文本")
    parser.add_argument("--voice", default="teacher_bilingual", help="教学角色或 CosyVoice 音色 ID")
    parser.add_argument("--rate", type=float, default=1.0, help="语速（0.75 慢速 / 1.0 原速）")
    parser.add_argument("--fmt", default="mp3", help="音频格式：mp3 | wav")
    parser.add_argument("--live", action="store_true", help="调用阿里云百炼 CosyVoice 真机合成（默认离线 Mock）")
    parser.add_argument("--sync", action="store_true", help="执行本地与飞书云盘双向增量同步")
    args = parser.parse_args()

    with K12StudyStore() as st, build_default_tts(use_env_tts=args.live, store=st) as tts:
        if args.sync:
            rep = tts.sync_remote()
            print(rep.model_dump_json(indent=2))
            return
        asset = tts.synthesize(args.text, voice=args.voice, rate=args.rate, fmt=args.fmt)
        tts.wait_for_uploads()
        print(asset.model_dump_json(indent=2))
        print("Stats:", tts.get_stats().model_dump_json())


if __name__ == "__main__":
    _cli()
