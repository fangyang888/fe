"""第一波 & 第二波能力升级全量离线单测（Wave 1A/1B + Wave 2A/2B）：

覆盖模块：
1. Wave 1A（OpenMAIC）：实况课堂语音输入转写 + 联动舞台 `stage_lab_key` + 第 3 角色「学霸同桌」+ 可编辑 `.pptx` 课件导出
2. Wave 1B（DeepTutor）：L2 长期画像正向衰减与自动消退 + 全链路注入出题/错题教练/学习规划 + `AskTutor` 口语语义与知识图谱混合检索
3. Wave 2A（VisualLearning Skill）：双模式三角形面积内置实验 + Playwright 运行时质检回调与失败自修复重试闭环
4. Wave 2B（OpenLingo）：修复语境填空词性匹配 + 错词定制分级双语伴读 + 点词查自然拼读一键加 SM-2 词本 + 全单元动态情景与语音对话弱词回流
5. Starlette Web API 全部新增与升级路由端到端集成测试
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    AskTutorService,
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
    EnglishSpeakingCoach,
    ExamPaper,
    ExamQuestion,
    InteractiveLabService,
    K12MistakeType,
    K12PaperGrader,
    K12QuestionType,
    K12StudyStore,
    LabQAReport,
    LearnerMemoryManager,
    LessonTutor,
    LiveClassroomService,
    MistakeCoach,
    MockK12LLM,
    MockK12TTS,
    QuestionGenMode,
    QuestionGenerator,
    StudyPlanGenerator,
    VocabTrainer,
    create_k12_web_app,
    export_lesson_pptx,
    verify_lab_in_browser,
)
from langgraph_py.k12_tutor.tts import K12TTSService
from langgraph_py.k12_tutor.vocab_trainer import _make_context_sentence


class TestWave1AndWave2Upgrades(unittest.TestCase):
    def test_wave1a_classroom_voice_xueba_stage_and_pptx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with K12StudyStore(Path(tmp) / "study.db") as store:
                # 1) Mock LLM 顺序返回：先语音转写，再三角色评判通关
                mock_llm = MockK12LLM(
                    responses=[
                        json.dumps({"transcript": "分母代表每一份的大小，不能把分母相加，应该等于 4/8 再约分成 1/2！"}, ensure_ascii=False),
                        json.dumps(
                            {
                                "resolved": True,
                                "xiaomihu_reply": "哇！原来分母不变只加分子，我秒懂了！",
                                "xiaomihu_mood": "lightbulb",
                                "teacher_reply": "讲得太透彻了，猫头鹰博士为你鼓掌！",
                                "xueba_tip": "顺手检查 4/8 分子分母同除以 4，约分成 1/2 就满分啦！",
                                "spotlight": "✅ 1/8 + 3/8 = 4/8 = 1/2",
                            },
                            ensure_ascii=False,
                        ),
                    ]
                )
                tts = K12TTSService(provider=MockK12TTS(), cache_dir=Path(tmp) / "audio")
                offline_tutor = LessonTutor(kb_dir=Path(tmp) / "empty_kb", llm=None, store=store)
                svc = LiveClassroomService(
                    store=store,
                    kb_dir=Path(tmp) / "empty_kb",
                    llm=mock_llm,
                    tts=tts,
                    math_tutor=offline_tutor,
                )

                started = svc.start_classroom(student_id="stu_w1a", subject="数学", grade=3, semester="上册")
                self.assertTrue(started.auto_play_queue)
                self.assertTrue(started.stage_lab_key)
                self.assertTrue(started.knowledge_keys)

                # 通过语音录音（无文字 explanation）提交讲解
                turned = svc.submit_student_explanation(
                    session_id=started.session_id,
                    student_id="stu_w1a",
                    explanation="",
                    audio_base64="data:audio/webm;base64,RkFLRV9BVURJTw==",
                    audio_format="webm",
                    synthesize_audio=True,
                )
                self.assertTrue(turned.resolved)
                self.assertIn("分母", turned.transcribed_explanation)
                speakers = [m.speaker_id for m in turned.messages]
                self.assertIn("xiaomihu", speakers)
                self.assertIn("xueba_peer", speakers)
                self.assertIn("owl_teacher", speakers)

                # 验证可编辑 PPTX 导出为合法 OOXML 压缩包且包含多页幻灯片
                pptx_bytes = export_lesson_pptx(
                    title="分数的简单计算",
                    subject="数学",
                    grade_label="小学三年级上册",
                    core_points=["同分母分数相加，分母不变，分子相加"],
                    misconception="1/8 + 3/8 = 4/16",
                    correct_fix="分母 8 不变，分子 1+3=4，约分得 1/2",
                    quiz_prompts=["计算 2/8 + 4/8 = （ ）"],
                    memory_chant="同分母加减，分母不变只算分子！",
                )
                self.assertGreater(len(pptx_bytes), 1000)
                with zipfile.ZipFile(io.BytesIO(pptx_bytes), "r") as zf:
                    names = zf.namelist()
                    self.assertIn("ppt/slides/slide1.xml", names)
                    self.assertIn("ppt/slides/slide3.xml", names)
                    slide_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
                    self.assertIn("分数的简单计算", slide_xml)

    def test_wave1b_memory_decay_full_pipeline_and_hybrid_rag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kb_dir = Path(tmp) / "kb"
            kb_dir.mkdir(parents=True, exist_ok=True)
            # 构造迷你 kb_meta.db 验证口语语义+知识图谱混合检索（不含“围篱笆”字样也能精准召回周长/面积文档）
            conn = sqlite3.connect(str(kb_dir / "kb_meta.db"))
            conn.execute(
                "CREATE TABLE kb_documents (doc_id TEXT, kb_id TEXT, breadcrumbs TEXT, content TEXT)"
            )
            conn.execute(
                "INSERT INTO kb_documents VALUES (?, ?, ?, ?)",
                (
                    "doc_area_peri",
                    "k12_primary_math_concepts",
                    "18_平面图形与周长 > 周长与面积的区别",
                    "相同面积的长方形，形状越细长周长越大；面积看铺方格数量，周长看外边框一整圈。",
                ),
            )
            conn.commit()
            conn.close()

            with K12StudyStore(Path(tmp) / "study.db") as store:
                mem = LearnerMemoryManager(store, llm=None)
                mem.upsert_fact("stu_lele", category="preference", fact_key="interest_乐高", fact_value="喜欢乐高积木", confidence=0.95)
                mem.upsert_fact("stu_lele", category="error_pattern", fact_key="fraction_simplify_check", fact_value="分数算完常忘约分", confidence=0.90)
                mem.upsert_fact("stu_lele", category="error_pattern", fact_key="unit_reminder", fact_value="周长面积易漏写单位", confidence=0.90)

                # 1) AskTutor 口语问法语义+图谱混合召回
                ask_svc = AskTutorService(store=store, kb_dir=kb_dir, llm=None, memory=mem)
                reply = ask_svc.ask(
                    student_id="stu_lele",
                    question="老师，两块菜地一样大，为什么围篱笆需要的长度不一样？",
                    subject="数学",
                    grade="三年级",
                    semester="下册",
                )
                self.assertEqual(reply.retrieval_mode, "hybrid_graph")
                self.assertIn("18_平面图形与周长", reply.detected_knowledge_keys)
                self.assertIn("19_平面图形面积", reply.detected_knowledge_keys)
                self.assertTrue(any("易混对比" in r for r in reply.graph_relations))
                self.assertGreaterEqual(len(reply.evidence_docs), 1)
                self.assertEqual(reply.evidence_docs[0]["doc_id"], "doc_area_peri")

                # 2) 出题模块自动注入 L2 记忆 + 交卷前专属自查清单（数学 & 英语）
                qgen = QuestionGenerator(llm=None, store=store, memory=mem)
                bundle = qgen.generate(
                    mode=QuestionGenMode.MICRO_QUIZ,
                    grade=3,
                    semester="上册",
                    student_id="stu_lele",
                    knowledge_keys=["08_分数加减法"],
                    num_questions=2,
                )
                self.assertTrue(bundle.personalized_checklist)
                self.assertIn("约分", " ".join(bundle.personalized_checklist))
                self.assertIn("交卷前专属自查清单", bundle.student_paper_md)
                self.assertTrue(bundle.applied_memory_facts)

                en_qgen = EnglishQuestionGenerator(llm=None, store=store, memory=mem)
                en_bundle = en_qgen.generate_paper(
                    mode=EnglishQuestionGenMode.VOCAB_DICTATION,
                    student_id="stu_lele",
                    grade=3,
                    semester="上册",
                )
                self.assertTrue(en_bundle.personalized_checklist)

                # 3) 学习方案自动融合兴趣画像与重点盯防
                planner = StudyPlanGenerator(store=store, llm=None, memory=mem)
                plan = planner.generate_plan("stu_lele", horizon_days=3, grade="三年级", semester="上册")
                self.assertIn("乐高", plan.diagnosis_summary)
                self.assertTrue(any("乐高" in g for g in plan.parent_guidance))
                self.assertTrue(any("L2 长期画像重点盯防" in g for g in plan.parent_guidance))

                # 4) 正向练习多次后易错习惯置信度衰减并自动消退归档
                r1 = mem.record_positive_practice("stu_lele", knowledge_key="08_分数加减法", simplified_ok=True)
                self.assertTrue(r1)
                self.assertLess(r1[0].confidence, 0.90)
                mem.record_positive_practice("stu_lele", knowledge_key="08_分数加减法", simplified_ok=True)
                mem.record_positive_practice("stu_lele", knowledge_key="08_分数加减法", simplified_ok=True)
                active_keys = {f.fact_key for f in mem.list_facts("stu_lele", active_only=True)}
                self.assertNotIn("fraction_simplify_check", active_keys)

                # 5) MistakeCoach 变式通关自动触发 L2 衰减
                mem.upsert_fact("stu_lele", category="error_pattern", fact_key="unit_reminder", fact_value="易漏单位", confidence=0.80)
                empty_kb = Path(tmp) / "empty_kb"
                grader = K12PaperGrader(kb_dir=empty_kb, llm=None, store=store, use_vector_kb=False)
                paper = ExamPaper(
                    paper_id="p_decay",
                    title="周长微测",
                    student_id="stu_lele",
                    grade="小学三年级上册",
                    subject="数学",
                    questions=[
                        ExamQuestion(
                            question_id="q1",
                            seq_no=1,
                            question_type=K12QuestionType.CALCULATION,
                            prompt="长 6 厘米、宽 4 厘米的长方形周长是多少？",
                            max_score=10.0,
                            knowledge_keys=["18_平面图形与周长"],
                            exact_answer="20厘米",
                            require_unit="厘米",
                        )
                    ],
                    student_answers={"q1": "20"},
                )
                grader.grade_paper(paper, auto_save=True)
                mistakes = store.list_mistakes("stu_lele")
                self.assertTrue(mistakes)
                mk = mistakes[0]
                coach = MistakeCoach(store=store, kb_dir=empty_kb, llm=None, memory=mem)
                variant = coach.generate_variant(mk, grade="三年级", semester="上册")
                ver = coach.verify_variant(mk, variant, variant.exact_answer or "20厘米", grade="三年级")
                self.assertTrue(ver.passed)
                unit_after = next(
                    (f for f in mem.list_facts("stu_lele") if f.fact_key == "unit_reminder"),
                    None,
                )
                self.assertTrue(unit_after is None or unit_after.confidence < 0.80)

    def test_wave2a_dual_mode_triangle_lab_and_playwright_qa_repair_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1) 内置双模式三角形双拼实验 + Playwright 真实浏览器体检
            svc_real = InteractiveLabService(cache_dir=Path(tmp) / "labs_real", llm=None)
            tri_lab = svc_real.get_lab("19_平面图形面积", topic_title="三角形的面积")
            self.assertTrue(tri_lab.supports_dual_mode)
            self.assertIn("分步动画讲解", tri_lab.html)
            self.assertIn("自由探索台", tri_lab.html)

            qa_real, png_bytes = verify_lab_in_browser(tri_lab.html)
            self.assertTrue(qa_real.static_ok)
            if qa_real.browser_checked:
                self.assertTrue(qa_real.browser_ok, f"内置三角形实验浏览器质检异常: {qa_real}")
                self.assertEqual(qa_real.console_errors, [])
                self.assertEqual(qa_real.svg_overlap_warnings, [])
                self.assertTrue(qa_real.slider_mutated_dom)
                self.assertGreater(len(png_bytes), 500)

            # 2) Mock Playwright 首次检出 JS 报错+重叠 -> 触发 LLM 第二轮自修复通关并写入缓存
            bad_html = (
                "<!DOCTYPE html><html><body><div>分步动画讲解 自由探索台</div>"
                "<svg width='200' height='120'><text x='10' y='20'>A</text></svg>"
                "<input type='range' min='1' max='10' value='2'/>"
                "<script>console.log('v1 broken');</script>" + (" " * 140) + "</body></html>"
            )
            good_html = (
                "<!DOCTYPE html><html><body><div>分步动画讲解 自由探索台</div>"
                "<svg width='200' height='120'><rect width='80' height='40'/></svg>"
                "<input type='range' min='1' max='10' value='2'/>"
                "<script>document.querySelector('input').oninput=()=>{};</script>" + (" " * 140) + "</body></html>"
            )
            call_count = {"n": 0}

            def fake_browser_qa(_html: str) -> tuple[LabQAReport, bytes]:
                call_count["n"] += 1
                if call_count["n"] == 1:
                    return (
                        LabQAReport(
                            static_ok=True,
                            browser_checked=True,
                            browser_ok=False,
                            console_errors=["pageerror: TypeError null"],
                            slider_mutated_dom=False,
                            svg_overlap_warnings=["SVG文字重叠:底与高"],
                            summary="Playwright 检出 2 处异常",
                        ),
                        b"",
                    )
                return (
                    LabQAReport(
                        static_ok=True,
                        browser_checked=True,
                        browser_ok=True,
                        console_errors=[],
                        slider_mutated_dom=True,
                        svg_overlap_warnings=[],
                        summary="Playwright 真浏览器 4 项实测通过",
                    ),
                    b"\x89PNG\r\n\x1a\nFAKEPNG",
                )

            mock_llm = MockK12LLM(
                responses=[
                    bad_html,  # attempt 1 -> intercepted by fake_browser_qa before blind review
                    good_html,  # attempt 2 -> passes fake_browser_qa
                    json.dumps({"passed": True, "issues": [], "summary": "双模式视觉核验通过"}, ensure_ascii=False),
                ]
            )
            svc_repair = InteractiveLabService(
                cache_dir=Path(tmp) / "labs_repair",
                llm=mock_llm,
                enable_browser_qa=True,
                browser_verifier=fake_browser_qa,
            )
            art = svc_repair.generate_lab("14_规律与数列", topic_title="数与形规律", force=True)
            self.assertEqual(call_count["n"], 2)
            self.assertEqual(art.source, "llm_generated")
            self.assertTrue(art.supports_dual_mode)
            self.assertIsNotNone(art.qa_report)
            self.assertTrue(art.qa_report.browser_checked)
            self.assertTrue(art.qa_report.browser_ok)

    def test_wave2b_openlingo_reader_cloze_and_dynamic_voice_roleplay(self) -> None:
        # 1) 验证语境填空修复：绝不再把 teacher / sunny 装进 schoolbag
        s_teacher = _make_context_sentence("teacher", "老师")
        s_sunny = _make_context_sentence("sunny", "晴朗的")
        self.assertNotIn("schoolbag", s_teacher)
        self.assertNotIn("schoolbag", s_sunny)
        self.assertIn("______", s_teacher)
        self.assertIn("______", s_sunny)

        with tempfile.TemporaryDirectory() as tmp:
            with K12StudyStore(Path(tmp) / "study.db") as store:
                mem = LearnerMemoryManager(store, llm=None)
                mem.upsert_fact("stu_en", category="preference", fact_key="interest_恐龙", fact_value="喜欢恐龙", confidence=0.92)
                vt = VocabTrainer(store=store, memory=mem)
                vt.quick_add_word("stu_en", "sunny", meaning_cn="晴朗的")
                vt.quick_add_word("stu_en", "panda", meaning_cn="熊猫")

                # 2) 分级双语伴读 + 点词即查 + 一键加词本
                story = vt.generate_graded_story("stu_en", grade=3, semester="上册")
                self.assertGreaterEqual(len(story.sentences), 3)
                self.assertIn("sunny", story.target_words)
                self.assertIn("恐龙", story.theme)

                info = vt.lookup_story_word("stu_en", "hungry")
                self.assertFalse(info.in_vocab_book)
                self.assertTrue(info.phonics_segments)
                self.assertEqual(info.meaning_cn, "饥饿的")

                vt.quick_add_word("stu_en", "hungry", meaning_cn=info.meaning_cn)
                info_after = vt.lookup_story_word("stu_en", "hungry")
                self.assertTrue(info_after.in_vocab_book)

                # 3) 全单元动态情景 + 语音输入 + 发音弱词自动回流 SM-2
                mock_llm = MockK12LLM(
                    responses=[
                        json.dumps(
                            {
                                "transcript": "Hello! I have a cloudy day.",
                                "weak_words": ["cloudy"],
                                "pronunciation_tip_cn": "注意 cloudy 的 ou 发 /aʊ/ 音哦！",
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(
                            {
                                "ai_reply_en": "Oh, it is cloudy! Let's read books at home.",
                                "ai_reply_cn": "哦，多云天气！我们一起在家看书吧。",
                                "grammar_tip_cn": "",
                                "praise_cn": "敢开口说长句子太棒啦！",
                                "suggested_replies": ["Great! I like books."],
                            },
                            ensure_ascii=False,
                        ),
                    ]
                )
                coach = EnglishSpeakingCoach(store=store, llm=mock_llm)
                rp_start = coach.start_roleplay(
                    student_id="stu_en",
                    scenario_id="dynamic_unit",
                    grade=4,
                    semester="下册",
                    unit_hint="Unit 1",
                )
                self.assertTrue(rp_start.scenario_id.startswith("dyn_"))
                self.assertTrue(rp_start.scenario_title)

                rp_next = coach.submit_roleplay_turn(
                    session_id=rp_start.session_id,
                    student_id="stu_en",
                    audio_base64="data:audio/webm;base64,RkFLRV9FTg==",
                    audio_format="webm",
                )
                self.assertIn("cloudy", rp_next.transcribed_student_reply)
                self.assertIn("cloudy", rp_next.synced_weak_words)
                all_vocab = {str(r["word"]).lower() for r in store.list_vocab("stu_en", limit=50)}
                self.assertIn("cloudy", all_vocab)

    def test_web_app_wave1_and_wave2_routes_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_k12_web_app(
                kb_dir=Path(tmp) / "empty_kb",
                study_db_path=Path(tmp) / "study.db",
                audio_cache_dir=Path(tmp) / "audio",
                lab_cache_dir=Path(tmp) / "labs",
                llm=None,
                tts=K12TTSService(provider=MockK12TTS(), cache_dir=Path(tmp) / "audio"),
            )
            client = TestClient(app)

            # 1) 分级伴读 + 查词 + 一键入词本
            r_story = client.post(
                "/api/english/reader/story",
                json={"student_id": "stu_web_w2", "grade": 3, "semester": "上册"},
            )
            self.assertEqual(r_story.status_code, 200)
            self.assertGreaterEqual(len(r_story.json()["sentences"]), 3)

            r_lookup = client.get("/api/english/reader/lookup?student_id=stu_web_w2&word=share")
            self.assertEqual(r_lookup.status_code, 200)
            self.assertEqual(r_lookup.json()["word"], "share")

            r_add = client.post(
                "/api/english/vocab/quick_add",
                json={"student_id": "stu_web_w2", "word": "share", "meaning_cn": "分享"},
            )
            self.assertEqual(r_add.status_code, 200)
            self.assertEqual(r_add.json()["record"]["word"], "share")

            # 2) 动态单元情景 + 语音回复（离线兜底）
            r_rp0 = client.post(
                "/api/english/roleplay/start",
                json={
                    "student_id": "stu_web_w2",
                    "scenario_id": "dynamic_unit",
                    "grade": 3,
                    "semester": "上册",
                    "unit_hint": "Unit 1",
                },
            )
            self.assertEqual(r_rp0.status_code, 200)
            sid = r_rp0.json()["session_id"]
            r_rp1 = client.post(
                "/api/english/roleplay/turn",
                json={
                    "session_id": sid,
                    "student_id": "stu_web_w2",
                    "audio_base64": "data:audio/webm;base64,RkFLRQ==",
                },
            )
            self.assertEqual(r_rp1.status_code, 200)
            self.assertTrue(r_rp1.json()["transcribed_student_reply"])

            # 3) 费曼课堂语音回复 + PPTX 课件导出
            r_cls0 = client.post(
                "/api/classroom/start",
                json={"student_id": "stu_web_w2", "subject": "数学", "grade": 3, "semester": "上册"},
            )
            self.assertEqual(r_cls0.status_code, 200)
            self.assertTrue(r_cls0.json()["stage_lab_key"])
            r_cls1 = client.post(
                "/api/classroom/turn",
                json={
                    "session_id": r_cls0.json()["session_id"],
                    "student_id": "stu_web_w2",
                    "audio_base64": "data:audio/webm;base64,RkFLRQ==",
                },
            )
            self.assertEqual(r_cls1.status_code, 200)
            self.assertTrue(r_cls1.json()["transcribed_explanation"])

            r_pptx = client.post(
                "/api/lesson/export_pptx",
                json={"student_id": "stu_web_w2", "subject": "数学", "grade": 3, "semester": "上册"},
            )
            self.assertEqual(r_pptx.status_code, 200)
            self.assertIn("presentationml", r_pptx.headers.get("content-type", ""))
            self.assertGreater(len(r_pptx.content), 1000)


if __name__ == "__main__":
    unittest.main()
