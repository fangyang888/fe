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
import base64
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext
import functools
import io
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
from typing import Any

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from .ask_tutor import AskTutorService
from .auth import (
    SESSION_COOKIE_NAME,
    ExternalAuthError,
    ExternalFeServerAuthClient,
    K12AuthManager,
    K12SecurityConfig,
)
from .classroom_live import LiveClassroomService, export_lesson_pptx, export_lesson_standalone_html
from .english_knowledge_map import (
    PRIMARY_ENGLISH_TOPICS,
    PrimaryEnglishKnowledgeMap,
    get_default_english_knowledge_map,
)
from .english_lesson_tutor import EnglishLessonTutor
from .english_memory_kit import get_english_memory_kit
from .english_question_gen import EnglishQuestionGenMode, EnglishQuestionGenerator
from .english_speaking import EnglishSpeakingCoach
from .english_verifier import verify_english_sentence, verify_english_spelling
from .exam_printer import ExamPrintOptions, export_exam_printable_html
from .exemplar_bank import ExemplarBank, PastPaperIngestor
from .open_exemplar_sync import ALL_OPEN_SOURCES, sync_open_exemplars
from .expander import KnowledgeExpander
from .interactive_lab import DEFAULT_LAB_CACHE_DIR, InteractiveLabService
from .knowledge_map import (
    PRIMARY_MATH_TOPICS,
    PrimaryMathKnowledgeMap,
    get_default_knowledge_map,
    normalize_grade_semester,
)
from .learner_memory import LearnerMemoryManager
from .lesson_tutor import LessonTutor
from .llm import BaseK12LLM, FallbackK12LLM, OpenAIK12LLM, build_default_llm, build_exam_and_grading_llm
from .math_verifier import verify_choice_answer, verify_math_answer
from .mistake_coach import MistakeCoach
from .paper_grader import CONCEPTS_KB_ID, DEFAULT_K12_KB_DIR, TEXTBOOK_KB_ID, K12PaperGrader
from .photo_grader import PhotoPaperGrader
from .plan_generator import StudyPlanGenerator, render_study_plan_md
from .question_gen import (
    QuestionGenMode,
    QuestionGenerator,
    build_paper_from_mistakes,
    build_question_visual,
    render_student_paper_md,
    render_teacher_key_md,
)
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
DEFAULT_FRONTEND_DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "k12-tutor-web" / "dist"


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
        self._located_pages_cache: dict[tuple[str, str, str, int], list[int]] = {}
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
        """定位本节对应的 1~2 页真实课本页码（1-based，自动跳过封面与目录页，结果按章节缓存）。"""
        loc_key = (file_id, (section_title or "").strip(), (unit_title or "").strip(), int(max_pages))
        with self._lock:
            cached_pages = self._located_pages_cache.get(loc_key)
            if cached_pages is not None:
                return list(cached_pages)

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
            with self._lock:
                self._located_pages_cache[loc_key] = []
            return []
        scored.sort(key=lambda x: (-x[0], x[1]))
        first_page = scored[0][1]
        result = [first_page]
        if max_pages >= 2 and first_page + 1 <= len(texts):
            # 若下一页也在高匹配里，或者紧邻主课页，顺手带出方便孩子连看
            if any(p == first_page + 1 for _, p in scored[:4]):
                result.append(first_page + 1)
        final_pages = result[:max_pages]
        with self._lock:
            self._located_pages_cache[loc_key] = final_pages
        return list(final_pages)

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


_PUBLIC_API_PATHS: frozenset[str] = frozenset(
    {
        "/api/health",
        "/api/auth/me",
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/logout",
    }
)


def _quota_group_for_path(path: str, method: str) -> str | None:
    if method.upper() != "POST":
        return None
    if path.startswith("/api/exam/photo/"):
        return "photo"
    if path.startswith("/api/tts/") or path == "/api/english/speaking/evaluate":
        return "tts"
    if path == "/api/video/render":
        return "video"
    if path in (
        "/api/tutor/ask",
        "/api/expand",
        "/api/plan/generate",
        "/api/lab/generate",
        "/api/classroom/turn",
        "/api/english/roleplay/turn",
        "/api/english/reader/story",
        "/api/exam/generate",
    ):
        return "llm"
    return None


class _BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """全局请求体上限门禁（默认 10MB），防止恶意超大图片/录音打爆轻量服务器内存。"""

    def __init__(self, app: Any, *, max_body_bytes: int) -> None:
        super().__init__(app)
        self.max_body_bytes = max(1024, int(max_body_bytes))

    async def dispatch(self, request: Request, call_next: Callable[[Request], Any]) -> Response:
        if request.method in ("POST", "PUT", "PATCH"):
            cl = request.headers.get("content-length")
            if cl:
                try:
                    if int(cl) > self.max_body_bytes:
                        mb = round(self.max_body_bytes / (1024 * 1024), 1)
                        return JSONResponse(
                            {"error": f"上传内容超过大小限制（上限 {mb} MB），请压缩图片或缩短录音后重试"},
                            status_code=413,
                        )
                except ValueError:
                    pass
            body = await request.body()
            if len(body) > self.max_body_bytes:
                mb = round(self.max_body_bytes / (1024 * 1024), 1)
                return JSONResponse(
                    {"error": f"上传内容超过大小限制（上限 {mb} MB），请压缩图片或缩短录音后重试"},
                    status_code=413,
                )
        return await call_next(request)


class _AuthAndQuotaMiddleware(BaseHTTPMiddleware):
    """生产级会话鉴权 + 每日 API 限流配额中间件（本地默认关闭鉴权以保持开发/单测零摩擦）。"""

    def __init__(
        self,
        app: Any,
        *,
        auth_mgr: K12AuthManager,
        store: K12StudyStore,
        config: K12SecurityConfig,
        external_auth_client: ExternalFeServerAuthClient | None = None,
    ) -> None:
        super().__init__(app)
        self.auth_mgr = auth_mgr
        self.store = store
        self.config = config
        self.external_auth_client = external_auth_client

    async def dispatch(self, request: Request, call_next: Callable[[Request], Any]) -> Response:
        path = request.url.path
        request.state.user = None
        request.state.auth_token = ""

        # 解析登录态（优先 HttpOnly Cookie，其次 Authorization: Bearer）
        token = request.cookies.get(SESSION_COOKIE_NAME) or ""
        if not token:
            auth_hdr = request.headers.get("authorization") or ""
            if auth_hdr.lower().startswith("bearer "):
                token = auth_hdr[7:].strip()
        if token:
            request.state.auth_token = token
            user = self.auth_mgr.verify_token(token)
            if user is not None and self.external_auth_client is not None and user.get("source") == "fe_server":
                user = self.external_auth_client.enrich_user(user)
            elif user is None and self.external_auth_client is not None and token.count(".") == 2:
                # 仅配置了 K12_EXTERNAL_AUTH_URL 而未配 K12_EXTERNAL_JWT_SECRET 时，通过 fe/server /api/user/profile 兜底校验（带 60s 缓存）
                user = await anyio.to_thread.run_sync(self.external_auth_client.fetch_profile, token)
            request.state.user = user

        # 鉴权门禁（仅作用于受保护的 /api/* 路由，OPTIONS 预检放行）
        if (
            self.config.auth_enabled
            and request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in _PUBLIC_API_PATHS
        ):
            if request.state.user is None:
                return JSONResponse(
                    {"error": "请先登录账号后再继续使用", "code": "AUTH_REQUIRED"},
                    status_code=401,
                )

        # 每日限流配额校验（按账号隔离，未登录时按客户端 IP）
        q_group = _quota_group_for_path(path, request.method)
        if q_group:
            limit = self.config.quota_for_group(q_group)
            if limit > 0:
                user = request.state.user
                subject_key = (
                    f"user:{user['user_id']}"
                    if isinstance(user, dict)
                    else f"ip:{request.client.host if request.client else 'local'}"
                )
                q_res = self.store.consume_daily_quota(subject_key, q_group, limit)
                if not q_res["allowed"]:
                    return JSONResponse(
                        {
                            "error": f"今日 {q_group} 额度已用完（{q_res['used']}/{q_res['limit']}），明天 0 点自动重置",
                            "code": "DAILY_QUOTA_EXCEEDED",
                            "quota": q_res,
                        },
                        status_code=429,
                    )

        return await call_next(request)


