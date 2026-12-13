"""E6 单元测试：三级 TTS 引擎升级（Gemini TTS 免费优先 → 阿里云百炼兜底 → macOS 离线兜底 + 429 冷却 + L1/L2 缓存）。"""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import wave

from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import (
    DEFAULT_GEMINI_TTS_MODEL,
    BaseK12TTS,
    DashScopeCosyVoiceTTS,
    FallbackTTSProvider,
    GeminiTTSProvider,
    InMemoryRemoteAudioCache,
    K12TTSService,
    MockK12TTS,
    build_default_tts,
    describe_tts_provider,
    is_live_tts_provider,
    make_silence_wav_bytes,
    pcm_to_wav_bytes,
    resolve_gemini_tts_voice,
)


class _FakeHTTPResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload


class _CountingTTS(BaseK12TTS):
    def __init__(self, provider_name: str, model_name: str, *, fail_msg: str = "") -> None:
        self.provider_name = provider_name
        self.model_name = model_name
        self.fail_msg = fail_msg
        self.calls: int = 0

    def synthesize_raw(self, text: str, *, voice: str = "teacher_bilingual", rate: float = 1.0, fmt: str = "wav") -> tuple[bytes, str]:
        self.calls += 1
        if self.fail_msg:
            raise RuntimeError(self.fail_msg)
        return make_silence_wav_bytes(400), "wav"


