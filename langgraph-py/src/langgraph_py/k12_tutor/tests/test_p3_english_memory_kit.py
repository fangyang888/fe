"""P3 离线单测（0 API 费用）：
覆盖英语易记口诀、自然拼读彩色音块、词族转盘、象形记忆钩子与拍手节奏童谣：
1. `build_phonics_segments`：复合词（birthday）、Magic E（cake）、字母组合（elephant/green）拆解；
2. `build_word_memory_aid`：象形图词汇（eye/bed）与规则兜底词汇记忆钩子；
3. `pick_word_families_for_words` / `pick_grammar_chants` / `build_unit_rhythm_chant`；
4. `EnglishLessonTutor.teach_lesson` 自动挂载彩色音块、词族转盘、语法顺口溜与单元拍手童谣；
5. Web API `GET /api/english/memory_kit` 与 `POST /api/lesson/teach`（英语）端到端返回。
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    ENGLISH_GRAMMAR_CHANTS,
    WORD_FAMILY_WHEELS,
    EnglishLessonTutor,
    K12StudyStore,
    build_phonics_segments,
    build_unit_rhythm_chant,
    build_word_memory_aid,
    create_k12_web_app,
    get_english_memory_kit,
    pick_grammar_chants,
    pick_word_families_for_words,
)


class TestEnglishMemoryKit(unittest.TestCase):
    def test_phonics_segments_and_memory_aids(self) -> None:
        # 复合词积木拆分
        bday = build_phonics_segments("birthday")
        self.assertEqual([s.text for s in bday], ["birth", "day"])
        self.assertEqual(bday[0].kind, "compound")
        self.assertEqual(bday[1].kind, "compound")

        # Magic E 魔法尾音
        cake_segs = build_phonics_segments("cake")
        self.assertEqual(cake_segs[-1].text, "e")
        self.assertEqual(cake_segs[-1].kind, "magic_e")

        # 字母组合音
        ele_segs = build_phonics_segments("elephant")
        self.assertTrue(any(s.text == "ph" and s.kind == "digraph" for s in ele_segs))

        # 象形记忆钩子
        bed_aid = build_word_memory_aid("bed", meaning_cn="床")
        self.assertEqual(bed_aid.pictograph_kind, "bed")
        self.assertIn("床", bed_aid.memory_hook)

        eye_aid = build_word_memory_aid("eye", meaning_cn="眼睛")
        self.assertEqual(eye_aid.pictograph_kind, "eye")
        self.assertEqual(eye_aid.memory_method, "象形图记")

    def test_word_families_grammar_chants_and_rhythm_chant(self) -> None:
        self.assertGreaterEqual(len(ENGLISH_GRAMMAR_CHANTS), 12)
        self.assertGreaterEqual(len(WORD_FAMILY_WHEELS), 9)

        fams = pick_word_families_for_words(["cake", "book", "duck"], limit=3)
        rimes = [f.rime for f in fams]
        self.assertIn("-ake", rimes)
        self.assertIn("-ook", rimes)

        chants = pick_grammar_chants(["en_09_be_verb", "en_06_articles_a_an_the"], limit=3)
        ids = [c.chant_id for c in chants]
        self.assertIn("chant_be_verb", ids)
        self.assertIn("chant_articles", ids)

        rhythm = build_unit_rhythm_chant(
            [
                {"word": "pencil", "meaning_cn": "铅笔"},
                {"word": "ruler", "meaning_cn": "尺子"},
                {"word": "book", "meaning_cn": "书本"},
            ],
            unit_title="Unit 1",
        )
        self.assertEqual(len(rhythm.lines), 4)
        self.assertIn("pencil", rhythm.full_tts_text.lower())
        self.assertGreaterEqual(rhythm.bpm, 80)

        kit = get_english_memory_kit(knowledge_keys=["en_09_be_verb"], words=["cake", "bed"])
        self.assertTrue(kit["grammar_chants"])
        self.assertTrue(kit["word_families"])
        self.assertEqual(len(kit["word_aids"]), 2)

    def test_english_lesson_and_web_api_attach_memory_kit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "study.db"
            store = K12StudyStore(db_path=db_path)
            try:
                tutor = EnglishLessonTutor(store=store)
                syllabus = tutor.build_syllabus(3, "上册")
                self.assertTrue(syllabus)
                pack = tutor.teach_lesson("stu_en_kit", syllabus[0], grade=3, semester="上册")
                self.assertTrue(pack.step2_word_cards)
                for wc in pack.step2_word_cards:
                    self.assertTrue(wc.phonics_segments)
                    self.assertTrue(wc.memory_hook)
                    self.assertTrue(wc.memory_method)
                self.assertIsNotNone(pack.unit_rhythm_chant)
                self.assertEqual(len(pack.unit_rhythm_chant.lines), 4)
                self.assertTrue(pack.grammar_chants)
                self.assertTrue(pack.word_families)

                app = create_k12_web_app(study_db_path=db_path, store=store)
                with TestClient(app) as client:
                    r_kit = client.get("/api/english/memory_kit")
                    self.assertEqual(r_kit.status_code, 200)
                    kit_data = r_kit.json()
                    self.assertEqual(len(kit_data["grammar_chants"]), 12)
                    self.assertGreaterEqual(len(kit_data["word_families"]), 9)

                    r_filtered = client.get(
                        "/api/english/memory_kit?knowledge_keys=en_09_be_verb&words=bed,cake"
                    )
                    self.assertEqual(r_filtered.status_code, 200)
                    fd = r_filtered.json()
                    self.assertEqual(fd["grammar_chants"][0]["chant_id"], "chant_be_verb")
                    self.assertEqual(len(fd["word_aids"]), 2)
                    self.assertEqual(fd["word_aids"][0]["pictograph_kind"], "bed")

                    r_lesson = client.post(
                        "/api/lesson/teach",
                        json={
                            "subject": "英语",
                            "student_id": "stu_en_kit",
                            "grade": "三年级",
                            "semester": "上册",
                            "lesson_id": syllabus[0].lesson_id,
                        },
                    )
                    self.assertEqual(r_lesson.status_code, 200)
                    lp = r_lesson.json()["pack"]
                    self.assertTrue(lp["step2_word_cards"][0]["phonics_segments"])
                    self.assertTrue(lp["grammar_chants"])
                    self.assertTrue(lp["word_families"])
                    self.assertEqual(len(lp["unit_rhythm_chant"]["lines"]), 4)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