def create_k12_web_app(
    *,
    kb_dir: str | Path = DEFAULT_K12_KB_DIR,
    study_db_path: str | Path = DEFAULT_STUDY_DB_PATH,
    store: K12StudyStore | None = None,
    exemplar_bank: ExemplarBank | None = None,
    llm: BaseK12LLM | None = None,
    exam_llm: BaseK12LLM | None = None,
    use_env_llm: bool = False,
    tts: K12TTSService | None = None,
    use_env_tts: bool = False,
    audio_cache_dir: str | Path = DEFAULT_AUDIO_CACHE_DIR,
    video_cache_dir: str | Path = DEFAULT_VIDEO_CACHE_DIR,
    lab_cache_dir: str | Path = DEFAULT_LAB_CACHE_DIR,
    video_exporter: K12VideoExporter | None = None,
    frontend_dist: str | Path | None = None,
    security_config: K12SecurityConfig | None = None,
    external_auth_client: ExternalFeServerAuthClient | None = None,
    host: str = "0.0.0.0",
    port: int = 8090,
) -> Starlette:
    """构建 `k12_tutor` Web 应用（Starlette ASGI：支持本地局域网模式与公网生产安全模式）。"""
    sec_cfg = security_config or K12SecurityConfig.from_env()
    resolved_kb_dir = Path(kb_dir)
    owns_store = store is None
    active_store = store if store is not None else K12StudyStore(study_db_path)
    auth_mgr = K12AuthManager(active_store, sec_cfg)
    owns_ext_auth = external_auth_client is None and bool(sec_cfg.external_auth_url)
    active_ext_auth = (
        external_auth_client
        if external_auth_client is not None
        else (ExternalFeServerAuthClient(sec_cfg.external_auth_url) if sec_cfg.external_auth_url else None)
    )
    auth_provider = "fe_server" if active_ext_auth is not None else "local"
    km: PrimaryMathKnowledgeMap = get_default_knowledge_map()
    ekm: PrimaryEnglishKnowledgeMap = get_default_english_knowledge_map()

    def _describe_llm(target: BaseK12LLM | None) -> str:
        if isinstance(target, FallbackK12LLM):
            return f"智能路由：{target.describe()}"
        if isinstance(target, OpenAIK12LLM):
            return f"大模型模式：{target.describe()}"
        if target is not None:
            return f"自定义 LLM（{type(target).__name__}）"
        return "离线确定性引擎（0 API 费用）"

    resolved_llm = llm
    if resolved_llm is None and use_env_llm:
        resolved_llm = build_default_llm(allow_none=True, deploy_region=sec_cfg.deploy_region)

    # 改题与出考卷专用通道：默认 Google Gemini 优先 -> 百炼 Qwen / Qwen-VL 兜底 -> OpenAI 兼容兜底
    resolved_exam_llm = exam_llm
    if resolved_exam_llm is None:
        if llm is not None:
            resolved_exam_llm = llm
        elif use_env_llm:
            resolved_exam_llm = build_exam_and_grading_llm(allow_none=True, deploy_region=sec_cfg.deploy_region)

    llm_label = _describe_llm(resolved_llm)
    exam_llm_label = _describe_llm(resolved_exam_llm)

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
    owns_exemplar_bank = exemplar_bank is None
    active_exemplar_bank = (
        exemplar_bank
        if exemplar_bank is not None
        else ExemplarBank(kb_dir=resolved_kb_dir, math_knowledge_map=km, english_knowledge_map=ekm)
    )
    memory_mgr = LearnerMemoryManager(active_store, llm=resolved_llm)
    paper_ingestor = PastPaperIngestor(active_exemplar_bank, llm=resolved_exam_llm)
    qgen = QuestionGenerator(
        llm=resolved_exam_llm,
        knowledge_map=km,
        kb_dir=resolved_kb_dir,
        exemplar_bank=active_exemplar_bank,
        store=active_store,
        memory=memory_mgr,
    )
    en_qgen = EnglishQuestionGenerator(
        llm=resolved_exam_llm,
        tts=active_tts,
        lesson_tutor=en_tutor,
        knowledge_map=ekm,
        kb_dir=resolved_kb_dir,
        exemplar_bank=active_exemplar_bank,
        store=active_store,
        memory=memory_mgr,
    )
    vocab_trainer = VocabTrainer(
        store=active_store,
        lesson_tutor=en_tutor,
        tts=active_tts,
        llm=resolved_llm,
        memory=memory_mgr,
    )
    grader = K12PaperGrader(
        kb_dir=resolved_kb_dir,
        llm=resolved_exam_llm,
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
        memory=memory_mgr,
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
        memory=memory_mgr,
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

    photo_grader = PhotoPaperGrader(
        grader=grader,
        llm=resolved_exam_llm,
        store=active_store,
        memory=memory_mgr,
        knowledge_map=km,
        english_knowledge_map=ekm,
    )
    ask_tutor_svc = AskTutorService(
        store=active_store,
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        memory=memory_mgr,
        math_km=km,
        english_km=ekm,
    )
    lab_service = InteractiveLabService(
        cache_dir=lab_cache_dir,
        llm=resolved_llm,
        knowledge_map=km,
    )
    speaking_coach = EnglishSpeakingCoach(
        store=active_store,
        llm=resolved_llm,
        tts=active_tts,
        english_km=ekm,
        lesson_tutor=en_tutor,
    )
    classroom_svc = LiveClassroomService(
        store=active_store,
        kb_dir=resolved_kb_dir,
        llm=resolved_llm,
        tts=active_tts,
        math_tutor=tutor,
        english_tutor=en_tutor,
        memory=memory_mgr,
    )

    lan_ip = detect_lan_ip() if host in ("0.0.0.0", "::", "") else host
    lan_url = f"http://{lan_ip}:{port}"
    # 已拆掉全局粗粒度阻塞锁：SQLite WAL+RLock、FallbackK12LLM._lock、video_jobs_lock 与 _TextbookPageRenderer._lock
    # 各自按细粒度保护共享状态，慢 LLM/TTS/PDF 请求通过 anyio 线程池并发执行，杜绝“一人提问全站排队”。
    op_lock = nullcontext()
    page_renderer = _TextbookPageRenderer(resolved_kb_dir)

    async def _run_sync(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return await anyio.to_thread.run_sync(functools.partial(fn, *args, **kwargs))

    def _resolve_student_id(request: Request, raw_id: Any = None) -> str:
        """账号隔离：开启鉴权后普通学生强制绑定登录态 student_id，防前端伪造越权查看他人档案。"""
        user = getattr(request.state, "user", None)
        if sec_cfg.auth_enabled and isinstance(user, dict) and user.get("role") != "admin":
            return str(user["student_id"])
        clean = str(raw_id or "").strip()
        if clean:
            return clean
        if isinstance(user, dict) and user.get("student_id"):
            return str(user["student_id"])
        return "demo_xiaoming"

    def _is_https_request(request: Request) -> bool:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
        return proto == "https"

    def _is_en_subj(raw: Any) -> bool:
        s = str(raw or "").strip().lower()
        return "英语" in s or "english" in s

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owns_exemplar_bank:
                active_exemplar_bank.close()
            if owns_ext_auth and active_ext_auth is not None:
                active_ext_auth.close()
            if owns_tts:
                active_tts.close()
            if owns_store:
                active_store.close()

    resolved_frontend_dist: Path | None = None
    if frontend_dist is not None:
        cand = Path(frontend_dist).resolve()
        if (cand / "index.html").is_file():
            resolved_frontend_dist = cand

    async def index(_request: Request) -> Response:
        if resolved_frontend_dist is not None:
            return FileResponse(resolved_frontend_dist / "index.html")
        return HTMLResponse(content=_UI_HTML_PATH.read_text(encoding="utf-8"))

    async def spa_fallback(request: Request) -> Response:
        full_path = (request.path_params.get("full_path") or "").lstrip("/")
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse({"error": f"未找到 API 路由: /{full_path}"}, status_code=404)
        assert resolved_frontend_dist is not None
        if full_path:
            try:
                candidate = (resolved_frontend_dist / full_path).resolve()
                if candidate.is_relative_to(resolved_frontend_dist) and candidate.is_file():
                    return FileResponse(candidate)
            except Exception:
                pass
        return FileResponse(resolved_frontend_dist / "index.html")

    async def api_info(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        def _load_info() -> tuple[Any, ...]:
            due = active_store.get_due_mistakes(student_id)
            fav_mistakes = active_store.list_mistakes(student_id, favorites_only=True)
            mastery = active_store.get_student_mastery(student_id)
            due_vocab = active_store.get_due_vocab(student_id)
            audio_stats = active_tts.get_stats()
            kb_stats = _read_kb_stats(resolved_kb_dir)
            exemplar_stats = active_exemplar_bank.get_stats()
            gamif = active_store.get_gamification_profile(student_id)
            facts_list = active_store.list_learner_facts(student_id, limit=20)
            return due, fav_mistakes, mastery, due_vocab, audio_stats, kb_stats, exemplar_stats, gamif, facts_list

        due, fav_mistakes, mastery, due_vocab, audio_stats, kb_stats, exemplar_stats, gamif, facts_list = await _run_sync(_load_info)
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
                "exam_llm_mode": exam_llm_label,
                "tts_mode": tts_label,
                "tts_live": is_live_tts_provider(active_tts.provider),
                "audio_stats": audio_stats.model_dump(mode="json"),
                "kb_stats": kb_stats,
                "exemplar_stats": exemplar_stats,
                "student_id": student_id,
                "due_mistake_count": len(due),
                "favorite_mistake_count": len(fav_mistakes),
                "due_vocab_count": len(due_vocab),
                "mastered_topic_count": sum(1 for m in mastery if m.mastery_score >= 0.85),
                "tracked_topic_count": len(mastery),
                "learner_facts_count": len(facts_list),
                "gamification": gamif,
                "features": {
                    "auth_enabled": sec_cfg.auth_enabled,
                    "auth_provider": auth_provider,
                    "invite_required": bool(sec_cfg.invite_codes),
                    "allow_textbook_pages": sec_cfg.allow_textbook_pages,
                    "enable_video_export": sec_cfg.enable_video_export,
                    "deploy_region": sec_cfg.deploy_region,
                },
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

        def _load_syl() -> tuple[list[Any], list[str]]:
            if _is_en_subj(subject):
                items = en_tutor.build_syllabus(
                    grade=grade,
                    semester=semester,
                    include_exercises=include_ex,
                )
                if unit_filter:
                    uf = unit_filter.strip().lower()
                    items = [it for it in items if uf in it.unit_title.lower()]
                return items, ekm.get_grade_allowed_keys(grade, semester)
            items = tutor.build_syllabus(
                grade=grade,
                semester=semester,
                include_exercises=include_ex,
                unit_filter=unit_filter,
            )
            return items, km.get_grade_allowed_keys(grade, semester)

        lessons, allowed = await _run_sync(_load_syl)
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
        if not sec_cfg.allow_textbook_pages:
            return JSONResponse(
                {"error": "当前站点已关闭教材扫描原页预览（版权合规模式），可使用拍照上传作业/课本页功能"},
                status_code=403,
            )
        file_id = request.path_params["file_id"].strip()
        try:
            page_no = int(request.path_params["page_no"])
        except ValueError:
            return JSONResponse({"error": "非法页码"}, status_code=400)
        img_bytes = await _run_sync(page_renderer.render_jpeg, file_id, page_no)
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
        student_id = _resolve_student_id(request, body.get("student_id"))
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        lesson_id = body.get("lesson_id")
        show_answers = bool(body.get("show_answers", False))
        synthesize_audio = bool(body.get("synthesize_audio", False))
        force_refresh = bool(body.get("force_refresh", False))
        try:
            if _is_en_subj(subject) or (isinstance(lesson_id, str) and lesson_id.startswith("en_")):
                en_pack = await _run_sync(
                    en_tutor.teach_lesson,
                    student_id=student_id,
                    lesson_or_id=lesson_id or "en_g3_s1_u01_s01",
                    grade=grade,
                    semester=semester,
                    synthesize_audio=synthesize_audio,
                )
                page_urls_en = (
                    [
                        {
                            "page_no": p,
                            "url": f"/api/textbook/page/{en_pack.source_file_id}/{p}",
                            "label": f"PEP 英语课本 第 {p} 页",
                        }
                        for p in en_pack.textbook_pages
                    ]
                    if (sec_cfg.allow_textbook_pages and en_pack.source_file_id)
                    else []
                )
                return JSONResponse(
                    {
                        "subject": "英语",
                        "pack": en_pack.model_dump(mode="json"),
                        "markdown": en_pack.to_markdown(show_answers=show_answers),
                        "textbook_pages": page_urls_en,
                    }
                )
            pack = await _run_sync(
                tutor.teach_lesson,
                student_id=student_id,
                lesson_id=lesson_id,
                grade=grade,
                semester=semester,
                force_refresh=force_refresh,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        page_urls: list[dict[str, Any]] = []
        if sec_cfg.allow_textbook_pages and pack.source_file_id:
            pages = await _run_sync(
                page_renderer.locate_pages,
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

        # 后台静默预热相邻下一课节（不阻塞当前响应、不写进度、已缓存自动跳过），让点“下一节”秒开
        if resolved_llm is not None:
            try:
                syl = tutor.build_syllabus(grade=grade, semester=semester, subject="数学")
                cur_idx = next((i for i, item in enumerate(syl) if item.lesson_id == pack.lesson.lesson_id), -1)
                if 0 <= cur_idx < len(syl) - 1:
                    tutor.prefetch_lesson_background(syl[cur_idx + 1], student_id="prefetch")
            except Exception:
                pass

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
        student_id = _resolve_student_id(request, body.get("student_id"))
        preset = body.get("preset")
        difficulty = str(body.get("difficulty") or "standard").strip().lower()
        custom_title = str(body.get("title") or "").strip() or None
        region_in = str(body.get("region") or "").strip() or None
        track_in = str(body.get("track") or "").strip() or None
        if preset == "grade3_demo":
            paper, sample_answers = _build_grade3_demo_preset(student_id)
            await _run_sync(active_store.save_exam_paper, paper)
            return JSONResponse(
                {
                    "paper": paper.model_dump(mode="json"),
                    "student_paper_md": render_student_paper_md(paper),
                    "teacher_key_md": render_teacher_key_md(paper),
                    "common_pitfalls": {},
                    "verification_audit": [],
                    "rejected_out_of_syllabus": 0,
                    "sample_answers": sample_answers,
                    "generation_source": "preset",
                    "generation_provider": "offline",
                    "generation_model": "grade3_demo",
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
            en_bundle = await _run_sync(
                en_qgen.generate_paper,
                mode=en_mode_raw,
                student_id=student_id,
                grade=grade,
                semester=semester,
                unit_hint=unit_hint,
                difficulty=difficulty,
                count=count,
                synthesize_audio=synthesize_audio,
                region=region_in,
                track=track_in,
                use_llm=(preset != "english_g3_demo"),
            )
            if custom_title:
                en_bundle.paper.title = custom_title
            await _run_sync(active_store.save_exam_paper, en_bundle.paper)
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
                    "common_pitfalls": {},
                    "verification_audit": [a.model_dump(mode="json") for a in en_bundle.audits],
                    "rejected_out_of_syllabus": en_bundle.rejected_count,
                    "audio_urls": {
                        qid: f"/api/audio/{asset.cache_key}" for qid, asset in en_bundle.audio_assets.items()
                    },
                    "sample_answers": sample_ans,
                    "generation_source": en_bundle.generation_source,
                    "generation_provider": en_bundle.generation_provider,
                    "generation_model": en_bundle.generation_model,
                    "fallback_reason": en_bundle.fallback_reason,
                    "exemplars_used": en_bundle.exemplars_used,
                    "kb_references_used": en_bundle.kb_references_used,
                    "blueprint_summary": en_bundle.blueprint_summary,
                    "critic_notes": en_bundle.critic_notes,
                    "region": en_bundle.region,
                    "track": en_bundle.track,
                    "personalized_checklist": en_bundle.personalized_checklist,
                    "applied_memory_facts": en_bundle.applied_memory_facts,
                }
            )

        mode = str(body.get("mode") or QuestionGenMode.MICRO_QUIZ.value)
        if mode not in {m.value for m in QuestionGenMode}:
            mode = QuestionGenMode.MICRO_QUIZ.value
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        knowledge_keys = body.get("knowledge_keys") or None
        raw_num = body.get("num_questions")
        num_questions = int(raw_num) if raw_num else (20 if mode == QuestionGenMode.CALCULATION_SHEET.value else 4)
        focus_favorites = bool(body.get("focus_favorites", False))
        weak_keys: list[str] | None = None
        if focus_favorites:
            favs = await _run_sync(active_store.list_mistakes, student_id, favorites_only=True)
            weak_keys = list(dict.fromkeys(m.knowledge_key for m in favs if m.knowledge_key and not m.knowledge_key.startswith("en_")))

        bundle = await _run_sync(
            qgen.generate,
            mode=mode,
            grade=grade,
            semester=semester,
            student_id=student_id,
            knowledge_keys=knowledge_keys,
            weak_knowledge_keys=weak_keys,
            difficulty=difficulty,
            num_questions=num_questions,
            title=custom_title,
            region=region_in,
            track=track_in,
        )
        await _run_sync(active_store.save_exam_paper, bundle.paper)
        return JSONResponse(
            {
                "paper": bundle.paper.model_dump(mode="json"),
                "student_paper_md": bundle.student_paper_md,
                "teacher_key_md": bundle.teacher_key_md,
                "common_pitfalls": bundle.common_pitfalls,
                "verification_audit": [a.model_dump(mode="json") for a in bundle.verification_audit],
                "rejected_out_of_syllabus": bundle.rejected_out_of_syllabus,
                "sample_answers": {},
                "generation_source": bundle.generation_source,
                "generation_provider": bundle.generation_provider,
                "generation_model": bundle.generation_model,
                "fallback_reason": bundle.fallback_reason,
                "exemplars_used": bundle.exemplars_used,
                "kb_references_used": bundle.kb_references_used,
                "blueprint_summary": bundle.blueprint_summary,
                "critic_notes": bundle.critic_notes,
                "region": bundle.region,
                "track": bundle.track,
                "personalized_checklist": bundle.personalized_checklist,
                "applied_memory_facts": bundle.applied_memory_facts,
            }
        )

    async def api_exemplars_stats(_request: Request) -> JSONResponse:
        def _load() -> dict[str, Any]:
            stats = active_exemplar_bank.get_stats()
            stats["recent_imports"] = active_exemplar_bank.list_imports(limit=20)
            return stats

        return JSONResponse(await _run_sync(_load))

    async def api_exemplars_list(request: Request) -> JSONResponse:
        qp = request.query_params
        subject_q = (qp.get("subject") or "").strip() or None
        raw_grade = (qp.get("grade") or "").strip()
        grade_num_q: int | None = None
        if raw_grade:
            try:
                grade_num_q, _ = normalize_grade_semester(raw_grade, None)
            except Exception:
                grade_num_q = None
        semester_q = (qp.get("semester") or "").strip() or None
        topic_q = (qp.get("topic") or "").strip() or None
        source_q = (qp.get("source_file") or "").strip() or None
        region_q = (qp.get("region") or "").strip() or None
        track_q = (qp.get("track") or "").strip() or None
        limit_q = int(qp.get("limit") or 50)
        offset_q = int(qp.get("offset") or 0)
        items = await _run_sync(
            active_exemplar_bank.list_exemplars,
            subject=subject_q,
            grade_num=grade_num_q,
            semester=semester_q,
            knowledge_key=topic_q,
            source_file=source_q,
            region=region_q,
            track=track_q,
            limit=limit_q,
            offset=offset_q,
        )
        return JSONResponse({"exemplars": [x.model_dump(mode="json") for x in items], "count": len(items)})

    async def api_exemplars_import(request: Request) -> JSONResponse:
        ctype = (request.headers.get("content-type") or "").lower()
        raw_bytes = b""
        filename = ""
        subject_in: str | None = None
        grade_in: str | int | None = None
        semester_in: str | None = None
        unit_hint = ""
        region_in: str | None = None
        track_in: str | None = None
        parse_mode = "auto"
        max_pages = 25

        if "multipart/form-data" in ctype:
            form = await request.form()
            up = form.get("file")
            if up is None or not hasattr(up, "read"):
                return JSONResponse({"error": "请上传真题文件（字段名 file，支持 PDF/图片/Markdown/JSONL）"}, status_code=400)
            raw_bytes = await up.read()
            if hasattr(up, "close"):
                await up.close()
            filename = str(getattr(up, "filename", "") or "uploaded_paper.pdf").strip()
            subject_in = str(form.get("subject") or "").strip() or None
            grade_in = str(form.get("grade") or "").strip() or None
            semester_in = str(form.get("semester") or "").strip() or None
            unit_hint = str(form.get("unit_hint") or "").strip()
            region_in = str(form.get("region") or "").strip() or None
            track_in = str(form.get("track") or "").strip() or None
            parse_mode = str(form.get("parse_mode") or "auto").strip().lower()
            if form.get("max_pages"):
                max_pages = max(1, min(40, int(str(form.get("max_pages")))))
        else:
            body = await request.json()
            filename = str(body.get("filename") or "pasted_paper.md").strip()
            if body.get("content_base64"):
                b64_raw = str(body["content_base64"]).strip()
                if "," in b64_raw and b64_raw.startswith("data:"):
                    b64_raw = b64_raw.split(",", 1)[1]
                try:
                    raw_bytes = base64.b64decode(b64_raw)
                except Exception as exc:
                    return JSONResponse({"error": f"content_base64 解码失败：{exc}"}, status_code=400)
            elif body.get("content_text") is not None:
                raw_bytes = str(body.get("content_text") or "").encode("utf-8")
            else:
                return JSONResponse({"error": "请提供 file 或 content_base64 / content_text"}, status_code=400)
            subject_in = str(body.get("subject") or "").strip() or None
            grade_in = body.get("grade") or None
            semester_in = str(body.get("semester") or "").strip() or None
            unit_hint = str(body.get("unit_hint") or "").strip()
            region_in = str(body.get("region") or "").strip() or None
            track_in = str(body.get("track") or "").strip() or None
            parse_mode = str(body.get("parse_mode") or "auto").strip().lower()
            if body.get("max_pages"):
                max_pages = max(1, min(40, int(body.get("max_pages"))))

        if not raw_bytes:
            return JSONResponse({"error": "上传文件内容为空"}, status_code=400)

        try:
            report = await _run_sync(
                paper_ingestor.ingest_bytes,
                raw_bytes,
                filename=filename,
                subject=subject_in,
                grade=grade_in,
                semester=semester_in,
                unit_hint=unit_hint,
                region=region_in,
                track=track_in,
                parse_mode=parse_mode,
                max_pages=max_pages,
            )
        except Exception as exc:
            return JSONResponse({"error": f"真题导入失败：{exc}"}, status_code=400)

        stats = await _run_sync(active_exemplar_bank.get_stats)
        return JSONResponse({"report": report.model_dump(mode="json"), "stats": stats})

    async def api_exemplars_promote(request: Request) -> JSONResponse:
        body = await request.json()
        raw_q = body.get("question")
        if not isinstance(raw_q, dict):
            return JSONResponse({"error": "请传入有效的 question 对象"}, status_code=400)
        q_obj = ExamQuestion.model_validate(raw_q)
        subject_in = str(body.get("subject") or "数学")
        g_num, sem = normalize_grade_semester(body.get("grade") or "三年级", body.get("semester") or "上册")
        ex, is_new = await _run_sync(
            active_exemplar_bank.promote_question,
            q_obj,
            subject=subject_in,
            grade_num=g_num,
            semester=sem,
            difficulty=str(body.get("difficulty") or "standard"),
            trap_type=str(body.get("trap_type") or ""),
            source_file=str(body.get("source_file") or "优质出题沉淀"),
            unit_hint=str(body.get("unit_hint") or ""),
            region=str(body.get("region") or "全国通用"),
            track=str(body.get("track") or "school_sync"),
            verify_expr=body.get("verify_expr"),
        )
        return JSONResponse({"exemplar": ex.model_dump(mode="json"), "created": is_new})

    async def api_exemplars_sync_open(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            body = {}
        raw_sources = body.get("sources")
        if isinstance(raw_sources, list) and raw_sources:
            sources = [str(s).strip() for s in raw_sources if str(s).strip() in ALL_OPEN_SOURCES]
        else:
            sources = list(ALL_OPEN_SOURCES)
        max_per = max(20, min(1500, int(body.get("max_per_source") or 600)))
        summary = await _run_sync(
            sync_open_exemplars,
            active_exemplar_bank,
            sources=sources,
            max_per_source=max_per,
        )
        stats = await _run_sync(active_exemplar_bank.get_stats)
        return JSONResponse({"summary": summary.model_dump(mode="json"), "stats": stats})

    async def api_exemplars_delete_source(request: Request) -> JSONResponse:
        source_file = (request.query_params.get("source_file") or "").strip()
        if not source_file:
            try:
                body = await request.json()
                source_file = str(body.get("source_file") or "").strip()
            except Exception:
                source_file = ""
        if not source_file:
            return JSONResponse({"error": "source_file 不能为空"}, status_code=400)
        deleted = await _run_sync(active_exemplar_bank.delete_by_source, source_file)
        return JSONResponse({"source_file": source_file, "deleted_count": deleted})

    async def api_exemplars_delete(request: Request) -> JSONResponse:
        ex_id = request.path_params["exemplar_id"].strip()
        ok = await _run_sync(active_exemplar_bank.delete_exemplar, ex_id)
        if not ok:
            return JSONResponse({"error": f"未找到母题: {ex_id}"}, status_code=404)
        return JSONResponse({"exemplar_id": ex_id, "deleted": True})

    async def api_exam_export_html(request: Request) -> Response:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        paper_dict = body.get("paper")
        paper_id = str(body.get("paper_id") or "").strip()
        paper: ExamPaper | None = None
        if isinstance(paper_dict, dict):
            paper = ExamPaper.model_validate(paper_dict)
        elif paper_id:
            paper = await _run_sync(active_store.get_exam_paper, paper_id, student_id=student_id)
        if paper is None:
            return JSONResponse({"error": "缺少有效的 paper 或 paper_id"}, status_code=400)

        raw_opts = body.get("options") if isinstance(body.get("options"), dict) else {}
        merged_opts = {
            **raw_opts,
            **{
                k: body[k]
                for k in (
                    "include_answer_key",
                    "answer_key_only",
                    "layout",
                    "workspace_size",
                    "show_binding_line",
                    "show_student_info",
                    "show_answer_lines",
                    "show_diagrams",
                    "show_knowledge_tags",
                    "duration_minutes",
                    "auto_print",
                )
                if k in body
            },
        }
        opts = ExamPrintOptions.model_validate(merged_opts)
        pitfalls = body.get("common_pitfalls") if isinstance(body.get("common_pitfalls"), dict) else {}
        html_doc = await _run_sync(
            export_exam_printable_html,
            paper,
            options=opts,
            common_pitfalls={str(k): str(v) for k, v in pitfalls.items()},
        )
        headers: dict[str, str] = {}
        if bool(body.get("download", False)):
            safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", paper.paper_id or "exam")[:48]
            headers["Content-Disposition"] = f'attachment; filename="k12_{safe_id}.html"'
        return Response(
            content=html_doc.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers=headers,
        )

    async def api_exam_grade(request: Request) -> JSONResponse:
        body = await request.json()
        paper_dict = body.get("paper")
        if not paper_dict:
            return JSONResponse({"error": "缺少 paper 对象"}, status_code=400)
        paper = ExamPaper.model_validate(paper_dict)
        if isinstance(body.get("student_answers"), dict):
            paper.student_answers = {str(k): str(v) for k, v in body["student_answers"].items()}
        paper.student_id = _resolve_student_id(request, body.get("student_id") or paper.student_id)
        auto_save = bool(body.get("auto_save", True))

        def _do_grade() -> tuple[Any, list[Any], dict[str, Any]]:
            rep = grader.grade_paper(paper, auto_save=auto_save)
            facts = memory_mgr.distill_from_grading_report(rep) if auto_save else []
            gm = (
                active_store.record_activity_xp(paper.student_id, xp=15, stars=1)
                if auto_save
                else active_store.get_gamification_profile(paper.student_id)
            )
            return rep, facts, gm

        report, new_facts, gamif = await _run_sync(_do_grade)
        return JSONResponse(
            {
                "report": report.model_dump(mode="json"),
                "markdown": report.to_markdown(),
                "distilled_facts_count": len(new_facts),
                "gamification": gamif,
            }
        )

    async def api_mistakes_list(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        favorites_only = (request.query_params.get("favorites_only") or "false").strip().lower() in ("1", "true", "yes")

        def _load_mk() -> tuple[Any, ...]:
            all_list = active_store.list_mistakes(student_id)
            return (
                all_list,
                active_store.get_due_mistakes(student_id),
                active_store.get_student_mastery(student_id),
                active_store.list_grading_reports(student_id, limit=5),
            )

        all_mistakes, due_mistakes, mastery, reports = await _run_sync(_load_mk)
        fav_count = sum(1 for m in all_mistakes if m.is_favorite)
        filtered_mistakes = [m for m in all_mistakes if m.is_favorite] if favorites_only else all_mistakes

        weak_keys = [m.knowledge_key for m in mastery if m.mastery_score < 0.85]
        weak_order = km.topological_weakness_order(weak_keys, include_missing_prereqs=True)
        return JSONResponse(
            {
                "student_id": student_id,
                "due_count": len(due_mistakes),
                "favorite_count": fav_count,
                "total_count": len(all_mistakes),
                "favorites_only": favorites_only,
                "mistakes": [m.model_dump(mode="json") for m in filtered_mistakes],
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

    async def api_mistake_favorite(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        is_favorite = bool(body.get("is_favorite", True))
        mistake_id = str(body.get("mistake_id") or "").strip()
        paper_id = str(body.get("paper_id") or "").strip()
        question_id = str(body.get("question_id") or "").strip()

        if mistake_id:
            updated = await _run_sync(active_store.set_mistake_favorite, student_id, mistake_id, is_favorite)
            if updated is None:
                return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
            return JSONResponse({"mistake": updated.model_dump(mode="json"), "is_favorite": updated.is_favorite})

        if paper_id and question_id:
            snap = body.get("question_snapshot") if isinstance(body.get("question_snapshot"), dict) else {}
            k_key = str(body.get("knowledge_key") or "").strip()
            if not k_key and isinstance(snap.get("knowledge_keys"), list) and snap["knowledge_keys"]:
                k_key = str(snap["knowledge_keys"][0])
            updated = await _run_sync(
                active_store.set_question_favorite,
                student_id=student_id,
                paper_id=paper_id,
                question_id=question_id,
                is_favorite=is_favorite,
                knowledge_key=k_key or "综合",
                mistake_type=str(body.get("mistake_type") or "concept_gap"),
                student_answer=str(body.get("student_answer") or ""),
                question_snapshot=snap,
            )
            return JSONResponse(
                {
                    "mistake": updated.model_dump(mode="json") if updated is not None else None,
                    "is_favorite": bool(updated.is_favorite) if updated is not None else False,
                }
            )

        return JSONResponse({"error": "请提供 mistake_id 或 paper_id + question_id"}, status_code=400)

    async def api_mistakes_build_paper(request: Request) -> JSONResponse:
        """根据用户收藏的错题一键生成可打印重做卷（original，0 费用）或同考点变式巩固卷（variant，Google Gemini 优先 -> 兜底）。"""
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        build_mode = str(body.get("mode") or "original").strip().lower()
        favorites_only = bool(body.get("favorites_only", True))
        raw_ids = body.get("mistake_ids")
        id_filter = {str(x).strip() for x in raw_ids if str(x).strip()} if isinstance(raw_ids, list) and raw_ids else None
        subject_filter = str(body.get("subject") or "").strip()
        grade = str(body.get("grade") or "三年级").strip()
        semester = str(body.get("semester") or "上册").strip()
        custom_title = str(body.get("title") or "").strip()

        all_mk = await _run_sync(active_store.list_mistakes, student_id, favorites_only=favorites_only)
        if id_filter:
            selected = [m for m in all_mk if m.mistake_id in id_filter]
        else:
            selected = list(all_mk)

        if subject_filter:
            want_en = _is_en_subj(subject_filter)
            filtered_by_subj = []
            for m in selected:
                snap = m.question_snapshot or {}
                snap_subj = str(snap.get("subject") or "")
                is_m_en = _is_en_subj(snap_subj) or m.knowledge_key.startswith("en_") or str(snap.get("question_type") or "") in (
                    "listening_choice",
                    "dictation",
                    "sentence_order",
                )
                if is_m_en == want_en:
                    filtered_by_subj.append(m)
            if filtered_by_subj:
                selected = filtered_by_subj

        if not selected:
            msg = (
                "还没有收藏错题哦！请先在错题本或批改报告里点击 ⭐ 收藏想要重做或打印的错题。"
                if favorites_only
                else "当前错题本为空，先去做一份试卷并批改吧！"
            )
            return JSONResponse({"error": msg, "code": "NO_FAVORITE_MISTAKES"}, status_code=400)

        if build_mode == "variant":
            # 按收藏错题考点生成同考点变式巩固卷（Google Gemini 优先 -> 兜底）
            first_mk = selected[0]
            first_snap = first_mk.question_snapshot or {}
            is_en = _is_en_subj(subject_filter or str(first_snap.get("subject") or "")) or first_mk.knowledge_key.startswith("en_")
            num_q = max(2, min(12, int(body.get("num_questions") or len(selected))))
            if is_en:
                en_bundle = await _run_sync(
                    en_qgen.generate_paper,
                    mode=EnglishQuestionGenMode.MISTAKE_VARIANT,
                    student_id=student_id,
                    grade=grade,
                    semester=semester,
                    target_mistake=first_mk,
                    count=num_q,
                )
                if custom_title:
                    en_bundle.paper.title = custom_title
                else:
                    en_bundle.paper.title = f"收藏错题同考点变式巩固卷（{en_bundle.paper.grade}英语）"
                await _run_sync(active_store.save_exam_paper, en_bundle.paper)
                return JSONResponse(
                    {
                        "subject": "英语",
                        "paper": en_bundle.paper.model_dump(mode="json"),
                        "student_paper_md": en_bundle.student_markdown,
                        "teacher_key_md": en_bundle.teacher_markdown,
                        "common_pitfalls": {},
                        "verification_audit": [a.model_dump(mode="json") for a in en_bundle.audits],
                        "rejected_out_of_syllabus": en_bundle.rejected_count,
                        "sample_answers": {},
                        "generation_source": en_bundle.generation_source,
                        "generation_provider": en_bundle.generation_provider,
                        "generation_model": en_bundle.generation_model,
                        "fallback_reason": en_bundle.fallback_reason,
                        "source_mistake_count": len(selected),
                    }
                )
            k_keys = list(dict.fromkeys(m.knowledge_key for m in selected if m.knowledge_key and not m.knowledge_key.startswith("en_")))
            bundle = await _run_sync(
                qgen.generate,
                mode=QuestionGenMode.MISTAKE_VARIANT,
                grade=grade,
                semester=semester,
                student_id=student_id,
                knowledge_keys=k_keys or None,
                mistake=first_mk,
                num_questions=num_q,
                title=custom_title or f"小学{grade}{semester}·收藏错题同考点变式巩固卷",
            )
            await _run_sync(active_store.save_exam_paper, bundle.paper)
            return JSONResponse(
                {
                    "paper": bundle.paper.model_dump(mode="json"),
                    "student_paper_md": bundle.student_paper_md,
                    "teacher_key_md": bundle.teacher_key_md,
                    "common_pitfalls": bundle.common_pitfalls,
                    "verification_audit": [a.model_dump(mode="json") for a in bundle.verification_audit],
                    "rejected_out_of_syllabus": bundle.rejected_out_of_syllabus,
                    "sample_answers": {},
                    "generation_source": bundle.generation_source,
                    "generation_provider": bundle.generation_provider,
                    "generation_model": bundle.generation_model,
                    "fallback_reason": bundle.fallback_reason,
                    "source_mistake_count": len(selected),
                }
            )

        # 默认 original：0 API 费用直接将用户收藏的错题组装为可打印/重做卷
        bundle = await _run_sync(
            build_paper_from_mistakes,
            selected,
            student_id=student_id,
            title=custom_title,
            subject=subject_filter or None,
            grade=f"小学{grade}{semester}" if grade else None,
        )
        await _run_sync(active_store.save_exam_paper, bundle.paper)
        return JSONResponse(
            {
                "subject": bundle.paper.subject,
                "paper": bundle.paper.model_dump(mode="json"),
                "student_paper_md": bundle.student_paper_md,
                "teacher_key_md": bundle.teacher_key_md,
                "common_pitfalls": bundle.common_pitfalls,
                "verification_audit": [],
                "rejected_out_of_syllabus": 0,
                "sample_answers": {},
                "generation_source": bundle.generation_source,
                "generation_provider": bundle.generation_provider,
                "generation_model": bundle.generation_model,
                "source_mistake_count": len(selected),
            }
        )

    async def api_mistake_retry_start(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        mistake_id = str(body.get("mistake_id") or "").strip()
        grade = str(body.get("grade") or "小学三年级")
        hint_level = int(body.get("hint_level") or 1)
        all_mk = await _run_sync(active_store.list_mistakes, student_id)
        mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
        if mk is None:
            return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
        card = await _run_sync(coach.start_retry, mk, hint_level=hint_level, grade=grade)
        return JSONResponse({"card": card.model_dump(mode="json"), "markdown": card.to_markdown()})

    async def api_mistake_retry_submit(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        mistake_id = str(body.get("mistake_id") or "").strip()
        retry_answer = str(body.get("retry_answer") or "")
        hint_level = int(body.get("current_hint_level") or 1)
        grade = str(body.get("grade") or "小学三年级")
        semester = str(body.get("semester") or "上册")
        all_mk = await _run_sync(active_store.list_mistakes, student_id)
        mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
        if mk is None:
            return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
        outcome = await _run_sync(coach.submit_retry, mk, retry_answer, current_hint_level=hint_level, grade=grade)
        variant = (
            await _run_sync(coach.generate_variant, outcome.mistake, grade=grade, semester=semester)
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
        student_id = _resolve_student_id(request, body.get("student_id"))
        mistake_id = str(body.get("mistake_id") or "").strip()
        variant_dict = body.get("variant_question")
        student_answer = str(body.get("student_answer") or "")
        grade = str(body.get("grade") or "小学三年级")
        if not variant_dict:
            return JSONResponse({"error": "缺少 variant_question"}, status_code=400)
        variant_q = ExamQuestion.model_validate(variant_dict)
        all_mk = await _run_sync(active_store.list_mistakes, student_id)
        mk = next((m for m in all_mk if m.mistake_id == mistake_id), None)
        if mk is None:
            return JSONResponse({"error": f"未找到错题: {mistake_id}"}, status_code=404)
        result = await _run_sync(coach.verify_variant, mk, variant_q, student_answer, grade=grade)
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
        if mode == "deep_dive":
            rep = await _run_sync(expander.deep_dive, topic, grade=grade, semester=semester, subject=subject)
        else:
            rep = await _run_sync(expander.expand, topic, direction=direction, grade=grade, semester=semester, subject=subject)
        return JSONResponse({"report": rep.model_dump(mode="json"), "markdown": rep.to_markdown()})

    async def api_plan_generate(request: Request) -> JSONResponse:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = _resolve_student_id(request, body.get("student_id"))
        horizon_days = int(body.get("horizon_days") or 7)
        daily_minutes = int(body.get("daily_minutes") or 25)
        grade = str(body.get("grade") or "小学三年级")
        semester = str(body.get("semester") or "上册")
        plan = await _run_sync(
            planner.generate_plan,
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
        asset = await _run_sync(active_tts.synthesize, text, voice=voice, rate=rate, fmt=fmt, repeat=repeat)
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
        bundle = await _run_sync(active_tts.synthesize_dialogue, turns, rate=rate, merge_wav=merge_wav)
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
        found = await _run_sync(active_tts.get_cached_audio_path, cache_key)
        if found is None:
            return JSONResponse({"error": f"未找到音频缓存: {cache_key}"}, status_code=404)
        file_path, ext = found
        raw = await _run_sync(file_path.read_bytes)
        return Response(
            content=raw,
            media_type=mime_type_for_format(ext),
            headers={
                "Cache-Control": "public, max-age=86400",
                "Accept-Ranges": "bytes",
            },
        )

    async def api_audio_stats(_request: Request) -> JSONResponse:
        stats = await _run_sync(active_tts.get_stats)
        return JSONResponse(stats.model_dump(mode="json"))

    async def api_audio_sync(_request: Request) -> JSONResponse:
        rep = await _run_sync(active_tts.sync_remote)
        return JSONResponse(rep.model_dump(mode="json"))

    async def api_vocab_seed(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        grade = str(body.get("grade") or "三年级")
        semester = str(body.get("semester") or "上册")
        unit_hint = str(body.get("unit_hint") or "Unit 1")
        recs = await _run_sync(
            vocab_trainer.seed_unit_vocab,
            student_id=student_id,
            grade=grade,
            semester=semester,
            unit_hint=unit_hint,
        )
        return JSONResponse({"count": len(recs), "words": [r.model_dump(mode="json") for r in recs]})

    async def api_vocab_due(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        limit = int(request.query_params.get("limit") or 8)
        synth = (request.query_params.get("synthesize_audio") or "false").lower() == "true"
        mode = (request.query_params.get("mode") or "dictation").strip()
        items = await _run_sync(
            vocab_trainer.build_due_dictation_pack,
            student_id=student_id,
            limit=limit,
            synthesize_audio=synth,
            mode=mode,
        )
        gamif = await _run_sync(active_store.get_gamification_profile, student_id)
        return JSONResponse(
            {
                "student_id": student_id,
                "mode": mode,
                "count": len(items),
                "gamification": gamif,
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
        student_id = _resolve_student_id(request, body.get("student_id"))
        word = str(body.get("word") or "").strip()
        student_spelling = str(body.get("student_spelling") or "")
        if not word:
            return JSONResponse({"error": "word 不能为空"}, status_code=400)
        raw_quality = body.get("quality")
        quality_val = int(raw_quality) if raw_quality is not None else None
        out = await _run_sync(
            vocab_trainer.submit_dictation_attempt,
            student_id=student_id,
            word=word,
            student_spelling=student_spelling,
            meaning_cn=str(body.get("meaning_cn") or ""),
            unit_key=str(body.get("unit_key") or ""),
            quiz_mode=str(body.get("quiz_mode") or "dictation"),
            quality=quality_val,
        )
        return JSONResponse(out.model_dump(mode="json"))

    async def api_english_memory_kit(request: Request) -> JSONResponse:
        raw_keys = (request.query_params.get("knowledge_keys") or "").strip()
        raw_words = (request.query_params.get("words") or "").strip()
        keys = [k.strip() for k in raw_keys.split(",") if k.strip()] if raw_keys else None
        words = [w.strip() for w in raw_words.split(",") if w.strip()] if raw_words else None
        payload = get_english_memory_kit(knowledge_keys=keys, words=words)
        return JSONResponse(payload)

    async def api_english_reader_story(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        raw_words = body.get("custom_words")
        custom_words = [str(w) for w in raw_words] if isinstance(raw_words, list) else None
        pack = await _run_sync(
            vocab_trainer.generate_graded_story,
            student_id=student_id,
            grade=body.get("grade") or 3,
            semester=str(body.get("semester") or "上册"),
            unit_hint=str(body.get("unit_hint") or ""),
            custom_words=custom_words,
            max_sentences=int(body.get("max_sentences") or 5),
        )
        return JSONResponse(pack.model_dump(mode="json"))

    async def api_english_reader_lookup(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        word = (request.query_params.get("word") or "").strip()
        if not word:
            return JSONResponse({"error": "word 不能为空"}, status_code=400)
        info = await _run_sync(
            vocab_trainer.lookup_story_word,
            student_id=student_id,
            word=word,
            meaning_cn=(request.query_params.get("meaning_cn") or "").strip(),
        )
        return JSONResponse(info.model_dump(mode="json"))

    async def api_vocab_quick_add(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        word = str(body.get("word") or "").strip()
        if not word:
            return JSONResponse({"error": "word 不能为空"}, status_code=400)
        rec = await _run_sync(
            vocab_trainer.quick_add_word,
            student_id=student_id,
            word=word,
            meaning_cn=str(body.get("meaning_cn") or ""),
            unit_key=str(body.get("unit_key") or "graded_reader"),
        )
        return JSONResponse({"record": rec.model_dump(mode="json")})

    # ------------------------------------------------------------------
    # 第一梯队 + 第二梯队新增 API：L2 画像 / 拍照批改 / 随时问老师 / 互动实验 / 口语陪练 / 费曼课堂
    # ------------------------------------------------------------------
    async def api_memory_facts_list(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        category = (request.query_params.get("category") or "").strip() or None
        facts = await _run_sync(memory_mgr.list_facts, student_id, category=category, limit=30)
        return JSONResponse(
            {
                "student_id": student_id,
                "count": len(facts),
                "facts": [f.model_dump(mode="json") for f in facts],
            }
        )

    async def api_memory_facts_upsert(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        category = str(body.get("category") or "preference").strip()
        fact_key = str(body.get("fact_key") or f"custom_{len(str(body.get('fact_value') or ''))}").strip()
        fact_value = str(body.get("fact_value") or "").strip()
        if not fact_value:
            return JSONResponse({"error": "fact_value 不能为空"}, status_code=400)
        fact = await _run_sync(
            memory_mgr.upsert_fact,
            student_id,
            category=category,
            fact_key=fact_key,
            fact_value=fact_value,
            confidence=float(body.get("confidence", 0.92)),
            source=str(body.get("source") or "manual"),
        )
        return JSONResponse({"fact": fact.model_dump(mode="json")})

    async def api_memory_facts_delete(request: Request) -> JSONResponse:
        fact_id = request.path_params["fact_id"].strip()
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        deleted = await _run_sync(memory_mgr.delete_fact, student_id, fact_id)
        return JSONResponse({"deleted": deleted, "fact_id": fact_id})

    async def api_student_gamification(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        profile = await _run_sync(active_store.get_gamification_profile, student_id)
        return JSONResponse(profile)

    async def api_tutor_ask(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        question = str(body.get("question") or "").strip()
        image_data = str(body.get("image_data") or "")
        if not question and not image_data:
            return JSONResponse({"error": "请输入问题或上传题目图片"}, status_code=400)
        reply = await _run_sync(
            ask_tutor_svc.ask,
            student_id=student_id,
            question=question,
            subject=str(body.get("subject") or "数学"),
            grade=str(body.get("grade") or "三年级"),
            semester=str(body.get("semester") or "上册"),
            session_id=str(body.get("session_id") or "default"),
            page_context=body.get("page_context") if isinstance(body.get("page_context"), dict) else {},
            image_data=image_data,
            mime_type=str(body.get("mime_type") or "image/jpeg"),
        )
        return JSONResponse(reply.model_dump(mode="json"))

    async def api_tutor_history(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        session_id = (request.query_params.get("session_id") or "default").strip()
        if request.method == "DELETE":
            deleted = await _run_sync(active_store.clear_chat_messages, student_id, session_id=session_id)
            return JSONResponse({"cleared": deleted})
        msgs = await _run_sync(active_store.list_chat_messages, student_id, session_id=session_id, limit=40)
        facts = await _run_sync(memory_mgr.list_facts, student_id, limit=12)
        return JSONResponse(
            {
                "student_id": student_id,
                "session_id": session_id,
                "messages": msgs,
                "facts": [f.model_dump(mode="json") for f in facts],
            }
        )

    async def _resolve_reference_paper(body: dict[str, Any], student_id: str) -> ExamPaper | None:
        raw_ref = body.get("reference_paper")
        if isinstance(raw_ref, dict):
            try:
                return ExamPaper.model_validate(raw_ref)
            except Exception:
                return None
        ref_id = str(body.get("reference_paper_id") or "").strip()
        if ref_id:
            return await _run_sync(active_store.get_exam_paper, ref_id, student_id=student_id)
        return None

    async def api_exam_photo_recognize(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        ref_paper = await _resolve_reference_paper(body, student_id)
        rec = await _run_sync(
            photo_grader.recognize_photo,
            student_id=student_id,
            subject=str(body.get("subject") or (ref_paper.subject if ref_paper else "数学")),
            grade=str(body.get("grade") or (ref_paper.grade if ref_paper else "小学三年级上册")),
            image_data=str(body.get("image_data") or ""),
            mime_type=str(body.get("mime_type") or "image/jpeg"),
            ocr_hint_text=str(body.get("ocr_hint_text") or ""),
            paper_title=str(body.get("paper_title") or ""),
            reference_paper=ref_paper,
        )
        return JSONResponse(rec.model_dump(mode="json"))

    async def api_exam_photo_grade(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        ref_paper = await _resolve_reference_paper(body, student_id)
        outcome = await _run_sync(
            photo_grader.recognize_and_grade,
            student_id=student_id,
            subject=str(body.get("subject") or (ref_paper.subject if ref_paper else "数学")),
            grade=str(body.get("grade") or (ref_paper.grade if ref_paper else "小学三年级上册")),
            image_data=str(body.get("image_data") or ""),
            mime_type=str(body.get("mime_type") or "image/jpeg"),
            ocr_hint_text=str(body.get("ocr_hint_text") or ""),
            paper_title=str(body.get("paper_title") or ""),
            reference_paper=ref_paper,
            auto_save=bool(body.get("auto_save", True)),
        )
        return JSONResponse(
            {
                "recognition": outcome.recognition.model_dump(mode="json"),
                "report": outcome.report.model_dump(mode="json"),
                "markdown": outcome.report.to_markdown(),
                "new_facts_count": outcome.new_facts_count,
            }
        )

    async def api_labs_list(_request: Request) -> JSONResponse:
        labs = await _run_sync(lab_service.list_available_labs)
        return JSONResponse({"count": len(labs), "labs": labs})

    async def api_lab_get(request: Request) -> Response:
        knowledge_key = request.path_params["knowledge_key"].strip()
        topic_title = (request.query_params.get("title") or "").strip()
        grade = (request.query_params.get("grade") or "小学数学").strip()
        fmt = (request.query_params.get("format") or "json").strip().lower()
        art = await _run_sync(lab_service.get_lab, knowledge_key, topic_title=topic_title, grade=grade)
        if fmt == "html":
            return HTMLResponse(content=art.html)
        return JSONResponse(art.model_dump(mode="json"))

    async def api_lab_generate(request: Request) -> JSONResponse:
        body = await request.json()
        knowledge_key = str(body.get("knowledge_key") or "").strip()
        if not knowledge_key:
            return JSONResponse({"error": "knowledge_key 不能为空"}, status_code=400)
        art = await _run_sync(
            lab_service.generate_lab,
            knowledge_key,
            topic_title=str(body.get("title") or ""),
            grade=str(body.get("grade") or "小学数学"),
            verify_exprs=list(body.get("verify_exprs") or []),
            force=bool(body.get("force", False)),
        )
        return JSONResponse(art.model_dump(mode="json"))

    async def api_speaking_evaluate(request: Request) -> JSONResponse:
        body = await request.json()
        target_text = str(body.get("target_text") or "").strip()
        if not target_text:
            return JSONResponse({"error": "target_text 不能为空"}, status_code=400)
        student_id = _resolve_student_id(request, body.get("student_id"))
        rep = await _run_sync(
            speaking_coach.evaluate_speaking,
            student_id=student_id,
            target_text=target_text,
            spoken_text=str(body.get("spoken_text") or ""),
            audio_base64=str(body.get("audio_base64") or ""),
            audio_format=str(body.get("audio_format") or "wav"),
            unit_key=str(body.get("unit_key") or ""),
        )
        return JSONResponse(rep.model_dump(mode="json"))

    async def api_speaking_history(request: Request) -> JSONResponse:
        student_id = _resolve_student_id(request, request.query_params.get("student_id"))
        recs = await _run_sync(active_store.list_speaking_records, student_id, limit=20)
        return JSONResponse({"student_id": student_id, "count": len(recs), "records": recs})

    async def api_roleplay_scenarios(_request: Request) -> JSONResponse:
        return JSONResponse({"scenarios": speaking_coach.list_scenarios()})

    async def api_roleplay_start(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        turn = await _run_sync(
            speaking_coach.start_roleplay,
            student_id=student_id,
            scenario_id=str(body.get("scenario_id") or "hello_friends"),
            grade=body.get("grade") or 3,
            semester=str(body.get("semester") or "上册"),
            unit_hint=str(body.get("unit_hint") or ""),
            synthesize_audio=bool(body.get("synthesize_audio", False)),
        )
        data = turn.model_dump(mode="json")
        data["audio_url"] = f"/api/audio/{turn.audio_cache_key}" if turn.audio_cache_key else ""
        return JSONResponse(data)

    async def api_roleplay_turn(request: Request) -> JSONResponse:
        body = await request.json()
        student_reply = str(body.get("student_reply") or "").strip()
        audio_base64 = str(body.get("audio_base64") or "").strip()
        if not student_reply and not audio_base64:
            return JSONResponse({"error": "student_reply 与 audio_base64 不能同时为空"}, status_code=400)
        student_id = _resolve_student_id(request, body.get("student_id"))
        turn = await _run_sync(
            speaking_coach.submit_roleplay_turn,
            session_id=str(body.get("session_id") or "").strip(),
            student_id=student_id,
            student_reply=student_reply,
            audio_base64=audio_base64,
            audio_format=str(body.get("audio_format") or "webm"),
            scenario_id=str(body.get("scenario_id") or "hello_friends"),
            synthesize_audio=bool(body.get("synthesize_audio", False)),
        )
        data = turn.model_dump(mode="json")
        data["audio_url"] = f"/api/audio/{turn.audio_cache_key}" if turn.audio_cache_key else ""
        return JSONResponse(data)

    async def api_classroom_start(request: Request) -> JSONResponse:
        body = await request.json()
        student_id = _resolve_student_id(request, body.get("student_id"))
        res = await _run_sync(
            classroom_svc.start_classroom,
            student_id=student_id,
            subject=str(body.get("subject") or "数学"),
            grade=body.get("grade") or 3,
            semester=str(body.get("semester") or "上册"),
            lesson_id=str(body.get("lesson_id") or "").strip() or None,
            synthesize_audio=bool(body.get("synthesize_audio", False)),
        )
        data = res.model_dump(mode="json")
        for m in data["messages"]:
            m["audio_url"] = f"/api/audio/{m['audio_cache_key']}" if m.get("audio_cache_key") else ""
        return JSONResponse(data)

    async def api_classroom_turn(request: Request) -> JSONResponse:
        body = await request.json()
        session_id = str(body.get("session_id") or "").strip()
        explanation = str(body.get("explanation") or "").strip()
        audio_base64 = str(body.get("audio_base64") or "").strip()
        if not session_id or (not explanation and not audio_base64):
            return JSONResponse({"error": "session_id 不能为空，且需提供文字或语音讲解"}, status_code=400)
        student_id = _resolve_student_id(request, body.get("student_id"))
        try:
            res = await _run_sync(
                classroom_svc.submit_student_explanation,
                session_id=session_id,
                student_id=student_id,
                explanation=explanation,
                audio_base64=audio_base64,
                audio_format=str(body.get("audio_format") or "webm"),
                synthesize_audio=bool(body.get("synthesize_audio", False)),
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        data = res.model_dump(mode="json")
        for m in data["messages"]:
            m["audio_url"] = f"/api/audio/{m['audio_cache_key']}" if m.get("audio_cache_key") else ""
        return JSONResponse(data)

    async def api_lesson_export_pptx(request: Request) -> Response:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = _resolve_student_id(request, body.get("student_id"))
        grade = body.get("grade") or 3
        semester = str(body.get("semester") or "上册")
        lesson_id = str(body.get("lesson_id") or "").strip() or None

        def _build_pptx() -> bytes:
            if _is_en_subj(subject):
                pack = en_tutor.teach_lesson(
                    student_id=student_id,
                    lesson_or_id=lesson_id,
                    grade=grade,
                    semester=semester,
                    synthesize_audio=False,
                )
                title = f"{pack.lesson.unit_title} · {pack.lesson.section_title}"
                core_pts = [f"{w.word}（{w.meaning_cn}）：{w.example_sentence}" for w in pack.step2_word_cards[:6]]
                return export_lesson_pptx(
                    title=title,
                    subject="英语",
                    grade_label=f"{pack.lesson.grade}{pack.lesson.semester}",
                    core_points=core_pts,
                    misconception=pack.mistake_case,
                    correct_fix=pack.mistake_fix,
                    quiz_prompts=[q.prompt for q in pack.step5_micro_quiz[:4]],
                    memory_chant=pack.memory_chant,
                    markdown_body=pack.to_markdown(show_answers=False),
                )
            pack = tutor.teach_lesson(
                student_id=student_id,
                lesson_id=lesson_id,
                grade=grade,
                semester=semester,
            )
            title = f"{pack.lesson.unit_title} · {pack.lesson.section_title}"
            core_pts = [f"{c.title}：{c.summary}" for c in pack.core_points[:6]]
            return export_lesson_pptx(
                title=title,
                subject="数学",
                grade_label=f"{pack.lesson.grade}{pack.lesson.semester}",
                core_points=core_pts,
                misconception=pack.mistake_case,
                correct_fix=pack.mistake_fix,
                quiz_prompts=[q.question for q in pack.step4_micro_quiz[:4]],
                memory_chant=pack.step5_memory_chant,
                markdown_body=pack.to_markdown(show_answers=False),
            )

        pptx_bytes = await _run_sync(_build_pptx)
        return Response(
            content=pptx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": 'attachment; filename="k12_lesson_slides.pptx"'},
        )

    async def api_lesson_export_html(request: Request) -> Response:
        body = await request.json()
        subject = str(body.get("subject") or "数学")
        student_id = _resolve_student_id(request, body.get("student_id"))
        grade = body.get("grade") or 3
        semester = str(body.get("semester") or "上册")
        lesson_id = str(body.get("lesson_id") or "").strip() or None

        def _build_export() -> str:
            if _is_en_subj(subject):
                pack = en_tutor.teach_lesson(
                    student_id=student_id,
                    lesson_or_id=lesson_id,
                    grade=grade,
                    semester=semester,
                    synthesize_audio=False,
                )
                title = f"{pack.lesson.unit_title} · {pack.lesson.section_title}"
                return export_lesson_standalone_html(
                    title=title,
                    subject="英语",
                    grade_label=f"{pack.lesson.grade}{pack.lesson.semester}",
                    markdown_body=pack.to_markdown(show_answers=True),
                    memory_chant=pack.memory_chant,
                )
            pack = tutor.teach_lesson(
                student_id=student_id,
                lesson_id=lesson_id,
                grade=grade,
                semester=semester,
            )
            title = f"{pack.lesson.unit_title} · {pack.lesson.section_title}"
            lab_html = ""
            if pack.lesson.knowledge_keys:
                lab_art = lab_service.get_lab(pack.lesson.knowledge_keys[0], topic_title=title)
                lab_html = lab_art.html
            return export_lesson_standalone_html(
                title=title,
                subject="数学",
                grade_label=f"{pack.lesson.grade}{pack.lesson.semester}",
                markdown_body=pack.to_markdown(show_answers=True),
                memory_chant=pack.step5_memory_chant,
                lab_html=lab_html,
            )

        html_doc = await _run_sync(_build_export)
        return Response(
            content=html_doc.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="k12_lesson_courseware.html"'},
        )

    # ------------------------------------------------------------------
    # 生产级运维、观测与鉴权接口（/api/health · /api/llm/stats · /api/auth/*）
    # ------------------------------------------------------------------
    async def api_health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "deploy_region": sec_cfg.deploy_region,
                "auth_enabled": sec_cfg.auth_enabled,
                "allow_textbook_pages": sec_cfg.allow_textbook_pages,
                "enable_video_export": sec_cfg.enable_video_export,
            }
        )

    async def api_llm_stats(request: Request) -> JSONResponse:
        user = getattr(request.state, "user", None)
        subject_key = (
            f"user:{user['user_id']}"
            if isinstance(user, dict)
            else f"ip:{request.client.host if request.client else 'local'}"
        )
        llm_stats = resolved_llm.get_stats() if isinstance(resolved_llm, FallbackK12LLM) else {"mode": llm_label}
        exam_llm_stats = (
            resolved_exam_llm.get_stats()
            if isinstance(resolved_exam_llm, FallbackK12LLM)
            else {"mode": exam_llm_label}
        )
        quota_today = await _run_sync(active_store.get_daily_quota_summary, subject_key)
        return JSONResponse(
            {
                "llm_mode": llm_label,
                "exam_llm_mode": exam_llm_label,
                "deploy_region": sec_cfg.deploy_region,
                "llm_stats": llm_stats,
                "exam_llm_stats": exam_llm_stats,
                "quota_today": quota_today,
                "quota_limits": {
                    "llm": sec_cfg.quota_llm_daily,
                    "photo": sec_cfg.quota_photo_daily,
                    "tts": sec_cfg.quota_tts_daily,
                    "video": sec_cfg.quota_video_daily,
                },
            }
        )

    async def api_auth_me(request: Request) -> JSONResponse:
        user = getattr(request.state, "user", None)
        auth_token = str(getattr(request.state, "auth_token", "") or "")
        if active_ext_auth is not None and auth_token and isinstance(user, dict) and user.get("source") == "fe_server":
            fresh = await _run_sync(active_ext_auth.fetch_profile, auth_token)
            if fresh is not None:
                user = fresh
        subject_key = (
            f"user:{user['user_id']}"
            if isinstance(user, dict)
            else f"ip:{request.client.host if request.client else 'local'}"
        )
        quota_today = await _run_sync(active_store.get_daily_quota_summary, subject_key)
        return JSONResponse(
            {
                "auth_enabled": sec_cfg.auth_enabled,
                "auth_provider": auth_provider,
                "authenticated": user is not None,
                "invite_required": bool(sec_cfg.invite_codes),
                "user": user,
                "quota_today": quota_today,
                "quota_limits": {
                    "llm": sec_cfg.quota_llm_daily,
                    "photo": sec_cfg.quota_photo_daily,
                    "tts": sec_cfg.quota_tts_daily,
                    "video": sec_cfg.quota_video_daily,
                },
            }
        )

    async def api_auth_register(request: Request) -> JSONResponse:
        body = await request.json()
        username = str(body.get("username") or "")
        password = str(body.get("password") or "")
        display_name = str(body.get("display_name") or "")
        invite_code = str(body.get("invite_code") or "")
        if active_ext_auth is not None:
            if sec_cfg.invite_codes and invite_code.strip() not in sec_cfg.invite_codes:
                return JSONResponse({"error": "邀请码无效或已过期，请向管理员获取内测邀请码"}, status_code=403)
            try:
                user, token = await _run_sync(
                    active_ext_auth.register,
                    username=username,
                    password=password,
                    display_name=display_name,
                    invite_code=invite_code,
                )
            except ExternalAuthError as exc:
                return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        else:
            try:
                user = await _run_sync(
                    auth_mgr.register,
                    username=username,
                    password=password,
                    display_name=display_name,
                    invite_code=invite_code,
                )
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            token = auth_mgr.issue_token(user)
        resp = JSONResponse({"user": user, "token": token, "auth_provider": auth_provider})
        resp.set_cookie(
            SESSION_COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            max_age=sec_cfg.token_ttl_seconds,
            path="/",
        )
        return resp

    async def api_auth_login(request: Request) -> JSONResponse:
        body = await request.json()
        username = str(body.get("username") or "")
        password = str(body.get("password") or "")
        if active_ext_auth is not None:
            try:
                user, token = await _run_sync(active_ext_auth.login, username, password)
            except ExternalAuthError as exc:
                return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        else:
            user = await _run_sync(auth_mgr.authenticate, username, password)
            if user is None:
                return JSONResponse({"error": "用户名或密码错误"}, status_code=401)
            token = auth_mgr.issue_token(user)
        resp = JSONResponse({"user": user, "token": token, "auth_provider": auth_provider})
        resp.set_cookie(
            SESSION_COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            max_age=sec_cfg.token_ttl_seconds,
            path="/",
        )
        return resp

    async def api_auth_logout(request: Request) -> JSONResponse:
        auth_token = str(getattr(request.state, "auth_token", "") or "")
        if active_ext_auth is not None and auth_token:
            await _run_sync(active_ext_auth.logout, auth_token)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
        return resp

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
        data = check_export_prerequisites().model_dump(mode="json")
        data["enabled_by_server"] = sec_cfg.enable_video_export
        if not sec_cfg.enable_video_export:
            data["ready"] = False
        return JSONResponse(data)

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
        if not sec_cfg.enable_video_export:
            return JSONResponse(
                {
                    "error": "当前轻量服务器已关闭 MP4 离线导出以节省内存，请直接使用网页互动剧场 0 秒播放",
                    "code": "VIDEO_EXPORT_DISABLED",
                },
                status_code=403,
            )
        body = await request.json()
        quality = str(body.get("quality") or "1080p")
        overwrite = bool(body.get("overwrite", False))
        backup_to_feishu = bool(body.get("backup_to_feishu", False))
        sync_mode = bool(body.get("sync", False))
        student_id = _resolve_student_id(request, body.get("student_id"))

        sb = await _run_sync(_build_storyboard_from_body, body)

        if sync_mode:
            try:
                res = await _run_sync(
                    active_video_exporter.export_mp4,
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

        # 异步后台任务（供 Web UI 进度轮询，不阻塞请求，并同步落盘至 runtime_sessions 防重启丢状态）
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
        init_snap = {
            "job_id": job_id,
            "status": "running",
            "current_frame": 0,
            "total_frames": 0,
            "message": "正在准备渲染环境...",
            "result": None,
            "error": "",
        }
        with video_jobs_lock:
            video_jobs[job_id] = dict(init_snap)
        active_store.save_runtime_session(job_id, "video_job", student_id, init_snap)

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
                    final_snap = dict(video_jobs[job_id])
                active_store.save_runtime_session(job_id, "video_job", student_id, final_snap)
            except Exception as exc:
                with video_jobs_lock:
                    video_jobs[job_id]["status"] = "error"
                    video_jobs[job_id]["error"] = str(exc)
                    video_jobs[job_id]["message"] = f"❌ 导出失败：{exc}"
                    err_snap = dict(video_jobs[job_id])
                active_store.save_runtime_session(job_id, "video_job", student_id, err_snap)

        threading.Thread(target=_worker, daemon=True, name=f"k12_{job_id}").start()
        return JSONResponse({"job_id": job_id, "status": "running"}, status_code=202)

    async def api_video_job_status(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"].strip()
        with video_jobs_lock:
            job = video_jobs.get(job_id)
        if job is None:
            job = await _run_sync(active_store.load_runtime_session, job_id, session_type="video_job")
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

    routes: list[Route | Mount] = [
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
        Route("/api/exam/export_html", api_exam_export_html, methods=["POST"]),
        Route("/api/exam/grade", api_exam_grade, methods=["POST"]),
        Route("/api/exemplars/stats", api_exemplars_stats, methods=["GET"]),
        Route("/api/exemplars", api_exemplars_list, methods=["GET"]),
        Route("/api/exemplars/import", api_exemplars_import, methods=["POST"]),
        Route("/api/exemplars/promote", api_exemplars_promote, methods=["POST"]),
        Route("/api/exemplars/sync_open", api_exemplars_sync_open, methods=["POST"]),
        Route("/api/exemplars/source", api_exemplars_delete_source, methods=["DELETE"]),
        Route("/api/exemplars/{exemplar_id}", api_exemplars_delete, methods=["DELETE"]),
        Route("/api/mistakes", api_mistakes_list, methods=["GET"]),
        Route("/api/mistakes/favorite", api_mistake_favorite, methods=["POST"]),
        Route("/api/mistakes/build_paper", api_mistakes_build_paper, methods=["POST"]),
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
        Route("/api/english/vocab/quick_add", api_vocab_quick_add, methods=["POST"]),
        Route("/api/english/reader/story", api_english_reader_story, methods=["POST"]),
        Route("/api/english/reader/lookup", api_english_reader_lookup, methods=["GET"]),
        Route("/api/english/memory_kit", api_english_memory_kit, methods=["GET"]),
        # 第一梯队 + 第二梯队新增路由
        Route("/api/memory/facts", api_memory_facts_list, methods=["GET"]),
        Route("/api/memory/facts", api_memory_facts_upsert, methods=["POST"]),
        Route("/api/memory/facts/{fact_id}", api_memory_facts_delete, methods=["DELETE"]),
        Route("/api/student/gamification", api_student_gamification, methods=["GET"]),
        Route("/api/tutor/ask", api_tutor_ask, methods=["POST"]),
        Route("/api/tutor/history", api_tutor_history, methods=["GET", "DELETE"]),
        Route("/api/exam/photo/recognize", api_exam_photo_recognize, methods=["POST"]),
        Route("/api/exam/photo/grade", api_exam_photo_grade, methods=["POST"]),
        Route("/api/labs", api_labs_list, methods=["GET"]),
        Route("/api/lab/generate", api_lab_generate, methods=["POST"]),
        Route("/api/lab/{knowledge_key:path}", api_lab_get, methods=["GET"]),
        Route("/api/english/speaking/evaluate", api_speaking_evaluate, methods=["POST"]),
        Route("/api/english/speaking/history", api_speaking_history, methods=["GET"]),
        Route("/api/english/roleplay/scenarios", api_roleplay_scenarios, methods=["GET"]),
        Route("/api/english/roleplay/start", api_roleplay_start, methods=["POST"]),
        Route("/api/english/roleplay/turn", api_roleplay_turn, methods=["POST"]),
        Route("/api/classroom/start", api_classroom_start, methods=["POST"]),
        Route("/api/classroom/turn", api_classroom_turn, methods=["POST"]),
        Route("/api/lesson/export_html", api_lesson_export_html, methods=["POST"]),
        Route("/api/lesson/export_pptx", api_lesson_export_pptx, methods=["POST"]),
        # 生产级运维、观测与鉴权路由
        Route("/api/health", api_health, methods=["GET"]),
        Route("/api/llm/stats", api_llm_stats, methods=["GET"]),
        Route("/api/auth/me", api_auth_me, methods=["GET"]),
        Route("/api/auth/register", api_auth_register, methods=["POST"]),
        Route("/api/auth/login", api_auth_login, methods=["POST"]),
        Route("/api/auth/logout", api_auth_logout, methods=["POST"]),
    ]

    if resolved_frontend_dist is not None:
        assets_dir = resolved_frontend_dist / "assets"
        if assets_dir.is_dir():
            routes.append(Mount("/assets", app=StaticFiles(directory=str(assets_dir)), name="frontend_assets"))
        routes.append(Route("/{full_path:path}", spa_fallback, methods=["GET"]))

    allow_all_cors = sec_cfg.cors_origins == ("*",)
    middleware = [
        Middleware(
            CORSMiddleware,
            allow_origins=list(sec_cfg.cors_origins),
            allow_credentials=not allow_all_cors,
            allow_methods=["*"],
            allow_headers=["*"],
        ),
        Middleware(_BodySizeLimitMiddleware, max_body_bytes=sec_cfg.max_body_bytes),
        Middleware(
            _AuthAndQuotaMiddleware,
            auth_mgr=auth_mgr,
            store=active_store,
            config=sec_cfg,
            external_auth_client=active_ext_auth,
        ),
    ]

    return Starlette(debug=False, routes=routes, middleware=middleware, lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 k12_tutor 局域网演示网页（Starlette + Uvicorn）")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0 允许局域网访问）")
    parser.add_argument("--port", type=int, default=8090, help="监听端口（默认 8090）")
    parser.add_argument("--kb-dir", default=str(DEFAULT_K12_KB_DIR), help="教材双库目录（默认 data/k12_kb_data）")
    parser.add_argument("--study-db", default=str(DEFAULT_STUDY_DB_PATH), help="学习档案库路径（默认 data/k12_study.db）")
    parser.add_argument(
        "--frontend-dist",
        default="",
        help="React + Vite 前端构建产物 dist 目录（默认自动探测 frontend/k12-tutor-web/dist）",
    )
    parser.add_argument(
        "--legacy-ui",
        action="store_true",
        help="强制使用旧版单文件 web_ui.html 界面",
    )
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="启用 .env 中的真实大模型（默认离线确定性模式，0 API 费用秒级响应）",
    )
    parser.add_argument(
        "--use-tts",
        action="store_true",
        help="启用 .env 中的真实 TTS 语音合成（默认离线模式，前端自动支持浏览器朗读）",
    )
    parser.add_argument(
        "--auth",
        action="store_true",
        help="开启公网登录鉴权与账号隔离（等价于环境变量 K12_AUTH_ENABLED=true）",
    )
    parser.add_argument(
        "--no-textbook-pages",
        action="store_true",
        help="关闭人教版 PDF 原页预览接口（公网版权合规模式，等价于 K12_ALLOW_TEXTBOOK_PAGES=false）",
    )
    parser.add_argument(
        "--no-video-export",
        action="store_true",
        help="关闭 MP4 离线导出以节省轻量服务器内存（等价于 K12_ENABLE_VIDEO_EXPORT=false）",
    )
    parser.add_argument(
        "--region",
        choices=("global", "cn"),
        default="",
        help="部署区域线路：cn（国内服务器，百炼主力且跳过不通的 Gemini）或 global（海外服务器，Gemini 优先）",
    )
    parser.add_argument(
        "--external-auth-url",
        default="",
        help="对接 fe/server 统一账号中心地址（如 http://127.0.0.1:3000，等价于 K12_EXTERNAL_AUTH_URL）",
    )
    parser.add_argument(
        "--external-jwt-secret",
        default="",
        help="与 fe/server 一致的 JWT_SECRET（等价于 K12_EXTERNAL_JWT_SECRET，用于本地零延迟验签）",
    )
    args = parser.parse_args()

    if args.region:
        os.environ["K12_DEPLOY_REGION"] = args.region
    sec_cfg = K12SecurityConfig.from_env(
        auth_enabled=True if args.auth else None,
        allow_textbook_pages=False if args.no_textbook_pages else None,
        enable_video_export=False if args.no_video_export else None,
        external_auth_url=args.external_auth_url or None,
        external_jwt_secret=args.external_jwt_secret or None,
    )

    resolved_dist: Path | None = None
    if not args.legacy_ui:
        cand = Path(args.frontend_dist) if args.frontend_dist else DEFAULT_FRONTEND_DIST_DIR
        if (cand / "index.html").is_file():
            resolved_dist = cand.resolve()

    lan_ip = detect_lan_ip() if args.host in ("0.0.0.0", "::", "") else args.host
    print("=" * 64)
    print("🎓 k12_tutor 中小学智能学习辅导系统 · Web 服务已启动")
    print(f"   本机访问：http://127.0.0.1:{args.port}")
    print(f"   局域网直连：http://{lan_ip}:{args.port}")
    print(
        f"   部署模式：region={sec_cfg.deploy_region} | 鉴权={'已开启' if sec_cfg.auth_enabled else '关闭(本地模式)'} "
        f"| 账号源={sec_cfg.auth_provider}{(' (' + sec_cfg.external_auth_url + ')') if sec_cfg.external_auth_url else ''} "
        f"| 课本原页={'开启' if sec_cfg.allow_textbook_pages else '关闭(版权合规)'} "
        f"| MP4导出={'开启' if sec_cfg.enable_video_export else '关闭(轻量模式)'}"
    )
    print(
        f"   前端界面：{'React + Vite 生产包 (' + str(resolved_dist) + ')' if resolved_dist else '内置单文件 web_ui.html（可构建 frontend/k12-tutor-web 自动启用新版）'}"
    )
    print(f"   大模型模式：{'自动路由 (' + sec_cfg.deploy_region + ')' if args.use_llm else '离线确定性引擎 (0 API 费用)'}")
    print(f"   英语语音：{'云端语音 (' + sec_cfg.deploy_region + ')' if args.use_tts else '离线缓存 / 浏览器 Web Speech 兜底'}")
    print("=" * 64)

    app = create_k12_web_app(
        kb_dir=args.kb_dir,
        study_db_path=args.study_db,
        use_env_llm=args.use_llm,
        use_env_tts=args.use_tts,
        frontend_dist=resolved_dist,
        security_config=sec_cfg,
        host=args.host,
        port=args.port,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
