"""E4 里程碑离线单测（0 API 费用）：英语艾宾浩斯听写本 + 英语错题三步消错 + 拓展深研 + 英语 7 天方案。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor.expander import ExpansionDirection, KnowledgeExpander
from langgraph_py.k12_tutor.mistake_coach import MistakeCoach
from langgraph_py.k12_tutor.paper_grader import K12PaperGrader
from langgraph_py.k12_tutor.plan_generator import StudyPlanGenerator, render_study_plan_md
from langgraph_py.k12_tutor.schemas import ExamPaper, ExamQuestion, K12QuestionType, MistakeStatus
from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.vocab_trainer import VocabTrainer


class TestE4VocabCoachExpanderAndPlan(unittest.TestCase):
    def test_vocab_trainer_ebbinghaus_forgetting_curve_and_audio_pack(self) -> None:
        t0 = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            audio_dir = Path(tmp) / "audio"
            with K12StudyStore(db_path) as store, K12TTSService(
                MockK12TTS(),
                cache_dir=audio_dir,
                store=store,
                async_remote_upload=False,
            ) as tts:
                trainer = VocabTrainer(store=store, tts=tts)
                seeded = trainer.seed_unit_vocab("stu_en1", grade=3, semester="上册", unit_hint="Unit 1", now=t0)
                self.assertGreaterEqual(len(seeded), 4)

                pack = trainer.build_due_dictation_pack("stu_en1", as_of=t0, limit=5, synthesize_audio=True)
                self.assertEqual(len(pack), len(seeded))
                self.assertTrue(bool(pack[0].audio_key_normal))
                self.assertTrue(bool(pack[0].audio_key_slow))

                # 1) 拼错 pencil -> 阶段归零，记录错拼，当天仍到期
                w_bad = trainer.submit_dictation_attempt("stu_en1", "pencil", "penci", now=t0)
                self.assertFalse(w_bad.passed)
                self.assertEqual(w_bad.review_stage, 0)
                self.assertEqual(w_bad.record.last_wrong_spelling, "penci")
                due_after_wrong = [r.word for r in trainer.get_due_words("stu_en1", as_of=t0)]
                self.assertIn("pencil", due_after_wrong)

                # 2) 拼对 pencil -> 推进 stage=1，+1 天复测
                w_ok1 = trainer.submit_dictation_attempt("stu_en1", "pencil", "pencil", now=t0)
                self.assertTrue(w_ok1.passed)
                self.assertEqual(w_ok1.review_stage, 1)
                self.assertIn("2026-12-12", w_ok1.next_review_at)
                # 当天不再到期，+1 天后到期
                self.assertNotIn("pencil", [r.word for r in trainer.get_due_words("stu_en1", as_of=t0)])
                t1 = t0 + timedelta(days=1)
                self.assertIn("pencil", [r.word for r in trainer.get_due_words("stu_en1", as_of=t1)])

                # 3) 第 2 次复测再对 -> stage=2，+3 天复测
                w_ok2 = trainer.submit_dictation_attempt("stu_en1", "pencil", "pencil", now=t1)
                self.assertEqual(w_ok2.review_stage, 2)
                self.assertIn("2026-12-15", w_ok2.next_review_at)

    def test_english_mistake_coach_3_step_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                grader = K12PaperGrader(store=store, use_vector_kb=False)
                paper = ExamPaper(
                    paper_id="p_en_coach",
                    title="PEP 三上 Unit 4 随堂测",
                    student_id="stu_coach",
                    grade="小学三年级上册",
                    subject="英语",
                    questions=[
                        ExamQuestion(
                            question_id="q1",
                            seq_no=1,
                            question_type=K12QuestionType.DICTATION,
                            prompt="听录音拼写单词（大象）",
                            max_score=10,
                            knowledge_keys=["en_06_articles_a_an_the"],
                            exact_answer="elephant",
                            audio_script="elephant",
                        )
                    ],
                    student_answers={"q1": "elefant"},
                )
                grader.grade_paper(paper, auto_save=True)
                due = store.get_due_mistakes("stu_coach")
                self.assertEqual(len(due), 1)
                mk = due[0]

                coach = MistakeCoach(store=store)
                # Step 1 启动重做（隐藏答案）
                card = coach.start_retry(mk, hint_level=1, grade="小学三年级上册")
                self.assertFalse(card.hint.reveals_final_answer)
                self.assertEqual(card.status, MistakeStatus.RETRYING)

                # Step 1 再次拼错 -> 给出 Level 2 骨架提示与英语前置基础（en_02_letters_phonics）
                fail_out = coach.submit_retry(mk, "elephnt", current_hint_level=1, grade="小学三年级上册")
                self.assertFalse(fail_out.passed)
                self.assertIn("e _ _ _ _ _ _ t", fail_out.next_hint.hint_content)
                self.assertIn("en_02_letters_phonics", fail_out.recommended_prereqs)

                # Step 1 拼对 -> 自动推进 VERIFYING + Step 2 提炼英语避坑口诀
                ok_out = coach.submit_retry(mk, "elephant", current_hint_level=2, grade="小学三年级上册")
                self.assertTrue(ok_out.passed)
                self.assertEqual(ok_out.mistake.status, MistakeStatus.VERIFYING)
                self.assertTrue(bool(ok_out.pitfall_note))

                # Step 3 生成英语同考点变式题并通过验收 -> MASTERED
                variant = coach.generate_variant(ok_out.mistake, grade="小学三年级上册", semester="上册")
                self.assertTrue(variant.knowledge_keys[0].startswith("en_"))
                var_out = coach.verify_variant(
                    ok_out.mistake,
                    variant,
                    variant.exact_answer or "",
                    grade="小学三年级上册",
                )
                self.assertTrue(var_out.passed)
                self.assertEqual(var_out.mistake.status, MistakeStatus.MASTERED)
                self.assertEqual(var_out.review_stage, 1)

    def test_english_expander_deep_dive_and_subject_isolated_study_plans(self) -> None:
        exp = KnowledgeExpander()
        rep = exp.expand("en_16_there_be_sentence", direction=ExpansionDirection.ALL, grade="小学五年级", semester="上册", subject="英语")
        self.assertIn("en_08_prepositions_place", rep.prereq_keys)
        self.assertIn("en_10_do_like_have", rep.contrast_keys)
        self.assertIn("There have", rep.contrast_section)
        self.assertGreaterEqual(len(rep.flashcards), 2)

        dd = exp.deep_dive("一般过去时", grade="小学六年级", semester="下册", subject="英语")
        self.assertEqual(dd.resolved_knowledge_key, "en_24_past_simple")
        self.assertIn("Did you went", dd.dim3_boundary_and_counterexamples)

        # 验证同一学生在数学与英语双学科下方案完全隔离，互不污染
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                grader = K12PaperGrader(store=store, use_vector_kb=False)
                # 同时写入一道数学错题和一道英语错题 + 英语词汇
                math_paper = ExamPaper(
                    paper_id="pm1",
                    title="数学测",
                    student_id="stu_dual",
                    grade="小学三年级上册",
                    subject="数学",
                    questions=[
                        ExamQuestion(
                            question_id="mq1",
                            seq_no=1,
                            question_type=K12QuestionType.CALCULATION,
                            prompt="1/8 + 3/8 =",
                            max_score=10,
                            knowledge_keys=["08_分数加减法"],
                            exact_answer="1/2",
                        )
                    ],
                    student_answers={"mq1": "4/16"},
                )
                en_paper = ExamPaper(
                    paper_id="pe1",
                    title="英语测",
                    student_id="stu_dual",
                    grade="小学三年级上册",
                    subject="英语",
                    questions=[
                        ExamQuestion(
                            question_id="eq1",
                            seq_no=1,
                            question_type=K12QuestionType.DICTATION,
                            prompt="拼写",
                            max_score=10,
                            knowledge_keys=["en_06_articles_a_an_the"],
                            exact_answer="apple",
                            audio_script="apple",
                        )
                    ],
                    student_answers={"eq1": "aple"},
                )
                grader.grade_paper(math_paper, auto_save=True)
                grader.grade_paper(en_paper, auto_save=True)
                VocabTrainer(store=store).seed_unit_vocab("stu_dual", grade=3, semester="上册", unit_hint="Unit 1")

                planner = StudyPlanGenerator(store=store)
                en_plan = planner.generate_plan("stu_dual", horizon_days=7, grade="小学三年级", semester="上册", subject="英语")
                math_plan = planner.generate_plan("stu_dual", horizon_days=7, grade="小学三年级", semester="上册", subject="数学")

                self.assertTrue(all(k.startswith("en_") for k in en_plan.priority_knowledge_order))
                self.assertTrue(all(not k.startswith("en_") for k in math_plan.priority_knowledge_order))
                # 英语前置拓扑：en_02_letters_phonics 排在 en_06_articles_a_an_the 前面
                self.assertLess(
                    en_plan.priority_knowledge_order.index("en_02_letters_phonics"),
                    en_plan.priority_knowledge_order.index("en_06_articles_a_an_the"),
                )
                en_md = render_study_plan_md(en_plan)
                self.assertIn("手机一键播音抽查", en_md)
                self.assertIn("单词听写", en_md)


if __name__ == "__main__":
    unittest.main()
