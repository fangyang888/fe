"""V1 里程碑离线单测（0 API 费用）：数学/英语统一动画分镜、数学防错验算、WAV 30fps 口型包络与 SRT 字幕。"""

from __future__ import annotations

import io
import math
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.video import (
    StoryboardGenerator,
    VideoAspectRatio,
    VideoLayout,
    extract_wav_lip_envelope,
    render_srt,
)


def _make_tone_then_silence_wav(*, sr: int = 16000) -> bytes:
    """生成前 0.5 秒响亮正弦波 + 后 0.5 秒静音的测试 WAV，验证 RMS 口型包络精确度。"""
    buf = io.BytesIO()
    samples: list[int] = []
    half = sr // 2
    for i in range(half):
        val = int(20000 * math.sin(2.0 * math.pi * 440.0 * i / sr))
        samples.append(val)
    samples.extend([0] * half)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


class TestV1VideoStoryboard(unittest.TestCase):
    def test_math_storyboards_verified_and_srt_valid(self) -> None:
        gen = StoryboardGenerator()
        for topic, expected_action in [
            ("08_分数加减法", "fraction_pie_cut"),
            ("18_平面图形与周长", "rect_perimeter_trace"),
            ("02_加法和减法", "vertical_calc_step"),
            ("16_时间与时刻", "formula_steps"),
        ]:
            sb = gen.generate_math_storyboard(topic=topic, grade=3, semester="上册")
            self.assertEqual(sb.layout, VideoLayout.MATH_BOARD)
            self.assertTrue(sb.math_verified)
            self.assertGreaterEqual(len(sb.scenes), 2)
            self.assertGreater(sb.total_duration_ms, 0)
            all_actions = [a.action_type for sc in sb.scenes for a in sc.board_actions]
            self.assertIn(expected_action, all_actions)
            for sc in sb.scenes:
                self.assertGreater(len(sc.lip_envelope), 0)
                for a in sc.board_actions:
                    self.assertGreaterEqual(a.start_f, 0.0)
                    self.assertLessEqual(a.start_f, a.end_f)
                    self.assertLessEqual(a.end_f, 1.0)
            self.assertIn("00:00:00,000 -->", sb.srt_subtitles)

    def test_english_theater_storyboard_multi_puppets_and_phonics(self) -> None:
        gen = StoryboardGenerator()
        sb = gen.generate_english_storyboard(
            grade=3,
            semester="上册",
            unit_hint="Unit 1",
            aspect_ratio=VideoAspectRatio.PORTRAIT_9_16,
            max_words=3,
        )
        self.assertEqual(sb.layout, VideoLayout.ENGLISH_THEATER)
        self.assertEqual(sb.aspect_ratio, VideoAspectRatio.PORTRAIT_9_16)
        self.assertGreaterEqual(len(sb.scenes), 7)

        action_types = {a.action_type for sc in sb.scenes for a in sc.board_actions}
        self.assertIn("word_card_pop", action_types)
        self.assertIn("phonics_split", action_types)
        self.assertIn("dialogue_bubble", action_types)
        self.assertIn("chant_banner", action_types)

        # 对话幕包含双人纸偶且恰好 1 人为 active_speaker
        dialogue_scenes = [
            sc for sc in sb.scenes if any(a.action_type == "dialogue_bubble" for a in sc.board_actions)
        ]
        self.assertGreaterEqual(len(dialogue_scenes), 3)
        for dsc in dialogue_scenes:
            self.assertEqual(len(dsc.avatars), 2)
            self.assertEqual(sum(1 for av in dsc.avatars if av.active_speaker), 1)

        # 双语字幕（英文主字幕 + 中文辅助字幕）
        self.assertIn("-->", sb.srt_subtitles)
        self.assertTrue(any(sc.checkpoint and sc.checkpoint.checkpoint_type == "dubbing" for sc in sb.scenes))

    def test_wav_rms_lip_envelope_accuracy(self) -> None:
        wav_bytes = _make_tone_then_silence_wav(sr=16000)
        env = extract_wav_lip_envelope(wav_bytes, fps=30)
        self.assertGreaterEqual(len(env), 28)
        first_half_avg = sum(env[:12]) / 12
        second_half_avg = sum(env[-12:]) / 12
        self.assertGreater(first_half_avg, 0.8)
        self.assertLess(second_half_avg, 0.05)

    def test_bind_audio_caches_and_updates_monotonic_timings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            audio_dir = Path(tmp) / "audio"
            mock_provider = MockK12TTS()
            with K12StudyStore(db_path) as store, K12TTSService(
                mock_provider,
                cache_dir=audio_dir,
                store=store,
                async_remote_upload=False,
            ) as tts:
                gen = StoryboardGenerator(store=store, tts=tts)
                sb = gen.generate_math_storyboard(topic="08_分数加减法", bind_tts=True)
                first_calls = mock_provider.call_count
                self.assertEqual(first_calls, len(sb.scenes))

                timings = sb.scene_timings()
                prev_end = -1
                for sc, tm in zip(sb.scenes, timings, strict=True):
                    self.assertTrue(sc.audio_url.startswith("/api/audio/"))
                    self.assertTrue(Path(sc.audio_file_path).exists())
                    self.assertGreater(int(tm["start_ms"]), prev_end)
                    self.assertGreater(int(tm["end_ms"]), int(tm["start_ms"]))
                    prev_end = int(tm["end_ms"])

                # 再次绑定同一分镜 -> 100% 命中 L1 音频缓存，0 次新增 TTS 调用！
                sb2 = gen.bind_audio(sb, tts)
                self.assertEqual(mock_provider.call_count, first_calls)
                self.assertEqual(render_srt(sb2), sb.srt_subtitles)


if __name__ == "__main__":
    unittest.main()
