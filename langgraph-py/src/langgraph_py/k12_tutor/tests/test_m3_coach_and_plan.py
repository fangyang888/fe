"""M3 离线单元测试（0 API 费用，标准库 unittest 可直接运行）。

覆盖：
1. `MistakeCoach` 完整三步消错法（隐解析重做 -> 错时前置提醒 -> 对时提炼避坑口诀 -> 变式题验证 -> MASTERED + 遗忘曲线）；
2. `KnowledgeExpander` 三维拓展（prereq / contrast / extension / all）+ 4 维深入研究；
3. `StudyPlanGenerator` 前置拓扑补弱顺序、按错因配比任务、7/14 天计划落盘、家长 3 分钟抽查话术与新学生冷启动。

运行方式：
    .venv/bin/python -m unittest discover -s src/langgraph_py/k12_tutor/tests -p "test_*.py" -v
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from langgraph_py.k12_tutor import (
    ExamPaper,
    ExamQuestion,
    ExpansionDirection,
    K12PaperGrader,
    K12QuestionType,
    K12StudyStore,
    KnowledgeExpander,
    MistakeCoach,
    MistakeStatus,
    MockK12LLM,
    StudyPlanGenerator,
    render_study_plan_md,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


def _seed_sample_exam(store: K12StudyStore, student_id: str, now: datetime) -> None:
    """用 M1 改卷引擎写入一份三年级试卷，沉淀真实错题与薄弱掌握度。"""
    paper = ExamPaper(
        paper_id="m3_seed_paper_01",
        title="三年级分数与周长诊断卷",
        student_id=student_id,
        grade="小学三年级上册",
        subject="数学",
        questions=[
            ExamQuestion(
                question_id="q1",
                seq_no=1,
                question_type=K12QuestionType.CALCULATION,
                prompt="计算：1/8 + 3/8 =",
                max_score=20,
                knowledge_keys=["08_分数加减法"],
                exact_answer="1/2",
                require_simplified=True,
                reference_solution="1/8 + 3/8 = 4/8 = 1/2",
            ),
            ExamQuestion(
                question_id="q2",
                seq_no=2,
                question_type=K12QuestionType.CALCULATION,
                prompt="计算：1/6 + 2/6 =",
                max_score=20,
                knowledge_keys=["08_分数加减法"],
                exact_answer="1/2",
                require_simplified=True,
                reference_solution="1/6 + 2/6 = 3/6 = 1/2",
            ),
            ExamQuestion(
                question_id="q3",
                seq_no=3,
                question_type=K12QuestionType.FILL_BLANK,
                prompt="一个长方形长 6 厘米、宽 4 厘米，它的周长是（ ）。",
                max_score=20,
                knowledge_keys=["18_平面图形与周长"],
                exact_answer="20厘米",
                require_unit="厘米",
                reference_solution="(6 + 4) × 2 = 20（厘米）",
            ),
        ],
        student_answers={
            "q1": "4/16",  # CONCEPT_GAP (0/20)
            "q2": "3/6",   # FORMAT_INCOMPLETE (16/20)
            "q3": "20",    # FORMAT_INCOMPLETE (16/20)
        },
    )
    grader = K12PaperGrader(kb_dir=REAL_K12_KB_DIR, llm=None, store=store, use_vector_kb=False)
    report = grader.grade_paper(paper, auto_save=False)
    store.save_grading_report(report, paper, now=now)


class TestMistakeCoach(unittest.TestCase):
    """验证三步消错法完整状态机流转。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = K12StudyStore(Path(self._tmpdir.name) / "m3_coach.db")
        self.t0 = datetime(2026, 12, 11, 9, 0, 0, tzinfo=timezone.utc)
        _seed_sample_exam(self.store, "stu_m3", self.t0)
        self.coach = MistakeCoach(store=self.store, kb_dir=REAL_K12_KB_DIR, llm=None)

    def tearDown(self) -> None:
        self.store.close()
        self._tmpdir.cleanup()

    def test_three_step_remediation_full_lifecycle(self) -> None:
        due = self.coach.pick_due_mistakes("stu_m3", as_of=self.t0)
        self.assertEqual(len(due), 3)
        mk = next(m for m in due if m.question_id == "q1")
        self.assertEqual(mk.status, MistakeStatus.NEW)

        # Step 1a: 开始重做，隐藏答案并给 Level 1 提示 -> RETRYING
        card = self.coach.start_retry(mk, hint_level=1, now=self.t0)
        self.assertEqual(card.status, MistakeStatus.RETRYING)
        self.assertFalse(card.hint.reveals_final_answer)
        self.assertIn("解析与答案已隐藏", card.to_markdown())

        # Step 1b: 故意再错一次 -> 升级至 Level 2 提示并推荐前置知识点 07_分数的意义与大小
        fail_out = self.coach.submit_retry(mk, "4/16", current_hint_level=1, now=self.t0)
        self.assertFalse(fail_out.passed)
        self.assertIsNotNone(fail_out.next_hint)
        assert fail_out.next_hint is not None
        self.assertEqual(fail_out.next_hint.hint_level, 2)
        self.assertIn("07_分数的意义与大小", fail_out.recommended_prereqs)
        self.assertIn("前置基础", fail_out.prereq_advice)

        # Step 1c + Step 2: 原题做对 -> 推进至 VERIFYING + 提炼避坑口诀并写入 SQLite
        ok_out = self.coach.submit_retry(mk, "1/2", current_hint_level=2, now=self.t0)
        self.assertTrue(ok_out.passed)
        self.assertEqual(ok_out.mistake.status, MistakeStatus.VERIFYING)
        self.assertTrue(len(ok_out.pitfall_note) >= 8)
        self.assertEqual(ok_out.mistake.pitfall_note, ok_out.pitfall_note)

        # Step 3a: 生成同考点换场景变式题
        variant = self.coach.generate_variant(ok_out.mistake, grade="三年级", semester="上册")
        self.assertIn("08_分数加减法", variant.knowledge_keys)
        self.assertNotEqual(variant.prompt, mk.question_snapshot.get("prompt"))
        self.assertTrue(bool(variant.exact_answer))

        # Step 3b: 变式题做错 -> 退回 RETRYING，不能虚假掌握
        var_fail = self.coach.verify_variant(ok_out.mistake, variant, "99/100", now=self.t0)
        self.assertFalse(var_fail.passed)
        self.assertEqual(var_fail.mistake.status, MistakeStatus.RETRYING)

        # Step 3c: 变式题做对 -> 推进至 MASTERED + 遗忘曲线 stage=1 (+1天)
        var_ok = self.coach.verify_variant(
            ok_out.mistake, variant, variant.exact_answer or "", now=self.t0
        )
        self.assertTrue(var_ok.passed)
        self.assertEqual(var_ok.mistake.status, MistakeStatus.MASTERED)
        self.assertEqual(var_ok.review_stage, 1)
        self.assertEqual(var_ok.next_review_at, (self.t0 + timedelta(days=1)).isoformat())
        self.assertIn("MASTERED", var_ok.summary_markdown)


