"""M5 局域网演示 Web 应用 API 集成单测（0 API 费用，Starlette TestClient 直测）。

运行方式：
    .venv/bin/python -m unittest discover -s src/langgraph_py/k12_tutor/tests -p "test_*.py" -v
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import K12StudyStore, create_k12_web_app

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


class TestK12WebApp(unittest.TestCase):
    """覆盖首页 HTML 与全部 5 个页签核心 API 端到端链路。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = K12StudyStore(Path(self._tmpdir.name) / "web_test.db")
        self.app = create_k12_web_app(
            kb_dir=REAL_K12_KB_DIR,
            store=self.store,
            llm=None,
            host="127.0.0.1",
            port=8090,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.store.close()
        self._tmpdir.cleanup()

    def test_index_and_info(self) -> None:
        r_html = self.client.get("/")
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("K12 智能学伴", r_html.text)
        self.assertIn("在线交卷批改", r_html.text)

        r_info = self.client.get("/api/info?student_id=web_stu")
        self.assertEqual(r_info.status_code, 200)
        data = r_info.json()
        self.assertEqual(len(data["topics"]), 30)
        self.assertIn("http://", data["lan_url"])

    def test_syllabus_teach_and_hint_flow(self) -> None:
        r_syl = self.client.get("/api/syllabus?grade=三年级&semester=上册&unit_filter=8 分数的初步认识")
        self.assertEqual(r_syl.status_code, 200)
        lessons = r_syl.json()["lessons"]
        self.assertGreaterEqual(len(lessons), 4)

        first = lessons[0]
        r_teach = self.client.post(
            "/api/lesson/teach",
            json={"student_id": "web_stu", "lesson_id": first["lesson_id"], "grade": "三年级", "semester": "上册"},
        )
        self.assertEqual(r_teach.status_code, 200)
        teach_data = r_teach.json()
        self.assertIn("答案已隐藏", teach_data["markdown"])
        self.assertTrue(bool(teach_data["pack"]["visual_diagram"].get("kind")))
        self.assertGreaterEqual(len(teach_data["pack"]["core_points"]), 2)
        self.assertTrue(bool(teach_data["pack"]["mistake_case"]))

        # 人教版课本原页渲染接口（返回真实 JPEG 图片）
        tb_pages = teach_data.get("textbook_pages") or []
        if tb_pages:
            r_img = self.client.get(tb_pages[0]["url"])
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.headers["content-type"], "image/jpeg")
            self.assertGreater(len(r_img.content), 5000)

        # 微测内嵌即时批改接口
        r_chk = self.client.post(
            "/api/lesson/check_quiz",
            json={"question": "把长方形纸平均折成 5 份取 1 份", "student_answer": "1/5", "expected_answer": "1/5"},
        )
        self.assertEqual(r_chk.status_code, 200)
        self.assertTrue(r_chk.json()["passed"])

        # 原文抽屉接口（若有真实 doc_id）
        if first["doc_ids"]:
            r_doc = self.client.get(f"/api/doc/{first['doc_ids'][0]}")
            self.assertEqual(r_doc.status_code, 200)
            self.assertIn("path", r_doc.json())

        # 三阶提示接口
        r_hint = self.client.post(
            "/api/lesson/hint",
            json={"question": "计算：1/8 + 3/8 =", "student_attempt": "4/16", "hint_level": 1, "expected_answer": "1/2"},
        )
        self.assertEqual(r_hint.status_code, 200)
        self.assertFalse(r_hint.json()["reveals_final_answer"])

    def test_exam_grade_mistakes_coach_expand_and_plan_end_to_end(self) -> None:
        # 1) 加载三年级 6 题经典演示卷并按典型错答提交批改
        r_gen = self.client.post(
            "/api/exam/generate",
            json={"student_id": "web_stu", "preset": "grade3_demo"},
        )
        self.assertEqual(r_gen.status_code, 200)
        gen_data = r_gen.json()
        self.assertEqual(len(gen_data["paper"]["questions"]), 6)
        # 所有 6 道经典演示题均自带无剧透 visual_diagram
        for q in gen_data["paper"]["questions"]:
            self.assertTrue(bool(q["visual_diagram"].get("kind")), f"第 {q['seq_no']} 题缺少配图")
            # 确认配图规格中绝不泄露标准答案（如 20厘米、60厘米、5/7）
            if q["exact_answer"] and len(q["exact_answer"]) >= 2:
                self.assertNotIn(q["exact_answer"], str(q["visual_diagram"]))

        # 自动出 4 题同样带无剧透配图
        r_auto = self.client.post(
            "/api/exam/generate",
            json={"student_id": "web_stu", "grade": "三年级", "semester": "上册", "mode": "micro_quiz", "num_questions": 4},
        )
        self.assertEqual(r_auto.status_code, 200)
        self.assertTrue(all(bool(q["visual_diagram"].get("kind")) for q in r_auto.json()["paper"]["questions"]))

        r_grade = self.client.post(
            "/api/exam/grade",
            json={
                "student_id": "web_stu",
                "paper": gen_data["paper"],
                "student_answers": gen_data["sample_answers"],
                "auto_save": True,
            },
        )
        self.assertEqual(r_grade.status_code, 200)
        rep = r_grade.json()["report"]
        self.assertEqual(rep["total_score"], 76.0)
        self.assertEqual(rep["auto_recorded_mistakes"], 4)

        # 2) 查询错题本 & 跑通三步消错 API
        r_mk = self.client.get("/api/mistakes?student_id=web_stu")
        self.assertEqual(r_mk.status_code, 200)
        mk_data = r_mk.json()
        self.assertEqual(mk_data["due_count"], 4)
        q2_mk = next(m for m in mk_data["mistakes"] if m["question_id"] == "q2")

        r_start = self.client.post(
            "/api/mistakes/retry/start",
            json={"student_id": "web_stu", "mistake_id": q2_mk["mistake_id"], "grade": "小学三年级"},
        )
        self.assertEqual(r_start.status_code, 200)

        r_sub = self.client.post(
            "/api/mistakes/retry/submit",
            json={
                "student_id": "web_stu",
                "mistake_id": q2_mk["mistake_id"],
                "retry_answer": "1/2",
                "current_hint_level": 1,
                "grade": "小学三年级",
                "semester": "上册",
            },
        )
        self.assertEqual(r_sub.status_code, 200)
        self.assertTrue(r_sub.json()["outcome"]["passed"])
        variant_q = r_sub.json()["variant_question"]
        self.assertIsNotNone(variant_q)

        r_var = self.client.post(
            "/api/mistakes/variant/verify",
            json={
                "student_id": "web_stu",
                "mistake_id": q2_mk["mistake_id"],
                "variant_question": variant_q,
                "student_answer": variant_q["exact_answer"],
                "grade": "小学三年级",
            },
        )
        self.assertEqual(r_var.status_code, 200)
        self.assertTrue(r_var.json()["passed"])
        self.assertEqual(r_var.json()["mistake"]["status"], "mastered")

        # 3) 7 天学习方案 + 拓展与深研 API
        r_plan = self.client.post(
            "/api/plan/generate",
            json={"student_id": "web_stu", "horizon_days": 7, "daily_minutes": 25, "grade": "小学三年级", "semester": "上册"},
        )
        self.assertEqual(r_plan.status_code, 200)
        self.assertEqual(len(r_plan.json()["plan"]["daily_schedule"]), 7)
        self.assertIn("家长在家 3 分钟抽查话术", r_plan.json()["markdown"])

        r_exp = self.client.post(
            "/api/expand",
            json={"topic": "18_平面图形与周长", "mode": "expand", "direction": "contrast", "grade": "小学三年级"},
        )
        self.assertEqual(r_exp.status_code, 200)
        self.assertIn("平面图形面积", r_exp.json()["markdown"])
        exp_rep = r_exp.json()["report"]
        self.assertTrue(bool(exp_rep["visual_diagram"].get("kind")))
        self.assertGreaterEqual(len(exp_rep["flashcards"]), 2)
        self.assertTrue(bool(exp_rep["graph_neighbors"]["contrast"]))

        r_dd = self.client.post(
            "/api/expand",
            json={"topic": "同分母分数加减", "mode": "deep_dive", "grade": "小学三年级"},
        )
        self.assertEqual(r_dd.status_code, 200)
        self.assertIn("① 底层原理", r_dd.json()["markdown"])
        self.assertGreaterEqual(len(r_dd.json()["report"]["flashcards"]), 2)
        self.assertTrue(bool(r_dd.json()["report"]["memory_chant"]))


if __name__ == "__main__":
    unittest.main()