class TestE6GeminiTTSAndFallback(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_gemini_tts_handles_native_wav_and_raw_pcm_wrapping(self) -> None:
        self.assertEqual(resolve_gemini_tts_voice("teacher_bilingual"), "Kore")
        self.assertEqual(resolve_gemini_tts_voice("kid_boy"), "Puck")
        self.assertEqual(resolve_gemini_tts_voice("kid_girl"), "Aoede")
        self.assertEqual(resolve_gemini_tts_voice("CustomVoice"), "CustomVoice")

        # 1) 原生 audio/wav 响应（如 gemini-3.8-flash-lite-tts）
        wav_sample = make_silence_wav_bytes(350, sample_rate=24000)
        captured_urls: list[str] = []

        def fake_post_wav(url: str, *, params: dict, json: dict, timeout: float):
            captured_urls.append(url)
            self.assertEqual(params["key"], "test-gemini-key")
            self.assertEqual(json["generationConfig"]["responseModalities"], ["AUDIO"])
            self.assertEqual(
                json["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"],
                "Puck",
            )
            return _FakeHTTPResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "audio/wav",
                                            "data": base64.b64encode(wav_sample).decode("ascii"),
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        prov1 = GeminiTTSProvider(api_key="test-gemini-key", http_post=fake_post_wav)
        raw1, fmt1 = prov1.synthesize_raw("Hello Mike!", voice="kid_boy", rate=0.75)
        self.assertEqual(fmt1, "wav")
        self.assertTrue(raw1.startswith(b"RIFF"))
        self.assertIn(DEFAULT_GEMINI_TTS_MODEL, captured_urls[0])

        # 2) 原始 Linear-16 PCM 响应（如 gemini-2.5-flash-preview-tts）自动补 WAV 头
        raw_pcm = b"\x00\x00" * 4800  # 200ms @ 24kHz mono 16-bit

        def fake_post_pcm(url: str, *, params: dict, json: dict, timeout: float):
            return _FakeHTTPResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "audio/L16;codec=pcm;rate=24000",
                                            "data": base64.b64encode(raw_pcm).decode("ascii"),
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        prov2 = GeminiTTSProvider(api_key="test-gemini-key", http_post=fake_post_pcm)
        raw2, fmt2 = prov2.synthesize_raw("Good morning!", voice="teacher_bilingual")
        self.assertEqual(fmt2, "wav")
        with wave.open(io.BytesIO(raw2), "rb") as wf:
            self.assertEqual(wf.getframerate(), 24000)
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getnframes(), 4800)

        # pcm_to_wav_bytes 直接校验
        wrapped = pcm_to_wav_bytes(raw_pcm, sample_rate=24000)
        self.assertTrue(wrapped.startswith(b"RIFF"))

    def test_fallback_tts_429_cooldown_and_l1_l2_caching(self) -> None:
        # 1) Gemini 正常命中，不调用百炼
        g_ok = _CountingTTS("gemini_tts", "gemini-3.8-flash-lite-tts")
        b_idle = _CountingTTS("dashscope_tts", "qwen3-tts-flash")
        router = FallbackTTSProvider([("gemini", g_ok), ("dashscope", b_idle)])
        store = K12StudyStore(self.tmp_dir / "study.db")
        remote = InMemoryRemoteAudioCache()
        svc = K12TTSService(
            provider=router,
            cache_dir=self.tmp_dir / "audio",
            store=store,
            remote_cache=remote,
        )
        try:
            a1 = svc.synthesize("Hello Sarah!", voice="kid_girl", fmt="wav")
            svc.wait_for_uploads()
            self.assertEqual(a1.provider, "gemini")
            self.assertEqual(a1.cache_layer, "synthesized")
            self.assertEqual(g_ok.calls, 1)
            self.assertEqual(b_idle.calls, 0)
            self.assertEqual(remote.upload_count, 1)

            # 二次请求命中 L1 本地缓存，0 API 调用
            a2 = svc.synthesize("Hello Sarah!", voice="kid_girl", fmt="wav")
            self.assertTrue(a2.cached)
            self.assertEqual(a2.cache_layer, "l1")
            self.assertEqual(g_ok.calls, 1)
        finally:
            svc.close()
            store.close()

        # 2) Gemini 触发 429 限流 -> 自动无缝切百炼，并在冷却期内直接走百炼不卡顿
        g_429 = _CountingTTS("gemini_tts", "gemini-3.8-flash-lite-tts", fail_msg="HTTP 429 RESOURCE_EXHAUSTED")
        b_ok = _CountingTTS("dashscope_tts", "qwen3-tts-flash")
        router_fb = FallbackTTSProvider([("gemini", g_429), ("dashscope", b_ok)], cooldown_sec=60.0)

        raw_a, fmt_a = router_fb.synthesize_raw("Sentence 1")
        self.assertEqual(fmt_a, "wav")
        self.assertTrue(raw_a.startswith(b"RIFF"))
        self.assertEqual(router_fb.last_used_provider, "dashscope")
        self.assertEqual(router_fb.fallback_count, 1)
        self.assertEqual(g_429.calls, 1)
        self.assertEqual(b_ok.calls, 1)

        # 冷却期内第二句直接跳过已限流的 Gemini，不再白白等 429
        router_fb.synthesize_raw("Sentence 2")
        self.assertEqual(g_429.calls, 1)
        self.assertEqual(b_ok.calls, 2)
        self.assertEqual(router_fb.fallback_count, 2)

    def test_build_default_tts_env_routing_and_labels(self) -> None:
        fake_env = {
            "GEMINI_API_KEY": "fake-gem-key",
            "DASHSCOPE_API_KEY": "fake-ds-key",
        }
        with (
            mock.patch("langgraph_py.k12_tutor.tts.load_dotenv"),
            mock.patch.dict(os.environ, fake_env, clear=True),
        ):
            # 默认 Gemini 优先 → 百炼兜底
            s1 = build_default_tts(use_env_tts=True, use_feishu_cache=False, cache_dir=self.tmp_dir / "a1")
            try:
                self.assertIsInstance(s1.provider, FallbackTTSProvider)
                assert isinstance(s1.provider, FallbackTTSProvider)
                self.assertEqual(s1.provider.provider_names, ["gemini", "dashscope"])
                self.assertTrue(is_live_tts_provider(s1.provider))
                self.assertIn("gemini", describe_tts_provider(s1.provider))
                self.assertIn("dashscope", describe_tts_provider(s1.provider))
            finally:
                s1.close()

            # K12_TTS_PRIMARY=bailian 可反转顺序
            with mock.patch.dict(os.environ, {"K12_TTS_PRIMARY": "bailian"}):
                s2 = build_default_tts(use_env_tts=True, use_feishu_cache=False, cache_dir=self.tmp_dir / "a2")
                try:
                    self.assertIsInstance(s2.provider, FallbackTTSProvider)
                    assert isinstance(s2.provider, FallbackTTSProvider)
                    self.assertEqual(s2.provider.provider_names, ["dashscope", "gemini"])
                finally:
                    s2.close()

            # 仅配百炼时退化为单个 DashScopeCosyVoiceTTS
            with mock.patch.dict(os.environ, {"DASHSCOPE_API_KEY": "fake-ds-key"}, clear=True):
                s3 = build_default_tts(use_env_tts=True, use_feishu_cache=False, cache_dir=self.tmp_dir / "a3")
                try:
                    self.assertIsInstance(s3.provider, DashScopeCosyVoiceTTS)
                    self.assertTrue(is_live_tts_provider(s3.provider))
                finally:
                    s3.close()

            # use_env_tts=False 保持离线 Mock 0 费用
            s4 = build_default_tts(use_env_tts=False, use_feishu_cache=False, cache_dir=self.tmp_dir / "a4")
            try:
                self.assertIsInstance(s4.provider, MockK12TTS)
                self.assertFalse(is_live_tts_provider(s4.provider))
            finally:
                s4.close()


if __name__ == "__main__":
    unittest.main()