class TestKnowledgeExpander(unittest.TestCase):
    """验证三维拓展与四维深入研究模式（离线与 Mock LLM）。"""

    def test_expand_all_and_single_direction(self) -> None:
        exp = KnowledgeExpander(kb_dir=REAL_K12_KB_DIR, llm=None)

        rep_all = exp.expand("08_分数加减法", direction=ExpansionDirection.ALL, grade="小学三年级", semester="上册")
        self.assertIn("07_分数的意义与大小", rep_all.prereq_keys)
        self.assertIn("09_分数乘除法", rep_all.contrast_keys)
        self.assertIn("26_应用题常见数量关系", rep_all.extension_keys)
        self.assertTrue(rep_all.prereq_section)
        self.assertTrue(rep_all.contrast_section)
        self.assertTrue(rep_all.extension_section)
        md_all = rep_all.to_markdown()
        self.assertIn("前置补基", md_all)
        self.assertIn("横向易混对比表", md_all)
        self.assertIn("向上拔高", md_all)
        if (REAL_K12_KB_DIR / "kb_meta.db").exists():
            self.assertTrue(len(rep_all.evidence_paths) >= 1)

        # 仅看 contrast 方向
        rep_c = exp.expand("18_平面图形与周长", direction="contrast", grade="小学三年级")
        self.assertEqual(rep_c.prereq_section, "")
        self.assertEqual(rep_c.extension_section, "")
        self.assertIn("平面图形面积", rep_c.contrast_section)
        self.assertIn("|", rep_c.contrast_section)

    def test_deep_dive_offline_and_mock_llm(self) -> None:
        exp_off = KnowledgeExpander(kb_dir=REAL_K12_KB_DIR, llm=None)
        dd = exp_off.deep_dive("同分母分数加减", grade="小学三年级", semester="上册")
        self.assertEqual(dd.resolved_knowledge_key, "08_分数加减法")
        md = dd.to_markdown()
        for heading in ("① 底层原理", "② 一题多解对比", "③ 边界与反例实验", "④ 出题陷阱与自查口诀"):
            self.assertIn(heading, md)

        mock_llm = MockK12LLM(
            responses=[
                json.dumps(
                    {
                        "dim1_underlying_principle": "原理说明",
                        "dim2_multi_solutions": "解法一 vs 解法二",
                        "dim3_boundary_and_counterexamples": "反例实验",
                        "dim4_traps_and_checklist": "陷阱与口诀",
                    },
                    ensure_ascii=False,
                )
            ]
        )
        exp_llm = KnowledgeExpander(kb_dir=REAL_K12_KB_DIR, llm=mock_llm)
        dd_llm = exp_llm.deep_dive("长方形周长", grade="小学三年级")
        self.assertEqual(dd_llm.resolved_knowledge_key, "18_平面图形与周长")
        self.assertEqual(dd_llm.dim1_underlying_principle, "原理说明")


