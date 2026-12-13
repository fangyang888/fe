"""`k12_tutor` 局域网演示 Web 应用（基于 Starlette + Uvicorn，零额外依赖，与 `dev_kb` 零耦合）。

功能页签：
1. 📘 课表导学：浏览人教版清洗后课表 → 5 步互动微课 → 三阶脚手架提示；
2. 📝 在线交卷批改：一键加载三年级经典演示卷或按教材自动出卷（含 sympy 验算审计）→ 在线作答 → 双版批改报告 + 点击查看教材出处原文；
3. 🎯 错题本 & 三步消错：查看知识点掌握度画像与到期错题 → Step 1 重做 → Step 2 避坑口诀 → Step 3 变式通关 + 遗忘曲线排期；
4. 📅 7/14 天学习方案：前置拓扑补弱 + 每日清单 + 家长在家 3 分钟抽查话术；
5. 🔬 拓展与深研：30 课知识图谱三维拓展（前置/对比/拔高）+ 四维深入研究报告。

启动方式：
    uv run python -m langgraph_py.k12_tutor.web_app --port 8090
    # 如需启用 .env 中的真实大模型（默认离线 0 API 费用秒级响应）：
    uv run python -m langgraph_py.k12_tutor.web_app --port 8090 --use-llm
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import io
import json
from pathlib import Path
import re
import socket
import sqlite3
import threading
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route
import uvicorn

from .english_knowledge_map import (
    PRIMARY_ENGLISH_TOPICS,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_lesson_tutor import EnglishLessonTutor
from .english_question_gen import EnglishQuestionGenMode, EnglishQuestionGenerator
from .english_verifier import verify_english_sentence, verify_english_spelling
from .expander import KnowledgeExpander
from .knowledge_map import PRIMARY_MATH_TOPICS, PrimaryMathKnowledgeMap, get_default_knowledge_map
from .lesson_tutor import LessonTutor
from .llm import BaseK12LLM, FallbackK12LLM, OpenAIK12LLM, build_default_llm
from .math_verifier import verify_choice_answer, verify_math_answer
from .mistake_coach import MistakeCoach
from .paper_grader import CONCEPTS_KB_ID, DEFAULT_K12_KB_DIR, TEXTBOOK_KB_ID, K12PaperGrader
from .plan_generator import StudyPlanGenerator, render_study_plan_md
from .question_gen import QuestionGenMode, QuestionGenerator, build_question_visual, render_student_paper_md
from .schemas import ExamPaper, ExamQuestion, K12QuestionType, RubricStep
from .store import DEFAULT_STUDY_DB_PATH, K12StudyStore
from .tts import (
    DEFAULT_AUDIO_CACHE_DIR,
    DashScopeCosyVoiceTTS,
    DialogueTurn,
    K12TTSService,
    build_default_tts,
    describe_tts_provider,
    is_live_tts_provider,
    mime_type_for_format,
)
from .video import (
    DEFAULT_VIDEO_CACHE_DIR,
    ExportPrerequisiteError,
    K12VideoExporter,
    StoryboardGenerator,
    VideoAspectRatio,
    VideoStoryboard,
    check_export_prerequisites,
)
from .vocab_trainer import VocabTrainer

_UI_HTML_PATH = Path(__file__).with_name("web_ui.html")
_VIDEO_STAGE_HTML_PATH = Path(__file__).parent / "video" / "stage.html"


def detect_lan_ip() -> str:
    """探测本机局域网 IPv4 地址，方便同网段手机/平板/电脑扫码或直连。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    finally:
        sock.close()
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return "127.0.0.1"


def _build_grade3_demo_preset(student_id: str) -> tuple[ExamPaper, dict[str, str]]:
    """内置《三年级分数与周长经典演示卷》及典型学生错答样例，方便局域网一键体验改卷效果。"""
    paper = ExamPaper(
        paper_id="demo_web_g3_unit8_01",
        title="三年级上册·分数与周长经典演示卷",
        student_id=student_id,
        grade="小学三年级上册",
        subject="数学",
        questions=[
            ExamQuestion(
                question_id="q1",
                seq_no=1,
                question_type=K12QuestionType.CHOICE,
                prompt="把一个月饼平均分成 4 份，每份是这个月饼的（ ）。 A. 1/2  B. 1/4  C. 4/1",
                max_score=10,
                knowledge_keys=["07_分数的意义与大小"],
                exact_answer="B",
                reference_solution="平均分成 4 份，取其中 1 份是 1/4，选 B。",
            ),
            ExamQuestion(
                question_id="q2",
                seq_no=2,
                question_type=K12QuestionType.CALCULATION,
                prompt="直接写出得数：1/8 + 3/8 =",
                max_score=15,
                knowledge_keys=["08_分数加减法"],
                exact_answer="1/2",
                require_simplified=True,
                reference_solution="同分母分数相加，分母不变，分子相加：1/8 + 3/8 = 4/8 = 1/2。",
            ),
            ExamQuestion(
                question_id="q3",
                seq_no=3,
                question_type=K12QuestionType.CALCULATION,
                prompt="直接写出得数并约分：1/6 + 2/6 =",
                max_score=15,
                knowledge_keys=["08_分数加减法"],
                exact_answer="1/2",
                require_simplified=True,
                reference_solution="1/6 + 2/6 = 3/6 = 1/2（化成最简分数）。",
            ),
            ExamQuestion(
                question_id="q4",
                seq_no=4,
                question_type=K12QuestionType.FILL_BLANK,
                prompt="一个长方形的长是 6 厘米，宽是 4 厘米，它的周长是（ ）。",
                max_score=20,
                knowledge_keys=["18_平面图形与周长"],
                exact_answer="20厘米",
                require_unit="厘米",
                reference_solution="(6 + 4) × 2 = 20（厘米）。",
            ),
            ExamQuestion(
                question_id="q5",
                seq_no=5,
                question_type=K12QuestionType.WORD_PROBLEM,
                prompt="给一块边长 15 厘米的正方形手帕四周缝一圈花边，至少需要多长的花边？",
                max_score=20,
                knowledge_keys=["18_平面图形与周长"],
                exact_answer="60厘米",
                require_unit="厘米",
                rubric_steps=[
                    RubricStep(step_id="P1_FORMULA", description="列式正确", max_score=8),
                    RubricStep(step_id="P2_CALC", description="计算正确", max_score=7),
                    RubricStep(step_id="P3_UNIT", description="单位规范", max_score=3),
                    RubricStep(step_id="P4_ANSWER", description="规范写答", max_score=2),
                ],
                reference_solution="15 × 4 = 60（厘米）\n答：至少需要 60 厘米花边。",
            ),
            ExamQuestion(
                question_id="q6",
                seq_no=6,
                question_type=K12QuestionType.WORD_PROBLEM,
                prompt="一本绘本，小明第一天看了 2/7，第二天看了 3/7，两天一共看了全书的几分之几？",
                max_score=20,
                knowledge_keys=["08_分数加减法", "26_应用题常见数量关系"],
                exact_answer="5/7",
                reference_solution="2/7 + 3/7 = 5/7\n答：两天一共看了全书的 5/7。",
            ),
        ],
    )
    for q in paper.questions:
        if not q.visual_diagram:
            q.visual_diagram = build_question_visual(q)
    sample_answers = {
        "q1": "B",
        "q2": "4/16",
        "q3": "3/6",
        "q4": "20",
        "q5": "15×4=60厘米",
        "q6": "2/7 + 3/7 = 5/7\n答：两天一共看了全书的 5/7。",
    }
    return paper, sample_answers


