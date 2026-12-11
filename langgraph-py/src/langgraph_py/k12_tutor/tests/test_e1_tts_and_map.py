"""E1 里程碑离线单测（0 API 费用）：英语知识图谱 + 概念卡 + TTS 引擎与 L1/L2 飞书云盘缓存。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import wave

from langgraph_py.k12_tutor.english_knowledge_map import (
    ENGLISH_CONCEPT_CARD_MAP,
    ENGLISH_CONCEPT_CARDS,
    PRIMARY_ENGLISH_TOPICS,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from langgraph_py.k12_tutor.knowledge_map import PRIMARY_MATH_TOPICS
from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import (
    DialogueTurn,
    FeishuDriveAudioCache,
    InMemoryRemoteAudioCache,
    K12TTSService,
    MacOSSayFallbackTTS,
    MockK12TTS,
    infer_voice_for_speaker,
)


class _FakeFeishuDriveClient:
    """模拟 FeishuClient 云盘文件列表/上传/下载，用于 0 网络单测。"""

    def __init__(self) -> None:
        self.folder_files: dict[str, dict[str, bytes]] = {}
        self.tokens: dict[str, tuple[str, str]] = {}  # token -> (folder, filename)
        self.upload_calls: int = 0
        self.download_calls: int = 0

    def list_drive_folder_files(self, folder_token: str, *, page_size: int = 200) -> list[dict[str, str]]:
        files = self.folder_files.get(folder_token, {})
        out: list[dict[str, str]] = []
        for tok, (fld, fname) in self.tokens.items():
            if fld == folder_token and fname in files:
                out.append({"name": fname, "token": tok, "type": "file"})
        return out

    def upload_drive_file(
        self,
        file_path: str | Path,
        parent_folder_token: str,
        *,
        file_name: str | None = None,
    ) -> dict[str, str]:
        self.upload_calls += 1
        src = Path(file_path)
        fname = file_name or src.name
        data = src.read_bytes()
        self.folder_files.setdefault(parent_folder_token, {})[fname] = data
        tok = f"boxcn_tok_{self.upload_calls}"
        self.tokens[tok] = (parent_folder_token, fname)
        return {"file_token": tok}

    def download_drive_file(self, file_token: str, dest_path: str | Path) -> Path:
        self.download_calls += 1
        fld, fname = self.tokens[file_token]
        data = self.folder_files[fld][fname]
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return out


class TestEnglishKnowledgeMap(unittest.TestCase):
    def setUp(self) -> None:
        self.ekm = PrimaryEnglishKnowledgeMap()

    def test_24_topics_disjoint_from_math_and_have_concept_cards(self) -> None:
        self.assertEqual(len(PRIMARY_ENGLISH_TOPICS), 24)
        self.assertEqual(len(ENGLISH_CONCEPT_CARDS), 24)
        # 命名空间与小学数学 30 课完全隔离
        overlap = set(PRIMARY_ENGLISH_TOPICS.keys()) & set(PRIMARY_MATH_TOPICS.keys())
        self.assertEqual(overlap, set())
        for key in PRIMARY_ENGLISH_TOPICS:
            self.assertTrue(key.startswith("en_"))
            card = ENGLISH_CONCEPT_CARD_MAP.get(key)
            self.assertIsNotNone(card)
            md = card.to_markdown()
            self.assertIn(card.title, md)
            self.assertIn("一句话记忆口诀", md)

    def test_prereq_dag_and_topological_weakness_order(self) -> None:
        # 一般过去时依赖一般现在时三单，一般现在时三单依赖 Do you/have，后者依赖复数与冠词
        ordered = self.ekm.topological_weakness_order(
            ["en_24_past_simple", "en_10_do_like_have", "en_21_present_simple_3sg"],
            include_missing_prereqs=False,
        )
        self.assertEqual(
            ordered,
            ["en_10_do_like_have", "en_21_present_simple_3sg", "en_24_past_simple"],
        )
        # 带上所有缺失前置基础
        full = self.ekm.topological_weakness_order(["en_18_present_continuous"], include_missing_prereqs=True)
        self.assertLess(full.index("en_01_greetings_intro"), full.index("en_05_pronouns_be_verb"))
        self.assertLess(full.index("en_05_pronouns_be_verb"), full.index("en_18_present_continuous"))
        # 易混对比对称
        self.assertIn("en_10_do_like_have", self.ekm.get_contrasts("en_16_there_be_sentence"))
        self.assertIn("en_16_there_be_sentence", self.ekm.get_contrasts("en_10_do_like_have"))

    def test_grade_syllabus_boundaries_and_pep_unit_mapping(self) -> None:
        g3_s1 = self.ekm.get_grade_allowed_keys(3, "上册")
        self.assertIn("en_01_greetings_intro", g3_s1)
        self.assertIn("en_06_articles_a_an_the", g3_s1)
        self.assertNotIn("en_24_past_simple", g3_s1)
        self.assertNotIn("en_23_comparatives", g3_s1)
        self.assertFalse(self.ekm.is_within_grade_syllabus("en_24_past_simple", "小学三年级上册"))

        g6_s2 = self.ekm.get_grade_allowed_keys("六年级下册")
        self.assertEqual(len(g6_s2), 24)

        # 单元精准映射（含弯引号兼容）
        self.assertIn("en_11_family_appearance_adj", self.ekm.map_unit_to_knowledge_keys(5, "上册", "Unit 1 What‘s he like?"))
        self.assertIn("en_16_there_be_sentence", self.ekm.map_unit_to_knowledge_keys(5, "上册", "Unit 5 There is a big bed"))
        self.assertIn("en_24_past_simple", self.ekm.map_unit_to_knowledge_keys(6, "下册", "Unit 2 Last weekend"))
        self.assertEqual(len(self.ekm.list_units_for_term(3, "上册")), 8)  # 6 units + 2 recycles
        self.assertIs(get_default_english_knowledge_map(), get_default_english_knowledge_map())


class TestK12TTSServiceAndL1L2Cache(unittest.TestCase):
    def test_l1_cache_hit_and_rate_voice_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            cache_dir = Path(tmp) / "audio"
            mock_provider = MockK12TTS()
            with K12StudyStore(db_path) as store, K12TTSService(
                mock_provider,
                cache_dir=cache_dir,
                store=store,
                async_remote_upload=False,
            ) as tts:
                a1 = tts.synthesize("Hello! I'm Sarah.", voice="kid_girl", rate=1.0)
                self.assertFalse(a1.cached)
                self.assertEqual(a1.cache_layer, "synthesized")
                self.assertEqual(mock_provider.call_count, 1)
                self.assertTrue(Path(a1.file_path).exists())

                # 二次请求相同文本（即使多余空格）直接命中 L1，0 次新调用
                a2 = tts.synthesize("  Hello!   I'm Sarah. ", voice="kid_girl", rate=1.0)
                self.assertTrue(a2.cached)
                self.assertEqual(a2.cache_layer, "l1")
                self.assertEqual(a2.cache_key, a1.cache_key)
                self.assertEqual(mock_provider.call_count, 1)

                # 切换慢速 0.75x 必须生成不同缓存键
                a3 = tts.synthesize("Hello! I'm Sarah.", voice="kid_girl", rate=0.75)
                self.assertFalse(a3.cached)
                self.assertNotEqual(a3.cache_key, a1.cache_key)
                self.assertEqual(mock_provider.call_count, 2)

                stats = tts.get_stats()
                self.assertEqual(stats.total_entries, 2)
                self.assertEqual(stats.total_hits, 1)
                self.assertGreater(stats.total_chars, 0)

    def test_l2_remote_backup_cross_device_pull_and_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            cache_dir = Path(tmp) / "audio"
            mock_provider = MockK12TTS()
            remote = InMemoryRemoteAudioCache()

            with K12StudyStore(db_path) as store, K12TTSService(
                mock_provider,
                cache_dir=cache_dir,
                store=store,
                remote_cache=remote,
                async_remote_upload=False,
            ) as tts:
                a1 = tts.synthesize("Good morning, Miss White!", voice="teacher_bilingual")
                self.assertEqual(mock_provider.call_count, 1)
                self.assertEqual(remote.upload_count, 1)
                self.assertTrue(a1.remote_token.startswith("mem_tok_"))

                # 模拟换电脑 / 删除本地音频文件
                local_file = Path(a1.file_path)
                local_file.unlink()
                self.assertFalse(local_file.exists())

                # 再次合成 -> L1 未命中 -> 自动从 L2 拉回本地，0 次重新调 TTS！
                a2 = tts.synthesize("Good morning, Miss White!", voice="teacher_bilingual")
                self.assertTrue(a2.cached)
                self.assertEqual(a2.cache_layer, "l2")
                self.assertEqual(mock_provider.call_count, 1)
                self.assertEqual(remote.download_count, 1)
                self.assertTrue(local_file.exists())

                # 清空本地后测试 sync_remote 双向同步回拉
                local_file.unlink()
                rep = tts.sync_remote()
                self.assertEqual(rep.downloaded, 1)
                self.assertTrue(local_file.exists())

    def test_l2_upload_failure_does_not_break_playback_and_fallback_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "audio"
            failing_primary = MockK12TTS(fail_on_substring="BOOM")
            fallback = MockK12TTS()
            remote = InMemoryRemoteAudioCache(fail_upload=True)

            with K12TTSService(
                failing_primary,
                cache_dir=cache_dir,
                remote_cache=remote,
                fallback_provider=fallback,
                async_remote_upload=False,
            ) as tts:
                # 1) 云盘上传异常不影响本地正常合成返回
                ok_asset = tts.synthesize("Apple is red.")
                self.assertEqual(ok_asset.cache_layer, "synthesized")
                self.assertTrue(Path(ok_asset.file_path).exists())

                # 2) 主引擎异常自动切换兜底引擎，且不污染 L2
                fb_asset = tts.synthesize("Trigger BOOM error")
                self.assertEqual(fb_asset.cache_layer, "fallback")
                self.assertEqual(fallback.call_count, 1)
                self.assertTrue(Path(fb_asset.file_path).exists())

    def test_dictation_repeat_and_multi_role_dialogue_merge_wav(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "audio"
            mock_provider = MockK12TTS()
            with K12TTSService(mock_provider, cache_dir=cache_dir, async_remote_upload=False) as tts:
                # 听写自动播两遍（仅调 1 次底层 TTS，通过标准库 wave 拼接停顿）
                single = tts.synthesize("elephant", voice="teacher_bilingual", fmt="wav", repeat=1)
                twice = tts.synthesize("elephant", voice="teacher_bilingual", fmt="wav", repeat=2, repeat_pause_ms=600)
                self.assertEqual(mock_provider.call_count, 2)
                self.assertGreater(twice.duration_ms, single.duration_ms + 400)

                # 多角色对话自动推断音色 + 合并整段 WAV
                turns = [
                    DialogueTurn(speaker="Sarah", text="Hello! I'm Sarah.", pause_after_ms=400),
                    DialogueTurn(speaker="Mike", text="Hi! I'm Mike.", pause_after_ms=400),
                    DialogueTurn(speaker="Miss White", text="Welcome back to school!"),
                ]
                bundle = tts.synthesize_dialogue(turns, rate=0.85, merge_wav=True)
                self.assertEqual(len(bundle.items), 3)
                self.assertEqual(bundle.turns[0].voice, "kid_girl")
                self.assertEqual(bundle.turns[1].voice, "kid_boy")
                self.assertEqual(bundle.turns[2].voice, "teacher_bilingual")
                self.assertIsNotNone(bundle.merged_audio)
                merged_path = Path(bundle.merged_audio.file_path)
                self.assertTrue(merged_path.exists())
                with wave.open(str(merged_path), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertGreater(wf.getnframes(), 0)

    def test_feishu_drive_audio_cache_adapter_with_fake_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "audio"
            db_path = Path(tmp) / "study.db"
            fake_feishu = _FakeFeishuDriveClient()
            feishu_cache = FeishuDriveAudioCache(folder_token="fld_demo_audio", client=fake_feishu)
            mock_provider = MockK12TTS()

            with K12StudyStore(db_path) as store, K12TTSService(
                mock_provider,
                cache_dir=cache_dir,
                store=store,
                remote_cache=feishu_cache,
                async_remote_upload=False,
            ) as tts:
                asset = tts.synthesize("Nice to meet you!", voice="kid_girl")
                self.assertEqual(fake_feishu.upload_calls, 1)
                self.assertEqual(asset.remote_token, "boxcn_tok_1")

                # 模拟另一台电脑：清空本地文件 + 清空 SQLite，仅靠飞书云盘目录检索自动回拉
                Path(asset.file_path).unlink()
                hit = tts.get_cached_audio_path(asset.cache_key)
                self.assertIsNotNone(hit)
                self.assertEqual(fake_feishu.download_calls, 1)
                self.assertTrue(hit[0].exists())

    def test_speaker_inference_and_macos_fallback_smoke(self) -> None:
        self.assertEqual(infer_voice_for_speaker("Wu Binbin"), "kid_boy")
        self.assertEqual(infer_voice_for_speaker("Chen Jie"), "kid_girl")
        self.assertEqual(infer_voice_for_speaker("Mr Jones"), "teacher_bilingual")
        if MacOSSayFallbackTTS.is_available():
            raw, fmt = MacOSSayFallbackTTS().synthesize_raw("Hello", rate=1.0)
            self.assertEqual(fmt, "wav")
            self.assertEqual(raw[:4], b"RIFF")


if __name__ == "__main__":
    unittest.main()