class TestStudyPlanGenerator(unittest.TestCase):
    """验证前置拓扑补弱顺序、错因配比、7/14 天计划持久化与冷启动。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = K12StudyStore(Path(self._tmpdir.name) / "m3_plan.db")
        self.t0 = datetime(2026, 12, 11, 9, 0, 0, tzinfo=timezone.utc)
        self.planner = StudyPlanGenerator(store=self.store, llm=None)

    def tearDown(self) -> None:
        self.store.close()
        self._tmpdir.cleanup()

    def test_topological_order_mistake_weighting_and_persistence(self) -> None:
        _seed_sample_exam(self.store, "stu_plan", self.t0)

        plan = self.planner.generate_plan(
            "stu_plan",
            horizon_days=7,
            daily_minutes=25,
            grade="小学三年级",
            semester="上册",
            now=self.t0,
        )
        self.assertEqual(plan.horizon_days, 7)
        self.assertEqual(len(plan.daily_schedule), 7)
        self.assertTrue(len(plan.parent_guidance) >= 3)

        # 验证严格前置拓扑顺序：07_分数的意义与大小（前置）排在 08_分数加减法之前；15_量与单位换算 排在 18_平面图形与周长之前
        order = plan.priority_knowledge_order
        self.assertIn("07_分数的意义与大小", order)
        self.assertIn("08_分数加减法", order)
        self.assertLess(order.index("07_分数的意义与大小"), order.index("08_分数加减法"))
        if "15_量与单位换算" in order and "18_平面图形与周长" in order:
            self.assertLess(order.index("15_量与单位换算"), order.index("18_平面图形与周长"))

        # 本次模拟卷有 2 次 format_incomplete vs 1 次 concept_gap -> 应偏向 careless_format_heavy 配比
        all_tasks_text = "\n".join(t for d in plan.daily_schedule for t in d.tasks)
        self.assertIn("三查清单", all_tasks_text)

        # 验证计划落盘 SQLite 且 Markdown 渲染完整
        saved = self.store.get_latest_study_plan("stu_plan")
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.plan_id, plan.plan_id)

        md = render_study_plan_md(plan)
        self.assertIn("家长在家 3 分钟抽查话术", md)
        self.assertIn("Day 1", md)
        self.assertIn("Day 7", md)

    def test_cold_start_and_14_day_plan(self) -> None:
        plan14 = self.planner.generate_plan(
            "stu_brand_new",
            horizon_days=14,
            daily_minutes=20,
            grade="小学三年级",
            semester="上册",
        )
        self.assertEqual(len(plan14.daily_schedule), 14)
        self.assertTrue(all(d.estimated_minutes == 20 for d in plan14.daily_schedule))
        self.assertIn("启航摸底", plan14.diagnosis_summary)


if __name__ == "__main__":
    unittest.main()