def _read_kb_stats(kb_dir: Path) -> dict[str, Any]:
    meta_db = kb_dir / "kb_meta.db"
    if not meta_db.exists():
        return {"exists": False, "concept_files": 0, "textbook_files": 0, "total_chunks": 0}
    conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
    try:
        rows = conn.execute(
            "SELECT kb_id, COUNT(*), COALESCE(SUM(chunk_count), 0) FROM kb_files GROUP BY kb_id"
        ).fetchall()
    finally:
        conn.close()
    by_kb = {r[0]: {"files": int(r[1]), "chunks": int(r[2])} for r in rows}
    return {
        "exists": True,
        "concept_files": by_kb.get(CONCEPTS_KB_ID, {}).get("files", 0),
        "textbook_files": by_kb.get(TEXTBOOK_KB_ID, {}).get("files", 0),
        "total_chunks": sum(v["chunks"] for v in by_kb.values()),
    }


def _read_doc_detail(kb_dir: Path, doc_id: str) -> dict[str, Any] | None:
    meta_db = kb_dir / "kb_meta.db"
    if not meta_db.exists():
        return None
    conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT doc_id, kb_id, node_type, doc_json FROM kb_documents WHERE doc_id = ? LIMIT 1",
            (doc_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    d = json.loads(row["doc_json"] or "{}")
    bc = d.get("breadcrumbs") or []
    return {
        "doc_id": row["doc_id"],
        "kb_id": row["kb_id"],
        "node_type": row["node_type"],
        "path": " / ".join(bc) if bc else row["doc_id"],
        "content": (d.get("content") or "").strip(),
    }


class _TextbookPageRenderer:
    """按需索引并高速渲染人教版 PDF 原页图（pypdfium2 + 内存 LRU 缓存，单页 ~0.15s，命中缓存 0ms）。"""

    def __init__(self, kb_dir: Path, max_cached_images: int = 48) -> None:
        self.kb_dir = kb_dir
        self._lock = threading.RLock()
        self._file_paths: dict[str, Path] = {}
        self._page_text_index: dict[str, list[str]] = {}
        self._image_cache: OrderedDict[tuple[str, int], bytes] = OrderedDict()
        self._max_cached = max_cached_images

    def _resolve_pdf_path(self, file_id: str) -> Path | None:
        if not file_id:
            return None
        with self._lock:
            if file_id in self._file_paths:
                p = self._file_paths[file_id]
                return p if p.exists() else None
            meta_db = self.kb_dir / "kb_meta.db"
            if not meta_db.exists():
                return None
            conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=10.0)
            try:
                row = conn.execute(
                    "SELECT file_path FROM kb_files WHERE file_id = ? LIMIT 1",
                    (file_id,),
                ).fetchone()
            finally:
                conn.close()
            if not row or not row[0]:
                return None
            p = Path(row[0])
            self._file_paths[file_id] = p
            return p if p.exists() else None

    def _get_page_texts(self, file_id: str) -> list[str]:
        with self._lock:
            if file_id in self._page_text_index:
                return self._page_text_index[file_id]
            pdf_path = self._resolve_pdf_path(file_id)
            if pdf_path is None:
                return []
            try:
                import pypdfium2 as pdfium

                pdf = pdfium.PdfDocument(str(pdf_path))
                texts = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
                pdf.close()
                self._page_text_index[file_id] = texts
                return texts
            except Exception:
                return []

    def locate_pages(
        self,
        file_id: str,
        *,
        section_title: str,
        unit_title: str = "",
        max_pages: int = 2,
    ) -> list[int]:
        """定位本节对应的 1~2 页真实课本页码（1-based，自动跳过封面与目录页）。"""
        texts = self._get_page_texts(file_id)
        if not texts:
            return []

        sec_clean = re.sub(r"^\d+[\s.、]*", "", (section_title or "").strip())
        unit_clean = re.sub(r"^\d+[\s.、]*", "", (unit_title or "").strip())
        sec_compact = re.sub(r"\s+", "", sec_clean)
        unit_compact = re.sub(r"\s+", "", unit_clean)

        scored: list[tuple[int, int]] = []
        # 跳过前 5 页（封面/前言/目录）
        start_idx = 5 if len(texts) > 8 else 0
        for idx in range(start_idx, len(texts)):
            t_compact = re.sub(r"\s+", "", texts[idx])
            if not t_compact:
                continue
            score = 0
            if sec_compact and sec_compact in t_compact:
                score += 10
            if unit_compact and unit_compact in t_compact:
                score += 4
            if score > 0:
                scored.append((score, idx + 1))

        if not scored:
            return []
        scored.sort(key=lambda x: (-x[0], x[1]))
        first_page = scored[0][1]
        result = [first_page]
        if max_pages >= 2 and first_page + 1 <= len(texts):
            # 若下一页也在高匹配里，或者紧邻主课页，顺手带出方便孩子连看
            if any(p == first_page + 1 for _, p in scored[:4]):
                result.append(first_page + 1)
        return result[:max_pages]

    def render_jpeg(self, file_id: str, page_no: int, *, scale: float = 1.45) -> bytes | None:
        key = (file_id, page_no)
        with self._lock:
            if key in self._image_cache:
                self._image_cache.move_to_end(key)
                return self._image_cache[key]

        pdf_path = self._resolve_pdf_path(file_id)
        if pdf_path is None:
            return None
        try:
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(pdf_path))
            try:
                if page_no < 1 or page_no > len(pdf):
                    return None
                bmp = pdf[page_no - 1].render(scale=scale)
                pil_img = bmp.to_pil()
                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=84)
                img_bytes = buf.getvalue()
            finally:
                pdf.close()

            with self._lock:
                self._image_cache[key] = img_bytes
                self._image_cache.move_to_end(key)
                while len(self._image_cache) > self._max_cached:
                    self._image_cache.popitem(last=False)
            return img_bytes
        except Exception:
            return None


