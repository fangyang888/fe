"""E5 里程碑离线单测（0 API 费用）：Web 英语/音频/听写本 API + LangGraph 多学科状态机路由。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from starlette.testclient import TestClient

from langgraph_py.k12_tutor.graph import build_graph, detect_subject
from langgraph_py.k12_tutor.store import K12StudyStore
from langgraph_py.k12_tutor.tts import InMemoryRemoteAudioCache, K12TTSService, MockK12TTS
from langgraph_py.k12_tutor.web_app import create_k12_web_app


class TestE5WebAudioAndEnglishFlow(unittest.TestCase):
    def test_web_tts_audio_stream_vocab_lesson_exam_expand_and_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            audio_dir = Path(tmp) / "audio"
            remote = InMemoryRemoteAudioCache()
            store = K12StudyStore(db_path)
            tts = K12TTSService(
                MockK12TTS(),
                cache_dir=audio_dir,
                store=store,
                remote_cache=remote,
                async_remote_upload=False,
            )
            app = create_k12_web_app(store=store, tts=tts, use_env_llm=False, use_env_tts=False)
            try:
                with TestClient(app) as client:
                    # 1) 首页包含双学科切换与英语听写本
                    r_idx = client.get("/")
                    self.assertEqual(r_idx.status_code, 200)
                    self.assertIn("小学英语 PEP", r_idx.text)
                    self.assertIn("单词听写本", r_idx.text)

                    # 2) /api/info 返回 24 课英语图谱与音频状态
                    info = client.get("/api/info?student_id=stu_e5").json()
                    self.assertEqual(len(info["english_topics"]), 24)
                    self.assertIn("audio_stats", info)

                    # 3) TTS 合成 + /api/audio/{cache_key} 音频流播放 + 多角色对话 + 云盘同步
                    r_tts = client.post(
                        "/api/tts/synthesize",
                        json={"text": "Hello! I'm Sarah.", "voice": "kid_girl", "rate": 1.0},
                    )
                    self.assertEqual(r_tts.status_code, 200)
                    audio_url = r_tts.json()["audio_url"]
                    r_bin = client.get(audio_url)
                    self.assertEqual(r_bin.status_code, 200)
                    self.assertEqual(r_bin.content[:4], b"RIFF")

                    r_dlg = client.post(
                        "/api/tts/dialogue",
                        json={
                            "turns": [
                                {"speaker": "Sarah", "text": "Hello!"},
                                {"speaker": "Mike", "text": "Hi!"},
                            ],
                            "merge_wav": True,
                        },
                    )
                    self.assertEqual(r_dlg.status_code, 200)
                    self.assertEqual(len(r_dlg.json()["items"]), 2)
                    self.assertTrue(bool(r_dlg.json()["merged_audio_url"]))

                    r_sync = client.post("/api/audio/sync")
                    self.assertEqual(r_sync.status_code, 200)
                    self.assertEqual(r_sync.json()["remote_provider"], "memory_mock")

                    # 4) 英语课表 + 5 步英语微课 + 骨架提示 + 英语微测判分
                    syl = client.get("/api/syllabus?subject=英语&grade=三年级&semester=上册").json()
                    self.assertEqual(syl["subject"], "英语")
                    self.assertGreaterEqual(syl["count"], 18)

                    teach = client.post(
                        "/api/lesson/teach",
                        json={
                            "subject": "英语",
                            "student_id": "stu_e5",
                            "lesson_id": syl["lessons"][0]["lesson_id"],
                            "grade": "三年级",
                            "semester": "上册",
                            "synthesize_audio": True,
                        },
                    ).json()
                    self.assertEqual(teach["subject"], "英语")
                    self.assertGreaterEqual(len(teach["pack"]["step2_word_cards"]), 4)

                    hint = client.post(
                        "/api/lesson/hint",
                        json={
                            "subject": "英语",
                            "question": "听录音拼写单词",
                            "expected_answer": "pencil",
                            "hint_level": 2,
                            "question_type": "dictation",
                        },
                    ).json()
                    self.assertIn("p _ _ _ _ l", hint["hint_content"])

                    chk = client.post(
                        "/api/lesson/check_quiz",
                        json={
                            "subject": "英语",
                            "question_type": "dictation",
                            "question": "听写",
                            "student_answer": "pencil",
                            "expected_answer": "pencil",
                        },
                    ).json()
                    self.assertTrue(chk["passed"])

                    # 5) 艾宾浩斯单词听写本导入 -> 获取到期词 -> 提交拼写复习
                    seeded = client.post(
                        "/api/english/vocab/seed",
                        json={"student_id": "stu_e5", "grade": "三年级", "semester": "上册", "unit_hint": "Unit 1"},
                    ).json()
                    self.assertGreaterEqual(seeded["count"], 4)

                    due = client.get("/api/english/vocab/due?student_id=stu_e5&synthesize_audio=true").json()
                    self.assertGreaterEqual(due["count"], 4)
                    first_word = due["items"][0]["word"]
                    self.assertTrue(due["items"][0]["audio_url_normal"].startswith("/api/audio/"))

                    rev_ok = client.post(
                        "/api/english/vocab/review",
                        json={"student_id": "stu_e5", "word": first_word, "student_spelling": first_word},
                    ).json()
                    self.assertTrue(rev_ok["passed"])
                    self.assertEqual(rev_ok["review_stage"], 1)

                    # 6) 英语一键演示卷 -> 批改 -> 英语拓展 -> 英语 7 天方案
                    gen = client.post(
                        "/api/exam/generate",
                        json={"subject": "英语", "student_id": "stu_e5", "preset": "english_g3_demo"},
                    ).json()
                    self.assertEqual(gen["paper"]["subject"], "英语")
                    graded = client.post(
                        "/api/exam/grade",
                        json={
                            "student_id": "stu_e5",
                            "paper": gen["paper"],
                            "student_answers": gen["sample_answers"],
                        },
                    ).json()
                    self.assertEqual(graded["report"]["subject"], "英语")
                    self.assertGreater(graded["report"]["total_score"], 0)

                    exp = client.post(
                        "/api/expand",
                        json={"subject": "英语", "topic": "en_16_there_be_sentence", "mode": "expand"},
                    ).json()
                    self.assertIn("There have", exp["markdown"])

                    plan = client.post(
                        "/api/plan/generate",
                        json={"subject": "英语", "student_id": "stu_e5", "horizon_days": 7, "grade": "小学三年级"},
                    ).json()
                    self.assertEqual(plan["subject"], "英语")
                    self.assertIn("手机一键播音抽查", plan["markdown"])
            finally:
                tts.close()
                store.close()


class TestE5LangGraphMultiSubject(unittest.TestCase):
    def test_detect_subject_and_english_graph_branches(self) -> None:
        self.assertEqual(detect_subject("帮我学三年级 PEP 英语 Unit 1"), "英语")
        self.assertEqual(detect_subject("帮我听写单词"), "英语")
        self.assertEqual(detect_subject("同分母分数加减法怎么算"), "数学")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "study.db"
            with K12StudyStore(db_path) as store:
                g = build_graph(checkpointer=InMemorySaver(), store=store)

                # 1) 英语 7 天学习方案分支
                res_plan = g.invoke(
                    {"student_id": "stu_g", "grade": "小学三年级", "user_query": "帮我做一个7天英语学习方案"},
                    config={"configurable": {"thread_id": "en_plan_t1"}},
                )
                self.assertEqual(res_plan["subject"], "英语")
                self.assertIn("PEP", res_plan["last_output_md"])

                # 2) 英语三维拓展分支
                res_exp = g.invoke(
                    {"student_id": "stu_g", "grade": "小学五年级", "user_query": "帮我拓展一下英语 There be 易混对比"},
                    config={"configurable": {"thread_id": "en_exp_t1"}},
                )
                self.assertEqual(res_exp["subject"], "英语")
                self.assertIn("There have", res_exp["last_output_md"])

                # 3) 英语微课 + interrupt 断点续学分支
                cfg_lesson = {"configurable": {"thread_id": "en_lesson_t1"}}
                out1 = g.invoke(
                    {"student_id": "stu_g", "grade": "小学三年级", "user_query": "帮我讲一下 PEP 英语 Unit 1"},
                    config=cfg_lesson,
                )
                self.assertEqual(out1["subject"], "英语")
                self.assertIn("__interrupt__", out1)
                # 先要提示 -> 拿到 Level 1 提示，再答正确单词过关
                out2 = g.invoke(Command(resume="提示"), config=cfg_lesson)
                self.assertIn("__interrupt__", out2)
                ans = out1["active_lesson"]["micro_quiz"][0]["answer"]
                out3 = g.invoke(Command(resume=ans), config=cfg_lesson)
                self.assertIn("通过", out3["last_output_md"])


if __name__ == "__main__":
    unittest.main()
