"""M1 离线单元测试（0 API 费用，标准库 unittest 可直接运行）。

运行方式：
    .venv/bin/python -m unittest discover -s src/langgraph_py/k12_tutor/tests -p "test_*.py" -v
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pydantic import BaseModel

from langgraph_py.k12_tutor import (
    ExamPaper,
    ExamQuestion,
    K12MistakeType,
    K12PaperGrader,
    K12QuestionType,
    K12StudyStore,
    KnowledgeRelationType,
    MistakeStatus,
    MockK12LLM,
    ModelTier,
    PRIMARY_MATH_TOPICS,
    PrimaryMathKnowledgeMap,
    RubricStep,
    safe_eval_math_expr,
    verify_choice_answer,
    verify_math_answer,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


class TestMathVerifier(unittest.TestCase):
    """覆盖确定性数学/客观题验算器及 M1 新增高频小学题型与 sympy 安全求值。"""

    def test_choice_and_blank(self) -> None:
        ok = verify_choice_answer("选 B", "B", 5)
        self.assertTrue(ok.is_full_score)
        self.assertEqual(ok.awarded_score, 5)

        tf = verify_choice_answer("√", "对", 2)
        self.assertTrue(tf.is_full_score)

        blank = verify_choice_answer("   ", "A", 5)
        self.assertFalse(blank.is_full_score)
        self.assertEqual(blank.awarded_score, 0)
        self.assertEqual(blank.mistake_types, [K12MistakeType.STRATEGY_STUCK])

    def test_fraction_unsimplified_and_denominator_addition(self) -> None:
        unsimp = verify_math_answer("计算 1/6 + 2/6", "3/6", "1/2", 10, require_simplified=True)
        self.assertFalse(unsimp.is_full_score)
        self.assertEqual(unsimp.awarded_score, 8.0)
        self.assertIn(K12MistakeType.FORMAT_INCOMPLETE, unsimp.mistake_types)

        den_err = verify_math_answer("计算 1/8 + 3/8", "4/16", "1/2", 10)
        self.assertFalse(den_err.is_full_score)
        self.assertEqual(den_err.awarded_score, 0.0)
        self.assertEqual(den_err.mistake_types, [K12MistakeType.CONCEPT_GAP])
        self.assertIn("分母", den_err.feedback)

    def test_units_missing_and_minute_alias_fix(self) -> None:
        miss_unit = verify_math_answer("长方形周长是多少？", "20", "20厘米", 10, require_unit="厘米")
        self.assertFalse(miss_unit.is_full_score)
        self.assertEqual(miss_unit.awarded_score, 8.0)
        self.assertIn(K12MistakeType.FORMAT_INCOMPLETE, miss_unit.mistake_types)

        # 时间语境：期望“分钟”，学生写“30分”应等价满分
        time_ok = verify_math_answer("经过了多长时间？", "30分", "30分钟", 5, require_unit="分钟")
        self.assertTrue(time_ok.is_full_score)
        self.assertEqual(time_ok.awarded_score, 5)

        # 货币语境：期望“分”，学生写“30分钟”不应被误判等价
        money_err = verify_math_answer("3角等于多少分？", "30分钟", "30分", 5, require_unit="分")
        self.assertFalse(money_err.is_full_score)
        self.assertIn(K12MistakeType.FORMAT_INCOMPLETE, money_err.mistake_types)

    def test_quotient_remainder(self) -> None:
        ok1 = verify_math_answer("17 ÷ 3 = ?", "5……2", "5……2", 6)
        ok2 = verify_math_answer("17 ÷ 3 = ?", "商5余2", "5……2", 6)
        self.assertTrue(ok1.is_full_score)
        self.assertTrue(ok2.is_full_score)

        # 余数 >= 除数 -> CONCEPT_GAP
        bad = verify_math_answer("17 ÷ 3 = ?", "4……5", "5……2", 6)
        self.assertFalse(bad.is_full_score)
        self.assertEqual(bad.mistake_types, [K12MistakeType.CONCEPT_GAP])
        self.assertIn("余数", bad.feedback)

    def test_ratio_equation_compound_multiblank_and_pi(self) -> None:
        # 比与比例
        ratio_ok = verify_math_answer("化简比 12:16", "3：4", "3:4", 5)
        self.assertTrue(ratio_ok.is_full_score)
        ratio_unsimp = verify_math_answer("化简比 12:16", "6:8", "3:4", 5)
        self.assertFalse(ratio_unsimp.is_full_score)
        self.assertEqual(ratio_unsimp.awarded_score, 4.0)
        self.assertIn(K12MistakeType.FORMAT_INCOMPLETE, ratio_unsimp.mistake_types)

        # 简单方程
        eq_ok = verify_math_answer("解方程 2x + 3 = 13", "解：x = 5", "x = 5", 5)
        self.assertTrue(eq_ok.is_full_score)
        eq_var_wrong = verify_math_answer("解方程 2x + 3 = 13", "y = 5", "x = 5", 5)
        self.assertFalse(eq_var_wrong.is_full_score)
        self.assertIn(K12MistakeType.FORMAT_INCOMPLETE, eq_var_wrong.mistake_types)

        # 复名数
        comp_ok = verify_math_answer("经过多长时间？", "2小时30分钟", "2时30分", 4)
        self.assertTrue(comp_ok.is_full_score)
        comp_single = verify_math_answer("经过多长时间？", "150分钟", "2时30分", 4)
        self.assertTrue(comp_single.is_full_score)

        # 多空填空
        mb_partial = verify_math_answer("填两空", "3, 6", "3；5", 4)
        self.assertFalse(mb_partial.is_full_score)
        self.assertEqual(mb_partial.awarded_score, 2.0)

        # 多行应用题作答（含换行与“答：……”）应能准确提取最终结果
        multiline_ok = verify_math_answer(
            "两天一共看了全书的几分之几？",
            "2/7 + 3/7 = 5/7\n答：两天一共看了全书的 5/7。",
            "5/7",
            20,
        )
        self.assertTrue(multiline_ok.is_full_score)
        self.assertEqual(multiline_ok.awarded_score, 20.0)

        # 含 π 圆计算
        pi_exact = verify_math_answer("半径2厘米的圆周长", "4π厘米", "4π厘米", 6, require_unit="厘米")
        self.assertTrue(pi_exact.is_full_score)
        pi_approx = verify_math_answer("半径2厘米的圆周长", "12.56厘米", "4π厘米", 6, require_unit="厘米")
        self.assertTrue(pi_approx.is_full_score)

    def test_safe_eval_math_expr_sympy(self) -> None:
        r1 = safe_eval_math_expr("(12 + 8) × 2")
        self.assertTrue(r1.ok)
        self.assertEqual(r1.value_fraction, Fraction(40))

        r2 = safe_eval_math_expr("1/7 + 3/7")
        self.assertTrue(r2.ok)
        self.assertEqual(r2.value_fraction, Fraction(4, 7))

        r3 = safe_eval_math_expr("4 * π")
        self.assertTrue(r3.ok)
        self.assertIn("π", r3.exact_str)

        # 安全拦截恶意代码注入
        bad = safe_eval_math_expr("__import__('os').system('echo hack')")
        self.assertFalse(bad.ok)


class TestLLMAdapter(unittest.TestCase):
    """覆盖 LLM 分级、JSON 提取重试与防静默 0 分降级标记。"""

    def test_structured_retry_then_success(self) -> None:
        class SampleOut(BaseModel):
            score: int
            comment: str

        mock_llm = MockK12LLM(
            responses=[
                "这不是合法 JSON",
                "```json\n{\"score\": 8, \"comment\": \"很好\"}\n```",
            ]
        )
        res = mock_llm.complete_structured(
            [{"role": "user", "content": "打分"}],
            SampleOut,
            tier=ModelTier.STRONG,
            max_retries=2,
        )
        self.assertTrue(res.ok)
        self.assertFalse(res.needs_human_review)
        self.assertEqual(res.attempts, 2)
        self.assertIsNotNone(res.parsed)
        assert res.parsed is not None
        self.assertEqual(res.parsed.score, 8)
        self.assertEqual(mock_llm.calls[0].tier, ModelTier.STRONG)

    def test_structured_exhaust_retries_sets_human_review(self) -> None:
        class SampleOut(BaseModel):
            score: int

        mock_llm = MockK12LLM(responses=["bad-1", "bad-2", "bad-3"])
        res = mock_llm.complete_structured(
            [{"role": "user", "content": "打分"}],
            SampleOut,
            tier=ModelTier.STRONG,
            max_retries=2,
        )
        self.assertFalse(res.ok)
        self.assertTrue(res.needs_human_review)
        self.assertEqual(res.attempts, 3)


class TestKnowledgeMap(unittest.TestCase):
    """覆盖 30 课图谱完整性、DAG 无环、传递拓扑排序及人教版单元/年级大纲映射。"""

    def setUp(self) -> None:
        self.km = PrimaryMathKnowledgeMap()

    def test_30_topics_and_prereq_dag_acyclic(self) -> None:
        self.assertEqual(len(PRIMARY_MATH_TOPICS), 30)

        # 验证 PREREQ 子图严格无环（DFS 三色法）
        adj: dict[str, list[str]] = {k: [] for k in PRIMARY_MATH_TOPICS}
        for e in self.km.get_all_edges():
            self.assertIn(e.from_key, PRIMARY_MATH_TOPICS)
            self.assertIn(e.to_key, PRIMARY_MATH_TOPICS)
            if e.relation_type == KnowledgeRelationType.PREREQ:
                adj[e.from_key].append(e.to_key)

        color: dict[str, int] = {k: 0 for k in PRIMARY_MATH_TOPICS}

        def has_cycle(u: str) -> bool:
            color[u] = 1
            for v in adj[u]:
                if color[v] == 1 or (color[v] == 0 and has_cycle(v)):
                    return True
            color[u] = 2
            return False

        for node in PRIMARY_MATH_TOPICS:
            if color[node] == 0:
                self.assertFalse(has_cycle(node), f"发现前置依赖环路: {node}")

        # 若真实 kb_meta.db 存在，核对 30 课 key 与概念库文件 100% 对齐
        meta_db = REAL_K12_KB_DIR / "kb_meta.db"
        if meta_db.exists():
            conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True)
            try:
                fnames = [
                    Path(r[0]).stem
                    for r in conn.execute(
                        "SELECT file_name FROM kb_files WHERE kb_id='k12_primary_math_concepts'"
                    ).fetchall()
                ]
            finally:
                conn.close()
            self.assertEqual(set(fnames), set(PRIMARY_MATH_TOPICS.keys()))

    def test_topological_weakness_order_transitive(self) -> None:
        # 故意打乱顺序且跳过中间节点 07_分数的意义与大小，验证 06 -> 08 -> 12 传递顺序
        ordered = self.km.topological_weakness_order(
            ["12_比与比例", "08_分数加减法", "06_因数倍数与质数"]
        )
        self.assertLess(ordered.index("06_因数倍数与质数"), ordered.index("08_分数加减法"))
        self.assertLess(ordered.index("08_分数加减法"), ordered.index("12_比与比例"))

        # 验证双向 contrast 与 extension
        self.assertIn("19_平面图形面积", self.km.get_contrasts("18_平面图形与周长"))
        self.assertIn("18_平面图形与周长", self.km.get_contrasts("19_平面图形面积"))
        self.assertIn("26_应用题常见数量关系", self.km.get_extensions("08_分数加减法"))

    def test_grade_boundary_and_renjiao_unit_mapping(self) -> None:
        g3_up = self.km.get_grade_allowed_keys("三年级上册")
        self.assertIn("07_分数的意义与大小", g3_up)
        self.assertIn("18_平面图形与周长", g3_up)
        self.assertNotIn("13_用字母表示数与方程", g3_up)
        self.assertNotIn("30_认识正数负数", g3_up)

        mapped = self.km.map_unit_to_knowledge_keys("三年级", "上册", "8 分数的初步认识")
        self.assertIn("07_分数的意义与大小", mapped)
        self.assertIn("08_分数加减法", mapped)


class TestStudyStoreAndPaperGrader(unittest.TestCase):
    """端到端离线验收：6 题三年级模拟卷改卷 + Python 钳制 + 降级兜底 + 真实教材出处 + SQLite EMA/遗忘曲线。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_k12_study.db"
        self.store = K12StudyStore(self.db_path)

    def tearDown(self) -> None:
        self.store.close()
        self._tmpdir.cleanup()

    @staticmethod
    def _build_grade3_sample_paper(student_id: str = "stu_xiaoming") -> ExamPaper:
        return ExamPaper(
            paper_id="paper_g3_unit8_001",
            title="小学三年级数学·分数与周长单元测试卷",
            student_id=student_id,
            grade="小学三年级上册",
            subject="数学",
            questions=[
                ExamQuestion(
                    question_id="q1",
                    seq_no=1,
                    question_type=K12QuestionType.CHOICE,
                    prompt="把一个蛋糕平均分成 4 份，每份是这个蛋糕的（ ）。 A. 1/2  B. 1/4  C. 4/1",
                    max_score=10,
                    knowledge_keys=["07_分数的意义与大小"],
                    exact_answer="B",
                    reference_solution="平均分成 4 份，每份占 1/4，选 B。",
                ),
                ExamQuestion(
                    question_id="q2",
                    seq_no=2,
                    question_type=K12QuestionType.CALCULATION,
                    prompt="计算：1/8 + 3/8 =",
                    max_score=15,
                    knowledge_keys=["08_分数加减法"],
                    exact_answer="1/2",
                    require_simplified=True,
                    reference_solution="同分母分数相加，分母不变分子相加：1/8 + 3/8 = 4/8 = 1/2。",
                ),
                ExamQuestion(
                    question_id="q3",
                    seq_no=3,
                    question_type=K12QuestionType.CALCULATION,
                    prompt="计算：1/6 + 2/6 =",
                    max_score=15,
                    knowledge_keys=["08_分数加减法"],
                    exact_answer="1/2",
                    require_simplified=True,
                    reference_solution="1/6 + 2/6 = 3/6 = 1/2（结果需约分为最简分数）。",
                ),
                ExamQuestion(
                    question_id="q4",
                    seq_no=4,
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt="一个长方形长 6 厘米、宽 4 厘米，它的周长是（ ）。",
                    max_score=20,
                    knowledge_keys=["18_平面图形与周长"],
                    exact_answer="20厘米",
                    require_unit="厘米",
                    reference_solution="长方形周长 = (6 + 4) × 2 = 20厘米。",
                ),
                ExamQuestion(
                    question_id="q5",
                    seq_no=5,
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt="一块正方形手帕的边长是 15 厘米，给它的四周缝一圈花边，至少需要多长的花边？",
                    max_score=20,
                    knowledge_keys=["18_平面图形与周长"],
                    exact_answer="60厘米",
                    require_unit="厘米",
                    rubric_steps=[
                        RubricStep(step_id="P1_FORMULA", description="列式正确", max_score=8),
                        RubricStep(step_id="P2_CALC", description="计算正确", max_score=7),
                        RubricStep(step_id="P3_UNIT", description="单位完整", max_score=3),
                        RubricStep(step_id="P4_ANSWER", description="规范写答", max_score=2),
                    ],
                    reference_solution="15 × 4 = 60（厘米）\n答：至少需要 60 厘米花边。",
                ),
                ExamQuestion(
                    question_id="q6",
                    seq_no=6,
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt="小明看一本故事书，第一天看了全书的 2/7，第二天看了全书的 3/7，两天一共看了全书的几分之几？",
                    max_score=20,
                    knowledge_keys=["08_分数加减法", "26_应用题常见数量关系"],
                    exact_answer="5/7",
                    rubric_steps=[
                        RubricStep(step_id="P1_FORMULA", description="列式正确", max_score=8),
                        RubricStep(step_id="P2_CALC", description="计算正确", max_score=8),
                        RubricStep(step_id="P3_UNIT", description="表述规范", max_score=2),
                        RubricStep(step_id="P4_ANSWER", description="规范写答", max_score=2),
                    ],
                    reference_solution="2/7 + 3/7 = 5/7\n答：两天一共看了全书的 5/7。",
                ),
            ],
            student_answers={
                "q1": "B",                  # 满分 10/10
                "q2": "4/16",               # 经典错因：分母相加 -> 0/15, CONCEPT_GAP
                "q3": "3/6",                # 未约分 -> 12/15, FORMAT_INCOMPLETE
                "q4": "20",                 # 漏单位 -> 16/20, FORMAT_INCOMPLETE
                "q5": "15×4=60厘米",        # 缺“答”句 -> Mock LLM 故意超额打分测试 Python 钳制！
                "q6": "2/7 + 3/7 = 5/7\n答：两天一共看了全书的 5/7。",  # Mock LLM 返回坏 JSON 测试降级不判 0！
            },
        )

    def test_full_paper_grading_clamping_fallback_and_store_persistence(self) -> None:
        # Q5：Mock LLM 故意给 P1 打 99 分（超过满分 8 分），验证 Python 必须钳制回 8 分并重算总分 18/20
        q5_mock_json = json.dumps(
            {
                "step_evaluations": [
                    {"step_id": "P1_FORMULA", "awarded_score": 99, "status": "full", "student_quote": "15×4", "comment": "列式正确"},
                    {"step_id": "P2_CALC", "awarded_score": 7, "status": "full", "student_quote": "60", "comment": "计算准确"},
                    {"step_id": "P3_UNIT", "awarded_score": 3, "status": "full", "student_quote": "厘米", "comment": "单位齐全"},
                    {"step_id": "P4_ANSWER", "awarded_score": 0, "status": "missing", "student_quote": "", "comment": "漏写答句"},
                ],
                "mistake_types": ["format_incomplete"],
                "kid_friendly_feedback": "列式和计算都对啦，只差最后补一句“答：……”就满分了！",
                "rewrite_demo": "15 × 4 = 60（厘米）\n答：至少需要 60 厘米花边。",
            },
            ensure_ascii=False,
        )
        # Q6：Mock LLM 连续 3 次输出非法 JSON -> 触发降级兜底，标记 needs_human_review=True 且不静默判 0 分
        mock_llm = MockK12LLM(responses=[q5_mock_json, "INVALID_JSON", "INVALID_JSON", "INVALID_JSON"])

        grader = K12PaperGrader(
            kb_dir=REAL_K12_KB_DIR,
            llm=mock_llm,
            store=self.store,
            use_vector_kb=False,
        )
        paper = self._build_grade3_sample_paper()
        report = grader.grade_paper(paper, auto_save=True)

        by_qid = {r.question_id: r for r in report.question_results}

        # Q1 满分
        self.assertTrue(by_qid["q1"].is_full_score)
        self.assertEqual(by_qid["q1"].awarded_score, 10.0)

        # Q2 分母相加 CONCEPT_GAP
        self.assertEqual(by_qid["q2"].awarded_score, 0.0)
        self.assertEqual(by_qid["q2"].mistake_types, [K12MistakeType.CONCEPT_GAP])

        # Q3 3/6 未约分
        self.assertEqual(by_qid["q3"].awarded_score, 12.0)
        self.assertEqual(by_qid["q3"].mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])

        # Q4 漏单位
        self.assertEqual(by_qid["q4"].awarded_score, 16.0)
        self.assertEqual(by_qid["q4"].mistake_types, [K12MistakeType.FORMAT_INCOMPLETE])

        # Q5 Python 严格钳制 P1=8，总分=8+7+3+0=18
        self.assertEqual(by_qid["q5"].awarded_score, 18.0)
        self.assertFalse(by_qid["q5"].is_full_score)
        p1_eval = next(s for s in by_qid["q5"].step_evaluations if s.step_id == "P1_FORMULA")
        self.assertEqual(p1_eval.awarded_score, 8.0)

        # Q6 LLM 失败降级兜底：绝不静默判 0，且标 needs_human_review=True
        self.assertTrue(by_qid["q6"].needs_human_review)
        self.assertGreater(by_qid["q6"].awarded_score, 0.0)

        # 若真实 kb_meta.db 存在，非满分题应挂出真实教材/概念出处
        if (REAL_K12_KB_DIR / "kb_meta.db").exists():
            self.assertTrue(len(by_qid["q2"].evidence_doc_ids) >= 1)
            self.assertTrue(len(by_qid["q2"].evidence_paths) >= 1)

        # 整卷 Markdown 渲染无报错且包含关键元素
        md = report.to_markdown()
        self.assertIn("整卷批改诊断报告", md)
        self.assertIn("4/16", md)
        self.assertIn("3/6", md)

        # 验证 SQLite WAL + 错题本 + 掌握度落盘
        mistakes = self.store.get_due_mistakes("stu_xiaoming")
        self.assertEqual(len(mistakes), report.auto_recorded_mistakes)
        mastery_list = self.store.get_student_mastery("stu_xiaoming")
        self.assertTrue(len(mastery_list) >= 3)
        # 按掌握度升序排列
        scores = [m.mastery_score for m in mastery_list]
        self.assertEqual(scores, sorted(scores))

    def test_ema_mastery_and_forgetting_curve(self) -> None:
        grader = K12PaperGrader(kb_dir=REAL_K12_KB_DIR, llm=None, store=self.store, use_vector_kb=False)
        t0 = datetime(2026, 12, 11, 10, 0, 0, tzinfo=timezone.utc)

        # 第 1 次作答：0/10 -> mastery = 0.0
        p1 = ExamPaper(
            paper_id="ema_p1",
            title="EMA 测验 1",
            student_id="stu_ema",
            questions=[
                ExamQuestion(
                    question_id="q1",
                    seq_no=1,
                    question_type=K12QuestionType.CALCULATION,
                    prompt="1/8 + 3/8 =",
                    max_score=10,
                    knowledge_keys=["08_分数加减法"],
                    exact_answer="1/2",
                )
            ],
            student_answers={"q1": "4/16"},
        )
        r1 = grader.grade_paper(p1, auto_save=False)
        self.store.save_grading_report(r1, p1, now=t0)
        m1 = self.store.get_student_mastery("stu_ema")[0]
        self.assertAlmostEqual(m1.mastery_score, 0.0, places=4)
        self.assertEqual(m1.attempt_count, 1)
        self.assertEqual(m1.wrong_count, 1)

        # 第 2 次作答：10/10 -> EMA = 0.6 * 1.0 + 0.4 * 0.0 = 0.6
        p2 = p1.model_copy(update={"paper_id": "ema_p2", "student_answers": {"q1": "1/2"}})
        r2 = grader.grade_paper(p2, auto_save=False)
        self.store.save_grading_report(r2, p2, now=t0 + timedelta(hours=1))
        m2 = self.store.get_student_mastery("stu_ema")[0]
        self.assertAlmostEqual(m2.mastery_score, 0.6, places=4)
        self.assertEqual(m2.attempt_count, 2)
        self.assertEqual(m2.wrong_count, 1)

        # 验证错题状态机遗忘曲线：[1, 3, 7, 14] 天
        mk = self.store.get_due_mistakes("stu_ema", as_of=t0)[0]
        mk_s1 = self.store.update_mistake_status(
            mk.mistake_id,
            MistakeStatus.MASTERED,
            pitfall_note="同分母分数相加，分母不变只加分子",
            now=t0,
        )
        assert mk_s1 is not None
        self.assertEqual(mk_s1.review_stage, 1)
        self.assertEqual(mk_s1.next_review_at, (t0 + timedelta(days=1)).isoformat())

        mk_s2 = self.store.update_mistake_status(
            mk.mistake_id,
            MistakeStatus.MASTERED,
            now=t0 + timedelta(days=1),
        )
        assert mk_s2 is not None
        self.assertEqual(mk_s2.review_stage, 2)
        self.assertEqual(mk_s2.next_review_at, (t0 + timedelta(days=4)).isoformat())


if __name__ == "__main__":
    unittest.main()
