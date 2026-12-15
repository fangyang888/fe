"""M2 离线单元测试（0 API 费用，标准库 unittest 可直接运行）。

覆盖：
1. `LessonTutor.build_syllabus` 目录清洗、去重合并、上下册文件名归一化、正课/练习区分与知识点挂载；
2. `LessonTutor.teach_lesson` 5 步互动课、默认防剧透、lesson_progress 落盘；
3. `LessonTutor.give_hint` Level 1/2 防剧透脱敏 + Level 3 分步精讲与追问；
4. `QuestionGenerator` 4 种模式、防超纲硬拦截、`sympy` 自动验算纠错、学生/教师双卷；
5. M2 出卷 -> M1 `K12PaperGrader` 端到端闭环。

运行方式：
    .venv/bin/python -m unittest discover -s src/langgraph_py/k12_tutor/tests -p "test_*.py" -v
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor import (
    K12MistakeType,
    K12PaperGrader,
    K12StudyStore,
    LessonKind,
    LessonTutor,
    MistakeRecord,
    MockK12LLM,
    QuestionGenMode,
    QuestionGenerator,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


class TestLessonTutor(unittest.TestCase):
    """覆盖课表清洗、5 步互动讲课与三阶脚手架提示。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = K12StudyStore(Path(self._tmpdir.name) / "m2_study.db")
        self.tutor = LessonTutor(kb_dir=REAL_K12_KB_DIR, llm=None, store=self.store)

    def tearDown(self) -> None:
        self.store.close()
        self._tmpdir.cleanup()

    def test_build_syllabus_grade3_unit8_cleaning_and_dedup(self) -> None:
        if not (REAL_K12_KB_DIR / "kb_meta.db").exists():
            self.skipTest("缺少真实 data/k12_kb_data/kb_meta.db")

        lessons = self.tutor.build_syllabus("三年级", "上册", unit_filter="8 分数的初步认识")
        titles = [item.section_title for item in lessons]

        # 应保留核心正课节与练习节，过滤掉 OCR 碎片标题
        self.assertIn("几分之一", titles)
        self.assertIn("几分之几", titles)
        self.assertIn("2. 分数的简单计算", titles)
        self.assertIn("3. 分数的简单应用", titles)
        self.assertIn("练习二十", titles)
        for noise in ("看图写出分数。 2", "= - 1 1 4 3", "看图计算。 1", "亲爱的同学：", "目 录"):
            self.assertNotIn(noise, titles)

        # 验证正课与练习区分、doc_ids 聚合合并（含子卡片如 做一做/阅读与理解）以及知识点自动挂载
        sec_app = next(i for i in lessons if i.section_title == "3. 分数的简单应用")
        self.assertEqual(sec_app.lesson_kind, LessonKind.LECTURE)
        self.assertGreaterEqual(len(sec_app.doc_ids), 4)
        self.assertIn("07_分数的意义与大小", sec_app.knowledge_keys)
        self.assertIn("08_分数加减法", sec_app.knowledge_keys)

        ex_20 = next(i for i in lessons if i.section_title == "练习二十")
        self.assertEqual(ex_20.lesson_kind, LessonKind.EXERCISE)

        # include_exercises=False 时只保留非练习课节
        lectures_only = self.tutor.build_syllabus(
            "三年级", "上册", unit_filter="8 分数的初步认识", include_exercises=False
        )
        self.assertTrue(all(i.lesson_kind != LessonKind.EXERCISE for i in lectures_only))

    def test_build_syllabus_filename_normalization_and_grade1_fallback(self) -> None:
        # 三年级下册文件名无空格（义务教育教科书·数学三年级下册.pdf），应同样顺利解析
        g3_dn = self.tutor.build_syllabus("三年级", "下册")
        self.assertTrue(len(g3_dn) > 0)

        # 一年级上册目录嵌套在 `目 录` 下，也应解析出全部 9 个单元并挂载真实教材 doc_ids
        g1_up = self.tutor.build_syllabus("一年级", "上册")
        self.assertTrue(len(g1_up) >= 4)
        if (REAL_K12_KB_DIR / "kb_meta.db").exists():
            g1_units = list(dict.fromkeys(i.unit_title for i in g1_up))
            self.assertEqual(len(g1_units), 9)
            self.assertTrue(all(len(i.doc_ids) > 0 for i in g1_up))

    def test_build_syllabus_grade4_down_and_all_12_terms_full_units(self) -> None:
        if not (REAL_K12_KB_DIR / "kb_meta.db").exists():
            self.skipTest("缺少真实 data/k12_kb_data/kb_meta.db")

        # 重点回归：四年级下册为扁平 2 级目录，应完整解析全部 10 个单元（不再只剩 5 节小数子节）
        g4_dn = self.tutor.build_syllabus("四年级", "下册")
        g4_units = list(dict.fromkeys(i.unit_title for i in g4_dn))
        self.assertEqual(
            g4_units,
            [
                "1 四则运算",
                "2 观察物体（二）",
                "3 运算律",
                "4 小数的意义和性质",
                "5 三角形",
                "6 小数的加法和减法",
                "7 图形的运动（二）",
                "8 平均数与条形统计图",
                "9 数学广角-鸡兔同笼",
                "10 总复习",
            ],
        )
        g4_titles = {i.section_title for i in g4_dn}
        for must_have in (
            "加、减法的意义和各部分间的关系",
            "括号",
            "观察物体（二）",
            "加法运算律",
            "乘法运算律",
            "1. 小数的意义和读写法",
            "三角形的特性",
            "三角形的内角和",
            "小数加减法",
            "轴对称",
            "平移",
            "平均数",
            "复式条形统计图",
            "数学广角-鸡兔同笼",
            "总复习",
        ):
            self.assertIn(must_have, g4_titles)
        self.assertTrue(all(len(i.doc_ids) > 0 for i in g4_dn))

        # 验证扁平目录中紧跟首节后的单元横幅正文被合并进首节（轴对称/平均数）而非丢失
        sec_axis = next(i for i in g4_dn if i.section_title == "轴对称")
        self.assertGreaterEqual(len(sec_axis.doc_ids), 2)
        sec_avg = next(i for i in g4_dn if i.section_title == "平均数")
        self.assertGreaterEqual(len(sec_avg.doc_ids), 4)

        # 验证 unit_filter 与全课表 lesson_id 一致，可直接交给 teach_lesson(lesson_id=...)
        filtered = self.tutor.build_syllabus("四年级", "下册", unit_filter="三角形")
        self.assertTrue(len(filtered) >= 3)
        pack = self.tutor.teach_lesson(
            "stu_g4_dn",
            lesson_id=filtered[0].lesson_id,
            grade="四年级",
            semester="下册",
        )
        self.assertEqual(pack.lesson.unit_title, "5 三角形")

        # 覆盖全部 12 册人教版数学教材：每册所有官方单元均完整解析且挂载真实 doc_ids
        expected_unit_counts = {
            ("一年级", "上册"): 9,
            ("一年级", "下册"): 8,
            ("二年级", "上册"): 9,
            ("二年级", "下册"): 10,
            ("三年级", "上册"): 10,
            ("三年级", "下册"): 9,
            ("四年级", "上册"): 9,
            ("四年级", "下册"): 10,
            ("五年级", "上册"): 8,
            ("五年级", "下册"): 9,
            ("六年级", "上册"): 9,
            ("六年级", "下册"): 6,
        }
        for (grade, sem), expected_cnt in expected_unit_counts.items():
            items = self.tutor.build_syllabus(grade, sem)
            units = list(dict.fromkeys(i.unit_title for i in items))
            self.assertEqual(len(units), expected_cnt, f"{grade}{sem} 单元数不匹配: {units}")
            self.assertTrue(all(len(i.doc_ids) > 0 for i in items), f"{grade}{sem} 存在空 doc_ids 课节")
            for u in units:
                if "总复习" in u or "整理和复习" in u:
                    continue
                first_in_u = next(i for i in items if i.unit_title == u)
                self.assertTrue(first_in_u.knowledge_keys, f"{grade}{sem} {u} 缺少 knowledge_keys")

    def test_teach_lesson_5_steps_no_spoiler_and_progress_saved(self) -> None:
        lessons = self.tutor.build_syllabus("三年级", "上册", unit_filter="8 分数的初步认识", include_exercises=False)
        first_lesson = lessons[0]

        pack = self.tutor.teach_lesson("stu_m2", lesson=first_lesson)
        self.assertTrue(pack.step1_goal_and_hook)
        self.assertTrue(pack.step2_core_breakdown)
        self.assertTrue(pack.step3_spot_the_mistake)
        self.assertTrue(len(pack.step4_micro_quiz) >= 1)
        self.assertTrue(pack.step5_memory_chant)

        # 默认学生视图隐藏答案，不剧透
        md_hidden = pack.to_markdown(show_answers=False)
        self.assertIn("答案已隐藏", md_hidden)
        self.assertNotIn("**参考答案**", md_hidden)

        md_shown = pack.to_markdown(show_answers=True)
        self.assertIn("**参考答案**", md_shown)

        # 验证 lesson_progress 已落盘 SQLite
        progress = self.store.get_lesson_progress("stu_m2")
        self.assertEqual(len(progress), 1)
        self.assertEqual(progress[0]["lesson_id"], first_lesson.lesson_id)

    def test_give_hint_3_levels_and_anti_spoiler_scrub(self) -> None:
        # 离线三阶提示
        h1 = self.tutor.give_hint("计算：1/8 + 3/8 =", "4/16", hint_level=1, expected_answer="1/2")
        h2 = self.tutor.give_hint("计算：1/8 + 3/8 =", "4/16", hint_level=2, expected_answer="1/2")
        h3 = self.tutor.give_hint("计算：1/8 + 3/8 =", "4/16", hint_level=3, expected_answer="1/2")
        self.assertFalse(h1.reveals_final_answer)
        self.assertFalse(h2.reveals_final_answer)
        self.assertTrue(h3.reveals_final_answer)
        self.assertTrue(bool(h3.follow_up_check))

        # Mock LLM 在 Level 1 意外吐出答案 "20厘米"，应被防剧透护栏脱敏
        leaky_llm = MockK12LLM(
            responses=[
                json.dumps(
                    {
                        "hint_title": "提示",
                        "hint_content": "先算长加宽再乘 2，答案就是 20厘米。",
                        "follow_up_check": "",
                    },
                    ensure_ascii=False,
                )
            ]
        )
        tutor_llm = LessonTutor(kb_dir=REAL_K12_KB_DIR, llm=leaky_llm)
        safe_h1 = tutor_llm.give_hint("求周长", "", hint_level=1, expected_answer="20厘米")
        self.assertNotIn("20厘米", safe_h1.hint_content)
        self.assertIn("待你自己算出", safe_h1.hint_content)


