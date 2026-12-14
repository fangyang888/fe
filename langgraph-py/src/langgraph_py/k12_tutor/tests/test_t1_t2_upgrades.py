"""第一梯队 + 第二梯队全量离线单测（0 API 费用）：

覆盖模块：
1. L2 长期学习画像记忆（`LearnerMemoryManager` + `store.learner_facts`）
2. 拍照批改纸质试卷 / 作业本（`PhotoPaperGrader`：离线算式解析 + Mock VLM 视觉识题 + SymPy 自动纠偏 + 低置信度人工复核门禁）
3. 全局共享上下文「随时问老师」（`AskTutorService`：SymPy 算式核验 + L2 画像捕捉与注入 + 会话持久化）
4. VisualLearning 互动数学实验室（`InteractiveLabService`：内置 7 套互动实验 + 安全门禁 + Mock LLM 盲审 + 磁盘缓存）
5. 英语 SM-2 动态艾宾浩斯多题型闯关 + 口语跟读打分 + PEP 受控词表情景陪练 + 游戏化连胜
6. 「猫头鹰博士 + 小迷糊同桌」费曼实况课堂 + 独立离线 HTML 课件导出
7. Starlette Web API 全新增路由端到端集成测试
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    AskTutorService,
    EnglishSpeakingCoach,
    InteractiveLabService,
    K12PaperGrader,
    K12StudyStore,
    LearnerMemoryManager,
    LiveClassroomService,
    MockK12LLM,
    MockK12TTS,
    PhotoPaperGrader,
    VocabTrainer,
    create_k12_web_app,
    export_lesson_standalone_html,
    validate_lab_html,
)
from langgraph_py.k12_tutor.tts import K12TTSService


class TestTier1AndTier2Backends(unittest.TestCase):
    def test_l2_learner_memory_and_photo_grader_with_mock_vlm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                # 1) Mock 视觉模型故意算错第 1 题标答，测试 SymPy 自动纠偏 + 第 2 题低置信度标记人工复核
                vlm_json = json.dumps(
                    {
                        "paper_title": "三年级数学课堂作业本",
                        "subject": "数学",
                        "questions": [
                            {
                                "seq_no": 1,
                                "question_type": "calculation",
                                "prompt": "计算：1/8 + 3/8 = （ ）",
                                "student_handwriting": "4/16",
                                "exact_answer": "4/9",  # 故意错标答，应被 SymPy 自动修正为 1/2
                                "verify_expr": "1/8 + 3/8",
                                "knowledge_keys": ["08_分数加减法"],
                                "confidence": 0.94,
                            },
                            {
                                "seq_no": 2,
                                "question_type": "calculation",
                                "prompt": "长 6 厘米、宽 4 厘米的长方形，周长是多少？",
                                "student_handwriting": "20",
                                "exact_answer": "20厘米",
                                "verify_expr": "(6 + 4) * 2",
                                "require_unit": "厘米",
                                "knowledge_keys": ["18_平面图形与周长"],
                                "confidence": 0.72,  # < 0.85 -> 必须标记人工复核
                            },
                        ],
                    },
                    ensure_ascii=False,
                )
                mock_llm = MockK12LLM(responses=[vlm_json])
                grader = K12PaperGrader(store=store, use_vector_kb=False)
                memory = LearnerMemoryManager(store, llm=None)
                photo_grader = PhotoPaperGrader(
                    grader=grader, llm=mock_llm, store=store, memory=memory
                )

                outcome = photo_grader.recognize_and_grade(
                    student_id="stu_photo",
                    subject="数学",
                    grade="小学三年级上册",
                    image_data=b"\xff\xd8\xff\xe0FAKEJPEG",
                    auto_save=True,
                )
                self.assertEqual(outcome.recognition.recognition_source, "vision_llm")
                self.assertTrue(outcome.recognition.needs_human_review)
                # 验证 SymPy 自动把 4/9 纠偏成 1/2
                self.assertEqual(outcome.recognition.paper.questions[0].exact_answer, "1/2")
                self.assertTrue(any("SymPy 自动纠偏" in n for n in outcome.recognition.verification_notes))
                # 验证批改准确抓出分母相加与漏单位，并自动沉淀 L2 画像与错题
                self.assertGreaterEqual(outcome.report.auto_recorded_mistakes, 2)
                self.assertGreaterEqual(outcome.new_facts_count, 2)
                facts = memory.list_facts("stu_photo")
                fact_keys = {f.fact_key for f in facts}
                self.assertIn("fraction_denom_trap", fact_keys)
                self.assertIn("unit_reminder", fact_keys)

                # 验证离线算式解析分支
                offline_pg = PhotoPaperGrader(grader=grader, llm=None, store=store, memory=memory)
                off_rec = offline_pg.recognize_photo(
                    student_id="stu_photo",
                    subject="数学",
                    ocr_hint_text="1) 1/8 + 3/8 = 4/16\n2) 12 + 8 = 20",
                )
                self.assertEqual(len(off_rec.paper.questions), 2)
                self.assertEqual(off_rec.paper.questions[0].exact_answer, "1/2")
                self.assertEqual(off_rec.paper.questions[1].exact_answer, "20")

    def test_ask_tutor_shared_context_sympy_verification_and_memory_capture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                svc = AskTutorService(store=store, kb_dir=Path(tmp) / "empty_kb", llm=None)
                reply = svc.ask(
                    student_id="stu_ask",
                    question="我喜欢乐高，帮我算算 1/8 + 3/8 为什么不是 4/16？",
                    subject="数学",
                    grade="三年级",
                    semester="上册",
                    page_context={
                        "route": "/lessons/math_g3_u8_s1",
                        "lesson_title": "8 分数的初步认识 · 分数的简单计算",
                        "knowledge_keys": ["08_分数加减法"],
                    },
                )
                # 确定性 SymPy 核验 1/8 + 3/8 = 1/2
                self.assertTrue(any(v.exact_str == "1/2" for v in reply.verified_calculations))
                # 自动捕获「乐高」兴趣偏好写入 L2 画像
                self.assertTrue(any(f.fact_key == "interest_乐高" for f in reply.new_facts_captured))
                self.assertIn("1/2", reply.reply_md)
                # 对话历史已持久化
                hist = store.list_chat_messages("stu_ask")
                self.assertEqual(len(hist), 2)
                self.assertEqual(hist[0]["role"], "user")
                self.assertEqual(hist[1]["role"], "assistant")

    def test_interactive_lab_builtin_security_validation_and_blind_review_cache(self) -> None:
        # 1) 安全门禁校验：拒绝外部 CDN 与 eval
        bad_res = validate_lab_html('<html><script src="https://evil.com/x.js"></script><svg></svg><button>x</button></html>')
        self.assertFalse(bad_res.ok)
        self.assertTrue(any("外部 CDN" in i for i in bad_res.issues))

        with tempfile.TemporaryDirectory() as tmp:
            lab_dir = Path(tmp) / "labs"
            # 2) 内置 7 套高精实验全部通过安全门禁
            svc_offline = InteractiveLabService(cache_dir=lab_dir, llm=None)
            for key in ("19_平面图形面积", "20_圆的周长与面积", "17_角与线的位置关系", "27_鸡兔同笼与植树问题", "08_分数加减法"):
                art = svc_offline.get_lab(key)
                self.assertTrue(validate_lab_html(art.html).ok, f"builtin lab {key} failed validation")
                self.assertEqual(art.source, "builtin")

            # 3) Mock LLM 生成 + 独立盲审通过 + 落盘缓存命中
            sample_html = (
                "<!DOCTYPE html><html><body>"
                "<input type='range' min='1' max='10' value='5' id='r'/>"
                "<svg width='200' height='120'><rect width='100' height='60'/></svg>"
                "<script>document.getElementById('r').oninput=function(){};</script>"
                "</body></html>"
                + (" " * 80)
            )
            review_ok = json.dumps({"passed": True, "issues": [], "summary": "数学严谨、适龄可交互"})
            mock_llm = MockK12LLM(responses=[sample_html, review_ok])
            svc_llm = InteractiveLabService(cache_dir=lab_dir, llm=mock_llm)
            gen = svc_llm.generate_lab(
                "12_比与比例",
                topic_title="比与比例",
                grade="六年级",
                verify_exprs=["3/4"],
            )
            self.assertEqual(gen.source, "llm_generated")
            self.assertTrue(gen.cached)
            # 二次获取应直接命中磁盘缓存，不再调用 LLM
            calls_before = len(mock_llm.calls)
            cached = svc_llm.generate_lab("12_比与比例")
            self.assertTrue(cached.cached)
            self.assertEqual(len(mock_llm.calls), calls_before)

    def test_sm2_vocab_multimode_speaking_and_roleplay(self) -> None:
        t0 = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store, K12TTSService(
                MockK12TTS(), cache_dir=Path(tmp) / "audio", store=store, async_remote_upload=False
            ) as tts:
                trainer = VocabTrainer(store=store, tts=tts)
                trainer.seed_unit_vocab("stu_en", grade=3, semester="上册", unit_hint="Unit 1", now=t0)

                # 多题型智能轮换包
                auto_pack = trainer.build_due_dictation_pack("stu_en", as_of=t0, limit=6, mode="auto")
                modes_seen = {it.quiz_mode for it in auto_pack}
                self.assertIn("audio_to_meaning", modes_seen)
                self.assertIn("phonics_fill", modes_seen)

                # SM-2 轻松档（quality=5）在 stage 1->2 时间隔扩展为 4 天
                word0 = auto_pack[0].word
                r1 = trainer.submit_dictation_attempt("stu_en", word0, word0, quality=5, now=t0)
                self.assertTrue(r1.passed)
                self.assertEqual(r1.interval_days, 1.0)
                r2 = trainer.submit_dictation_attempt(
                    "stu_en", word0, word0, quality=5, now=t0 + timedelta(days=1)
                )
                self.assertEqual(r2.interval_days, 4.0)
                self.assertGreater(r2.ease_factor, 2.5)
                self.assertGreaterEqual(r2.gamification["streak_days"], 2)

                # 口语跟读离线逐词打分
                coach = EnglishSpeakingCoach(store=store, llm=None, tts=tts)
                spk = coach.evaluate_speaking(
                    student_id="stu_en",
                    target_text="Hello! My name is Sarah.",
                    spoken_text="Hello my name is Sara",
                )
                self.assertGreaterEqual(spk.overall_score, 80.0)
                self.assertTrue(bool(spk.record_id))
                self.assertEqual(len(spk.word_feedback), 5)

                # PEP 情景对话 4 轮推进 + 语法微提醒
                rp0 = coach.start_roleplay(student_id="stu_en", scenario_id="zoo_animals", grade=3)
                self.assertEqual(rp0.turn_index, 1)
                rp1 = coach.submit_roleplay_turn(
                    session_id=rp0.session_id,
                    student_id="stu_en",
                    scenario_id="zoo_animals",
                    student_reply="it is a elephant",
                )
                self.assertIn("an", rp1.grammar_tip_cn)
                self.assertEqual(rp1.turn_index, 2)

    def test_feynman_live_classroom_and_standalone_html_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                cls_svc = LiveClassroomService(store=store, kb_dir=Path(tmp) / "empty_kb", llm=None)
                s0 = cls_svc.start_classroom(student_id="stu_feyn", subject="数学", grade=3, semester="上册")
                self.assertEqual(len(s0.messages), 2)
                self.assertEqual(s0.messages[0].speaker_id, "owl_teacher")
                self.assertEqual(s0.messages[1].speaker_id, "xiaomihu")
                self.assertFalse(s0.resolved)

                # 含糊回答 -> 追问引导不直接通关
                s1 = cls_svc.submit_student_explanation(
                    session_id=s0.session_id,
                    student_id="stu_feyn",
                    explanation="不对吧",
                )
                self.assertFalse(s1.resolved)
                self.assertEqual(s1.stage, "follow_up")

                # 点中核心概念 -> 通关并颁发「🦉 费曼小老师」勋章
                s2 = cls_svc.submit_student_explanation(
                    session_id=s0.session_id,
                    student_id="stu_feyn",
                    explanation=f"错啦！因为{s0.correct_key_idea}",
                )
                self.assertTrue(s2.resolved)
                self.assertEqual(s2.stage, "mastered")
                self.assertIn("🦉 费曼小老师", s2.gamification.get("badges", []))

                # 独立离线 HTML 课件导出
                lab_svc = InteractiveLabService(cache_dir=Path(tmp) / "labs")
                lab = lab_svc.get_lab("19_平面图形面积")
                html_out = export_lesson_standalone_html(
                    title="平行四边形的面积",
                    subject="数学",
                    grade_label="小学五年级上册",
                    markdown_body="# 核心拆解\n- 沿高剪开平移成长方形",
                    memory_chant="平行四边形面积 = 底 × 高",
                    lab_html=lab.html,
                )
                self.assertIn("<!DOCTYPE html>", html_out)
                self.assertIn('sandbox="allow-scripts"', html_out)
                self.assertIn("平行四边形面积 = 底 × 高", html_out)

    def test_web_app_all_tier1_and_tier2_routes_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            store = K12StudyStore(tmp_dir / "study.db")
            app = create_k12_web_app(
                kb_dir=tmp_dir / "empty_kb",
                store=store,
                audio_cache_dir=tmp_dir / "audio",
                video_cache_dir=tmp_dir / "videos",
                lab_cache_dir=tmp_dir / "labs",
                use_env_llm=False,
                use_env_tts=False,
            )
            with TestClient(app) as client:
                # 1) /api/info 带 gamification & learner_facts_count
                r_info = client.get("/api/info?student_id=stu_api")
                self.assertEqual(r_info.status_code, 200)
                self.assertIn("gamification", r_info.json())

                # 2) L2 画像增删查
                r_add = client.post(
                    "/api/memory/facts",
                    json={"student_id": "stu_api", "category": "preference", "fact_value": "喜欢恐龙故事"},
                )
                self.assertEqual(r_add.status_code, 200)
                fid = r_add.json()["fact"]["fact_id"]
                self.assertEqual(client.get("/api/memory/facts?student_id=stu_api").json()["count"], 1)

                # 3) 全局随时问老师
                r_ask = client.post(
                    "/api/tutor/ask",
                    json={
                        "student_id": "stu_api",
                        "question": "帮我算 1/8 + 3/8 等于多少？",
                        "subject": "数学",
                        "grade": "三年级",
                    },
                )
                self.assertEqual(r_ask.status_code, 200)
                self.assertEqual(r_ask.json()["verified_calculations"][0]["exact_str"], "1/2")
                self.assertEqual(len(client.get("/api/tutor/history?student_id=stu_api").json()["messages"]), 2)

                # 4) 拍照识题 + 一键批改
                r_photo = client.post(
                    "/api/exam/photo/grade",
                    json={
                        "student_id": "stu_api",
                        "subject": "数学",
                        "grade": "小学三年级上册",
                        "ocr_hint_text": "1) 1/8 + 3/8 = 4/16",
                    },
                )
                self.assertEqual(r_photo.status_code, 200)
                self.assertEqual(r_photo.json()["report"]["auto_recorded_mistakes"], 1)

                # 5) 互动数学实验获取与缓存生成
                r_lab = client.get("/api/lab/19_平面图形面积")
                self.assertEqual(r_lab.status_code, 200)
                self.assertIn("<svg", r_lab.json()["html"])
                r_lab_gen = client.post("/api/lab/generate", json={"knowledge_key": "19_平面图形面积"})
                self.assertEqual(r_lab_gen.status_code, 200)
                self.assertTrue(r_lab_gen.json()["cached"])

                # 6) 英语口语打分 + PEP 情景对话
                r_spk = client.post(
                    "/api/english/speaking/evaluate",
                    json={
                        "student_id": "stu_api",
                        "target_text": "I have a pencil.",
                        "spoken_text": "I have a pencil",
                    },
                )
                self.assertEqual(r_spk.status_code, 200)
                self.assertGreaterEqual(r_spk.json()["overall_score"], 95.0)

                r_sc = client.get("/api/english/roleplay/scenarios")
                self.assertEqual(r_sc.status_code, 200)
                self.assertGreaterEqual(len(r_sc.json()["scenarios"]), 5)

                r_rp0 = client.post("/api/english/roleplay/start", json={"student_id": "stu_api", "scenario_id": "hello_friends"})
                self.assertEqual(r_rp0.status_code, 200)
                r_rp1 = client.post(
                    "/api/english/roleplay/turn",
                    json={
                        "session_id": r_rp0.json()["session_id"],
                        "student_id": "stu_api",
                        "scenario_id": "hello_friends",
                        "student_reply": "Hello! I'm Xiaoming.",
                    },
                )
                self.assertEqual(r_rp1.status_code, 200)

                # 7) 费曼实况课堂 + 独立 HTML 导出
                r_cls0 = client.post("/api/classroom/start", json={"student_id": "stu_api", "subject": "数学", "grade": 3})
                self.assertEqual(r_cls0.status_code, 200)
                r_cls1 = client.post(
                    "/api/classroom/turn",
                    json={
                        "session_id": r_cls0.json()["session_id"],
                        "student_id": "stu_api",
                        "explanation": f"因为{r_cls0.json()['correct_key_idea']}",
                    },
                )
                self.assertEqual(r_cls1.status_code, 200)
                self.assertTrue(r_cls1.json()["resolved"])

                r_html = client.post("/api/lesson/export_html", json={"student_id": "stu_api", "subject": "数学", "grade": 3})
                self.assertEqual(r_html.status_code, 200)
                self.assertIn("<!DOCTYPE html>", r_html.text)

                # 删除手动画像校验
                r_del = client.delete(f"/api/memory/facts/{fid}?student_id=stu_api")
                self.assertTrue(r_del.json()["deleted"])
            store.close()


if __name__ == "__main__":
    unittest.main()
