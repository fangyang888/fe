"""E2 里程碑离线单测（0 API 费用）：英语确定性校验器 + 听力/听写/连词成句/读写全流程改卷闭环。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor.english_verifier import (
    detect_common_english_grammar_pitfalls,
    expand_english_contractions,
    levenshtein_distance,
    validate_sentence_order_tokens,
    verify_english_sentence,
    verify_english_spelling,
)
from langgraph_py.k12_tutor.llm import MockK12LLM
from langgraph_py.k12_tutor.paper_grader import K12PaperGrader
from langgraph_py.k12_tutor.schemas import ExamPaper, ExamQuestion, K12MistakeType, K12QuestionType
from langgraph_py.k12_tutor.store import K12StudyStore


class TestEnglishVerifier(unittest.TestCase):
    def test_spelling_exact_proper_noun_and_near_miss(self) -> None:
        # 1) 普通名词首字母大写（平板自动大写）不冤枉扣分
        ok_auto_cap = verify_english_spelling("Apple", "apple", max_score=10)
        self.assertTrue(ok_auto_cap.is_full_score)
        self.assertEqual(ok_auto_cap.awarded_score, 10.0)

        # 2) 专有名词小写（monday -> Monday）扣规范分 80% + FORMAT_INCOMPLETE
        prop = verify_english_spelling("monday", "Monday", max_score=10)
        self.assertFalse(prop.is_full_score)
        self.assertEqual(prop.awarded_score, 8.0)
        self.assertEqual(prop.mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])

        # 3) 少 1 个字母近形笔误（aple -> apple）与相邻字母写反（form -> from）
        near = verify_english_spelling("aple", "apple", max_score=10)
        self.assertFalse(near.is_full_score)
        self.assertEqual(near.awarded_score, 3.0)
        self.assertEqual(near.mistake_types, [K12MistakeType.CARELESS_CALCULATION])
        self.assertIn("[p]", near.spelling_diff)

        trans = verify_english_spelling("form", "from", max_score=10)
        self.assertEqual(trans.mistake_types, [K12MistakeType.CARELESS_CALCULATION])
        self.assertIn("写反", trans.feedback)

        # 4) 完全不会 / 空白
        wrong = verify_english_spelling("banana", "elephant", max_score=10)
        self.assertEqual(wrong.awarded_score, 0.0)
        self.assertEqual(wrong.mistake_types, [K12MistakeType.CONCEPT_GAP])

        blank = verify_english_spelling("", "elephant", max_score=10)
        self.assertEqual(blank.awarded_score, 0.0)
        self.assertEqual(blank.mistake_types, [K12MistakeType.STRATEGY_STUCK])
        self.assertEqual(levenshtein_distance("apple", "aple"), 1)

    def test_sentence_contractions_format_word_order_and_pitfalls(self) -> None:
        # 1) 缩写等价满分（I'm <-> I am，弯引号兼容）
        self.assertEqual(expand_english_contractions("I’m Sarah."), "i am sarah.")
        res_eq = verify_english_sentence("I am Sarah.", "I'm Sarah.", max_score=10)
        self.assertTrue(res_eq.is_full_score)
        self.assertEqual(res_eq.awarded_score, 10.0)

        # 2) 语序全对但句首漏大写 + 句尾漏问号 -> 80% 部分分 + FORMAT_INCOMPLETE
        res_fmt = verify_english_sentence("what is your name", "What's your name?", max_score=10)
        self.assertFalse(res_fmt.is_full_score)
        self.assertEqual(res_fmt.awarded_score, 8.0)
        self.assertEqual(res_fmt.mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])
        self.assertIn("`?`", res_fmt.feedback)

        # 3) 词袋全对但语序排错（连词成句典型错）
        res_order = verify_english_sentence("Your name what is?", "What is your name?", max_score=10)
        self.assertFalse(res_order.is_full_score)
        self.assertEqual(res_order.awarded_score, 2.0)
        self.assertEqual(res_order.mistake_types, [K12MistakeType.CONCEPT_GAP])
        self.assertIn("语序", res_order.feedback)

        # 4) 确定性小学语法陷阱检测
        pitfalls = detect_common_english_grammar_pitfalls(
            "There have a apple and He are happy. Did you went there?"
        )
        joined = "\n".join(pitfalls)
        self.assertIn("an apple", joined)
        self.assertIn("There is / There are", joined)
        self.assertIn("is", joined)
        self.assertIn("go", joined)

        # 5) 连词成句词袋自检
        ok_bag, _ = validate_sentence_order_tokens(["name", "What's", "your"], "What's your name?")
        self.assertTrue(ok_bag)
        bad_bag, msg = validate_sentence_order_tokens(["name", "What's"], "What's your name?")
        self.assertFalse(bad_bag)
        self.assertIn("your", msg)


class TestEnglishPaperGraderEndToEnd(unittest.TestCase):
    def _build_english_paper(self) -> ExamPaper:
        return ExamPaper(
            paper_id="en_g3_u1_demo_01",
            title="PEP 三年级上册·Unit 1-5 听力与读写综合测",
            student_id="stu_lily",
            grade="小学三年级上册",
            subject="英语",
            questions=[
                ExamQuestion(
                    question_id="q1",
                    seq_no=1,
                    question_type=K12QuestionType.LISTENING_CHOICE,
                    prompt="听录音，选出你听到的问候语。A. Goodbye!  B. Hello, I'm Sarah!  C. Good afternoon!",
                    max_score=15,
                    knowledge_keys=["en_01_greetings_intro"],
                    exact_answer="B",
                    audio_script="Hello, I'm Sarah! Nice to meet you!",
                    reference_solution="录音中说的是 Hello, I'm Sarah!，应选 B。",
                ),
                ExamQuestion(
                    question_id="q2",
                    seq_no=2,
                    question_type=K12QuestionType.DICTATION,
                    prompt="听录音，拼写出你听到的水果单词。",
                    max_score=15,
                    knowledge_keys=["en_02_letters_phonics", "en_04_food_numbers"],
                    exact_answer="apple",
                    audio_script="apple",
                    reference_solution="apple（苹果），拆成 ap-ple 记忆。",
                ),
                ExamQuestion(
                    question_id="q3",
                    seq_no=3,
                    question_type=K12QuestionType.DICTATION,
                    prompt="听录音，拼写出星期一的英文单词。",
                    max_score=15,
                    knowledge_keys=["en_17_days_months_ordinals"],
                    exact_answer="Monday",
                    audio_script="Monday",
                    reference_solution="Monday（星期一），首字母必须大写。",
                ),
                ExamQuestion(
                    question_id="q4",
                    seq_no=4,
                    question_type=K12QuestionType.SENTENCE_ORDER,
                    prompt="连词成句：name / What's / your (?)",
                    max_score=15,
                    knowledge_keys=["en_01_greetings_intro"],
                    exact_answer="What's your name?",
                    accepted_answers=["What is your name?"],
                    reference_solution="What's your name?",
                ),
                ExamQuestion(
                    question_id="q5",
                    seq_no=5,
                    question_type=K12QuestionType.SENTENCE_ORDER,
                    prompt="连词成句：an / I / apple / have (.)",
                    max_score=15,
                    knowledge_keys=["en_06_articles_a_an_the"],
                    exact_answer="I have an apple.",
                    reference_solution="I have an apple.",
                ),
                ExamQuestion(
                    question_id="q6",
                    seq_no=6,
                    question_type=K12QuestionType.READING_WRITING,
                    prompt="用 1~2 句英文向新同学打招呼并介绍自己的名字和喜欢的颜色。",
                    max_score=25,
                    knowledge_keys=["en_01_greetings_intro", "en_03_colors_body_animals"],
                    exact_answer="Hello! I'm Lily. I like red.",
                    reference_solution="Hello! I'm Lily. I like red.",
                ),
            ],
            student_answers={
                "q1": "A",                       # 听力选错 -> 应解锁听力原文 + 挂载英语证据
                "q2": "aple",                    # 漏 1 字母笔误 -> 30% = 4.5 分 + CARELESS_CALCULATION
                "q3": "monday",                  # 专有名词漏大写 -> 80% = 12 分 + FORMAT_INCOMPLETE
                "q4": "What is your name?",      # 缩写等价满分 -> 15 分
                "q5": "i have an apple",         # 漏首字母大写与句号 -> 80% = 12 分 + FORMAT_INCOMPLETE
                "q6": "Hello! I'm Lily. I like red.",  # 完整表达 -> 满分 25 分
            },
        )

    def test_full_english_paper_grading_evidence_and_store_persistence(self) -> None:
        paper = self._build_english_paper()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                grader = K12PaperGrader(store=store, llm=None, use_vector_kb=False)
                report = grader.grade_paper(paper, auto_save=True)

                by_id = {r.question_id: r for r in report.question_results}
                # q1 听力错题应解锁 audio_script 原文并回查英语概念/教材证据
                self.assertEqual(by_id["q1"].awarded_score, 0.0)
                self.assertIn("Hello, I'm Sarah!", by_id["q1"].rewrite_demo)
                self.assertTrue(len(by_id["q1"].evidence_paths) >= 1)

                # q2 听写近形笔误
                self.assertEqual(by_id["q2"].awarded_score, 4.5)
                self.assertEqual(by_id["q2"].mistake_types, [K12MistakeType.CARELESS_CALCULATION])
                self.assertIn("听写原文", by_id["q2"].rewrite_demo)

                # q3 专有名词小写
                self.assertEqual(by_id["q3"].awarded_score, 12.0)
                self.assertEqual(by_id["q3"].mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])

                # q4 缩写等价满分
                self.assertTrue(by_id["q4"].is_full_score)
                self.assertEqual(by_id["q4"].awarded_score, 15.0)

                # q5 大小写+标点扣规范分
                self.assertEqual(by_id["q5"].awarded_score, 12.0)
                self.assertEqual(by_id["q5"].mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])

                # q6 离线英语 4 步 Rubric 满分
                self.assertTrue(by_id["q6"].is_full_score)
                self.assertEqual(by_id["q6"].awarded_score, 25.0)

                # Python 精确汇总总分：0 + 4.5 + 12 + 15 + 12 + 25 = 68.5 / 100
                self.assertEqual(report.total_score, 68.5)
                self.assertEqual(report.max_score, 100.0)
                self.assertEqual(report.auto_recorded_mistakes, 4)

                # 家长总结使用英语专属话术（大小写+标点，而非数学约分/单位）
                self.assertIn("句首大写", report.summary_for_parent)
                self.assertNotIn("约分", report.summary_for_parent)

                # 确认英语错题与掌握度正确落盘 SQLite
                due = store.get_due_mistakes("stu_lily")
                self.assertEqual(len(due), 4)
                mastery = store.get_student_mastery("stu_lily")
                self.assertTrue(any(m.knowledge_key == "en_01_greetings_intro" for m in mastery))

    def test_english_writing_llm_rubric_clamping_and_fallback(self) -> None:
        q = ExamQuestion(
            question_id="q_write",
            seq_no=1,
            question_type=K12QuestionType.READING_WRITING,
            prompt="Write 2 sentences about your favourite animal.",
            max_score=20,
            knowledge_keys=["en_03_colors_body_animals"],
            reference_solution="I like pandas. They are black and white.",
        )
        # Mock LLM 返回超满分单步分（测试 Python 强制钳制）
        mock_llm = MockK12LLM(
            responses=[
                """{
                    "step_evaluations": [
                        {"step_id": "E1_CONTENT", "awarded_score": 999, "status": "full", "student_quote": "I like panda", "comment": "切题"},
                        {"step_id": "E2_VOCAB", "awarded_score": 5, "status": "full", "student_quote": "panda", "comment": "词汇正确"},
                        {"step_id": "E3_GRAMMAR", "awarded_score": 3, "status": "partial", "student_quote": "I like panda", "comment": "复数应为 pandas"},
                        {"step_id": "E4_FORMAT", "awarded_score": 0, "status": "missing", "student_quote": "I like panda", "comment": "漏句号"}
                    ],
                    "mistake_types": ["concept_gap", "format_incomplete"],
                    "kid_friendly_feedback": "写得很棒，记得 pandas 用复数并加句号！",
                    "rewrite_demo": "I like pandas."
                }"""
            ]
        )
        grader = K12PaperGrader(llm=mock_llm, use_vector_kb=False)
        res = grader.grade_question(q, "I like panda", grade="小学三年级上册", subject="英语")
        # 钳制后：E1=8, E2=5, E3=3, E4=0 -> 总分 16.0（绝不被 999 撑爆）
        self.assertEqual(res.awarded_score, 16.0)
        self.assertFalse(res.is_full_score)
        self.assertEqual(res.grading_method, "llm_rubric")

        # Mock LLM 输出全乱码 -> 优雅降级并标 needs_human_review=True，绝不静默判 0
        bad_llm = MockK12LLM(responses=["not json", "still broken", "invalid"])
        grader_bad = K12PaperGrader(llm=bad_llm, use_vector_kb=False)
        fb = grader_bad.grade_question(q, "I like pandas. They are cute.", grade="小学三年级上册", subject="英语")
        self.assertTrue(fb.needs_human_review)
        self.assertGreater(fb.awarded_score, 0.0)


if __name__ == "__main__":
    unittest.main()
