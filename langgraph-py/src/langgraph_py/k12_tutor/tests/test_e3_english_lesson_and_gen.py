"""E3 里程碑离线单测（0 API 费用）：PEP 英语分节讲课（带词句音频）+ 4 模式自动出卷与质检闭环。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor.english_lesson_tutor import (
    EnglishLessonTutor,
    build_word_skeleton,
)
from langgraph_py.k12_tutor.english_question_gen import (
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
)
from langgraph_py.k12_tutor.english_verifier import validate_sentence_order_tokens
from langgraph_py.k12_tutor.llm import MockK12LLM
from langgraph_py.k12_tutor.paper_grader import K12PaperGrader
from langgraph_py.k12_tutor.schemas import K12MistakeType, K12QuestionType, MistakeRecord
from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS


class TestEnglishLessonTutor(unittest.TestCase):
    def test_build_syllabus_real_kb_and_fallback_terms(self) -> None:
        tutor = EnglishLessonTutor()
        g3_s1 = tutor.build_syllabus(3, "上册")
        self.assertGreaterEqual(len(g3_s1), 18)  # 6 units * 3 + 2 recycles
        self.assertEqual(g3_s1[0].subject, "英语")
        self.assertIn("Unit 1", g3_s1[0].unit_title)
        # 三年级上册已入库 k12_primary_english_pep，应自动挂载真实 doc_ids
        self.assertTrue(len(g3_s1[0].doc_ids) >= 1)

        # 未入库的五年级上册也能完整生成课表
        g5_s1 = tutor.build_syllabus(5, "上册", include_exercises=False)
        self.assertEqual(len(g5_s1), 12)  # 6 formal units * 2 lecture parts
        self.assertTrue(any("There is a big bed" in item.unit_title for item in g5_s1))

    def test_teach_lesson_5_steps_with_audio_and_no_spoiler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            audio_dir = Path(tmp) / "audio"
            mock_tts_provider = MockK12TTS()
            with K12StudyStore(db_path) as store, K12TTSService(
                mock_tts_provider,
                cache_dir=audio_dir,
                store=store,
                async_remote_upload=False,
            ) as tts:
                tutor = EnglishLessonTutor(store=store, tts=tts)
                pack = tutor.teach_lesson(
                    "stu_tom",
                    "en_g3_s1_u01_s01",
                    grade=3,
                    semester="上册",
                    synthesize_audio=True,
                )
                self.assertGreaterEqual(len(pack.step2_word_cards), 4)
                self.assertGreaterEqual(len(pack.step3_dialogue_turns), 3)
                # 词卡自动绑定原速与 0.75x 慢速音频键，对话也完成合成
                self.assertTrue(bool(pack.step2_word_cards[0].audio_key_normal))
                self.assertTrue(bool(pack.step2_word_cards[0].audio_key_slow))
                self.assertNotEqual(
                    pack.step2_word_cards[0].audio_key_normal,
                    pack.step2_word_cards[0].audio_key_slow,
                )
                self.assertIsNotNone(pack.step3_dialogue_audio)
                self.assertEqual(len(pack.step3_dialogue_audio.items), len(pack.step3_dialogue_turns))

                # 防剧透校验：默认导出的讲义绝不泄露微测参考答案与听力原文标签
                student_md = pack.to_markdown(show_answers=False)
                self.assertNotIn("参考答案：", student_md)
                self.assertNotIn("听力原文：", student_md)
                teacher_md = pack.to_markdown(show_answers=True)
                self.assertIn("参考答案：", teacher_md)
                self.assertIn("听力原文：", teacher_md)

                # 进度落盘
                prog = store.get_lesson_progress("stu_tom")
                self.assertEqual(len(prog), 1)
                self.assertEqual(prog[0]["lesson_id"], "en_g3_s1_u01_s01")

    def test_english_3_level_hints_anti_spoiler(self) -> None:
        tutor = EnglishLessonTutor()
        self.assertIn("a _ _ _ e", build_word_skeleton("apple"))

        h1 = tutor.give_hint(
            "听录音拼写单词",
            expected_answer="elephant",
            hint_level=1,
            question_type=K12QuestionType.DICTATION,
            knowledge_key="en_06_articles_a_an_the",
        )
        self.assertFalse(h1.reveals_final_answer)
        self.assertNotIn("elephant", h1.hint_content.lower())

        h2 = tutor.give_hint(
            "听录音拼写单词",
            expected_answer="elephant",
            hint_level=2,
            question_type=K12QuestionType.DICTATION,
        )
        self.assertFalse(h2.reveals_final_answer)
        self.assertIn("e _ _ _ _ _ _ t", h2.hint_content)
        self.assertNotIn("elephant", h2.hint_content.lower())

        h3 = tutor.give_hint(
            "听录音拼写单词",
            expected_answer="elephant",
            student_attempt="elefant",
            hint_level=3,
            question_type=K12QuestionType.DICTATION,
        )
        self.assertTrue(h3.reveals_final_answer)
        self.assertIn("elephant", h3.hint_content)
        self.assertTrue(bool(h3.follow_up_check))


class TestEnglishQuestionGenerator(unittest.TestCase):
    def test_all_four_modes_audio_binding_and_e3_to_e2_grading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio_dir = Path(tmp) / "audio"
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store, K12TTSService(
                MockK12TTS(),
                cache_dir=audio_dir,
                store=store,
                async_remote_upload=False,
            ) as tts:
                gen = EnglishQuestionGenerator(tts=tts)

                # 1) 单词听写模式
                b_dict = gen.generate_paper(
                    mode=EnglishQuestionGenMode.VOCAB_DICTATION,
                    student_id="stu_amy",
                    grade=3,
                    semester="上册",
                    unit_hint="Unit 1",
                    count=4,
                    synthesize_audio=True,
                )
                self.assertEqual(len(b_dict.paper.questions), 4)
                self.assertEqual(len(b_dict.audio_assets), 4)
                # 学生卷防剧透：不泄露标准答案
                self.assertNotIn("标准答案", b_dict.student_markdown)
                self.assertIn("听力原文", b_dict.teacher_markdown)

                # 2) 纯听力专项模式
                b_listen = gen.generate_paper(
                    mode=EnglishQuestionGenMode.LISTENING_QUIZ,
                    grade=3,
                    semester="上册",
                    unit_hint="Unit 4",
                )
                self.assertTrue(all(q.audio_script for q in b_listen.paper.questions))

                # 3) 错题同考点变式模式
                fake_mistake = MistakeRecord(
                    mistake_id="m_en_1",
                    student_id="stu_amy",
                    paper_id="p_old",
                    question_id="q1",
                    knowledge_key="en_06_articles_a_an_the",
                    mistake_type=K12MistakeType.CONCEPT_GAP,
                    next_review_at="2026-12-12T00:00:00+00:00",
                )
                b_var = gen.generate_paper(
                    mode=EnglishQuestionGenMode.MISTAKE_VARIANT,
                    grade=3,
                    semester="上册",
                    target_mistake=fake_mistake,
                )
                self.assertEqual(len(b_var.paper.questions), 2)

                # 4) 单元综合卷 + 直接交给 E2 K12PaperGrader 批改
                b_exam = gen.generate_paper(
                    mode=EnglishQuestionGenMode.UNIT_EXAM,
                    student_id="stu_amy",
                    grade=3,
                    semester="上册",
                    unit_hint="Unit 1",
                    synthesize_audio=True,
                )
                self.assertEqual(len(b_exam.paper.questions), 6)
                self.assertEqual(b_exam.rejected_count, 0)

                # 模拟作答（答对一半，制造听写/标点错误）
                answers = {}
                for q in b_exam.paper.questions:
                    if q.question_type == K12QuestionType.DICTATION:
                        answers[q.question_id] = (q.exact_answer or "ruler")[:-1]  # 故意少最后一个字母
                    elif q.question_type == K12QuestionType.SENTENCE_ORDER:
                        answers[q.question_id] = (q.exact_answer or "").lower().rstrip(".?!")  # 漏大小写与标点
                    else:
                        answers[q.question_id] = q.exact_answer or ""
                b_exam.paper.student_answers = answers

                grader = K12PaperGrader(store=store, use_vector_kb=False)
                report = grader.grade_paper(b_exam.paper, auto_save=True)
                self.assertEqual(report.subject, "英语")
                self.assertGreater(report.total_score, 50.0)
                self.assertLess(report.total_score, report.max_score)
                self.assertGreaterEqual(report.auto_recorded_mistakes, 2)

    def test_out_of_syllabus_rejection_and_sentence_order_bag_auto_repair(self) -> None:
        # 构造带 1 道六年级超纲过去时 + 1 道词袋缺词连词成句 + 1 道漏脚本听写的 LLM 草稿
        mock_llm = MockK12LLM(
            responses=[
                """{
                    "title": "三年级英语测试草稿",
                    "questions": [
                        {
                            "question_type": "choice",
                            "prompt": "What did you do yesterday? A. went B. go",
                            "max_score": 20,
                            "knowledge_keys": ["en_24_past_simple"],
                            "exact_answer": "A"
                        },
                        {
                            "question_type": "sentence_order",
                            "prompt": "连词成句：name / What's (?)",
                            "max_score": 40,
                            "knowledge_keys": ["en_01_greetings_intro"],
                            "exact_answer": "What's your name?"
                        },
                        {
                            "question_type": "dictation",
                            "prompt": "听录音拼写单词",
                            "max_score": 40,
                            "knowledge_keys": ["en_02_letters_phonics"],
                            "exact_answer": "pencil"
                        }
                    ]
                }"""
            ]
        )
        gen = EnglishQuestionGenerator(llm=mock_llm)
        bundle = gen.generate_paper(
            mode=EnglishQuestionGenMode.UNIT_EXAM,
            grade=3,
            semester="上册",
        )
        # 超纲过去时题应被拦截
        self.assertEqual(bundle.rejected_count, 1)
        self.assertEqual(len(bundle.paper.questions), 2)

        # 连词成句的残缺词袋应已被自动修复为完整合法词袋
        q_order = bundle.paper.questions[0]
        self.assertEqual(q_order.question_type, K12QuestionType.SENTENCE_ORDER)
        bag_part = q_order.prompt.split("：", 1)[1].split("(")[0].strip()
        words = [w.strip() for w in bag_part.split("/") if w.strip()]
        ok_bag, _ = validate_sentence_order_tokens(words, q_order.exact_answer or "")
        self.assertTrue(ok_bag)

        # 听写题缺失的 audio_script 应已自动补全
        q_dict = bundle.paper.questions[1]
        self.assertEqual(q_dict.audio_script, "pencil")
        self.assertTrue(any(a.status == "auto_corrected" for a in bundle.audits))


if __name__ == "__main__":
    unittest.main()