def create_k12_web_app(
    *,
    kb_dir: str | Path = DEFAULT_K12_KB_DIR,
    study_db_path: str | Path = DEFAULT_STUDY_DB_PATH,
    store: K12StudyStore | None = None,
    llm: BaseK12LLM | None = None,
    use_env_llm: bool = False,
    tts: K12TTSService | None = None,
    use_env_tts: bool = False,
    audio_cache_dir: str | Path = DEFAULT_AUDIO_CACHE_DIR,
    video_cache_dir: str | Path = DEFAULT_VIDEO_CACHE_DIR,
    video_exporter: K12VideoExporter | None = None,
    host: str = "0.0.0.0",
    port: int = 8090,
) -> Starlette:
    """构建 `k12_tutor` 局域网演示 Web 应用（Starlette ASGI，支持小学数学与 PEP 小学英语+语音）。"""
    resolved_kb_dir = Path(kb_dir)
    owns_store = store is None
    active_store = store if store is not None else K12StudyStore(study_db_path)
    km: PrimaryMathKnowledgeMap = get_default_knowledge_map()
    ekm: PrimaryEnglishKnowledgeMap = get_default_english_knowledge_map()

    resolved_llm = llm
    if resolved_llm is None and use_env_llm:
        resolved_llm = build_default_llm(allow_none=True)

    llm_label = "离线确定性引擎（0 API 费用）"
    if isinstance(resolved_llm, FallbackK12LLM):
        llm_label = f"智能路由：{resolved_llm.describe()}"
    elif isinstance(resolved_llm, OpenAIK12LLM):
        llm_label = f"大模型模式：{resolved_llm.describe()}"
    elif resolved_llm is not None:
        llm_label = f"自定义 LLM（{type(resolved_llm).__name__}）"

    owns_tts = tts is None
    active_tts = (
        tts
        if tts is not None
        else build_default_tts(
            use_env_tts=use_env_tts,
            cache_dir=audio_cache_dir,
            store=active_store,
        )
    )
    tts_label = describe_tts_provider(active_tts.provider)
    if not is_live_tts_provider(active_tts.provider):
        tts_label = f"离线模式（{active_tts.provider.provider_name}，前端可用 Web Speech 朗读）"

    tutor = LessonTutor(kb_dir=resolved_kb_dir, llm=resolved_llm, store=active_store, knowledge_map=km)
    en_tutor = EnglishLessonTutor(
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        store=active_store,
        tts=active_tts,
        knowledge_map=ekm,
    )
    qgen = QuestionGenerator(llm=resolved_llm, knowledge_map=km)
    en_qgen = EnglishQuestionGenerator(
        llm=resolved_llm,
        tts=active_tts,
        lesson_tutor=en_tutor,
        knowledge_map=ekm,
    )
    vocab_trainer = VocabTrainer(store=active_store, lesson_tutor=en_tutor, tts=active_tts)
    grader = K12PaperGrader(
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        store=active_store,
        knowledge_map=km,
        english_knowledge_map=ekm,
        use_vector_kb=False,
    )
    coach = MistakeCoach(
        store=active_store,
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        tutor=tutor,
        question_gen=qgen,
        grader=grader,
        knowledge_map=km,
        english_knowledge_map=ekm,
        english_tutor=en_tutor,
        english_question_gen=en_qgen,
    )
    expander = KnowledgeExpander(
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        knowledge_map=km,
        english_knowledge_map=ekm,
    )
    planner = StudyPlanGenerator(
        store=active_store,
        llm=resolved_llm,
        knowledge_map=km,
        english_knowledge_map=ekm,
    )
    storyboard_gen = StoryboardGenerator(
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        store=active_store,
        tts=active_tts,
        math_km=km,
        english_km=ekm,
        math_tutor=tutor,
        english_tutor=en_tutor,
    )
    active_video_exporter = video_exporter or K12VideoExporter(cache_dir=video_cache_dir)
    video_jobs: dict[str, dict[str, Any]] = {}
    video_jobs_lock = threading.Lock()

    lan_ip = detect_lan_ip() if host in ("0.0.0.0", "::", "") else host
    lan_url = f"http://{lan_ip}:{port}"
    op_lock = threading.RLock()
    page_renderer = _TextbookPageRenderer(resolved_kb_dir)

    def _is_en_subj(raw: Any) -> bool:
        s = str(raw or "").strip().lower()
        return "英语" in s or "english" in s

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owns_tts:
                active_tts.close()
            if owns_store:
                active_store.close()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(content=_UI_HTML_PATH.read_text(encoding="utf-8"))

    async def api_info(request: Request) -> JSONResponse:
        student_id = (request.query_params.get("student_id") or "demo_xiaoming").strip() or "demo_xiaoming"
        with op_lock:
            due = active_store.get_due_mistakes(student_id)
            mastery = active_store.get_student_mastery(student_id)
            due_vocab = active_store.get_due_vocab(student_id)
            audio_stats = active_tts.get_stats()
            kb_stats = _read_kb_stats(resolved_kb_dir)
        topics = [
            {
                "key": m.key,
                "title": m.title,
                "domain": m.domain,
                "intro_grade": m.intro_grade,
                "intro_semester": m.intro_semester,
            }
            for m in PRIMARY_MATH_TOPICS.values()
        ]
        english_topics = [
            {
                "key": m.key,
                "title": m.title,
                "domain": m.domain,
                "intro_grade": m.intro_grade,
                "intro_semester": m.intro_semester,
            }
            for m in PRIMARY_ENGLISH_TOPICS.values()
        ]
        return JSONResponse(
            {
                "lan_url": lan_url,
                "llm_mode": llm_label,
                "tts_mode": tts_label,
                "tts_live": is_live_tts_provider(active_tts.provider),
                "audio_stats": audio_stats.model_dump(mode="json"),
                "kb_stats": kb_stats,
                "student_id": student_id,
                "due_mistake_count": len(due),
                "due_vocab_count": len(due_vocab),
                "mastered_topic_count": sum(1 for m in mastery if m.mastery_score >= 0.85),
                "tracked_topic_count": len(mastery),
                "topics": topics,
                "english_topics": english_topics,
            }
        )

    async def api_doc(request: Request) -> JSONResponse:
        doc_id = request.path_params["doc_id"].strip()
        detail = _read_doc_detail(resolved_kb_dir, doc_id)
        if detail is None:
            return JSONResponse({"error": f"未找到教材卡片: {doc_id}"}, status_code=404)
        return JSONResponse(detail)

    async def api_syllabus(request: Request) -> JSONResponse:
        subject = request.query_params.get("subject") or "数学"
        grade = request.query_params.get("grade") or "三年级"
        semester = request.query_params.get("semester") or "上册"
        include_ex = (request.query_params.get("include_exercises") or "true").lower() != "false"
        unit_filter = request.query_params.get("unit_filter") or None
        with op_lock:
            if _is_en_subj(subject):
                lessons = en_tutor.build_syllabus(
                    grade=grade,
                    semester=semester,
                    include_exercises=include_ex,
                )
                if unit_filter:
                    uf = unit_filter.strip().lower()
                    lessons = [it for it in lessons if uf in it.unit_title.lower()]
                allowed = ekm.get_grade_allowed_keys(grade, semester)
            else:
                lessons = tutor.build_syllabus(
                    grade=grade,
                    semester=semester,
                    include_exercises=include_ex,
                    unit_filter=unit_filter,
                )
                allowed = km.get_grade_allowed_keys(grade, semester)
        return JSONResponse(
            {
                "subject": "英语" if _is_en_subj(subject) else "数学",
                "grade": grade,
                "semester": semester,
                "count": len(lessons),
                "allowed_knowledge_keys": allowed,
                "lessons": [item.model_dump(mode="json") for item in lessons],
            }
        )

    async def api_textbook_page(request: Request) -> Response:
        file_id = request.path_params["file_id"].strip()
        try:
            page_no = int(request.path_params["page_no"])
        except ValueError:
            return JSONResponse({"error": "非法页码"}, status_code=400)
        img_bytes = page_renderer.render_jpeg(file_id, page_no)
        if img_bytes is None:
            return JSONResponse({"error": f"无法渲染课本页面: {file_id} p.{page_no}"}, status_code=404)
        return Response(
            content=img_bytes,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    async def api_lesson_teach(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        lesson_id = body.get("lesson_id")
        show_answers = bool(body.get("show_answers", False))
        synthesize_audio = bool(body.get("synthesize_audio", False))
        try:
            with op_lock:
                if _is_en_subj(subject) or (isinstance(lesson_id, str) and lesson_id.startswith("en_")):
                    en_pack = en_tutor.teach_lesson(
                        student_id=student_id,
                        lesson_or_id=lesson_id or "en_g3_s1_u01_s01",
                        grade=grade,
                        semester=semester,
                        synthesize_audio=synthesize_audio,
                    )
                    page_urls_en = [
                        {
                            "page_no": p,
                            "url": f"/api/textbook/page/{en_pack.source_file_id}/{p}",
                            "label": f"PEP 英语课本 第 {p} 页",
                        }
                        for p in en_pack.textbook_pages
                    ] if en_pack.source_file_id else []
                    return JSONResponse(
                        {
                            "subject": "英语",
                            "pack": en_pack.model_dump(mode="json"),
                            "markdown": en_pack.to_markdown(show_answers=show_answers),
                            "textbook_pages": page_urls_en,
                        }
                    )
                pack = tutor.teach_lesson(
                    student_id=student_id,
                    lesson_id=lesson_id,
                    grade=grade,
                    semester=semester,
                )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        page_urls: list[dict[str, Any]] = []
        if pack.source_file_id:
            pages = page_renderer.locate_pages(
                pack.source_file_id,
                section_title=pack.lesson.section_title,
                unit_title=pack.lesson.unit_title,
                max_pages=2,
            )
            pack.textbook_pages = pages
            page_urls = [
                {
                    "page_no": p,
                    "url": f"/api/textbook/page/{pack.source_file_id}/{p}",
                    "label": f"人教版课本 第 {p} 页",
                }
                for p in pages
            ]

        return JSONResponse(
            {
                "pack": pack.model_dump(mode="json"),
                "markdown": pack.to_markdown(show_answers=show_answers),
                "textbook_pages": page_urls,
            }
        )

    async def api_lesson_check_quiz(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        q_type = str(body.get("question_type") or "")
        question = str(body.get("question") or "")
        student_answer = str(body.get("student_answer") or "")
        expected_answer = str(body.get("expected_answer") or "")
        if not expected_answer:
            return JSONResponse({"passed": bool(student_answer.strip()), "feedback": "回答很棒！已记录你的思考。"})
        if expected_answer.strip().upper() in ("A", "B", "C", "D", "对", "错"):
            outcome: Any = verify_choice_answer(student_answer, expected_answer, 10.0)
        elif _is_en_subj(subject) or q_type in ("dictation", "sentence_order", "listening_choice"):
            if q_type == "sentence_order" or len(expected_answer.split()) >= 3:
                outcome = verify_english_sentence(student_answer, expected_answer, max_score=10.0)
            else:
                outcome = verify_english_spelling(student_answer, expected_answer, max_score=10.0)
        else:
            outcome = verify_math_answer(question, student_answer, expected_answer, 10.0)
        return JSONResponse(
            {
                "passed": outcome.is_full_score,
                "awarded_score": outcome.awarded_score,
                "max_score": outcome.max_score,
                "feedback": outcome.feedback,
                "mistake_types": [m.value for m in outcome.mistake_types],
            }
        )

    async def api_lesson_hint(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        question = str(body.get("question") or "").strip()
        if not question:
            return JSONResponse({"error": "question 不能为空"}, status_code=400)
        if _is_en_subj(subject) or str(body.get("knowledge_key") or "").startswith("en_"):
            raw_qt = str(body.get("question_type") or K12QuestionType.DICTATION.value)
            try:
                qt_enum = K12QuestionType(raw_qt)
            except ValueError:
                qt_enum = K12QuestionType.DICTATION
            hint = en_tutor.give_hint(
                question_prompt=question,
                expected_answer=str(body.get("expected_answer") or ""),
                student_attempt=str(body.get("student_attempt") or ""),
                hint_level=int(body.get("hint_level") or 1),
                question_type=qt_enum,
                knowledge_key=str(body.get("knowledge_key") or ""),
            )
            return JSONResponse(hint.model_dump(mode="json"))

        hint = tutor.give_hint(
            question=question,
            student_attempt=str(body.get("student_attempt") or ""),
            hint_level=int(body.get("hint_level") or 1),
            grade=str(body.get("grade") or "小学三年级"),
            expected_answer=body.get("expected_answer"),
            knowledge_key=body.get("knowledge_key"),
        )
        return JSONResponse(hint.model_dump(mode="json"))

    async def api_exam_generate(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        preset = body.get("preset")
        if preset == "grade3_demo":
            paper, sample_answers = _build_grade3_demo_preset(student_id)
            return JSONResponse(
                {
                    "paper": paper.model_dump(mode="json"),
                    "student_paper_md": render_student_paper_md(paper),
                    "verification_audit": [],
                    "rejected_out_of_syllabus": 0,
                    "sample_answers": sample_answers,
                }
            )

        if _is_en_subj(subject) or preset == "english_g3_demo":
            en_mode_raw = str(body.get("mode") or EnglishQuestionGenMode.UNIT_EXAM.value)
            if en_mode_raw not in {m.value for m in EnglishQuestionGenMode}:
                en_mode_raw = EnglishQuestionGenMode.UNIT_EXAM.value
            grade = str(body.get("grade") or "三年级")
            semester = str(body.get("semester") or "上册")
            unit_hint = str(body.get("unit_hint") or "Unit 1")
            count = int(body.get("num_questions") or 5) if body.get("num_questions") else None
            synthesize_audio = bool(body.get("synthesize_audio", False))
            with op_lock:
                en_bundle = en_qgen.generate_paper(
                    mode=en_mode_raw,
                    student_id=student_id,
                    grade=grade,
                    semester=semester,
                    unit_hint=unit_hint,
                    count=count,
                    synthesize_audio=synthesize_audio,
                )
            sample_ans = {}
            if preset == "english_g3_demo":
                for q in en_bundle.paper.questions:
                    if q.question_type == K12QuestionType.DICTATION:
                        sample_ans[q.question_id] = (q.exact_answer or "ruler")[:-1]
                    elif q.question_type == K12QuestionType.SENTENCE_ORDER:
                        sample_ans[q.question_id] = (q.exact_answer or "").lower().rstrip(".?!")
                    else:
                        sample_ans[q.question_id] = q.exact_answer or ""
            return JSONResponse(
                {
                    "subject": "英语",
                    "paper": en_bundle.paper.model_dump(mode="json"),
                    "student_paper_md": en_bundle.student_markdown,
                    "teacher_key_md": en_bundle.teacher_markdown,
                    "verification_audit": [a.model_dump(mode="json") for a in en_bundle.audits],
                    "rejected_out_of_syllabus": en_bundle.rejected_count,
                    "audio_urls": {
                        qid: f"/api/audio/{asset.cache_key}" for qid, asset in en_bundle.audio_assets.items()
                    },
                    "sample_answers": sample_ans,
                }
            )

        mode = str(body.get("mode") or QuestionGenMode.MICRO_QUIZ.value)
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        knowledge_keys = body.get("knowledge_keys") or None
        num_questions = int(body.get("num_questions") or 4)
        with op_lock:
            bundle = qgen.generate(
                mode=mode,
                grade=grade,
                semester=semester,
                student_id=student_id,
                knowledge_keys=knowledge_keys,
                num_questions=num_questions,
            )
        return JSONResponse(
            {
                "paper": bundle.paper.model_dump(mode="json"),
                "student_paper_md": bundle.student_paper_md,
                "teacher_key_md": bundle.teacher_key_md,
                "verification_audit": [a.model_dump(mode="json") for a in bundle.verification_audit],
                "rejected_out_of_syllabus": bundle.rejected_out_of_syllabus,
                "sample_answers": {},
            }
        )

    async def api_exam_grade(request: Request) -> JSONResponse:
        body = await request.json()
        paper_dict = body.get("paper")
        if not paper_dict:
            return JSONResponse({"error": "缺少 paper 对象"}, status_code=400)
        paper = ExamPaper.model_validate(paper_dict)
        if isinstance(body.get("student_answers"), dict):
            paper.student_answers = {str(k): str(v) for k, v in body["student_answers"].items()}
        if body.get("student_id"):
            paper.student_id = str(body["student_id"]).strip()
        auto_save = bool(body.get("auto_save", True))

        with op_lock:
            report = grader.grade_paper(paper, auto_save=auto_save)
        return JSONResponse(
            {
                "report": report.model_dump(mode="json"),
                "markdown": report.to_markdown(),
            }
        )

    async def api_mistakes_list(request: Request) -> JSONResponse:
        student_id = (request.query_params.get("student_id") or "demo_xiaoming").strip()
        with op_lock:
            all_mistakes = active_store.list_mistakes(student_id)
            due_mistakes = active_store.get_due_mistakes(student_id)
            mastery = active_store.get_student_mastery(student_id)
            reports = active_store.list_grading_reports(student_id, limit=5)

        weak_keys = [m.knowledge_key for m in mastery if m.mastery_score < 0.85]
        weak_order = km.topological_weakness_order(weak_keys, include_missing_prereqs=True)
        return JSONResponse(
            {
                "student_id": student_id,
                "due_count": len(due_mistakes),
                "mistakes": [m.model_dump(mode="json") for m in all_mistakes],
                "mastery": [m.model_dump(mode="json") for m in mastery],
                "weak_order": weak_order,
                "recent_exams": [
                    {
                        "paper_id": r.paper_id,
                        "title": r.title,
                        "total_score": r.total_score,
                        "max_score": r.max_score,
                        "accuracy_rate": r.accuracy_rate,
                    }
                    for r in reports
                ],
            }
        )

    async def api_mistake_retry_start(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        mistake_id = str(body.get("mistake_id") or "").strip()
        grade = str(body.get("grade") or "小学三年级")
        hint_level = int(body.get("hint_level") or 1)
        with op_lock:
            all_mk = active_store.list_mistakes(student_id)
            mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
            if mk is None:
                return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
            card = coach.start_retry(mk, hint_level=hint_level, grade=grade)
        return JSONResponse({"card": card.model_dump(mode="json"), "markdown": card.to_markdown()})

    async def api_mistake_retry_submit(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        mistake_id = str(body.get("mistake_id") or "").strip()
        retry_answer = str(body.get("retry_answer") or "")
        hint_level = int(body.get("current_hint_level") or 1)
        grade = str(body.get("grade") or "小学三年级")
        semester = str(body.get("semester") or "上册")
        with op_lock:
            all_mk = active_store.list_mistakes(student_id)
            mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
            if mk is None:
                return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
            outcome = coach.submit_retry(mk, retry_answer, current_hint_level=hint_level, grade=grade)
            variant = (
                coach.generate_variant(outcome.mistake, grade=grade, semester=semester)
                if outcome.passed
                else None
            )
        return JSONResponse(
            {
                "outcome": outcome.model_dump(mode="json"),
                "variant_question": variant.model_dump(mode="json") if variant else None,
            }
        )

    async def api_mistake_variant_verify(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        mistake_id = str(body.get("mistake_id") or "").strip()
        variant_dict = body.get("variant_question")
        student_answer = str(body.get("student_answer") or "")
        grade = str(body.get("grade") or "小学三年级")
        if not variant_dict:
            return JSONResponse({"error": "缺少 variant_question"}, status_code=400)
        variant_q = ExamQuestion.model_validate(variant_dict)
        with op_lock:
            all_mk = active_store.list_mistakes(student_id)
            mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
            if mk is None:
                return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
            result = coach.verify_variant(mk, variant_q, student_answer, grade=grade)
        return JSONResponse(result.model_dump(mode="json"))

    async def api_expand(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        default_topic = "en_16_there_be_sentence" if _is_en_subj(subject) else "08_分数加减法"
        topic = str(body.get("topic") or default_topic).strip()
        mode = str(body.get("mode") or "expand")
        direction = str(body.get("direction") or "all")
        grade = str(body.get("grade") or "小学三年级")
        semester = str(body.get("semester") or "上册")
        with op_lock:
            if mode == "deep_dive":
                rep = expander.deep_dive(topic, grade=grade, semester=semester, subject=subject)
            else:
                rep = expander.expand(topic, direction=direction, grade=grade, semester=semester, subject=subject)
        return JSONResponse({"report": rep.model_dump(mode="json"), "markdown": rep.to_markdown()})

    async def api_plan_generate(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        horizon_days = int(body.get("horizon_days") or 7)
        daily_minutes = int(body.get("daily_minutes") or 25)
        grade = str(body.get("grade") or "小学三年级")
        semester = str(body.get("semester") or "上册")
        with op_lock:
            plan = planner.generate_plan(
                student_id=student_id,
                horizon_days=horizon_days,
                daily_minutes=daily_minutes,
                grade=grade,
                semester=semester,
                subject=subject,
                auto_save=True,
            )
        return JSONResponse(
            {
                "subject": "英语" if _is_en_subj(subject) else "数学",
                "plan": plan.model_dump(mode="json"),
                "markdown": render_study_plan_md(plan, knowledge_map=km, english_knowledge_map=ekm),
            }
        )

    # ------------------------------------------------------------------
    # E5 新增：英语 TTS 音频合成、缓存流播放、云盘同步与艾宾浩斯单词听写本 API
    # ------------------------------------------------------------------
    async def api_tts_synthesize(request: Request) -> JSONResponse:
        body = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            return JSONResponse({"error": "text 不能为空"}, status_code=400)
        voice = str(body.get("voice") or "teacher_bilingual").strip()
        rate = float(body.get("rate") or 1.0)
        fmt = str(body.get("fmt") or "mp3").strip()
        repeat = int(body.get("repeat") or 1)
        with op_lock:
            asset = active_tts.synthesize(text, voice=voice, rate=rate, fmt=fmt, repeat=repeat)
        return JSONResponse(
            {
                "asset": asset.model_dump(mode="json"),
                "audio_url": f"/api/audio/{asset.cache_key}",
            }
        )

    async def api_tts_dialogue(request: Request) -> JSONResponse:
        body = await request.json()
        raw_turns = body.get("turns") or []
        if not isinstance(raw_turns, list) or not raw_turns:
            return JSONResponse({"error": "turns 不能为空"}, status_code=400)
        turns = [DialogueTurn.model_validate(t) for t in raw_turns]
        rate = float(body.get("rate") or 1.0)
        merge_wav = bool(body.get("merge_wav", False))
        with op_lock:
            bundle = active_tts.synthesize_dialogue(turns, rate=rate, merge_wav=merge_wav)
        return JSONResponse(
            {
                "turns": [t.model_dump(mode="json") for t in bundle.turns],
                "items": [
                    {**item.model_dump(mode="json"), "audio_url": f"/api/audio/{item.cache_key}"}
                    for item in bundle.items
                ],
                "merged_audio_url": (
                    f"/api/audio/{bundle.merged_audio.cache_key}" if bundle.merged_audio else None
                ),
                "total_duration_ms": bundle.total_duration_ms,
            }
        )

    async def api_audio_serve(request: Request) -> Response:
        cache_key = request.path_params["cache_key"].strip()
        with op_lock:
            found = active_tts.get_cached_audio_path(cache_key)
        if found is None:
            return JSONResponse({"error": f"未找到音频缓存: {cache_key}"}, status_code=404)
        file_path, ext = found
        raw = file_path.read_bytes()
        return Response(
            content=raw,
            media_type=mime_type_for_format(ext),
            headers={
                "Cache-Control": "public, max-age=86400",
                "Accept-Ranges": "bytes",
            },
        )

    async def api_audio_stats(_request: Request) -> JSONResponse:
        with op_lock:
            stats = active_tts.get_stats()
        return JSONResponse(stats.model_dump(mode="json"))

    async def api_audio_sync(_request: Request) -> JSONResponse:
        with op_lock:
            rep = active_tts.sync_remote()
        return JSONResponse(rep.model_dump(mode="json"))

    async def api_vocab_seed(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        unit_hint = str(body.get("unit_hint") or "Unit 1")
        with op_lock:
            recs = vocab_trainer.seed_unit_vocab(
                student_id=student_id,
                grade=grade,
                semester=semester,
                unit_hint=unit_hint,
            )
        return JSONResponse({"count": len(recs), "words": [r.model_dump(mode="json") for r in recs]})

    async def api_vocab_due(request: Request) -> JSONResponse:
        student_id = (request.query_params.get("student_id") or "demo_xiaoming").strip()
        limit = int(request.query_params.get("limit") or 8)
        synth = (request.query_params.get("synthesize_audio") or "false").lower() == "true"
        with op_lock:
            items = vocab_trainer.build_due_dictation_pack(
                student_id=student_id,
                limit=limit,
                synthesize_audio=synth,
            )
        return JSONResponse(
            {
                "student_id": student_id,
                "count": len(items),
                "items": [
                    {
                        **it.model_dump(mode="json"),
                        "audio_url_normal": f"/api/audio/{it.audio_key_normal}" if it.audio_key_normal else "",
                        "audio_url_slow": f"/api/audio/{it.audio_key_slow}" if it.audio_key_slow else "",
                    }
                    for it in items
                ],
            }
        )

    async def api_vocab_review(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        word = str(body.get("word") or "").strip()
        student_spelling = str(body.get("student_spelling") or "")
        if not word:
            return JSONResponse({"error": "word 不能为空"}, status_code=400)
        with op_lock:
            out = vocab_trainer.submit_dictation_attempt(
                student_id=student_id,
                word=word,
                student_spelling=student_spelling,
                meaning_cn=str(body.get("meaning_cn") or ""),
                unit_key=str(body.get("unit_key") or ""),
            )
        return JSONResponse(out.model_dump(mode="json"))

    # ------------------------------------------------------------------
    # V2 新增：卡通动画微课双舞台播放器与分镜生成 API
    # ------------------------------------------------------------------
    async def video_stage(_request: Request) -> HTMLResponse:
        return HTMLResponse(content=_VIDEO_STAGE_HTML_PATH.read_text(encoding="utf-8"))

    async def api_video_storyboard(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        lesson_id = str(body.get("lesson_id") or "").strip() or None
        grade = body.get("grade") or 3
        semester = str(body.get("semester") or "上册")
        aspect_raw = str(body.get("aspect_ratio") or "16:9").strip()
        aspect = VideoAspectRatio.PORTRAIT_9_16 if aspect_raw == "9:16" else VideoAspectRatio.LANDSCAPE_16_9
        bind_tts = bool(body.get("bind_tts", False))
        fps = int(body.get("fps") or 30)

        with op_lock:
            if _is_en_subj(subject):
                sb = storyboard_gen.generate_english_storyboard(
                    student_id=student_id,
                    lesson_id=lesson_id,
                    unit_hint=str(body.get("unit_hint") or body.get("topic") or "Unit 1"),
                    grade=grade,
                    semester=semester,
                    aspect_ratio=aspect,
                    fps=fps,
                    max_words=int(body.get("max_words") or 3),
                    bind_tts=bind_tts,
                )
            else:
                sb = storyboard_gen.generate_math_storyboard(
                    student_id=student_id,
                    lesson_id=lesson_id,
                    topic=str(body.get("topic") or ""),
                    grade=grade,
                    semester=semester,
                    aspect_ratio=aspect,
                    character_id=str(body.get("character_id") or "owl_teacher"),
                    fps=fps,
                    bind_tts=bind_tts,
                )

        return JSONResponse(
            {
                "storyboard": sb.model_dump(mode="json"),
                "timings": sb.scene_timings(),
                "stage_url": "/video/stage",
            }
        )

    # ------------------------------------------------------------------
    # V4 新增：MP4 导出环境探测、后台渲染任务与 MP4/SRT 下载接口
    # ------------------------------------------------------------------
    async def api_video_prerequisites(_request: Request) -> JSONResponse:
        return JSONResponse(check_export_prerequisites().model_dump(mode="json"))

    def _build_storyboard_from_body(body: dict[str, Any]) -> VideoStoryboard:
        if isinstance(body.get("storyboard"), dict):
            return VideoStoryboard.model_validate(body["storyboard"])
        subject = str(body.get("subject") or "数学")
        student_id = str(body.get("student_id") or "demo_xiaoming").strip()
        lesson_id = str(body.get("lesson_id") or "").strip() or None
        grade = body.get("grade") or 3
        semester = str(body.get("semester") or "上册")
        aspect_raw = str(body.get("aspect_ratio") or "16:9").strip()
        aspect = VideoAspectRatio.PORTRAIT_9_16 if aspect_raw == "9:16" else VideoAspectRatio.LANDSCAPE_16_9
        bind_tts = bool(body.get("bind_tts", False))
        fps = int(body.get("fps") or 30)
        with op_lock:
            if _is_en_subj(subject):
                return storyboard_gen.generate_english_storyboard(
                    student_id=student_id,
                    lesson_id=lesson_id,
                    unit_hint=str(body.get("unit_hint") or body.get("topic") or "Unit 1"),
                    grade=grade,
                    semester=semester,
                    aspect_ratio=aspect,
                    fps=fps,
                    max_words=int(body.get("max_words") or 3),
                    bind_tts=bind_tts,
                )
            return storyboard_gen.generate_math_storyboard(
                student_id=student_id,
                lesson_id=lesson_id,
                topic=str(body.get("topic") or ""),
                grade=grade,
                semester=semester,
                aspect_ratio=aspect,
                character_id=str(body.get("character_id") or "owl_teacher"),
                fps=fps,
                bind_tts=bind_tts,
            )

    async def api_video_render(request: Request) -> JSONResponse:
        body = await request.json()
        quality = str(body.get("quality") or "1080p")
        overwrite = bool(body.get("overwrite", False))
        backup_to_feishu = bool(body.get("backup_to_feishu", False))
        sync_mode = bool(body.get("sync", False))

        sb = _build_storyboard_from_body(body)

        if sync_mode:
            try:
                res = active_video_exporter.export_mp4(
                    sb,
                    quality=quality,
                    overwrite=overwrite,
                    backup_to_feishu=backup_to_feishu,
                )
            except ExportPrerequisiteError as exc:
                return JSONResponse(
                    {
                        "error": str(exc),
                        "prerequisites": check_export_prerequisites().model_dump(mode="json"),
                    },
                    status_code=412,
                )
            return JSONResponse(
                {
                    "status": "done",
                    "result": res.model_dump(mode="json"),
                    "download_mp4_url": f"/api/video/download/{res.video_id}",
                    "download_srt_url": f"/api/video/download/{res.video_id}?fmt=srt",
                }
            )

        # 异步后台任务（供 Web UI 进度轮询，不阻塞请求）
        if active_video_exporter._frame_generator is None or active_video_exporter._ffmpeg_runner is None:
            prereq = check_export_prerequisites()
            if not prereq.ready:
                return JSONResponse(
                    {
                        "error": f"缺少 MP4 导出依赖：{', '.join(prereq.missing)}。请先执行：{prereq.install_hint}",
                        "prerequisites": prereq.model_dump(mode="json"),
                    },
                    status_code=412,
                )

        job_id = f"vjob_{sb.storyboard_id}_{len(video_jobs) + 1}"
        with video_jobs_lock:
            video_jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "current_frame": 0,
                "total_frames": 0,
                "message": "正在准备渲染环境...",
                "result": None,
                "error": "",
            }

        def _worker() -> None:
            def _on_prog(cur: int, tot: int, msg: str) -> None:
                with video_jobs_lock:
                    if job_id in video_jobs:
                        video_jobs[job_id]["current_frame"] = cur
                        video_jobs[job_id]["total_frames"] = tot
                        video_jobs[job_id]["message"] = msg

            try:
                res = active_video_exporter.export_mp4(
                    sb,
                    quality=quality,
                    overwrite=overwrite,
                    backup_to_feishu=backup_to_feishu,
                    progress_cb=_on_prog,
                )
                with video_jobs_lock:
                    video_jobs[job_id]["status"] = "done"
                    video_jobs[job_id]["message"] = "✅ 导出完成"
                    video_jobs[job_id]["result"] = {
                        **res.model_dump(mode="json"),
                        "download_mp4_url": f"/api/video/download/{res.video_id}",
                        "download_srt_url": f"/api/video/download/{res.video_id}?fmt=srt",
                    }
            except Exception as exc:
                with video_jobs_lock:
                    video_jobs[job_id]["status"] = "error"
                    video_jobs[job_id]["error"] = str(exc)
                    video_jobs[job_id]["message"] = f"❌ 导出失败：{exc}"

        threading.Thread(target=_worker, daemon=True, name=f"k12_{job_id}").start()
        return JSONResponse({"job_id": job_id, "status": "running"}, status_code=202)

    async def api_video_job_status(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"].strip()
        with video_jobs_lock:
            job = video_jobs.get(job_id)
        if job is None:
            return JSONResponse({"error": f"未找到视频导出任务: {job_id}"}, status_code=404)
        return JSONResponse(dict(job))

    async def api_video_download(request: Request) -> Response:
        video_id = request.path_params["video_id"].strip()
        if not re.match(r"^[a-zA-Z0-9_-]{4,64}$", video_id):
            return JSONResponse({"error": "非法的 video_id"}, status_code=400)
        fmt = (request.query_params.get("fmt") or "mp4").strip().lower()
        ext = "srt" if fmt == "srt" else "mp4"
        file_path = active_video_exporter.cache_dir / f"{video_id}.{ext}"
        if not file_path.exists() or not file_path.is_file():
            return JSONResponse({"error": f"未找到已缓存的视频文件: {video_id}.{ext}"}, status_code=404)
        media = "text/plain; charset=utf-8" if ext == "srt" else "video/mp4"
        return Response(
            content=file_path.read_bytes(),
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="{video_id}.{ext}"',
                "Cache-Control": "public, max-age=86400",
            },
        )

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/video/stage", video_stage, methods=["GET"]),
        Route("/api/video/storyboard", api_video_storyboard, methods=["POST"]),
        Route("/api/video/prerequisites", api_video_prerequisites, methods=["GET"]),
        Route("/api/video/render", api_video_render, methods=["POST"]),
        Route("/api/video/jobs/{job_id}", api_video_job_status, methods=["GET"]),
        Route("/api/video/download/{video_id}", api_video_download, methods=["GET"]),
        Route("/api/info", api_info, methods=["GET"]),
        Route("/api/doc/{doc_id:path}", api_doc, methods=["GET"]),
        Route("/api/textbook/page/{file_id}/{page_no}", api_textbook_page, methods=["GET"]),
        Route("/api/syllabus", api_syllabus, methods=["GET"]),
        Route("/api/lesson/teach", api_lesson_teach, methods=["POST"]),
        Route("/api/lesson/check_quiz", api_lesson_check_quiz, methods=["POST"]),
        Route("/api/lesson/hint", api_lesson_hint, methods=["POST"]),
        Route("/api/exam/generate", api_exam_generate, methods=["POST"]),
        Route("/api/exam/grade", api_exam_grade, methods=["POST"]),
        Route("/api/mistakes", api_mistakes_list, methods=["GET"]),
        Route("/api/mistakes/retry/start", api_mistake_retry_start, methods=["POST"]),
        Route("/api/mistakes/retry/submit", api_mistake_retry_submit, methods=["POST"]),
        Route("/api/mistakes/variant/verify", api_mistake_variant_verify, methods=["POST"]),
        Route("/api/expand", api_expand, methods=["POST"]),
        Route("/api/plan/generate", api_plan_generate, methods=["POST"]),
        # E5 英语音频与听写本路由
        Route("/api/tts/synthesize", api_tts_synthesize, methods=["POST"]),
        Route("/api/tts/dialogue", api_tts_dialogue, methods=["POST"]),
        Route("/api/audio/stats", api_audio_stats, methods=["GET"]),
        Route("/api/audio/sync", api_audio_sync, methods=["POST"]),
        Route("/api/audio/{cache_key}", api_audio_serve, methods=["GET"]),
        Route("/api/english/vocab/seed", api_vocab_seed, methods=["POST"]),
        Route("/api/english/vocab/due", api_vocab_due, methods=["GET"]),
        Route("/api/english/vocab/review", api_vocab_review, methods=["POST"]),
    ]

    return Starlette(debug=False, routes=routes, lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 k12_tutor 局域网演示网页（Starlette + Uvicorn）")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0 允许局域网访问）")
    parser.add_argument("--port", type=int, default=8090, help="监听端口（默认 8090）")
    parser.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR), help="教材双库目录（默认 data/k12_kb_data）")
    parser.add_argument("--study-db", default=str(DEFAULT_STUDY_DB_PATH), help="学习档案库路径（默认 data/k12_study.db）")
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="启用 .env 中的真实大模型（默认离线确定性模式，0 API 费用秒级响应）",
    )
    parser.add_argument(
        "--use-tts",
        action="store_true",
        help="启用 .env 中的阿里云百炼真实 TTS 语音合成（默认离线模式，前端自动支持浏览器朗读）",
    )
    args = parser.parse_args()

    lan_ip = detect_lan_ip() if args.host in ("0.0.0.0", "::", "") else args.host
    print("=" * 64)
    print("🎓 k12_tutor 中小学智能学习辅导系统 · 局域网演示 Web 已启动")
    print(f"   本机访问：http://127.0.0.1:{args.port}")
    print(f"   局域网直连：http://{lan_ip}:{args.port}")
    print(f"   大模型模式：{'Gemini 优先 → 兜底百炼 Qwen (.env)' if args.use_llm else '离线确定性引擎 (0 API 费用)'}")
    print(f"   英语语音：{'Gemini 免费配音 → 兜底百炼 TTS (.env)' if args.use_tts else '离线缓存 / 浏览器 Web Speech 兜底'}")
    print("=" * 64)

    app = create_k12_web_app(
        kb_dir=args.kb_dir,
        study_db_path=args.study_db,
        use_env_llm=args.use_llm,
        use_env_tts=args.use_tts,
        host=args.host,
        port=args.port,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
