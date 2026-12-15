"""Q1 里程碑离线单测（0 API 费用）：真题母题库 + PDF/图片/MD 导入流水线 + 数学/英语三路 RAG 命题蓝图与质检闭环。

覆盖：
1. `infer_paper_metadata_from_name` 自动识别学科/年级/学期/单元；
2. `ExemplarBank` 去重、SymPy 复算纠偏、防超纲检索、沉淀飞轮与 JSONL 导入导出；
3. `PastPaperIngestor` 多格式导入（真实多页 PDF + 末尾参考答案页自动回填、图片、Markdown）；
4. `QuestionGenerator` 三路 RAG（教材/概念卡/真题母题）、命题蓝图、历史去重、选择题 SymPy 核验、
   解析同步修正、离散常识拦截、缺口补题、Critic 审题替换与扩展离线模板；
5. `EnglishQuestionGenerator` 全 8 册 PEP 教材绑定、三路 RAG 注入、命题蓝图与选项/缺口质检；
6. `web_app` `/api/exemplars/*` 全链路接口与 `/api/exam/generate` 命题依据透传。
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from PIL import Image
import httpx
from starlette.testclient import TestClient

from langgraph_py.k12_tutor import (
    DEFAULT_REGION,
    TRACK_OLYMPIAD_ENGLISH,
    TRACK_OLYMPIAD_MATH,
    TRACK_SCHOOL_SYNC,
    EnglishLessonTutor,
    EnglishQuestionGenMode,
    EnglishQuestionGenerator,
    ExamExemplar,
    ExamQuestion,
    ExemplarBank,
    K12QuestionType,
    K12StudyStore,
    MockK12LLM,
    PastPaperIngestor,
    QuestionGenMode,
    QuestionGenerator,
    build_builtin_english_olympiad_exemplars,
    clean_latex_math_text,
    create_k12_web_app,
    infer_paper_metadata_from_name,
    infer_region_from_text,
    infer_track_from_text,
    parse_cmath_jsonl_lines,
    parse_olympiad_markdown,
    parse_tal_scq5k_jsonl_lines,
    sync_open_exemplars,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_K12_KB_DIR = REPO_ROOT / "data" / "k12_kb_data"


def _make_two_page_pdf_bytes() -> bytes:
    """用 Pillow 生成一份真实 2 页 PDF 字节流（用于离线单测验证 pypdfium2 渲染与多页答案回填）。"""
    img1 = Image.new("RGB", (600, 800), color=(255, 255, 255))
    img2 = Image.new("RGB", (600, 800), color=(250, 250, 250))
    buf = io.BytesIO()
    img1.save(buf, format="PDF", save_all=True, append_images=[img2])
    return buf.getvalue()


class TestExemplarBankAndIngestor(unittest.TestCase):
    def test_filename_metadata_inference(self) -> None:
        m1 = infer_paper_metadata_from_name("2025人教版三上数学期末真题卷.pdf")
        self.assertEqual(m1["subject"], "数学")
        self.assertEqual(m1["grade_num"], 3)
        self.assertEqual(m1["semester"], "上册")
        self.assertEqual(m1["unit_hint"], "期末")

        m2 = infer_paper_metadata_from_name("PEP小学英语（三年级起点）五年级下册Unit 2测试卷.pdf")
        self.assertEqual(m2["subject"], "英语")
        self.assertEqual(m2["grade_num"], 5)
        self.assertEqual(m2["semester"], "下册")
        self.assertEqual(m2["unit_hint"], "Unit 2")

    def test_bank_dedup_sympy_verify_syllabus_filter_and_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=tmp) as bank:
                ex1 = ExamExemplar(
                    subject="数学",
                    grade_num=3,
                    semester="上册",
                    question_type=K12QuestionType.WORD_PROBLEM,
                    prompt="1. 小华上午看了一本故事书的 2/9，下午看了 4/9，全天一共看了几分之几？",
                    exact_answer="6/18",  # 故意错答，校验 SymPy 自动纠偏为 2/3
                    verify_expr="2/9 + 4/9",
                    knowledge_keys=["08_分数加减法"],
                    trap_type="同分母分数相加把分母也加起来且忘约分",
                    source_file="2025三上期末.pdf",
                )
                saved1, is_new1 = bank.upsert_exemplar(ex1)
                self.assertTrue(is_new1)
                self.assertFalse(saved1.prompt.startswith("1."))
                self.assertEqual(saved1.exact_answer, "2/3")
                self.assertEqual(saved1.verified_status, "sympy_corrected")

                # 重复导入同题干应自动去重
                _, is_new_dup = bank.upsert_exemplar(ex1)
                self.assertFalse(is_new_dup)

                # 导入一道五年级方程题，三年级检索必须严格过滤掉（防超纲）
                ex_g5 = ExamExemplar(
                    subject="数学",
                    grade_num=5,
                    semester="上册",
                    question_type=K12QuestionType.FILL_BLANK,
                    prompt="解方程 3x + 4 = 19，得 x = （ ）。",
                    exact_answer="5",
                    verify_expr="(19 - 4) / 3",
                    knowledge_keys=["13_用字母表示数与方程"],
                    source_file="五上单元测试.pdf",
                )
                bank.upsert_exemplar(ex_g5)

                allowed_g3 = bank.math_km.get_grade_allowed_keys(3, "上册")
                hits = bank.retrieve_for_generation(
                    subject="数学",
                    grade_num=3,
                    semester="上册",
                    target_keys=["08_分数加减法"],
                    allowed_keys=allowed_g3,
                    limit=5,
                )
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].exemplar_id, saved1.exemplar_id)

                # 沉淀优质题飞轮
                promoted, created = bank.promote_question(
                    ExamQuestion(
                        question_id="q1",
                        seq_no=1,
                        question_type=K12QuestionType.FILL_BLANK,
                        prompt="一个正方形花坛边长 15 米，周长是（ ）米。",
                        max_score=10,
                        knowledge_keys=["18_平面图形与周长"],
                        exact_answer="60米",
                        require_unit="米",
                    ),
                    subject="数学",
                    grade_num=3,
                    semester="上册",
                    verify_expr="15 * 4",
                )
                self.assertTrue(created)
                self.assertEqual(promoted.verified_status, "sympy_ok")

                # JSONL 导出与再导入
                jsonl_path = Path(tmp) / "backup.jsonl"
                exported_n = bank.export_jsonl(jsonl_path)
                self.assertEqual(exported_n, 3)

            with ExemplarBank(kb_dir=Path(tmp) / "kb2") as bank2:
                rep = bank2.import_jsonl(jsonl_path)
                self.assertEqual(rep.added_count, 3)

    def test_pdf_multipage_ingest_with_answer_key_backfill_and_markdown_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=tmp) as bank:
                # 1) 真实 2 页 PDF：第 1 页提取试题（缺答案），第 2 页为参考答案页自动回填
                page1_resp = json.dumps(
                    {
                        "is_answer_key_page": False,
                        "page_unit_hint": "第8单元 分数的初步认识",
                        "questions": [
                            {
                                "seq_no": 1,
                                "question_type": "word_problem",
                                "prompt": "1. 一条彩带剪去它的 3/10，还剩这条彩带的几分之几？",
                                "exact_answer": None,
                                "verify_expr": "1 - 3/10",
                                "knowledge_keys": ["08_分数加减法"],
                                "difficulty": "standard",
                                "trap_type": "不知道把整体 1 写成 10/10",
                            },
                            {
                                "seq_no": 2,
                                "question_type": "choice",
                                "prompt": "2. 长 9 厘米、宽 5 厘米的长方形周长是（ ）。 A. 14厘米  B. 28厘米  C. 45厘米",
                                "exact_answer": None,
                                "verify_expr": "(9 + 5) * 2",
                                "knowledge_keys": ["18_平面图形与周长"],
                                "difficulty": "easy",
                                "trap_type": "忘乘 2 只算长加宽",
                            },
                        ],
                        "answer_key_map": {},
                    },
                    ensure_ascii=False,
                )
                page2_resp = json.dumps(
                    {
                        "is_answer_key_page": True,
                        "page_unit_hint": "参考答案",
                        "questions": [],
                        "answer_key_map": {"1": "7/10", "2": "B"},
                    },
                    ensure_ascii=False,
                )
                mock_llm = MockK12LLM(responses=[page1_resp, page2_resp])
                ingestor = PastPaperIngestor(bank, llm=mock_llm)
                pdf_bytes = _make_two_page_pdf_bytes()
                rep = ingestor.ingest_bytes(
                    pdf_bytes,
                    filename="2025海淀区三上数学期末真题.pdf",
                    parse_mode="vision",
                )
                self.assertEqual(rep.pages_processed, 2)
                self.assertEqual(rep.answer_pages_merged, 1)
                self.assertEqual(rep.added_count, 2)
                self.assertEqual(rep.verified_count, 2)
                # 验证图像多模态内容块确实传给了视觉模型
                self.assertEqual(len(mock_llm.calls), 2)
                self.assertIsInstance(mock_llm.calls[0].messages[1]["content"], list)
                # 校验第 2 题答案由第 2 页参考答案自动回填
                stored = bank.list_exemplars(source_file="2025海淀区三上数学期末真题.pdf")
                choice_ex = next(x for x in stored if x.question_type == K12QuestionType.CHOICE)
                self.assertEqual(choice_ex.exact_answer, "B")

                # 2) 离线 Markdown 真题解析（0 API 费用）
                offline_ingestor = PastPaperIngestor(bank, llm=None)
                md_text = (
                    "1. 计算：2/7 + 3/7 = （ ）\n"
                    "答案：5/7\n"
                    "解析：同分母分数相加，分母不变分子相加。\n"
                    "易错点：把分母也加起来。\n\n"
                    "2. 一个正方形手帕边长 20 厘米，花边长多少厘米？\n"
                    "答案：80厘米\n"
                    "验算式：20 * 4\n"
                )
                rep_md = offline_ingestor.ingest_bytes(
                    md_text.encode("utf-8"),
                    filename="三上数学精选.md",
                )
                self.assertEqual(rep_md.added_count, 2)
                self.assertEqual(rep_md.verified_count, 2)


class TestUpgradedMathQuestionGenerator(unittest.TestCase):
    def test_rag_blueprint_choice_verify_solution_sync_commonsense_gap_and_critic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = K12StudyStore(Path(tmp) / "study.db")
            try:
                with ExemplarBank(kb_dir=REAL_K12_KB_DIR, db_path=Path(tmp) / "ex.db") as bank:
                    bank.upsert_exemplar(
                        ExamExemplar(
                            subject="数学",
                            grade_num=3,
                            semester="上册",
                            question_type=K12QuestionType.WORD_PROBLEM,
                            prompt="果园上午摘了全部苹果的 2/8，下午摘了 3/8，还剩几分之几没摘？",
                            exact_answer="3/8",
                            verify_expr="1 - 2/8 - 3/8",
                            knowledge_keys=["08_分数加减法"],
                            trap_type="审题漏看“还剩”，错算成一共摘了 5/8",
                            source_file="真题样例.pdf",
                        )
                    )

                    # 第 1 轮出卷：
                    # - q1 选择题：算出来是 4/7(B)，但 LLM 故意标错成 A -> 应自动修正为 B 且同步修正解析
                    # - q2 选择题：选项中根本不含正确答案 -> 应被拦截 rejected_invalid_choice
                    # - q3 离散应用题：“需要几辆车” 算出 7/2 辆 -> 应被拦截 rejected_commonsense
                    # - q4 计算题：LLM 答案 4/16 与 sympy 1/2 不符 -> 自动修正答案且同步修正 reference_solution
                    round1 = json.dumps(
                        {
                            "title": "三年级上册分数单元综合卷",
                            "questions": [
                                {
                                    "question_type": "choice",
                                    "prompt": "1. 计算 1/7 + 3/7 的结果是（ ）。 A. 4/14  B. 4/7  C. 3/7",
                                    "max_score": 25,
                                    "knowledge_keys": ["08_分数加减法"],
                                    "exact_answer": "A",
                                    "verify_expr": "1/7 + 3/7",
                                    "reference_solution": "分子分母相加得 A。",
                                },
                                {
                                    "question_type": "choice",
                                    "prompt": "2. 长 8 厘米、宽 4 厘米的长方形周长是（ ）。 A. 12厘米  B. 16厘米  C. 32厘米",
                                    "max_score": 25,
                                    "knowledge_keys": ["18_平面图形与周长"],
                                    "exact_answer": "A",
                                    "verify_expr": "(8 + 4) * 2",
                                    "reference_solution": "漏了正确选项 24厘米。",
                                },
                                {
                                    "question_type": "word_problem",
                                    "prompt": "3. 春游有 7 名同学，每辆车正好坐 2 人，需要几辆车？",
                                    "max_score": 25,
                                    "knowledge_keys": ["03_乘法和除法"],
                                    "exact_answer": "7/2辆",
                                    "verify_expr": "7 / 2",
                                    "require_unit": "辆",
                                    "reference_solution": "7 ÷ 2 = 7/2。",
                                },
                                {
                                    "question_type": "calculation",
                                    "prompt": "4. 计算并化简：1/8 + 3/8 =",
                                    "max_score": 25,
                                    "knowledge_keys": ["08_分数加减法"],
                                    "exact_answer": "4/16",
                                    "verify_expr": "1/8 + 3/8",
                                    "require_simplified": True,
                                    "reference_solution": "把分母相加得 4/16。",
                                },
                            ],
                        },
                        ensure_ascii=False,
                    )
                    # 第 2 轮缺口定向补题（补回被拦截的 2 道合规题）
                    round2_gap = json.dumps(
                        {
                            "title": "补题",
                            "questions": [
                                {
                                    "question_type": "fill_blank",
                                    "prompt": "把一块蛋糕平均分成 8 份，吃了 3 份，还剩（ ）。",
                                    "max_score": 25,
                                    "knowledge_keys": ["08_分数加减法"],
                                    "exact_answer": "5/8",
                                    "verify_expr": "1 - 3/8",
                                    "reference_solution": "1 - 3/8 = 5/8。",
                                },
                                {
                                    "question_type": "word_problem",
                                    "prompt": "一块正方形手帕边长 15 厘米，给它四周缝花边，至少需要多长花边？",
                                    "max_score": 25,
                                    "knowledge_keys": ["18_平面图形与周长"],
                                    "exact_answer": "60厘米",
                                    "verify_expr": "15 * 4",
                                    "require_unit": "厘米",
                                    "reference_solution": "15 × 4 = 60（厘米）。",
                                },
                            ],
                        },
                        ensure_ascii=False,
                    )
                    # 第 3 轮 Critic 独立审题：指出第 3 题不够生活化并给出替换题
                    round3_critic = json.dumps(
                        {
                            "passed": False,
                            "summary": "发现 1 题表述可更贴合情境，已替换",
                            "issues": [
                                {
                                    "seq_no": 3,
                                    "severity": "fatal",
                                    "reason": "题干未明确蛋糕大小是否平均分完，建议替换为更清晰的情境",
                                    "replacement": {
                                        "question_type": "fill_blank",
                                        "prompt": "一根彩带平均分成 9 段，用去 4 段，还剩这根彩带的（ ）。",
                                        "max_score": 25,
                                        "knowledge_keys": ["08_分数加减法"],
                                        "exact_answer": "5/9",
                                        "verify_expr": "1 - 4/9",
                                        "reference_solution": "1 - 4/9 = 5/9。",
                                    },
                                }
                            ],
                        },
                        ensure_ascii=False,
                    )

                    mock_llm = MockK12LLM(responses=[round1, round2_gap, round3_critic])
                    gen = QuestionGenerator(
                        llm=mock_llm,
                        kb_dir=REAL_K12_KB_DIR,
                        exemplar_bank=bank,
                        store=store,
                    )
                    bundle = gen.generate(
                        mode=QuestionGenMode.UNIT_EXAM,
                        grade="三年级",
                        semester="上册",
                        student_id="stu_rag",
                        knowledge_keys=["08_分数加减法", "18_平面图形与周长"],
                        num_questions=4,
                        fill_rejected_gaps=True,
                        enable_critic=True,
                    )

                    # 1) 验证三路 RAG（真题母题 + 教材/概念卡）与命题蓝图确实注入了 Prompt，且 UNIT_EXAM 启用 medium 推理深度
                    first_user_prompt = mock_llm.calls[0].messages[1]["content"]
                    self.assertIn("命题蓝图", first_user_prompt)
                    self.assertIn("历年真题母题", first_user_prompt)
                    self.assertIn("果园上午摘了全部苹果的 2/8", first_user_prompt)
                    self.assertEqual(mock_llm.calls[0].reasoning_effort, "medium")
                    self.assertTrue(len(bundle.exemplars_used) == 1)
                    self.assertTrue(bool(bundle.blueprint_summary))
                    if (REAL_K12_KB_DIR / "kb_meta.db").is_file():
                        self.assertTrue(any(r.startswith("教材:") or r.startswith("概念卡:") for r in bundle.kb_references_used))

                    # 2) 验证拦截、自动修正、同步解析、缺口补题与 Critic 审题替换全部生效
                    self.assertEqual(len(bundle.paper.questions), 4)
                    self.assertEqual(round(sum(q.max_score for q in bundle.paper.questions)), 100)
                    statuses = {a.status for a in bundle.verification_audit}
                    self.assertIn("rejected_invalid_choice", statuses)
                    self.assertIn("rejected_commonsense", statuses)
                    self.assertIn("auto_corrected", statuses)

                    q_choice = next(q for q in bundle.paper.questions if q.question_type == K12QuestionType.CHOICE)
                    self.assertEqual(q_choice.exact_answer, "B")
                    self.assertIn("4/7", q_choice.reference_solution)

                    q_calc = next(q for q in bundle.paper.questions if q.question_type == K12QuestionType.CALCULATION)
                    self.assertEqual(q_calc.exact_answer, "1/2")
                    self.assertIn("1/2", q_calc.reference_solution)
                    self.assertNotIn("4/16", q_calc.reference_solution)

                    # Critic 替换后的彩带题应在卷中
                    self.assertTrue(any("彩带平均分成 9 段" in q.prompt for q in bundle.paper.questions))
                    self.assertTrue(len(bundle.critic_notes) >= 2)
            finally:
                store.close()

    def test_expanded_offline_templates_cover_upper_grades(self) -> None:
        gen = QuestionGenerator(llm=None, kb_dir=None)
        b_g6 = gen.generate(
            mode=QuestionGenMode.UNIT_EXAM,
            grade="六年级",
            semester="上册",
            knowledge_keys=["11_百分数与折扣", "20_圆的周长与面积", "13_用字母表示数与方程"],
            num_questions=4,
        )
        self.assertEqual(len(b_g6.paper.questions), 4)
        all_prompts = "\n".join(q.prompt for q in b_g6.paper.questions)
        self.assertIn("折", all_prompts)
        self.assertIn("圆", all_prompts)
        self.assertIn("方程", all_prompts)


class TestUpgradedEnglishQuestionGeneratorAndPEP8Books(unittest.TestCase):
    def test_all_8_pep_english_books_indexed_and_three_way_rag_injected(self) -> None:
        if (REAL_K12_KB_DIR / "kb_meta.db").is_file():
            conn = sqlite3.connect(f"file:{REAL_K12_KB_DIR / 'kb_meta.db'}?mode=ro", uri=True)
            try:
                cnt = conn.execute(
                    "SELECT COUNT(*) FROM kb_files WHERE kb_id='k12_primary_english_pep' AND status='ready'"
                ).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(cnt, 8)
            tutor = EnglishLessonTutor(kb_dir=REAL_K12_KB_DIR)
            syl_g5 = tutor.build_syllabus(5, "上册", include_exercises=False)
            self.assertTrue(all(len(it.doc_ids) >= 1 for it in syl_g5))

        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=REAL_K12_KB_DIR, db_path=Path(tmp) / "en_ex.db") as bank:
                bank.upsert_exemplar(
                    ExamExemplar(
                        subject="英语",
                        grade_num=5,
                        semester="上册",
                        unit_hint="Unit 5",
                        question_type=K12QuestionType.CHOICE,
                        prompt="Look! ____ a big bed and two chairs in my room. A. There is  B. There are  C. There have",
                        exact_answer="A",
                        knowledge_keys=["en_16_there_be_sentence"],
                        trap_type="There be 就近原则与中式英语 There have",
                        source_file="五上英语单元真题.pdf",
                    )
                )
                draft_json = json.dumps(
                    {
                        "title": "PEP 五年级上册 Unit 5 单元测试",
                        "questions": [
                            {
                                "question_type": "choice",
                                "prompt": "There ____ a clock and some photos on the wall. A. is  B. are  C. have",
                                "max_score": 50,
                                "knowledge_keys": ["en_16_there_be_sentence"],
                                "exact_answer": "A",
                                "reference_solution": "There be 遵循就近原则，a clock 为单数选 A。",
                            },
                            {
                                "question_type": "choice",
                                "prompt": "重复选项废题：A. clock  B. clock  C. plant",
                                "max_score": 50,
                                "knowledge_keys": ["en_16_there_be_sentence"],
                                "exact_answer": "A",
                            },
                        ],
                    },
                    ensure_ascii=False,
                )
                gap_json = json.dumps(
                    {
                        "title": "补题",
                        "questions": [
                            {
                                "question_type": "sentence_order",
                                "prompt": "连词成句：is / a / There / bike / .",
                                "max_score": 50,
                                "knowledge_keys": ["en_16_there_be_sentence"],
                                "exact_answer": "There is a bike.",
                                "reference_solution": "There is a bike.",
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
                mock_llm = MockK12LLM(responses=[draft_json, gap_json])
                gen = EnglishQuestionGenerator(
                    llm=mock_llm,
                    kb_dir=REAL_K12_KB_DIR,
                    exemplar_bank=bank,
                )
                bundle = gen.generate_paper(
                    mode=EnglishQuestionGenMode.UNIT_EXAM,
                    grade=5,
                    semester="上册",
                    unit_hint="Unit 5",
                    count=2,
                    fill_rejected_gaps=True,
                )
                user_prompt = mock_llm.calls[0].messages[1]["content"]
                self.assertIn("英语命题蓝图", user_prompt)
                self.assertIn("英语真题母题", user_prompt)
                self.assertIn("There have", user_prompt)
                self.assertEqual(len(bundle.exemplars_used), 1)
                self.assertEqual(bundle.rejected_count, 1)  # 重复选项题被拦截
                self.assertEqual(len(bundle.paper.questions), 2)  # 缺口补题补满 2 题
                self.assertTrue(bool(bundle.blueprint_summary))


class TestExemplarWebAPIs(unittest.TestCase):
    def test_exemplar_import_list_promote_delete_and_exam_telemetry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = K12StudyStore(Path(tmp) / "web_study.db")
            bank = ExemplarBank(kb_dir=REAL_K12_KB_DIR, db_path=Path(tmp) / "web_ex.db")
            app = create_k12_web_app(
                kb_dir=REAL_K12_KB_DIR,
                store=store,
                exemplar_bank=bank,
                llm=None,
                use_env_llm=False,
                use_env_tts=False,
            )
            try:
                with TestClient(app) as client:
                    # 1) Multipart 上传 Markdown 真题
                    md_bytes = (
                        "1. 把一根绳子平均剪成 6 段，每段占全长的几分之几？\n"
                        "答案：1/6\n"
                        "易错点：分子分母写反。\n"
                    ).encode("utf-8")
                    r_imp = client.post(
                        "/api/exemplars/import",
                        files={"file": ("三上分数真题.md", md_bytes, "text/markdown")},
                        data={"subject": "数学", "grade": "三年级", "semester": "上册"},
                    )
                    self.assertEqual(r_imp.status_code, 200)
                    imp_data = r_imp.json()
                    self.assertEqual(imp_data["report"]["added_count"], 1)
                    self.assertEqual(imp_data["stats"]["total_exemplars"], 1)

                    # 2) /api/info 包含 exemplar_stats
                    r_info = client.get("/api/info")
                    self.assertEqual(r_info.status_code, 200)
                    self.assertEqual(r_info.json()["exemplar_stats"]["total_exemplars"], 1)

                    # 3) 生成考卷应透传 exemplars_used 与 blueprint_summary
                    r_gen = client.post(
                        "/api/exam/generate",
                        json={
                            "subject": "数学",
                            "student_id": "stu_web",
                            "grade": "三年级",
                            "semester": "上册",
                            "mode": "unit_exam",
                            "knowledge_keys": ["07_分数的意义与大小", "08_分数加减法"],
                            "num_questions": 4,
                        },
                    )
                    self.assertEqual(r_gen.status_code, 200)
                    gen_json = r_gen.json()
                    self.assertTrue(bool(gen_json.get("blueprint_summary")))
                    self.assertGreaterEqual(len(gen_json.get("exemplars_used") or []), 1)

                    # 4) 列表与删除
                    r_ls = client.get("/api/exemplars?subject=数学")
                    self.assertEqual(r_ls.status_code, 200)
                    self.assertEqual(r_ls.json()["count"], 1)
                    ex_id = r_ls.json()["exemplars"][0]["exemplar_id"]

                    r_del = client.delete(f"/api/exemplars/{ex_id}")
                    self.assertEqual(r_del.status_code, 200)
                    self.assertTrue(r_del.json()["deleted"])

                    # 5) 一键同步内置 KET 竞赛英语母题 + 地区/赛道过滤与出卷透传（0 网络/0 费用）
                    r_sync = client.post(
                        "/api/exemplars/sync_open",
                        json={"sources": ["english_ket"], "max_per_source": 50},
                    )
                    self.assertEqual(r_sync.status_code, 200)
                    sync_data = r_sync.json()
                    self.assertGreaterEqual(sync_data["summary"]["total_added"], 15)
                    self.assertGreaterEqual(sync_data["stats"]["by_track"].get("olympiad_english", 0), 15)

                    r_ls_ket = client.get("/api/exemplars?subject=英语&track=olympiad_english")
                    self.assertEqual(r_ls_ket.status_code, 200)
                    self.assertGreaterEqual(r_ls_ket.json()["count"], 15)

                    # 导入一道北京海淀奥数题并验证地区+赛道过滤及出卷透传
                    oly_md = (
                        "1. 一列数 2, 5, 11, 23, ( )，括号里应填几？\n"
                        "答案：47\n"
                        "易错点：未发现前项×2+1规律。\n"
                    ).encode("utf-8")
                    r_oly = client.post(
                        "/api/exemplars/import",
                        files={"file": ("2025北京海淀四年级迎春杯奥数真题.md", oly_md, "text/markdown")},
                        data={"region": "北京海淀", "track": "olympiad_math"},
                    )
                    self.assertEqual(r_oly.status_code, 200)
                    self.assertEqual(r_oly.json()["report"]["region"], "北京海淀")
                    self.assertEqual(r_oly.json()["report"]["track"], "olympiad_math")

                    r_gen_oly = client.post(
                        "/api/exam/generate",
                        json={
                            "subject": "数学",
                            "student_id": "stu_web",
                            "grade": "四年级",
                            "semester": "上册",
                            "mode": "unit_exam",
                            "region": "北京海淀",
                            "track": "olympiad_math",
                            "num_questions": 4,
                        },
                    )
                    self.assertEqual(r_gen_oly.status_code, 200)
                    oly_json = r_gen_oly.json()
                    self.assertEqual(oly_json["region"], "北京海淀")
                    self.assertEqual(oly_json["track"], "olympiad_math")
                    self.assertIn("奥数培优", oly_json["paper"]["title"])
                    self.assertIn("北京海淀", oly_json["paper"]["title"])
            finally:
                bank.close()
                store.close()


class TestRegionTrackAndOpenExemplarSync(unittest.TestCase):
    def test_region_and_track_inference_and_weighted_retrieval(self) -> None:
        m_oly = infer_paper_metadata_from_name("2025北京海淀五年级希望杯奥数真题.pdf")
        self.assertEqual(m_oly["region"], "北京海淀")
        self.assertEqual(m_oly["track"], TRACK_OLYMPIAD_MATH)
        self.assertEqual(infer_region_from_text("2021年武汉明心杯四年级决赛"), "湖北武汉")
        self.assertEqual(infer_track_from_text("剑桥KET五年级模拟卷", subject="英语"), TRACK_OLYMPIAD_ENGLISH)

        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=tmp) as bank:
                ex_sync, _ = bank.upsert_exemplar(
                    ExamExemplar(
                        subject="数学",
                        grade_num=4,
                        semester="上册",
                        region="全国通用",
                        track=TRACK_SCHOOL_SYNC,
                        question_type=K12QuestionType.WORD_PROBLEM,
                        prompt="四年级每班发 32 本作业本，6 个班一共发多少本？",
                        exact_answer="192",
                        verify_expr="32 * 6",
                        knowledge_keys=["03_乘法和除法"],
                        source_file="校内同步.md",
                    )
                )
                ex_oly_wh, _ = bank.upsert_exemplar(
                    ExamExemplar(
                        subject="数学",
                        grade_num=4,
                        semester="全一册",
                        region="湖北武汉",
                        track=TRACK_OLYMPIAD_MATH,
                        question_type=K12QuestionType.CHOICE,
                        prompt="武汉创新杯：一列数 1, 3, 7, 15, ( )，括号里填几？ A. 29  B. 31  C. 33",
                        exact_answer="B",
                        knowledge_keys=["14_规律与数列"],
                        source_file="武汉奥数.jsonl",
                    )
                )
                ex_oly_bj, _ = bank.upsert_exemplar(
                    ExamExemplar(
                        subject="数学",
                        grade_num=4,
                        semester="全一册",
                        region="北京",
                        track=TRACK_OLYMPIAD_MATH,
                        question_type=K12QuestionType.CHOICE,
                        prompt="北京迎春杯：鸡和兔共 12 只，脚共 34 只，鸡有几只？ A. 5  B. 7  C. 8",
                        exact_answer="B",
                        knowledge_keys=["26_应用题常见数量关系"],
                        source_file="北京奥数.jsonl",
                    )
                )

                allowed_g4 = bank.math_km.get_grade_allowed_keys(4, "上册")
                # 1) 校内同步赛道优先召回校内同步题，不被奥数题污染
                hits_sync = bank.retrieve_for_generation(
                    subject="数学",
                    grade_num=4,
                    semester="上册",
                    target_keys=["03_乘法和除法"],
                    allowed_keys=allowed_g4,
                    region="全国通用",
                    track=TRACK_SCHOOL_SYNC,
                    limit=3,
                )
                self.assertTrue(len(hits_sync) >= 1)
                self.assertEqual(hits_sync[0].exemplar_id, ex_sync.exemplar_id)
                self.assertEqual(hits_sync[0].track, TRACK_SCHOOL_SYNC)

                # 2) 奥数培优 + 湖北武汉优先命中武汉奥数母题
                hits_wh = bank.retrieve_for_generation(
                    subject="数学",
                    grade_num=4,
                    semester="上册",
                    target_keys=["14_规律与数列", "26_应用题常见数量关系"],
                    allowed_keys=allowed_g4,
                    region="湖北武汉",
                    track=TRACK_OLYMPIAD_MATH,
                    limit=2,
                )
                self.assertEqual(hits_wh[0].exemplar_id, ex_oly_wh.exemplar_id)
                self.assertEqual(hits_wh[0].region, "湖北武汉")

                # 3) 奥数培优 + 北京海淀（同省前缀“北京”）应优先命中北京奥数母题
                hits_bj = bank.retrieve_for_generation(
                    subject="数学",
                    grade_num=4,
                    semester="上册",
                    target_keys=["26_应用题常见数量关系"],
                    allowed_keys=allowed_g4,
                    region="北京海淀",
                    track=TRACK_OLYMPIAD_MATH,
                    limit=2,
                )
                self.assertEqual(hits_bj[0].exemplar_id, ex_oly_bj.exemplar_id)

                stats = bank.get_stats()
                self.assertEqual(stats["by_track"][TRACK_OLYMPIAD_MATH], 2)
                self.assertEqual(stats["by_region"]["湖北武汉"], 1)

    def test_math_and_english_generators_steer_prompts_with_region_and_track(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=tmp) as bank:
                bank.add_exemplars(build_builtin_english_olympiad_exemplars())
                math_draft = json.dumps(
                    {
                        "title": "四年级奥数模拟卷",
                        "questions": [
                            {
                                "question_type": "fill_blank",
                                "prompt": "找规律填数：3, 7, 15, 31, （ ）。",
                                "max_score": 100,
                                "knowledge_keys": ["14_规律与数列"],
                                "exact_answer": "63",
                                "verify_expr": "31 * 2 + 1",
                                "reference_solution": "每一项都是前一项乘 2 加 1，31×2+1=63。",
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
                mock_math = MockK12LLM(responses=[math_draft])
                mgen = QuestionGenerator(llm=mock_math, kb_dir=tmp, exemplar_bank=bank)
                mbundle = mgen.generate(
                    mode=QuestionGenMode.MICRO_QUIZ,
                    grade="四年级",
                    semester="上册",
                    num_questions=1,
                    region="上海",
                    track=TRACK_OLYMPIAD_MATH,
                )
                self.assertEqual(mbundle.region, "上海")
                self.assertEqual(mbundle.track, TRACK_OLYMPIAD_MATH)
                self.assertIn("奥数", mbundle.paper.title)
                self.assertIn("上海", mbundle.paper.title)
                self.assertEqual(mock_math.calls[0].reasoning_effort, "medium")
                self.assertIn("奥数培优", mock_math.calls[0].messages[1]["content"])

                en_draft = json.dumps(
                    {
                        "title": "五年级英语模拟卷",
                        "questions": [
                            {
                                "question_type": "choice",
                                "prompt": "Look! ____ a dog and two cats in the garden. A. There is  B. There are  C. There have",
                                "max_score": 100,
                                "knowledge_keys": ["en_16_there_be_sentence"],
                                "exact_answer": "A",
                                "reference_solution": "There be 就近原则，a dog 为单数选 A。",
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
                mock_en = MockK12LLM(responses=[en_draft])
                egen = EnglishQuestionGenerator(llm=mock_en, kb_dir=tmp, exemplar_bank=bank)
                ebundle = egen.generate_paper(
                    mode=EnglishQuestionGenMode.UNIT_EXAM,
                    grade=5,
                    semester="上册",
                    count=1,
                    region="上海",
                    track=TRACK_OLYMPIAD_ENGLISH,
                )
                self.assertEqual(ebundle.region, "上海")
                self.assertEqual(ebundle.track, TRACK_OLYMPIAD_ENGLISH)
                self.assertIn("竞赛英语", ebundle.paper.title)
                self.assertIn("上海", ebundle.paper.title)
                self.assertEqual(mock_en.calls[0].reasoning_effort, "medium")
                self.assertGreaterEqual(len(ebundle.exemplars_used), 1)
                self.assertIn("KET", mock_en.calls[0].messages[1]["content"])
                self.assertIn("上海", mock_en.calls[0].messages[1]["content"])

    def test_open_exemplar_sync_parsers_and_offline_mock_transport(self) -> None:
        self.assertEqual(clean_latex_math_text(r"$\frac{3}{4} \times 8 = 6$"), "3/4 × 8 = 6")

        cmath_lines = [
            json.dumps({"grade": 3, "input": "小明买了 4 支铅笔，每支 2 元，一共花了多少元？", "golden": "8", "reasoning_step": 1}, ensure_ascii=False),
            json.dumps({"grade": 6, "input": "一根绳子长 24 米，用去 3/8 后还剩多少米？", "golden": "15", "reasoning_step": 2}, ensure_ascii=False),
        ]
        c_items, c_filt = parse_cmath_jsonl_lines(cmath_lines)
        self.assertEqual(len(c_items), 2)
        self.assertEqual(c_filt, 0)
        self.assertEqual(c_items[0].track, TRACK_SCHOOL_SYNC)
        self.assertEqual(c_items[0].region, DEFAULT_REGION)

        tal_lines = [
            # 小学四年级武汉真题（应保留并识别 湖北武汉 + 4年级）
            json.dumps(
                {
                    "competition_source_list": ["2019年武汉明心资优生四年级初赛"],
                    "difficulty": "2",
                    "problem": r"【2019四年级第3题】计算 $12 \times 25 \div 3$ 等于多少？",
                    "answer_option_list": [[{"aoVal": "A", "content": "80"}, {"aoVal": "B", "content": "100"}, {"aoVal": "C", "content": "120"}]],
                    "knowledge_point_routes": ["小学数学->计算->巧算"],
                    "answer_analysis": [r"$12 \div 3 \times 25 = 100$"],
                    "answer_value": "B",
                },
                ensure_ascii=False,
            ),
            # 初中题（应过滤）
            json.dumps(
                {
                    "competition_source_list": ["2020年初三中考模拟"],
                    "difficulty": "2",
                    "problem": "已知二次函数抛物线顶点在原点，求最大值。",
                    "answer_option_list": [[{"aoVal": "A", "content": "1"}, {"aoVal": "B", "content": "2"}]],
                    "answer_value": "A",
                },
                ensure_ascii=False,
            ),
            # 缺图题（应过滤）
            json.dumps(
                {
                    "competition_source_list": ["2020年五年级希望杯"],
                    "difficulty": "1",
                    "problem": "如图所示，求阴影部分面积是多少平方厘米？",
                    "answer_option_list": [[{"aoVal": "A", "content": "10"}, {"aoVal": "B", "content": "20"}]],
                    "answer_value": "A",
                },
                ensure_ascii=False,
            ),
        ]
        t_items, t_filt = parse_tal_scq5k_jsonl_lines(tal_lines)
        self.assertEqual(len(t_items), 1)
        self.assertEqual(t_filt, 2)
        self.assertEqual(t_items[0].grade_num, 4)
        self.assertEqual(t_items[0].region, "湖北武汉")
        self.assertEqual(t_items[0].track, TRACK_OLYMPIAD_MATH)
        self.assertIn("12 × 25 ÷ 3", t_items[0].prompt)

        oly_md_sample = (
            "## 1. 植树问题\n"
            "### 例题 1\n"
            "一条长 60 米的小路一旁每隔 5 米栽一棵树，两端都栽，一共需要栽多少棵树？\n"
            "### 拓展 2\n"
            "如图所示，图形里有多少个三角形？![](img/tri.png)\n"
        )
        m_items, m_filt = parse_olympiad_markdown(oly_md_sample, grade_num=3, source_file="test_oly.md")
        self.assertEqual(len(m_items), 1)
        self.assertEqual(m_filt, 1)
        self.assertEqual(m_items[0].track, TRACK_OLYMPIAD_MATH)

        # 用 httpx.MockTransport 离线跑完 4 路 sync_open_exemplars（0 网络请求）
        def _handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if "cmath_dev.jsonl" in u:
                return httpx.Response(200, text="\n".join(cmath_lines))
            if "ch_single_choice_train_3K.jsonl" in u:
                return httpx.Response(200, text="\n".join(tal_lines))
            if "ch_single_choice_test_2K.jsonl" in u:
                return httpx.Response(200, text="")
            if "03-%E4%B8%89%E5%B9%B4%E7%BA%A7.md" in u:
                return httpx.Response(200, text=oly_md_sample)
            return httpx.Response(404, text="")

        with tempfile.TemporaryDirectory() as tmp:
            with ExemplarBank(kb_dir=tmp) as bank:
                summary = sync_open_exemplars(
                    bank,
                    max_per_source=100,
                    transport=httpx.MockTransport(_handler),
                )
                self.assertEqual(len(summary.sources), 4)
                by_src = {s.source: s for s in summary.sources}
                self.assertEqual(by_src["cmath"].added_count, 2)
                self.assertEqual(by_src["tal_scq5k"].added_count, 1)
                self.assertEqual(by_src["olympiad_md"].added_count, 1)
                self.assertGreaterEqual(by_src["english_ket"].added_count, 15)
                self.assertEqual(summary.bank_total_after, summary.total_added)

                # 幂等重跑：全部应去重跳过，total_added = 0
                summary2 = sync_open_exemplars(
                    bank,
                    max_per_source=100,
                    transport=httpx.MockTransport(_handler),
                )
                self.assertEqual(summary2.total_added, 0)
                self.assertEqual(summary2.total_duplicates, summary.total_added)


if __name__ == "__main__":
    unittest.main()