class TestQuestionGenerator(unittest.TestCase):
    """覆盖 4 种出题模式、防超纲拦截、sympy 自动纠错以及与 M1 改卷引擎的端到端衔接。"""

    def test_sympy_auto_correction_and_out_of_syllabus_rejection(self) -> None:
        # Mock LLM 故意产出 3 道题：
        # 1) 算错的三年级分数题（verify_expr='1/7 + 3/7' 但 LLM 错写 exact_answer='4/14'）-> 应被 Python 自动修正为 '4/7'
        # 2) 未约分的分数题（verify_expr='1/8 + 3/8' 但 LLM 写 '4/8'）-> 应被自动修正为 '1/2'
        # 3) 超纲六年级方程/负数题 -> 应被三年级大纲硬拦截！
        mock_payload = json.dumps(
            {
                "title": "三年级分数随堂测",
                "questions": [
                    {
                        "question_type": "calculation",
                        "prompt": "计算：1/7 + 3/7 =",
                        "max_score": 15,
                        "knowledge_keys": ["08_分数加减法"],
                        "exact_answer": "4/14",
                        "verify_expr": "1/7 + 3/7",
                        "require_simplified": True,
                        "reference_solution": "同分母相加得 4/7。",
                        "common_pitfall": "分母也相加",
                    },
                    {
                        "question_type": "calculation",
                        "prompt": "计算并化简：1/8 + 3/8 =",
                        "max_score": 15,
                        "knowledge_keys": ["08_分数加减法"],
                        "exact_answer": "4/8",
                        "verify_expr": "1/8 + 3/8",
                        "require_simplified": True,
                        "reference_solution": "4/8 约分为 1/2。",
                    },
                    {
                        "question_type": "calculation",
                        "prompt": "解方程：2x + 5 = 15，并且比较负数 -3 和 -5 的大小。",
                        "max_score": 20,
                        "knowledge_keys": ["13_用字母表示数与方程"],
                        "exact_answer": "5",
                        "verify_expr": "(15 - 5) / 2",
                    },
                ],
            },
            ensure_ascii=False,
        )
        gen = QuestionGenerator(llm=MockK12LLM(responses=[mock_payload]))
        bundle = gen.generate(
            mode=QuestionGenMode.MICRO_QUIZ,
            grade="三年级",
            semester="上册",
            knowledge_keys=["08_分数加减法"],
        )

        # 超纲题被拦截，只留 2 道合规题
        self.assertEqual(bundle.rejected_out_of_syllabus, 1)
        self.assertEqual(len(bundle.paper.questions), 2)

        # Python sympy 自动修正了两道题的标准答案
        self.assertEqual(bundle.paper.questions[0].exact_answer, "4/7")
        self.assertEqual(bundle.paper.questions[1].exact_answer, "1/2")
        corrected = [a for a in bundle.verification_audit if a.status == "auto_corrected"]
        self.assertEqual(len(corrected), 2)

        # 学生卷严禁泄露答案与参考解析
        self.assertNotIn("4/7", bundle.student_paper_md)
        self.assertNotIn("参考解析", bundle.student_paper_md)
        self.assertIn("4/7", bundle.teacher_key_md)

    def test_all_four_modes_offline_and_m2_to_m1_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = K12StudyStore(Path(tmpdir) / "e2e_m2_m1.db")
            try:
                tutor = LessonTutor(kb_dir=REAL_K12_KB_DIR, llm=None, store=store)
                lessons = tutor.build_syllabus(
                    "三年级", "上册", unit_filter="8 分数的初步认识", include_exercises=False
                )
                first_lesson = lessons[0]

                gen = QuestionGenerator(llm=None)

                # 1) 随堂 4 题卷 -> 模拟作答 -> 直接交给 M1 K12PaperGrader 批改
                quiz_bundle = gen.generate(
                    mode=QuestionGenMode.MICRO_QUIZ,
                    lesson=first_lesson,
                    student_id="stu_e2e",
                    num_questions=4,
                )
                self.assertEqual(len(quiz_bundle.paper.questions), 4)

                # 构造模拟作答（前两题按标准答案作答，后两题故意留空/填错以触发错题沉淀）
                sim_answers: dict[str, str] = {}
                for idx, q in enumerate(quiz_bundle.paper.questions):
                    if idx < 2 and q.exact_answer:
                        sim_answers[q.question_id] = q.exact_answer
                    else:
                        sim_answers[q.question_id] = ""
                quiz_bundle.paper.student_answers = sim_answers

                grader = K12PaperGrader(kb_dir=REAL_K12_KB_DIR, llm=None, store=store, use_vector_kb=False)
                report = grader.grade_paper(quiz_bundle.paper, auto_save=True)
                self.assertGreater(report.total_score, 0)
                self.assertLess(report.total_score, report.max_score)
                self.assertGreaterEqual(report.auto_recorded_mistakes, 1)

                # 2) 用沉淀的错题生成 mistake_variant 变式卷
                due = store.get_due_mistakes("stu_e2e")
                self.assertTrue(len(due) >= 1)
                var_bundle = gen.generate(
                    mode=QuestionGenMode.MISTAKE_VARIANT,
                    grade="三年级",
                    semester="上册",
                    mistake=due[0],
                    num_questions=2,
                )
                self.assertEqual(len(var_bundle.paper.questions), 2)

                # 3) unit_exam & deep_thinking 模式均可稳定产出
                exam_bundle = gen.generate(
                    mode=QuestionGenMode.UNIT_EXAM,
                    grade="三年级",
                    semester="上册",
                    knowledge_keys=["07_分数的意义与大小", "08_分数加减法", "18_平面图形与周长"],
                    num_questions=6,
                )
                self.assertEqual(len(exam_bundle.paper.questions), 6)

                deep_bundle = gen.generate(
                    mode=QuestionGenMode.DEEP_THINKING,
                    grade="三年级",
                    semester="上册",
                    knowledge_keys=["07_分数的意义与大小"],
                    num_questions=2,
                )
                self.assertEqual(len(deep_bundle.paper.questions), 2)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
