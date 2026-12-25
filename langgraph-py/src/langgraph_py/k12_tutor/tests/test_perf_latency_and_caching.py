"""性能与缓存专项离线单测（0 API 费用）：

覆盖本次「出卷慢 + 点击章节慢」核心优化点：
1. `OpenAIK12LLM` 关闭隐藏 SDK 重试（`max_retries=0`），超时/429/404 不做盲目二次重试，仅参数 400 降级重试；
   且百炼快模型默认值升级为 `qwen-flash`（修复 `qwen-turbo` 404）；
2. `LessonTutor` 分节微课改为 `ModelTier.FAST` + 二级缓存（L1 内存 + L2 SQLite `lesson_pack_cache`），
   跨学生、跨实例重启 0 次 LLM 秒开，仍各自写入 `lesson_progress`；`force_refresh=True` 强制刷新；
3. `QuestionGenerator` 默认关闭耗时 Critic 二次串行调用、常规卷采用 `ModelTier.FAST` + `low` 推理深度，
   单次 LLM 调用出卷并仍完整执行 SymPy 验算与防超纲拦截；
4. `EnglishQuestionGenerator` 支持并发 TTS 合成，且 Web `english_g3_demo` 预设 0 LLM 秒开。
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    EnglishLessonTutor,
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
    K12StudyStore,
    LessonTutor,
    MockK12LLM,
    MockK12TTS,
    ModelTier,
    OpenAIK12LLM,
    QuestionGenMode,
    QuestionGenerator,
    create_k12_web_app,
)
from langgraph_py.k12_tutor.llm import BaseK12LLM, DEFAULT_QWEN_FAST_MODEL, LLMResponse
from langgraph_py.k12_tutor.tts import K12TTSService


class _CountingFakeRealLLM(BaseK12LLM):
    """非 MockK12LLM 子类的真实形态测试替身，用于验证仅针对真实 LLM 启用的缓存与单次出卷策略。"""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def complete(
        self,
        messages: list[dict],
        *,
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_mode: bool = False,
        reasoning_effort: str | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "tier": tier,
                "json_mode": json_mode,
                "reasoning_effort": reasoning_effort,
                "max_tokens": max_tokens,
            }
        )
        text = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        return LLMResponse(content=text, model=f"fake-{tier.value}", provider="gemini", tier=tier)


class TestLatencyAndCachingOptimizations(unittest.TestCase):
    def test_llm_defaults_no_sdk_retries_and_smart_exception_handling(self) -> None:
        self.assertEqual(DEFAULT_QWEN_FAST_MODEL, "qwen-flash")
        llm = OpenAIK12LLM(
            provider_name="gemini",
            base_url="https://example.invalid/v1",
            api_key="dummy-key",
            fast_model="gemini-3.5-flash-lite",
            strong_model="gemini-3.5-flash",
            timeout=10.0,
        )
        self.assertEqual(llm._client.max_retries, 0)

        # 1) 超时 / 429 异常绝不在 complete() 内部二次盲重试
        call_cnt = 0

        def _raise_timeout(**_kwargs):
            nonlocal call_cnt
            call_cnt += 1
            raise TimeoutError("Connect timed out")

        llm._client.chat.completions.create = _raise_timeout  # type: ignore[method-assign]
        with self.assertRaises(TimeoutError):
            llm.complete([{"role": "user", "content": "hi"}], json_mode=True)
        self.assertEqual(call_cnt, 1)

        # 2) 参数不兼容（非 cooldown 错误）仍会剥离 response_format / reasoning_effort 重试一次
        compat_calls: list[dict] = []

        class _FakeMsg:
            content = '{"ok": true}'

        class _FakeChoice:
            message = _FakeMsg()

        class _FakeResp:
            choices = [_FakeChoice()]
            usage = None

        def _fail_first_param_then_ok(**kwargs):
            compat_calls.append(dict(kwargs))
            if len(compat_calls) == 1:
                raise ValueError("Unsupported parameter: reasoning_effort")
            return _FakeResp()

        llm._client.chat.completions.create = _fail_first_param_then_ok  # type: ignore[method-assign]
        res = llm.complete([{"role": "user", "content": "hi"}], json_mode=True)
        self.assertEqual(res.content, '{"ok": true}')
        self.assertEqual(len(compat_calls), 2)
        self.assertNotIn("reasoning_effort", compat_calls[1])
        self.assertNotIn("response_format", compat_calls[1])

    def test_lesson_tutor_fast_tier_and_l1_l2_sqlite_persistence_cache(self) -> None:
        lesson_payload_v1 = json.dumps(
            {
                "step1_goal_and_hook": "目标：学会同分母分数相加。",
                "step2_core_breakdown": "- 分母不变只加分子",
                "core_points": [
                    {"title": "分母不变", "summary": "每份大小不变", "example": "1/8+3/8=4/8"}
                ],
                "step3_spot_the_mistake": "错例：1/8+3/8=4/16。纠错：分母不能相加。",
                "mistake_case": "1/8+3/8=4/16",
                "mistake_fix": "分母不变，4/8 约分为 1/2",
                "step4_micro_quiz": [
                    {
                        "question": "计算 2/7 + 3/7 =",
                        "answer": "5/7",
                        "explanation": "分母 7 不变，分子 2+3=5",
                        "knowledge_key": "08_分数加减法",
                    }
                ],
                "step5_memory_chant": "同分母加减，分母不变只算分子！",
            },
            ensure_ascii=False,
        )
        lesson_payload_v2 = json.dumps(
            {
                "step1_goal_and_hook": "刷新版目标：吃透分数加减。",
                "step2_core_breakdown": "- 刷新版要点",
                "core_points": [
                    {"title": "刷新卡片", "summary": "强制刷新生效", "example": "2/5+1/5=3/5"}
                ],
                "step3_spot_the_mistake": "刷新版找茬",
                "mistake_case": "错例",
                "mistake_fix": "纠错",
                "step4_micro_quiz": [],
                "step5_memory_chant": "刷新版口诀！",
            },
            ensure_ascii=False,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            empty_kb = Path(tmp) / "empty_kb"
            with K12StudyStore(db_path) as store:
                fake_llm = _CountingFakeRealLLM([lesson_payload_v1, lesson_payload_v2])
                tutor1 = LessonTutor(kb_dir=empty_kb, llm=fake_llm, store=store)
                syl = tutor1.build_syllabus("三年级", "上册")
                lid = syl[0].lesson_id

                # 1) 首次冷加载：调用 1 次 FAST + low 推理，自动落盘缓存
                p1 = tutor1.teach_lesson("stu_a", lid, grade="三年级", semester="上册")
                self.assertEqual(len(fake_llm.calls), 1)
                self.assertEqual(fake_llm.calls[0]["tier"], ModelTier.FAST)
                self.assertEqual(fake_llm.calls[0]["reasoning_effort"], "low")
                self.assertEqual(p1.student_id, "stu_a")
                self.assertIn("同分母分数相加", p1.step1_goal_and_hook)

                # 2) 另一学生点击同章节 -> 命中 L1 内存缓存（0 次 LLM），且独立写入 stu_b 进度
                p2 = tutor1.teach_lesson("stu_b", lid, grade="三年级", semester="上册")
                self.assertEqual(len(fake_llm.calls), 1)
                self.assertEqual(p2.student_id, "stu_b")
                self.assertEqual(len(store.get_lesson_progress("stu_b")), 1)

                # 3) 模拟进程重启（全新 LessonTutor 实例）-> 命中 L2 SQLite 缓存（0 次 LLM）
                tutor2 = LessonTutor(kb_dir=empty_kb, llm=fake_llm, store=store)
                p3 = tutor2.teach_lesson("stu_c", lid, grade="三年级", semester="上册")
                self.assertEqual(len(fake_llm.calls), 1)
                self.assertEqual(p3.student_id, "stu_c")
                self.assertIn("同分母分数相加", p3.step1_goal_and_hook)

                # 4) force_refresh=True 强制重生成并覆盖缓存
                p4 = tutor2.teach_lesson("stu_c", lid, grade="三年级", semester="上册", force_refresh=True)
                self.assertEqual(len(fake_llm.calls), 2)
                self.assertIn("刷新版", p4.step1_goal_and_hook)

    def test_unit_exam_single_shot_fast_tier_without_blocking_critic(self) -> None:
        draft_4q = json.dumps(
            {
                "title": "三年级单元快卷",
                "questions": [
                    {
                        "question_type": "choice",
                        "prompt": "把月饼平均分成 4 份，每份是（ ）。 A. 1/2  B. 1/4  C. 4/1",
                        "max_score": 20,
                        "knowledge_keys": ["07_分数的意义与大小"],
                        "exact_answer": "B",
                        "verify_expr": "1/4",
                        "reference_solution": "平均分 4 份取 1 份为 1/4。",
                    },
                    {
                        "question_type": "fill_blank",
                        "prompt": "长 6 厘米、宽 4 厘米的长方形周长是（    ）。",
                        "max_score": 20,
                        "knowledge_keys": ["18_平面图形与周长"],
                        "exact_answer": "20厘米",
                        "verify_expr": "(6 + 4) * 2",
                        "require_unit": "厘米",
                        "reference_solution": "(6+4)×2=20厘米。",
                    },
                    {
                        "question_type": "calculation",
                        "prompt": "计算并化简：1/8 + 3/8 =",
                        "max_score": 25,
                        "knowledge_keys": ["08_分数加减法"],
                        "exact_answer": "1/2",
                        "verify_expr": "1/8 + 3/8",
                        "require_simplified": True,
                        "reference_solution": "4/8=1/2。",
                    },
                    {
                        "question_type": "word_problem",
                        "prompt": "正方形手帕边长 15 厘米，缝一圈花边至少需要多长？",
                        "max_score": 35,
                        "knowledge_keys": ["18_平面图形与周长"],
                        "exact_answer": "60厘米",
                        "verify_expr": "15 * 4",
                        "require_unit": "厘米",
                        "reference_solution": "15×4=60厘米。",
                    },
                ],
            },
            ensure_ascii=False,
        )
        fake_llm = _CountingFakeRealLLM([draft_4q])
        gen = QuestionGenerator(llm=fake_llm, kb_dir=None)
        bundle = gen.generate(
            mode=QuestionGenMode.UNIT_EXAM,
            grade="三年级",
            semester="上册",
            knowledge_keys=["07_分数的意义与大小", "08_分数加减法", "18_平面图形与周长"],
            num_questions=4,
        )
        # 关键性能断言：整卷出题严格只消耗 1 次 FAST+low LLM 调用（无默认 Critic 二次串行阻塞）
        self.assertEqual(len(fake_llm.calls), 1)
        self.assertEqual(fake_llm.calls[0]["tier"], ModelTier.FAST)
        self.assertEqual(fake_llm.calls[0]["reasoning_effort"], "low")
        self.assertEqual(len(bundle.paper.questions), 4)
        self.assertEqual(round(sum(q.max_score for q in bundle.paper.questions)), 100)

    def test_english_demo_preset_skips_llm_and_parallel_tts_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = K12StudyStore(Path(tmp) / "en_perf.db")
            tts = K12TTSService(MockK12TTS(), cache_dir=Path(tmp) / "audio", store=store, async_remote_upload=False)
            spy_llm = _CountingFakeRealLLM(['{"title": "不应被调用", "questions": []}'])
            app = create_k12_web_app(
                kb_dir=Path(tmp) / "empty_kb",
                store=store,
                llm=spy_llm,
                exam_llm=spy_llm,
                tts=tts,
                use_env_llm=False,
                use_env_tts=False,
            )
            try:
                with TestClient(app) as client:
                    # 1) 英语经典演示卷 0 LLM 秒开
                    r = client.post(
                        "/api/exam/generate",
                        json={"subject": "英语", "student_id": "stu_en_fast", "preset": "english_g3_demo"},
                    )
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(len(spy_llm.calls), 0)
                    self.assertEqual(r.json()["generation_source"], "offline")

                # 2) EnglishQuestionGenerator 并发音频合成结果完整
                en_gen = EnglishQuestionGenerator(llm=None, tts=tts, kb_dir=Path(tmp) / "empty_kb")
                b = en_gen.generate_paper(
                    mode=EnglishQuestionGenMode.VOCAB_DICTATION,
                    student_id="stu_en_fast",
                    grade=3,
                    semester="上册",
                    count=4,
                    synthesize_audio=True,
                )
                self.assertEqual(len(b.audio_assets), 4)

                # 3) EnglishLessonTutor 并发词卡+对话合成结果完整
                en_tutor = EnglishLessonTutor(kb_dir=Path(tmp) / "empty_kb", store=store, tts=tts)
                pack = en_tutor.teach_lesson("stu_en_fast", "en_g3_s1_u01_s01", synthesize_audio=True)
                self.assertTrue(all(w.audio_key_normal and w.audio_key_slow for w in pack.step2_word_cards))
                self.assertIsNotNone(pack.step3_dialogue_audio)
            finally:
                tts.close()
                store.close()


if __name__ == "__main__":
    unittest.main()
