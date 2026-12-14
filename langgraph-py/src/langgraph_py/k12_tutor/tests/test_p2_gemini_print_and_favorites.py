"""P2 专项离线单测（0 API 费用）：
覆盖：
1. 改题/出卷专用路由 `build_exam_and_grading_llm`（默认 Google Gemini 优先 -> 百炼 Qwen/Qwen-VL 兜底 -> OpenAI 兜底）
   及网络超时/不可达冷却熔断、视觉消息自动切换 `qwen-vl-plus`；
2. 改题优化：文字步骤计算题 LLM 辅助提取 + SymPy 二次核实、拍照批改关联原卷 `reference_paper`；
3. 出考卷优化：单元整卷大题分组 + 整数 100 分配分、每日口算打印卡 `calculation_sheet`（0 费用 + SymPy 验算）；
4. A4 仿真考卷打印 HTML（`exam_printer.py` + `POST /api/exam/export_html`）：防剧透、独立分页答案页、
   矢量 SVG 配图、英语四线三格、口算多列打印卡；
5. 用户错题收藏夹（`is_favorite`）：批改报告/错题本收藏切换、`favorites_only` 筛选、
   按收藏错题一键生成可打印原题重做卷（¥0）与变式巩固卷（Gemini 优先 -> 兜底）。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    ExamPaper,
    ExamPrintOptions,
    ExamQuestion,
    FallbackK12LLM,
    K12PaperGrader,
    K12QuestionType,
    K12StudyStore,
    MockK12LLM,
    ModelTier,
    OpenAIK12LLM,
    PhotoPaperGrader,
    QuestionGenMode,
    QuestionGenerator,
    build_default_llm,
    build_exam_and_grading_llm,
    build_paper_from_mistakes,
    create_k12_web_app,
    export_exam_printable_html,
)
from langgraph_py.k12_tutor.llm import DEFAULT_QWEN_VISION_MODEL, _messages_have_image


class TestGeminiFirstExamGradingPrintAndFavorites(unittest.TestCase):
    def test_exam_llm_prefers_gemini_with_vision_and_timeout_cooldown_fallback(self) -> None:
        env_vars = {
            "GEMINI_API_KEY": "fake-gem-key",
            "DASHSCOPE_API_KEY": "fake-qwen-key",
            "OPENAI_API_KEY": "",
            "K12_ALLOW_GEMINI_IN_CN": "false",
            "K12_EXAM_LLM_PRIMARY": "",
        }
        with patch.dict(os.environ, env_vars, clear=False):
            # 常规路由在国内线路跳过 Gemini；改题/出卷专用路由默认 Google Gemini 优先 -> 百炼兜底
            general_cn = build_default_llm(deploy_region="cn")
            self.assertIsInstance(general_cn, OpenAIK12LLM)
            assert isinstance(general_cn, OpenAIK12LLM)
            self.assertEqual(general_cn.provider_name, "qwen")

            exam_cn = build_exam_and_grading_llm(deploy_region="cn")
            self.assertIsInstance(exam_cn, FallbackK12LLM)
            assert isinstance(exam_cn, FallbackK12LLM)
            self.assertEqual(exam_cn.provider_names, ["gemini", "qwen"])

            # 兜底 Qwen 自动配置视觉模型 qwen-vl-plus，识图消息切视觉模型、纯文本走 qwen-plus
            qwen_prov = dict(exam_cn.providers)["qwen"]
            assert isinstance(qwen_prov, OpenAIK12LLM)
            self.assertEqual(qwen_prov.vision_model, DEFAULT_QWEN_VISION_MODEL)
            self.assertEqual(qwen_prov.resolve_model(ModelTier.STRONG, has_image=False), qwen_prov.strong_model)
            self.assertEqual(qwen_prov.resolve_model(ModelTier.STRONG, has_image=True), DEFAULT_QWEN_VISION_MODEL)

        img_msgs = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "识图"},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAA"}},
                ],
            }
        ]
        self.assertTrue(_messages_have_image(img_msgs))
        self.assertFalse(_messages_have_image([{"role": "user", "content": "纯文本"}]))

        # Gemini 建连超时后自动切兜底 Qwen 并进入冷却，第二次请求 0ms 直走 Qwen
        gem_fail = MockK12LLM(responses=[TimeoutError("Connect timed out to generativelanguage.googleapis.com")])
        qwen_ok = MockK12LLM(default_response='{"ok": true}')
        router = FallbackK12LLM([("gemini", gem_fail), ("qwen", qwen_ok)], cooldown_seconds=60.0)

        r1 = router.complete([{"role": "user", "content": "出卷"}])
        self.assertEqual(r1.provider, "qwen")
        self.assertEqual(len(gem_fail.calls), 1)
        self.assertEqual(len(qwen_ok.calls), 1)

        r2 = router.complete([{"role": "user", "content": "批改"}])
        self.assertEqual(r2.provider, "qwen")
        self.assertEqual(len(gem_fail.calls), 1)  # 冷却期内跳过 Gemini
        self.assertEqual(len(qwen_ok.calls), 2)
        stats = router.get_stats()
        self.assertIn("gemini", stats["active_cooldowns"])
        self.assertEqual(stats["last_used_provider"], "qwen")

    def test_unparsed_math_llm_assisted_grading_and_photo_reference_alignment(self) -> None:
        # 1) 学生写了文字过程，确定性解析失败 -> Gemini 优先提取最终答案后由 Python 二次验算
        assist_json = json.dumps(
            {
                "extracted_answer": "1/2",
                "awarded_score": 15.0,
                "is_full_score": True,
                "mistake_types": [],
                "kid_friendly_feedback": "思路清晰，先相加再化简成最简分数 1/2，完全正确！",
                "rewrite_demo": "",
            },
            ensure_ascii=False,
        )
        gem_llm = MockK12LLM(responses=[assist_json])
        router = FallbackK12LLM([("gemini", gem_llm), ("qwen", MockK12LLM(default_response="{}"))])

        q = ExamQuestion(
            question_id="q1",
            seq_no=1,
            question_type=K12QuestionType.CALCULATION,
            prompt="计算并化简：1/8 + 3/8 =",
            max_score=15.0,
            knowledge_keys=["08_分数加减法"],
            exact_answer="1/2",
            require_simplified=True,
        )
        grader = K12PaperGrader(llm=router, use_vector_kb=False)
        res = grader.grade_question(q, "先把分子加起来，最后化简得到一半", grade="小学三年级上册")
        self.assertTrue(res.is_full_score)
        self.assertEqual(res.awarded_score, 15.0)
        self.assertEqual(res.grading_method, "llm_assisted")
        self.assertEqual(res.grading_provider, "gemini")

        # 2) 拍照批改关联原卷 reference_paper：保留原卷 paper_id、question_id 与标准答案
        ref_paper = ExamPaper(
            paper_id="printed_ref_001",
            title="打印考卷原卷",
            student_id="stu_ref",
            grade="小学三年级上册",
            subject="数学",
            questions=[q],
        )
        vlm_json = json.dumps(
            {
                "paper_title": "识别标题",
                "subject": "数学",
                "questions": [
                    {
                        "seq_no": 1,
                        "question_type": "calculation",
                        "prompt": "计算 1/8 + 3/8",
                        "student_handwriting": "4/16",
                        "confidence": 0.93,
                    }
                ],
            },
            ensure_ascii=False,
        )
        vlm_router = FallbackK12LLM([("gemini", MockK12LLM(responses=[vlm_json])), ("qwen", MockK12LLM())])
        pg = PhotoPaperGrader(grader=grader, llm=vlm_router)
        rec = pg.recognize_photo(
            student_id="stu_ref",
            image_data=b"\xff\xd8\xff\xe0JPEG",
            reference_paper=ref_paper,
        )
        self.assertEqual(rec.recognition_provider, "gemini")
        self.assertEqual(rec.paper.paper_id, "printed_ref_001")
        self.assertEqual(rec.paper.questions[0].question_id, "q1")
        self.assertEqual(rec.paper.questions[0].exact_answer, "1/2")
        self.assertEqual(rec.student_answers["q1"], "4/16")

    def test_unit_exam_integer_100_scoring_calculation_sheet_and_a4_print_html(self) -> None:
        gen = QuestionGenerator(llm=None)

        # 1) 单元整卷 6 题：按大题排序 + 整数分值合计严格 100 分
        unit_bundle = gen.generate(
            mode=QuestionGenMode.UNIT_EXAM,
            grade="三年级",
            semester="上册",
            knowledge_keys=["07_分数的意义与大小", "08_分数加减法", "18_平面图形与周长"],
            num_questions=6,
        )
        scores = [q.max_score for q in unit_bundle.paper.questions]
        self.assertEqual(sum(scores), 100.0)
        self.assertTrue(all(float(s).is_integer() for s in scores), f"期望整数分值，实际: {scores}")

        # 导出学生空白打印卷（零剧透 + SVG 配图 + 密封线 + 试卷编号）
        student_html = export_exam_printable_html(
            unit_bundle.paper,
            options=ExamPrintOptions(
                include_answer_key=False,
                show_binding_line=True,
                show_diagrams=True,
            ),
            common_pitfalls=unit_bundle.common_pitfalls,
        )
        self.assertIn("@page", student_html)
        self.assertIn("装 &nbsp; · &nbsp; 订", student_html)
        self.assertIn(unit_bundle.paper.paper_id, student_html)
        self.assertIn("<svg", student_html)
        self.assertNotIn("参考答案与解析", student_html)
        self.assertNotIn("标准答案：", student_html)

        # 导出含独立分页参考答案页的打印 HTML
        both_html = export_exam_printable_html(
            unit_bundle.paper,
            options=ExamPrintOptions(include_answer_key=True),
            common_pitfalls=unit_bundle.common_pitfalls,
        )
        self.assertIn("page-break-before", both_html)
        self.assertIn("参考答案与解析", both_html)
        self.assertIn("标准答案：", both_html)

        # 2) 每日口算打印卡（20 题，0 LLM，SymPy 验算，多列网格打印）
        drill_bundle = gen.generate(
            mode=QuestionGenMode.CALCULATION_SHEET,
            grade="三年级",
            semester="上册",
            num_questions=20,
            seed=42,
        )
        self.assertEqual(len(drill_bundle.paper.questions), 20)
        self.assertEqual(drill_bundle.generation_source, "offline")
        self.assertTrue(all(q.exact_answer for q in drill_bundle.paper.questions))
        drill_html = export_exam_printable_html(drill_bundle.paper)
        self.assertIn("drill-grid", drill_html)

        # 3) 英语考卷包含经典四线三格，且学生卷隐藏听力原文、答案页附带听力原文
        en_paper = ExamPaper(
            paper_id="en_print_01",
            title="PEP 三上英语测试卷",
            student_id="stu_en",
            grade="三年级上册",
            subject="英语",
            questions=[
                ExamQuestion(
                    question_id="en_q1",
                    seq_no=1,
                    question_type=K12QuestionType.DICTATION,
                    prompt="听录音拼写单词（铅笔）。",
                    max_score=50,
                    knowledge_keys=["en_02_letters_phonics"],
                    exact_answer="pencil",
                    audio_script="SECRET_AUDIO_PENCIL",
                ),
                ExamQuestion(
                    question_id="en_q2",
                    seq_no=2,
                    question_type=K12QuestionType.SENTENCE_ORDER,
                    prompt="连词成句：name / is / My / Sarah (.)",
                    max_score=50,
                    knowledge_keys=["en_09_be_verb"],
                    exact_answer="My name is Sarah.",
                ),
            ],
        )
        en_student_html = export_exam_printable_html(en_paper, options=ExamPrintOptions(include_answer_key=False))
        self.assertIn("en-four-line", en_student_html)
        self.assertNotIn("SECRET_AUDIO_PENCIL", en_student_html)

        en_both_html = export_exam_printable_html(en_paper, options=ExamPrintOptions(include_answer_key=True))
        self.assertIn("SECRET_AUDIO_PENCIL", en_both_html)

    def test_user_favorite_mistakes_and_build_printable_paper_web_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = K12StudyStore(Path(tmp) / "fav_test.db")
            # 注入专用 exam_llm（模拟 Google Gemini 优先，验证变式出卷走 exam_llm）
            variant_json = json.dumps(
                {
                    "title": "Gemini 收藏错题同考点变式卷",
                    "questions": [
                        {
                            "question_type": "calculation",
                            "prompt": "计算并约分：2/10 + 3/10 =",
                            "max_score": 50,
                            "knowledge_keys": ["08_分数加减法"],
                            "exact_answer": "1/2",
                            "verify_expr": "2/10 + 3/10",
                            "require_simplified": True,
                            "reference_solution": "2/10 + 3/10 = 5/10 = 1/2",
                            "common_pitfall": "分母不变只加分子",
                        }
                    ],
                },
                ensure_ascii=False,
            )
            exam_router = FallbackK12LLM(
                [("gemini", MockK12LLM(responses=[variant_json])), ("qwen", MockK12LLM())]
            )
            app = create_k12_web_app(
                kb_dir=Path(tmp) / "empty_kb",
                store=store,
                llm=None,
                exam_llm=exam_router,
                use_env_llm=False,
                use_env_tts=False,
            )
            with TestClient(app) as client:
                # 1) 检查 /api/info 和 /api/llm/stats 展示专用 exam_llm_mode
                r_info = client.get("/api/info?student_id=stu_fav")
                self.assertEqual(r_info.status_code, 200)
                self.assertIn("gemini", r_info.json()["exam_llm_mode"])

                r_stats = client.get("/api/llm/stats")
                self.assertEqual(r_stats.status_code, 200)
                self.assertIn("exam_llm_stats", r_stats.json())

                # 2) 加载演示卷并交卷批改，沉淀错题
                r_gen = client.post("/api/exam/generate", json={"student_id": "stu_fav", "preset": "grade3_demo"})
                self.assertEqual(r_gen.status_code, 200)
                gen_body = r_gen.json()
                r_grade = client.post(
                    "/api/exam/grade",
                    json={
                        "student_id": "stu_fav",
                        "paper": gen_body["paper"],
                        "student_answers": gen_body["sample_answers"],
                        "auto_save": True,
                    },
                )
                self.assertEqual(r_grade.status_code, 200)

                # 3) 未收藏任何错题前，按收藏出卷应明确提示 NO_FAVORITE_MISTAKES
                r_empty = client.post(
                    "/api/mistakes/build_paper",
                    json={"student_id": "stu_fav", "mode": "original", "favorites_only": True},
                )
                self.assertEqual(r_empty.status_code, 400)
                self.assertEqual(r_empty.json()["code"], "NO_FAVORITE_MISTAKES")

                # 4) 用户收藏其中 2 道错题
                mk_list = client.get("/api/mistakes?student_id=stu_fav").json()["mistakes"]
                self.assertGreaterEqual(len(mk_list), 2)
                for mk in mk_list[:2]:
                    r_fav = client.post(
                        "/api/mistakes/favorite",
                        json={"student_id": "stu_fav", "mistake_id": mk["mistake_id"], "is_favorite": True},
                    )
                    self.assertEqual(r_fav.status_code, 200)
                    self.assertTrue(r_fav.json()["is_favorite"])

                # 也可以在批改报告里直接按 paper_id + question_id 收藏一道原本做对的好题
                r_fav_q1 = client.post(
                    "/api/mistakes/favorite",
                    json={
                        "student_id": "stu_fav",
                        "paper_id": gen_body["paper"]["paper_id"],
                        "question_id": "q1",
                        "is_favorite": True,
                        "knowledge_key": "07_分数的意义与大小",
                        "question_snapshot": gen_body["paper"]["questions"][0],
                    },
                )
                self.assertEqual(r_fav_q1.status_code, 200)
                self.assertTrue(r_fav_q1.json()["is_favorite"])

                # 5) 仅查已收藏错题，数量应为 3
                r_fav_only = client.get("/api/mistakes?student_id=stu_fav&favorites_only=true")
                self.assertEqual(r_fav_only.status_code, 200)
                self.assertEqual(r_fav_only.json()["favorite_count"], 3)
                self.assertEqual(len(r_fav_only.json()["mistakes"]), 3)

                # 6) 按用户收藏一键拼可打印原题重做卷（0 费用）并导出打印 HTML
                r_orig_paper = client.post(
                    "/api/mistakes/build_paper",
                    json={"student_id": "stu_fav", "mode": "original", "favorites_only": True},
                )
                self.assertEqual(r_orig_paper.status_code, 200)
                orig_data = r_orig_paper.json()
                self.assertEqual(len(orig_data["paper"]["questions"]), 3)
                self.assertEqual(orig_data["generation_source"], "mistakes_bookmark")

                # 凭 paper_id 直接导出可打印 HTML（含附件下载头）
                r_html = client.post(
                    "/api/exam/export_html",
                    json={
                        "student_id": "stu_fav",
                        "paper_id": orig_data["paper"]["paper_id"],
                        "include_answer_key": True,
                        "download": True,
                    },
                )
                self.assertEqual(r_html.status_code, 200)
                self.assertIn("text/html", r_html.headers["content-type"])
                self.assertIn("attachment", r_html.headers.get("content-disposition", ""))
                self.assertIn("参考答案与解析", r_html.text)

                # 7) 按用户收藏生成同考点变式巩固卷（验证命中使用 Google Gemini 通道）
                r_var_paper = client.post(
                    "/api/mistakes/build_paper",
                    json={
                        "student_id": "stu_fav",
                        "mode": "variant",
                        "favorites_only": True,
                        "grade": "三年级",
                        "semester": "上册",
                    },
                )
                self.assertEqual(r_var_paper.status_code, 200)
                var_data = r_var_paper.json()
                self.assertEqual(var_data["generation_provider"], "gemini")
                self.assertEqual(var_data["paper"]["questions"][0]["exact_answer"], "1/2")

                # 8) build_paper_from_mistakes 直接函数单测
                fav_recs = store.list_mistakes("stu_fav", favorites_only=True)
                direct_bundle = build_paper_from_mistakes(fav_recs, student_id="stu_fav")
                self.assertEqual(len(direct_bundle.paper.questions), 3)
            store.close()


if __name__ == "__main__":
    unittest.main()
