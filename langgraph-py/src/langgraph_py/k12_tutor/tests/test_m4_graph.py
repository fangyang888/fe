"""M4 离线单元测试：LangGraph 统一交互状态机 + SQLite Checkpointer 跨重启 `interrupt()` 断点续学。

运行方式：
    .venv/bin/python -m unittest discover -s src/langgraph_py/k12_tutor/tests -p "test_*.py" -v
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from langgraph_py.k12_tutor import (
    ExamPaper,
    ExamQuestion,
    K12QuestionType,
    K12StudyStore,
    MistakeStatus,
    build_graph,
    classify_intent,
    graph as studio_graph,
    open_sqlite_graph,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


class TestM4LangGraph(unittest.TestCase):
    """覆盖 5 大意图路由、Studio 托管兼容、以及 SQLite Checkpointer 跨连接隔天断点续学。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.study_db = Path(self._tmpdir.name) / "m4_study.db"
        self.checkpoint_db = Path(self._tmpdir.name) / "m4_checkpoints.db"
        self.store = K12StudyStore(self.study_db)

    def tearDown(self) -> None:
        self.store.close()
        self._tmpdir.cleanup()

    def test_intent_router_and_studio_export(self) -> None:
        self.assertEqual(classify_intent("帮我改试卷"), "grade_paper")
        self.assertEqual(classify_intent("一节一节讲课，学几分之一"), "teach_lesson")
        self.assertEqual(classify_intent("深入研究一下同分母分数加减的底层原理"), "expand_or_deep_dive")
        self.assertEqual(classify_intent("开始今天的错题攻坚"), "mistake_coach")
        self.assertEqual(classify_intent("给我生成 7 天学习方案"), "study_plan")

        # 验证注册到 langgraph.json 的 Studio 入口严格不带自定义 checkpointer
        self.assertIsNone(studio_graph.checkpointer)
        lg_cfg = json.loads((REPO_ROOT / "langgraph.json").read_text(encoding="utf-8"))
        self.assertEqual(lg_cfg["graphs"]["k12_tutor_agent"], "langgraph_py.k12_tutor.graph:graph")

    def test_sqlite_cross_restart_interrupt_for_paper_grading_and_mistake_coach(self) -> None:
        paper = ExamPaper(
            paper_id="m4_paper_001",
            title="M4 断点交卷测试",
            student_id="stu_m4",
            grade="小学三年级上册",
            subject="数学",
            questions=[
                ExamQuestion(
                    question_id="q1",
                    seq_no=1,
                    question_type=K12QuestionType.CHOICE,
                    prompt="把月饼平均分成 4 份，每份是（ ）。 A. 1/2  B. 1/4",
                    max_score=10,
                    knowledge_keys=["07_分数的意义与大小"],
                    exact_answer="B",
                ),
                ExamQuestion(
                    question_id="q2",
                    seq_no=2,
                    question_type=K12QuestionType.CALCULATION,
                    prompt="计算：1/8 + 3/8 =",
                    max_score=10,
                    knowledge_keys=["08_分数加减法"],
                    exact_answer="1/2",
                ),
            ],
        )

        # --- 1) 第一次运行：进入改卷分支，因未交答案触发 interrupt() 暂停 ---
        cfg_paper = {"configurable": {"thread_id": "thread_paper_01"}}
        with open_sqlite_graph(
            self.checkpoint_db,
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
        ) as g1:
            paused = g1.invoke(
                {
                    "student_id": "stu_m4",
                    "grade": "小学三年级",
                    "semester": "上册",
                    "active_paper": paper.model_dump(mode="json"),
                },
                config=cfg_paper,
            )
            self.assertIn("__interrupt__", paused)
            payload = paused["__interrupt__"][0].value
            self.assertEqual(payload["type"], "submit_paper_answers")

        # --- 2) 模拟隔天/新进程重开 SqliteSaver，使用 Command(resume=...) 断点续学完成交卷批改 ---
        with open_sqlite_graph(
            self.checkpoint_db,
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
        ) as g2:
            done = g2.invoke(
                Command(resume={"q1": "B", "q2": "4/16"}),
                config=cfg_paper,
            )
            self.assertNotIn("__interrupt__", done)
            self.assertIsNotNone(done.get("latest_report"))
            self.assertEqual(done["latest_report"]["total_score"], 10.0)
            self.assertEqual(done["latest_report"]["auto_recorded_mistakes"], 1)
            self.assertIn("4/16", done["last_output_md"])

        # --- 3) 错题攻坚分支：两段 interrupt()（原题重做 -> 跨重启变式题验证 -> MASTERED） ---
        cfg_mk = {"configurable": {"thread_id": "thread_mistake_01"}}
        with open_sqlite_graph(
            self.checkpoint_db,
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
        ) as g3:
            p_retry = g3.invoke(
                {
                    "student_id": "stu_m4",
                    "grade": "小学三年级",
                    "semester": "上册",
                    "messages": [HumanMessage(content="开始错题攻坚")],
                },
                config=cfg_mk,
            )
            self.assertIn("__interrupt__", p_retry)
            self.assertEqual(p_retry["__interrupt__"][0].value["type"], "mistake_retry")

            # 第 1 次重做仍错 -> 给前置提醒并再次暂停等待重做
            p_retry2 = g3.invoke(Command(resume="4/16"), config=cfg_mk)
            self.assertIn("__interrupt__", p_retry2)
            self.assertEqual(p_retry2["__interrupt__"][0].value["type"], "mistake_retry")
            self.assertIn("前置基础", p_retry2["last_output_md"])

            # 第 2 次重做正确 -> 提炼避坑口诀 + 出变式题 + 暂停在变式题验证
            p_var = g3.invoke(Command(resume="1/2"), config=cfg_mk)
            self.assertIn("__interrupt__", p_var)
            self.assertEqual(p_var["__interrupt__"][0].value["type"], "mistake_variant_verify")
            variant_ans = p_var["active_variant"]["exact_answer"]
            self.assertTrue(bool(variant_ans))

        # 再次重开 SQLite Checkpointer 完成 Step 3 变式题通关
        with open_sqlite_graph(
            self.checkpoint_db,
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
        ) as g4:
            finished_mk = g4.invoke(Command(resume=variant_ans), config=cfg_mk)
            self.assertNotIn("__interrupt__", finished_mk)
            self.assertIn("MASTERED", finished_mk["last_output_md"])
            mistakes_now = self.store.list_mistakes("stu_m4")
            self.assertEqual(mistakes_now[0].status, MistakeStatus.MASTERED)
            self.assertEqual(mistakes_now[0].review_stage, 1)

    def test_lesson_hint_loop_expand_and_study_plan_branches(self) -> None:
        g = build_graph(
            checkpointer=InMemorySaver(),
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
        )

        # 1) 分节讲课 -> 索要提示 -> 作答过关
        cfg_lesson = {"configurable": {"thread_id": "thread_lesson_01"}}
        p1 = g.invoke(
            {
                "student_id": "stu_m4_b",
                "grade": "小学三年级",
                "semester": "上册",
                "messages": [HumanMessage(content="一节一节讲课，教我几分之一")],
            },
            config=cfg_lesson,
        )
        self.assertIn("__interrupt__", p1)
        self.assertIn("互动微课", p1["last_output_md"])

        p2 = g.invoke(Command(resume="提示"), config=cfg_lesson)
        self.assertIn("__interrupt__", p2)
        self.assertEqual(p2["hint_level"], 1)
        self.assertIn("一阶提示", p2["last_output_md"])

        p3 = g.invoke(Command(resume="1/5"), config=cfg_lesson)
        self.assertNotIn("__interrupt__", p3)
        self.assertIn("过关微测通过", p3["last_output_md"])
        prog = self.store.get_lesson_progress("stu_m4_b")
        self.assertEqual(prog[0]["status"], "completed")

        # 2) 知识点拓展与深入研究分支
        cfg_exp = {"configurable": {"thread_id": "thread_exp_01"}}
        res_dd = g.invoke(
            {
                "student_id": "stu_m4_b",
                "grade": "小学三年级",
                "semester": "上册",
                "messages": [HumanMessage(content="深入研究一下同分母分数加减的底层原理")],
            },
            config=cfg_exp,
        )
        self.assertIn("① 底层原理", res_dd["last_output_md"])

        # 3) 生成 7 天个性化学习方案分支
        cfg_plan = {"configurable": {"thread_id": "thread_plan_01"}}
        res_plan = g.invoke(
            {
                "student_id": "stu_m4_b",
                "grade": "小学三年级",
                "semester": "上册",
                "messages": [HumanMessage(content="帮我生成 7 天每日 30 分钟学习方案")],
            },
            config=cfg_plan,
        )
        self.assertIsNotNone(res_plan.get("study_plan"))
        self.assertEqual(res_plan["study_plan"]["horizon_days"], 7)
        self.assertEqual(res_plan["study_plan"]["daily_schedule"][0]["estimated_minutes"], 30)
        self.assertIn("家长在家 3 分钟抽查话术", res_plan["last_output_md"])


if __name__ == "__main__":
    unittest.main()
