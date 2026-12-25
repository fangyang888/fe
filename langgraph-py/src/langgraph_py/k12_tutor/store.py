"""k12_tutor 学习档案持久化引擎（SQLite WAL + 线程锁 + EMA 掌握度 + 艾宾浩斯遗忘曲线）。

与教材向量库 `data/k12_kb_data/` 物理隔离，独立存储在 `data/k12_study.db`，包含 7 张表：
1. `knowledge_edges`      — 30 课知识点关系边（prereq / contrast / extension）
2. `exam_papers`          — 已创建/批改过的试卷原文
3. `exam_grading_records` — 整卷批改与学情诊断报告历史
4. `mistake_book`         — 错题本状态机（new -> retrying -> verifying -> mastered）
5. `student_mastery`      — 知识点掌握度档案（EMA：`0.6 * 新 + 0.4 * 旧`）
6. `study_plans`          — 7/14 天个性化学习方案记录
7. `lesson_progress`      — 分节讲课进度（为 M2 断点续学预留）
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid

from .knowledge_map import PrimaryMathKnowledgeMap, get_default_knowledge_map
from .schemas import (
    ExamGradingReport,
    ExamPaper,
    K12MistakeType,
    KnowledgeEdge,
    KnowledgeRelationType,
    MistakeRecord,
    MistakeStatus,
    StudentMastery,
    StudyPlan,
)

DEFAULT_STUDY_DB_PATH = Path("data/k12_study.db")
FORGETTING_CURVE_DAYS: tuple[int, ...] = (1, 3, 7, 14)
EMA_ALPHA_NEW: float = 0.6
EMA_ALPHA_OLD: float = 0.4


def _utc_now(dt: datetime | None = None) -> datetime:
    if dt is not None:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


class K12StudyStore:
    """K12 学习档案 SQLite 持久化管家（WAL 模式 + 30s busy_timeout + 线程锁）。"""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_STUDY_DB_PATH,
        *,
        knowledge_map: PrimaryMathKnowledgeMap | None = None,
        auto_seed_edges: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_db()
        if auto_seed_edges:
            km = knowledge_map or get_default_knowledge_map()
            self.seed_knowledge_edges(km.get_all_edges())

    def _init_db(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA busy_timeout=30000;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_edges (
                    from_key TEXT NOT NULL,
                    to_key TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (from_key, to_key, relation_type)
                );

                CREATE TABLE IF NOT EXISTS exam_papers (
                    paper_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    grade TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    paper_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exam_grading_records (
                    record_id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL,
                    student_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    grade TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    total_score REAL NOT NULL,
                    max_score REAL NOT NULL,
                    accuracy_rate REAL NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_grading_student_time
                    ON exam_grading_records (student_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS mistake_book (
                    mistake_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    paper_id TEXT NOT NULL,
                    question_id TEXT NOT NULL,
                    knowledge_key TEXT NOT NULL,
                    mistake_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    review_stage INTEGER NOT NULL DEFAULT 0,
                    next_review_at TEXT NOT NULL,
                    pitfall_note TEXT NOT NULL DEFAULT '',
                    student_answer TEXT NOT NULL DEFAULT '',
                    question_snapshot_json TEXT NOT NULL DEFAULT '{}',
                    is_favorite INTEGER NOT NULL DEFAULT 0,
                    favorite_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (student_id, paper_id, question_id)
                );
                CREATE INDEX IF NOT EXISTS idx_mistake_student_due
                    ON mistake_book (student_id, status, next_review_at);

                CREATE TABLE IF NOT EXISTS student_mastery (
                    student_id TEXT NOT NULL,
                    knowledge_key TEXT NOT NULL,
                    mastery_score REAL NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    wrong_count INTEGER NOT NULL DEFAULT 0,
                    last_practiced_at TEXT NOT NULL,
                    PRIMARY KEY (student_id, knowledge_key)
                );
                CREATE INDEX IF NOT EXISTS idx_mastery_student_score
                    ON student_mastery (student_id, mastery_score ASC);

                CREATE TABLE IF NOT EXISTS study_plans (
                    plan_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    horizon_days INTEGER NOT NULL,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_plans_student_time
                    ON study_plans (student_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS lesson_progress (
                    student_id TEXT NOT NULL,
                    lesson_id TEXT NOT NULL,
                    grade TEXT NOT NULL DEFAULT '',
                    semester TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    step_index INTEGER NOT NULL DEFAULT 0,
                    last_score REAL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (student_id, lesson_id)
                );

                CREATE TABLE IF NOT EXISTS audio_cache (
                    cache_key TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    voice TEXT NOT NULL,
                    rate REAL NOT NULL,
                    fmt TEXT NOT NULL,
                    text TEXT NOT NULL,
                    char_count INTEGER NOT NULL DEFAULT 0,
                    file_path TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    remote_token TEXT NOT NULL DEFAULT '',
                    remote_provider TEXT NOT NULL DEFAULT '',
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    synced_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_audio_cache_remote
                    ON audio_cache (remote_provider, remote_token);

                CREATE TABLE IF NOT EXISTS vocab_mastery (
                    student_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    unit_key TEXT NOT NULL DEFAULT '',
                    meaning_cn TEXT NOT NULL DEFAULT '',
                    familiarity REAL NOT NULL DEFAULT 0.0,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    wrong_count INTEGER NOT NULL DEFAULT 0,
                    review_stage INTEGER NOT NULL DEFAULT 0,
                    last_wrong_spelling TEXT NOT NULL DEFAULT '',
                    next_review_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    ease_factor REAL NOT NULL DEFAULT 2.5,
                    interval_days REAL NOT NULL DEFAULT 0.0,
                    streak_count INTEGER NOT NULL DEFAULT 0,
                    last_quality INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (student_id, word)
                );
                CREATE INDEX IF NOT EXISTS idx_vocab_student_due
                    ON vocab_mastery (student_id, next_review_at);

                CREATE TABLE IF NOT EXISTS learner_facts (
                    fact_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    fact_key TEXT NOT NULL,
                    fact_value TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.8,
                    source TEXT NOT NULL DEFAULT 'auto',
                    updated_at TEXT NOT NULL,
                    UNIQUE (student_id, category, fact_key)
                );
                CREATE INDEX IF NOT EXISTS idx_learner_facts_student
                    ON learner_facts (student_id, category, updated_at DESC);

                CREATE TABLE IF NOT EXISTS tutor_chat_history (
                    msg_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    session_id TEXT NOT NULL DEFAULT 'default',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    page_context_json TEXT NOT NULL DEFAULT '{}',
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_student_session
                    ON tutor_chat_history (student_id, session_id, created_at ASC);

                CREATE TABLE IF NOT EXISTS speaking_records (
                    record_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    unit_key TEXT NOT NULL DEFAULT '',
                    target_text TEXT NOT NULL,
                    spoken_text TEXT NOT NULL DEFAULT '',
                    overall_score REAL NOT NULL DEFAULT 0.0,
                    pronunciation_score REAL NOT NULL DEFAULT 0.0,
                    fluency_score REAL NOT NULL DEFAULT 0.0,
                    completeness_score REAL NOT NULL DEFAULT 0.0,
                    feedback_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_speaking_student_time
                    ON speaking_records (student_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS student_gamification (
                    student_id TEXT PRIMARY KEY,
                    streak_days INTEGER NOT NULL DEFAULT 0,
                    best_streak INTEGER NOT NULL DEFAULT 0,
                    total_xp INTEGER NOT NULL DEFAULT 0,
                    stars_count INTEGER NOT NULL DEFAULT 0,
                    last_active_date TEXT NOT NULL DEFAULT '',
                    badges_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL DEFAULT '',
                    student_id TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'student',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_quota_usage (
                    subject_key TEXT NOT NULL,
                    usage_date TEXT NOT NULL,
                    endpoint_group TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (subject_key, usage_date, endpoint_group)
                );

                CREATE TABLE IF NOT EXISTS runtime_sessions (
                    session_id TEXT PRIMARY KEY,
                    session_type TEXT NOT NULL,
                    student_id TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_runtime_sessions_type_student
                    ON runtime_sessions (session_type, student_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS lesson_pack_cache (
                    cache_key TEXT PRIMARY KEY,
                    lesson_id TEXT NOT NULL,
                    subject TEXT NOT NULL DEFAULT '数学',
                    grade TEXT NOT NULL DEFAULT '',
                    semester TEXT NOT NULL DEFAULT '',
                    generator_mode TEXT NOT NULL DEFAULT 'llm',
                    pack_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_lesson_pack_cache_lesson
                    ON lesson_pack_cache (lesson_id, updated_at DESC);
                """
            )
            # 兼容既有数据库的安全增量迁移（vocab_mastery SM-2 列）
            existing_cols = {
                str(r["name"])
                for r in cur.execute("PRAGMA table_info(vocab_mastery)").fetchall()
            }
            for col_name, col_def in (
                ("ease_factor", "REAL NOT NULL DEFAULT 2.5"),
                ("interval_days", "REAL NOT NULL DEFAULT 0.0"),
                ("streak_count", "INTEGER NOT NULL DEFAULT 0"),
                ("last_quality", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col_name not in existing_cols:
                    cur.execute(f"ALTER TABLE vocab_mastery ADD COLUMN {col_name} {col_def}")

            # 兼容既有数据库的安全增量迁移（mistake_book 用户收藏列）
            mk_cols = {
                str(r["name"])
                for r in cur.execute("PRAGMA table_info(mistake_book)").fetchall()
            }
            for col_name, col_def in (
                ("is_favorite", "INTEGER NOT NULL DEFAULT 0"),
                ("favorite_at", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in mk_cols:
                    cur.execute(f"ALTER TABLE mistake_book ADD COLUMN {col_name} {col_def}")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_mistake_student_fav ON mistake_book (student_id, is_favorite, favorite_at DESC)"
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "K12StudyStore":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # 1. 知识点关系边（knowledge_edges）
    # ------------------------------------------------------------------
    def seed_knowledge_edges(self, edges: list[KnowledgeEdge]) -> int:
        """幂等写入知识图谱关系边。"""
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT INTO knowledge_edges (from_key, to_key, relation_type, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(from_key, to_key, relation_type) DO UPDATE SET note = excluded.note
                """,
                [(e.from_key, e.to_key, e.relation_type.value, e.note) for e in edges],
            )
        return len(edges)

    def list_knowledge_edges(
        self,
        relation_type: KnowledgeRelationType | None = None,
    ) -> list[KnowledgeEdge]:
        with self._lock:
            if relation_type is not None:
                rows = self._conn.execute(
                    "SELECT from_key, to_key, relation_type, note FROM knowledge_edges WHERE relation_type = ?",
                    (relation_type.value,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT from_key, to_key, relation_type, note FROM knowledge_edges"
                ).fetchall()
        return [
            KnowledgeEdge(
                from_key=r["from_key"],
                to_key=r["to_key"],
                relation_type=KnowledgeRelationType(r["relation_type"]),
                note=r["note"],
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # 2. 整卷批改落盘 + 自动入错题本 + EMA 掌握度更新（单事务）
    # ------------------------------------------------------------------
    def save_grading_report(
        self,
        report: ExamGradingReport,
        paper: ExamPaper,
        *,
        now: datetime | None = None,
    ) -> int:
        """原子事务落盘：写试卷 -> 写整卷批改记录 -> 非满分题自动入错题本 -> EMA 更新知识点掌握度。

        返回本次自动写入/更新的错题数量。
        """
        ts_dt = _utc_now(now)
        ts = _iso(ts_dt)
        q_lookup = {q.question_id: q for q in paper.questions}
        recorded_mistakes = 0

        with self._lock, self._conn:
            # 1) 保存试卷原文
            self._conn.execute(
                """
                INSERT INTO exam_papers (paper_id, student_id, title, grade, subject, paper_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET
                    title = excluded.title,
                    grade = excluded.grade,
                    subject = excluded.subject,
                    paper_json = excluded.paper_json
                """,
                (
                    paper.paper_id,
                    paper.student_id,
                    paper.title,
                    paper.grade,
                    paper.subject,
                    paper.model_dump_json(),
                    ts,
                ),
            )

            # 2) 遍历逐题结果：写入错题本 + EMA 更新掌握度
            for qr in report.question_results:
                score_ratio = max(0.0, min(1.0, qr.awarded_score / qr.max_score)) if qr.max_score > 0 else 0.0
                k_keys = list(dict.fromkeys(qr.knowledge_keys))

                for k_key in k_keys:
                    row = self._conn.execute(
                        """
                        SELECT mastery_score, attempt_count, wrong_count
                        FROM student_mastery
                        WHERE student_id = ? AND knowledge_key = ?
                        """,
                        (report.student_id, k_key),
                    ).fetchone()
                    if row is None:
                        new_mastery = round(score_ratio, 4)
                        attempts = 1
                        wrongs = 0 if qr.is_full_score else 1
                    else:
                        old_mastery = float(row["mastery_score"])
                        new_mastery = round(EMA_ALPHA_NEW * score_ratio + EMA_ALPHA_OLD * old_mastery, 4)
                        attempts = int(row["attempt_count"]) + 1
                        wrongs = int(row["wrong_count"]) + (0 if qr.is_full_score else 1)

                    self._conn.execute(
                        """
                        INSERT INTO student_mastery (
                            student_id, knowledge_key, mastery_score, attempt_count, wrong_count, last_practiced_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT(student_id, knowledge_key) DO UPDATE SET
                            mastery_score = excluded.mastery_score,
                            attempt_count = excluded.attempt_count,
                            wrong_count = excluded.wrong_count,
                            last_practiced_at = excluded.last_practiced_at
                        """,
                        (report.student_id, k_key, new_mastery, attempts, wrongs, ts),
                    )

                if not qr.is_full_score:
                    recorded_mistakes += 1
                    primary_k = k_keys[0] if k_keys else "综合"
                    primary_m = (
                        qr.mistake_types[0]
                        if qr.mistake_types
                        else K12MistakeType.CARELESS_CALCULATION
                    )
                    src_q = q_lookup.get(qr.question_id)
                    snapshot = {
                        "seq_no": qr.seq_no,
                        "question_type": qr.question_type.value,
                        "prompt": qr.prompt,
                        "max_score": qr.max_score,
                        "awarded_score": qr.awarded_score,
                        "exact_answer": src_q.exact_answer if src_q else None,
                        "require_simplified": src_q.require_simplified if src_q else True,
                        "require_unit": src_q.require_unit if src_q else None,
                        "rubric_steps": [s.model_dump(mode="json") for s in src_q.rubric_steps] if src_q else [],
                        "reference_solution": src_q.reference_solution if src_q else "",
                        "audio_script": src_q.audio_script if src_q else None,
                        "audio_voice": src_q.audio_voice if src_q else "teacher_bilingual",
                        "audio_rate": src_q.audio_rate if src_q else 1.0,
                        "audio_repeat": src_q.audio_repeat if src_q else 2,
                        "accepted_answers": list(src_q.accepted_answers) if src_q else [],
                        "visual_diagram": dict(src_q.visual_diagram) if src_q else {},
                        "knowledge_keys": k_keys,
                        "mistake_types": [m.value for m in qr.mistake_types],
                        "kid_friendly_feedback": qr.kid_friendly_feedback,
                        "rewrite_demo": qr.rewrite_demo,
                        "evidence_doc_ids": qr.evidence_doc_ids,
                        "evidence_paths": qr.evidence_paths,
                        "subject": paper.subject,
                        "grade": paper.grade,
                    }
                    mistake_id = f"mk_{uuid.uuid4().hex[:12]}"
                    self._conn.execute(
                        """
                        INSERT INTO mistake_book (
                            mistake_id, student_id, paper_id, question_id, knowledge_key,
                            mistake_type, status, review_stage, next_review_at, pitfall_note,
                            student_answer, question_snapshot_json, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(student_id, paper_id, question_id) DO UPDATE SET
                            knowledge_key = excluded.knowledge_key,
                            mistake_type = excluded.mistake_type,
                            status = 'new',
                            review_stage = 0,
                            next_review_at = excluded.next_review_at,
                            student_answer = excluded.student_answer,
                            question_snapshot_json = excluded.question_snapshot_json,
                            updated_at = excluded.updated_at
                        """,
                        (
                            mistake_id,
                            report.student_id,
                            report.paper_id,
                            qr.question_id,
                            primary_k,
                            primary_m.value,
                            MistakeStatus.NEW.value,
                            0,
                            ts,
                            "",
                            qr.student_answer,
                            json.dumps(snapshot, ensure_ascii=False),
                            ts,
                            ts,
                        ),
                    )

            # 3) 写入整卷批改报告（同步更新 auto_recorded_mistakes）
            report.auto_recorded_mistakes = recorded_mistakes
            record_id = f"gr_{uuid.uuid4().hex[:12]}"
            self._conn.execute(
                """
                INSERT INTO exam_grading_records (
                    record_id, paper_id, student_id, title, grade, subject,
                    total_score, max_score, accuracy_rate, report_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    report.paper_id,
                    report.student_id,
                    report.title,
                    report.grade,
                    report.subject,
                    report.total_score,
                    report.max_score,
                    report.accuracy_rate,
                    report.model_dump_json(),
                    ts,
                ),
            )

        return recorded_mistakes

    def list_grading_reports(self, student_id: str, limit: int = 10) -> list[ExamGradingReport]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT report_json FROM exam_grading_records
                WHERE student_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (student_id, limit),
            ).fetchall()
        return [ExamGradingReport.model_validate_json(r["report_json"]) for r in rows]

    def save_exam_paper(self, paper: ExamPaper, *, now: datetime | None = None) -> None:
        """单独持久化一份已生成试卷（便于打印后凭 paper_id 关联拍照批改）。"""
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO exam_papers (paper_id, student_id, title, grade, subject, paper_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET
                    title = excluded.title,
                    grade = excluded.grade,
                    subject = excluded.subject,
                    paper_json = excluded.paper_json
                """,
                (
                    paper.paper_id,
                    paper.student_id,
                    paper.title,
                    paper.grade,
                    paper.subject,
                    paper.model_dump_json(),
                    ts,
                ),
            )

    def get_exam_paper(self, paper_id: str, *, student_id: str | None = None) -> ExamPaper | None:
        """按 paper_id 读取已保存试卷。"""
        with self._lock:
            if student_id:
                row = self._conn.execute(
                    "SELECT paper_json FROM exam_papers WHERE paper_id = ? AND student_id = ? LIMIT 1",
                    (paper_id, student_id),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT paper_json FROM exam_papers WHERE paper_id = ? LIMIT 1",
                    (paper_id,),
                ).fetchone()
        if row is None:
            return None
        return ExamPaper.model_validate_json(row["paper_json"])

    def list_recent_question_prompts(
        self,
        student_id: str,
        *,
        subject: str | None = None,
        limit: int = 20,
    ) -> list[str]:
        """读取该学生近期已做过试卷中的题干列表（供自动出卷做历史去重，避免反复出雷同题）。"""
        with self._lock:
            if subject:
                rows = self._conn.execute(
                    """
                    SELECT paper_json FROM exam_papers
                    WHERE student_id = ? AND subject = ?
                    ORDER BY created_at DESC
                    LIMIT 8
                    """,
                    (student_id, subject),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT paper_json FROM exam_papers
                    WHERE student_id = ?
                    ORDER BY created_at DESC
                    LIMIT 8
                    """,
                    (student_id,),
                ).fetchall()
        prompts: list[str] = []
        seen: set[str] = set()
        for r in rows:
            try:
                data = json.loads(r["paper_json"])
            except Exception:
                continue
            for q in data.get("questions") or []:
                p = str(q.get("prompt") or "").strip()
                if p and p not in seen:
                    seen.add(p)
                    prompts.append(p)
                    if len(prompts) >= limit:
                        return prompts
        return prompts

    # ------------------------------------------------------------------
    # 3. 错题本查询与遗忘曲线状态推进（mistake_book）
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_mistake(row: sqlite3.Row) -> MistakeRecord:
        keys = row.keys()
        is_fav = bool(row["is_favorite"]) if "is_favorite" in keys else False
        fav_at = str(row["favorite_at"] or "") if "favorite_at" in keys else ""
        return MistakeRecord(
            mistake_id=row["mistake_id"],
            student_id=row["student_id"],
            paper_id=row["paper_id"],
            question_id=row["question_id"],
            knowledge_key=row["knowledge_key"],
            mistake_type=K12MistakeType(row["mistake_type"]),
            status=MistakeStatus(row["status"]),
            review_stage=int(row["review_stage"]),
            next_review_at=row["next_review_at"],
            pitfall_note=row["pitfall_note"],
            student_answer=row["student_answer"],
            question_snapshot=json.loads(row["question_snapshot_json"] or "{}"),
            is_favorite=is_fav,
            favorite_at=fav_at,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_due_mistakes(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        include_mastered_due: bool = True,
        limit: int = 20,
    ) -> list[MistakeRecord]:
        """获取学生当前到期需要攻克/复测的错题清单（未掌握优先，其次按复测时间升序）。"""
        if isinstance(as_of, str):
            cutoff = as_of
        else:
            cutoff = _iso(_utc_now(as_of))

        with self._lock:
            if include_mastered_due:
                rows = self._conn.execute(
                    """
                    SELECT * FROM mistake_book
                    WHERE student_id = ?
                      AND (status != 'mastered' OR next_review_at <= ?)
                    ORDER BY
                        CASE status
                            WHEN 'new' THEN 0
                            WHEN 'retrying' THEN 1
                            WHEN 'verifying' THEN 2
                            ELSE 3
                        END ASC,
                        next_review_at ASC
                    LIMIT ?
                    """,
                    (student_id, cutoff, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM mistake_book
                    WHERE student_id = ? AND status != 'mastered'
                    ORDER BY next_review_at ASC
                    LIMIT ?
                    """,
                    (student_id, limit),
                ).fetchall()
        return [self._row_to_mistake(r) for r in rows]

    def list_mistakes(
        self,
        student_id: str,
        *,
        status: MistakeStatus | None = None,
        favorites_only: bool = False,
    ) -> list[MistakeRecord]:
        clauses = ["student_id = ?"]
        params: list[Any] = [student_id]
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        if favorites_only:
            clauses.append("is_favorite = 1")
        where_sql = " AND ".join(clauses)
        order_sql = "favorite_at DESC, updated_at DESC" if favorites_only else "is_favorite DESC, updated_at DESC"
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM mistake_book WHERE {where_sql} ORDER BY {order_sql}",
                tuple(params),
            ).fetchall()
        return [self._row_to_mistake(r) for r in rows]

    def set_mistake_favorite(
        self,
        student_id: str,
        mistake_id: str,
        is_favorite: bool,
        *,
        now: datetime | None = None,
    ) -> MistakeRecord | None:
        """按 mistake_id 设置/取消错题收藏状态。"""
        ts = _iso(_utc_now(now))
        fav_int = 1 if is_favorite else 0
        fav_at = ts if is_favorite else ""
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE mistake_book
                SET is_favorite = ?, favorite_at = ?, updated_at = ?
                WHERE student_id = ? AND mistake_id = ?
                """,
                (fav_int, fav_at, ts, student_id, mistake_id),
            )
            row = self._conn.execute(
                "SELECT * FROM mistake_book WHERE student_id = ? AND mistake_id = ? LIMIT 1",
                (student_id, mistake_id),
            ).fetchone()
        return self._row_to_mistake(row) if row is not None else None

    def set_question_favorite(
        self,
        *,
        student_id: str,
        paper_id: str,
        question_id: str,
        is_favorite: bool,
        knowledge_key: str = "综合",
        mistake_type: K12MistakeType | str = K12MistakeType.CONCEPT_GAP,
        student_answer: str = "",
        question_snapshot: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> MistakeRecord | None:
        """按 (student_id, paper_id, question_id) 收藏/取消收藏题目。

        若错题本中已存在该题则直接更新收藏标记；
        若原本满分未自动入错题本且用户主动点击收藏（`is_favorite=True`），则作为精选收藏题写入错题夹。
        """
        ts = _iso(_utc_now(now))
        fav_int = 1 if is_favorite else 0
        fav_at = ts if is_favorite else ""
        mt_val = mistake_type.value if isinstance(mistake_type, K12MistakeType) else str(mistake_type)
        try:
            K12MistakeType(mt_val)
        except ValueError:
            mt_val = K12MistakeType.CONCEPT_GAP.value

        with self._lock, self._conn:
            existing = self._conn.execute(
                """
                SELECT * FROM mistake_book
                WHERE student_id = ? AND paper_id = ? AND question_id = ?
                LIMIT 1
                """,
                (student_id, paper_id, question_id),
            ).fetchone()
            if existing is not None:
                snap_json = (
                    json.dumps(question_snapshot, ensure_ascii=False)
                    if question_snapshot
                    else existing["question_snapshot_json"]
                )
                self._conn.execute(
                    """
                    UPDATE mistake_book
                    SET is_favorite = ?, favorite_at = ?, question_snapshot_json = ?, updated_at = ?
                    WHERE mistake_id = ?
                    """,
                    (fav_int, fav_at, snap_json, ts, existing["mistake_id"]),
                )
                row = self._conn.execute(
                    "SELECT * FROM mistake_book WHERE mistake_id = ?",
                    (existing["mistake_id"],),
                ).fetchone()
                return self._row_to_mistake(row) if row is not None else None

            if not is_favorite:
                return None

            mistake_id = f"mk_{uuid.uuid4().hex[:12]}"
            self._conn.execute(
                """
                INSERT INTO mistake_book (
                    mistake_id, student_id, paper_id, question_id, knowledge_key,
                    mistake_type, status, review_stage, next_review_at, pitfall_note,
                    student_answer, question_snapshot_json, is_favorite, favorite_at,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mistake_id,
                    student_id,
                    paper_id,
                    question_id,
                    knowledge_key or "综合",
                    mt_val,
                    MistakeStatus.NEW.value,
                    0,
                    ts,
                    "",
                    student_answer,
                    json.dumps(question_snapshot or {}, ensure_ascii=False),
                    1,
                    ts,
                    ts,
                    ts,
                ),
            )
            row = self._conn.execute(
                "SELECT * FROM mistake_book WHERE mistake_id = ?",
                (mistake_id,),
            ).fetchone()
            return self._row_to_mistake(row) if row is not None else None

    def update_mistake_status(
        self,
        mistake_id: str,
        new_status: MistakeStatus,
        *,
        pitfall_note: str | None = None,
        advance_review_stage: bool | None = None,
        now: datetime | None = None,
    ) -> MistakeRecord | None:
        """推进错题状态机并按艾宾浩斯遗忘曲线 `[1, 3, 7, 14]` 天排定下次复测时间。"""
        ts_dt = _utc_now(now)
        ts = _iso(ts_dt)

        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM mistake_book WHERE mistake_id = ?",
                (mistake_id,),
            ).fetchone()
            if row is None:
                return None

            cur_stage = int(row["review_stage"])
            cur_note = row["pitfall_note"] if pitfall_note is None else pitfall_note
            should_advance = (
                advance_review_stage
                if advance_review_stage is not None
                else (new_status == MistakeStatus.MASTERED)
            )

            if should_advance:
                interval_days = FORGETTING_CURVE_DAYS[min(cur_stage, len(FORGETTING_CURVE_DAYS) - 1)]
                next_stage = cur_stage + 1
                next_review_at = _iso(ts_dt + timedelta(days=interval_days))
            elif new_status in (MistakeStatus.NEW, MistakeStatus.RETRYING):
                next_stage = 0
                next_review_at = ts
            else:
                next_stage = cur_stage
                next_review_at = row["next_review_at"]

            self._conn.execute(
                """
                UPDATE mistake_book
                SET status = ?, review_stage = ?, next_review_at = ?, pitfall_note = ?, updated_at = ?
                WHERE mistake_id = ?
                """,
                (new_status.value, next_stage, next_review_at, cur_note, ts, mistake_id),
            )
            updated = self._conn.execute(
                "SELECT * FROM mistake_book WHERE mistake_id = ?",
                (mistake_id,),
            ).fetchone()

        return self._row_to_mistake(updated) if updated is not None else None

    # ------------------------------------------------------------------
    # 4. 知识点掌握度画像（student_mastery）
    # ------------------------------------------------------------------
    def get_student_mastery(self, student_id: str) -> list[StudentMastery]:
        """按掌握度升序返回学生知识点画像（最薄弱知识点排最前）。"""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT student_id, knowledge_key, mastery_score, attempt_count, wrong_count, last_practiced_at
                FROM student_mastery
                WHERE student_id = ?
                ORDER BY mastery_score ASC, wrong_count DESC, knowledge_key ASC
                """,
                (student_id,),
            ).fetchall()
        return [
            StudentMastery(
                student_id=r["student_id"],
                knowledge_key=r["knowledge_key"],
                mastery_score=float(r["mastery_score"]),
                attempt_count=int(r["attempt_count"]),
                wrong_count=int(r["wrong_count"]),
                last_practiced_at=r["last_practiced_at"],
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # 5. 学习方案 & 课表进度（为 M2 / M3 预留）
    # ------------------------------------------------------------------
    def save_study_plan(self, plan: StudyPlan, *, now: datetime | None = None) -> None:
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO study_plans (plan_id, student_id, horizon_days, plan_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    horizon_days = excluded.horizon_days,
                    plan_json = excluded.plan_json
                """,
                (plan.plan_id, plan.student_id, plan.horizon_days, plan.model_dump_json(), ts),
            )

    def get_latest_study_plan(self, student_id: str) -> StudyPlan | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT plan_json FROM study_plans WHERE student_id = ? ORDER BY created_at DESC LIMIT 1",
                (student_id,),
            ).fetchone()
        return StudyPlan.model_validate_json(row["plan_json"]) if row else None

    def upsert_lesson_progress(
        self,
        student_id: str,
        lesson_id: str,
        *,
        grade: str = "",
        semester: str = "",
        status: str = "in_progress",
        step_index: int = 0,
        last_score: float | None = None,
        now: datetime | None = None,
    ) -> None:
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO lesson_progress (
                    student_id, lesson_id, grade, semester, status, step_index, last_score, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, lesson_id) DO UPDATE SET
                    grade = excluded.grade,
                    semester = excluded.semester,
                    status = excluded.status,
                    step_index = excluded.step_index,
                    last_score = excluded.last_score,
                    updated_at = excluded.updated_at
                """,
                (student_id, lesson_id, grade, semester, status, step_index, last_score, ts),
            )

    def get_lesson_progress(self, student_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM lesson_progress WHERE student_id = ? ORDER BY updated_at DESC",
                (student_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # 7. 音频缓存索引（audio_cache：L1 本地 + L2 飞书云盘元数据）
    # ------------------------------------------------------------------
    def get_audio_cache(self, cache_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM audio_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        return dict(row) if row else None

    def upsert_audio_cache(
        self,
        *,
        cache_key: str,
        provider: str,
        model: str,
        voice: str,
        rate: float,
        fmt: str,
        text: str,
        char_count: int,
        file_path: str,
        file_size: int = 0,
        duration_ms: int = 0,
        remote_token: str = "",
        remote_provider: str = "",
        now: datetime | None = None,
    ) -> None:
        ts = _iso(_utc_now(now))
        synced_at = ts if remote_token else ""
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO audio_cache (
                    cache_key, provider, model, voice, rate, fmt, text, char_count,
                    file_path, file_size, duration_ms, remote_token, remote_provider,
                    hit_count, created_at, synced_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    file_path = excluded.file_path,
                    file_size = excluded.file_size,
                    duration_ms = excluded.duration_ms,
                    remote_token = CASE
                        WHEN excluded.remote_token != '' THEN excluded.remote_token
                        ELSE audio_cache.remote_token
                    END,
                    remote_provider = CASE
                        WHEN excluded.remote_provider != '' THEN excluded.remote_provider
                        ELSE audio_cache.remote_provider
                    END,
                    synced_at = CASE
                        WHEN excluded.synced_at != '' THEN excluded.synced_at
                        ELSE audio_cache.synced_at
                    END
                """,
                (
                    cache_key,
                    provider,
                    model,
                    voice,
                    float(rate),
                    fmt,
                    text,
                    int(char_count),
                    file_path,
                    int(file_size),
                    int(duration_ms),
                    remote_token,
                    remote_provider,
                    ts,
                    synced_at,
                ),
            )

    def record_audio_cache_hit(self, cache_key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE audio_cache SET hit_count = hit_count + 1 WHERE cache_key = ?",
                (cache_key,),
            )

    def update_audio_remote_token(
        self,
        cache_key: str,
        *,
        remote_token: str,
        remote_provider: str = "feishu_drive",
        now: datetime | None = None,
    ) -> None:
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE audio_cache
                SET remote_token = ?, remote_provider = ?, synced_at = ?
                WHERE cache_key = ?
                """,
                (remote_token, remote_provider, ts, cache_key),
            )

    def list_audio_cache(self, *, only_unsynced: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if only_unsynced:
                rows = self._conn.execute(
                    "SELECT * FROM audio_cache WHERE remote_token = '' ORDER BY created_at DESC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM audio_cache ORDER BY created_at DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    def get_audio_cache_stats(self) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total_entries,
                    COALESCE(SUM(char_count), 0) AS total_chars,
                    COALESCE(SUM(hit_count), 0) AS total_hits,
                    COALESCE(SUM(file_size), 0) AS total_bytes,
                    SUM(CASE WHEN remote_token != '' THEN 1 ELSE 0 END) AS synced_remote_count
                FROM audio_cache
                """
            ).fetchone()
        return {
            "total_entries": int(row["total_entries"] or 0),
            "total_chars": int(row["total_chars"] or 0),
            "total_hits": int(row["total_hits"] or 0),
            "total_bytes": int(row["total_bytes"] or 0),
            "synced_remote_count": int(row["synced_remote_count"] or 0),
        }

    # ------------------------------------------------------------------
    # 8. 英语单词艾宾浩斯记忆本（vocab_mastery）
    # ------------------------------------------------------------------
    def upsert_vocab_word(
        self,
        student_id: str,
        word: str,
        *,
        unit_key: str = "",
        meaning_cn: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """幂等录入单词到学生的艾宾浩斯记忆本（新词默认立即到期可练）。"""
        clean_word = (word or "").strip()
        if not clean_word:
            raise ValueError("word 不能为空")
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO vocab_mastery (
                    student_id, word, unit_key, meaning_cn, familiarity,
                    attempt_count, wrong_count, review_stage, last_wrong_spelling,
                    next_review_at, updated_at
                )
                VALUES (?, ?, ?, ?, 0.0, 0, 0, 0, '', ?, ?)
                ON CONFLICT(student_id, word) DO UPDATE SET
                    unit_key = CASE WHEN excluded.unit_key != '' THEN excluded.unit_key ELSE vocab_mastery.unit_key END,
                    meaning_cn = CASE WHEN excluded.meaning_cn != '' THEN excluded.meaning_cn ELSE vocab_mastery.meaning_cn END
                """,
                (student_id, clean_word, unit_key, meaning_cn, ts, ts),
            )
            row = self._conn.execute(
                "SELECT * FROM vocab_mastery WHERE student_id = ? AND word = ?",
                (student_id, clean_word),
            ).fetchone()
        return dict(row)

    def record_vocab_attempt(
        self,
        student_id: str,
        word: str,
        *,
        correct: bool,
        wrong_spelling: str = "",
        unit_key: str = "",
        meaning_cn: str = "",
        quality: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """记录一次英语词汇复习并按 SM-2 动态间隔（首轮对齐 1/3 天遗忘阶梯）推进复测排期。"""
        clean_word = (word or "").strip()
        if not clean_word:
            raise ValueError("word 不能为空")
        ts_dt = _utc_now(now)
        ts = _iso(ts_dt)

        eff_quality = int(quality) if quality is not None else (4 if correct else 1)
        eff_quality = max(0, min(5, eff_quality))

        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM vocab_mastery WHERE student_id = ? AND word = ?",
                (student_id, clean_word),
            ).fetchone()
            if row is None:
                old_fam = 0.0
                old_attempts = 0
                old_wrong = 0
                old_stage = 0
                old_ef = 2.5
                old_interval = 0.0
                old_streak = 0
                eff_unit = unit_key
                eff_meaning = meaning_cn
            else:
                old_fam = float(row["familiarity"])
                old_attempts = int(row["attempt_count"])
                old_wrong = int(row["wrong_count"])
                old_stage = int(row["review_stage"])
                old_ef = float(row["ease_factor"] if "ease_factor" in row.keys() and row["ease_factor"] is not None else 2.5)
                old_interval = float(row["interval_days"] if "interval_days" in row.keys() and row["interval_days"] is not None else 0.0)
                old_streak = int(row["streak_count"] if "streak_count" in row.keys() and row["streak_count"] is not None else 0)
                eff_unit = unit_key or str(row["unit_key"])
                eff_meaning = meaning_cn or str(row["meaning_cn"])

            score_val = 1.0 if correct else 0.0
            new_fam = round(score_val if old_attempts == 0 else (EMA_ALPHA_NEW * score_val + EMA_ALPHA_OLD * old_fam), 4)
            new_attempts = old_attempts + 1
            new_wrong = old_wrong if correct else (old_wrong + 1)

            # SM-2 难度因子更新（钳制在 [1.3, 3.0]）
            q_diff = 5 - eff_quality
            new_ef = round(max(1.3, min(3.0, old_ef + (0.1 - q_diff * (0.08 + q_diff * 0.02)))), 3)

            if correct and eff_quality >= 3:
                new_streak = old_streak + 1
                if old_stage == 0:
                    interval_days = 1.0
                elif old_stage == 1:
                    # 质量=4 对齐经典 +3 天；轻松秒答(5) +4 天；犹豫/提示(3) +2 天
                    interval_days = 4.0 if eff_quality == 5 else (2.0 if eff_quality == 3 else 3.0)
                else:
                    base_int = old_interval if old_interval >= 2.0 else float(
                        FORGETTING_CURVE_DAYS[min(old_stage - 1, len(FORGETTING_CURVE_DAYS) - 1)]
                    )
                    interval_days = float(min(60, max(int(round(base_int * new_ef)), int(base_int) + 1)))
                next_dt = ts_dt + timedelta(days=interval_days)
                new_stage = min(old_stage + 1, 6)
                last_wrong = ""
            else:
                # 拼错立即归零阶段，当天需优先复练
                interval_days = 0.0
                new_streak = 0
                next_dt = ts_dt
                new_stage = 0
                last_wrong = wrong_spelling.strip()

            self._conn.execute(
                """
                INSERT INTO vocab_mastery (
                    student_id, word, unit_key, meaning_cn, familiarity,
                    attempt_count, wrong_count, review_stage, last_wrong_spelling,
                    next_review_at, updated_at, ease_factor, interval_days,
                    streak_count, last_quality
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, word) DO UPDATE SET
                    unit_key = excluded.unit_key,
                    meaning_cn = excluded.meaning_cn,
                    familiarity = excluded.familiarity,
                    attempt_count = excluded.attempt_count,
                    wrong_count = excluded.wrong_count,
                    review_stage = excluded.review_stage,
                    last_wrong_spelling = excluded.last_wrong_spelling,
                    next_review_at = excluded.next_review_at,
                    updated_at = excluded.updated_at,
                    ease_factor = excluded.ease_factor,
                    interval_days = excluded.interval_days,
                    streak_count = excluded.streak_count,
                    last_quality = excluded.last_quality
                """,
                (
                    student_id,
                    clean_word,
                    eff_unit,
                    eff_meaning,
                    new_fam,
                    new_attempts,
                    new_wrong,
                    new_stage,
                    last_wrong,
                    _iso(next_dt),
                    ts,
                    new_ef,
                    interval_days,
                    new_streak,
                    eff_quality,
                ),
            )
            out_row = self._conn.execute(
                "SELECT * FROM vocab_mastery WHERE student_id = ? AND word = ?",
                (student_id, clean_word),
            ).fetchone()
        return dict(out_row)

    def get_due_vocab(
        self,
        student_id: str,
        *,
        as_of: datetime | str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """获取学生当前到期的待复习英语单词（按熟悉度升序、错次降序）。"""
        cutoff = as_of if isinstance(as_of, str) else _iso(_utc_now(as_of))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM vocab_mastery
                WHERE student_id = ? AND next_review_at <= ?
                ORDER BY familiarity ASC, wrong_count DESC, next_review_at ASC
                LIMIT ?
                """,
                (student_id, cutoff, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_vocab(self, student_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM vocab_mastery
                WHERE student_id = ?
                ORDER BY familiarity ASC, updated_at DESC
                LIMIT ?
                """,
                (student_id, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # 9. L2 长期学习画像记忆（learner_facts）
    # ------------------------------------------------------------------
    def upsert_learner_fact(
        self,
        student_id: str,
        *,
        category: str,
        fact_key: str,
        fact_value: str,
        confidence: float = 0.85,
        source: str = "auto",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """幂等写入/更新学生 L2 长期认知画像记忆条（错因习惯/兴趣偏好/优势/薄弱项）。"""
        clean_cat = (category or "preference").strip()
        clean_key = (fact_key or "").strip()
        clean_val = (fact_value or "").strip()
        if not clean_key or not clean_val:
            raise ValueError("fact_key 与 fact_value 不能为空")
        ts = _iso(_utc_now(now))
        fid = f"fact_{uuid.uuid4().hex[:12]}"
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO learner_facts (
                    fact_id, student_id, category, fact_key, fact_value,
                    confidence, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, category, fact_key) DO UPDATE SET
                    fact_value = excluded.fact_value,
                    confidence = excluded.confidence,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (
                    fid,
                    student_id,
                    clean_cat,
                    clean_key,
                    clean_val,
                    max(0.0, min(1.0, float(confidence))),
                    (source or "auto").strip(),
                    ts,
                ),
            )
            row = self._conn.execute(
                "SELECT * FROM learner_facts WHERE student_id = ? AND category = ? AND fact_key = ?",
                (student_id, clean_cat, clean_key),
            ).fetchone()
        return dict(row)

    def list_learner_facts(
        self,
        student_id: str,
        *,
        category: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        with self._lock:
            if category:
                rows = self._conn.execute(
                    """
                    SELECT * FROM learner_facts
                    WHERE student_id = ? AND category = ?
                    ORDER BY confidence DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (student_id, category, int(limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM learner_facts
                    WHERE student_id = ?
                    ORDER BY confidence DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (student_id, int(limit)),
                ).fetchall()
        return [dict(r) for r in rows]

    def delete_learner_fact(self, student_id: str, fact_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM learner_facts WHERE student_id = ? AND fact_id = ?",
                (student_id, fact_id),
            )
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # 10. 全局「随时问老师」对话历史（tutor_chat_history）
    # ------------------------------------------------------------------
    def append_chat_message(
        self,
        student_id: str,
        *,
        role: str,
        content: str,
        session_id: str = "default",
        page_context: dict[str, Any] | None = None,
        evidence: list[dict[str, Any]] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = _iso(_utc_now(now))
        mid = f"msg_{uuid.uuid4().hex[:12]}"
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO tutor_chat_history (
                    msg_id, student_id, session_id, role, content,
                    page_context_json, evidence_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    student_id,
                    session_id or "default",
                    role,
                    content,
                    json.dumps(page_context or {}, ensure_ascii=False),
                    json.dumps(evidence or [], ensure_ascii=False),
                    ts,
                ),
            )
        return {
            "msg_id": mid,
            "student_id": student_id,
            "session_id": session_id or "default",
            "role": role,
            "content": content,
            "page_context": page_context or {},
            "evidence": evidence or [],
            "created_at": ts,
        }

    def list_chat_messages(
        self,
        student_id: str,
        *,
        session_id: str = "default",
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM (
                    SELECT rowid AS _rid, * FROM tutor_chat_history
                    WHERE student_id = ? AND session_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                ) sub
                ORDER BY created_at ASC, _rid ASC
                """,
                (student_id, session_id or "default", int(limit)),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "msg_id": str(r["msg_id"]),
                    "student_id": str(r["student_id"]),
                    "session_id": str(r["session_id"]),
                    "role": str(r["role"]),
                    "content": str(r["content"]),
                    "page_context": json.loads(r["page_context_json"] or "{}"),
                    "evidence": json.loads(r["evidence_json"] or "[]"),
                    "created_at": str(r["created_at"]),
                }
            )
        return out

    def clear_chat_messages(self, student_id: str, *, session_id: str = "default") -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM tutor_chat_history WHERE student_id = ? AND session_id = ?",
                (student_id, session_id or "default"),
            )
        return int(cur.rowcount)

    # ------------------------------------------------------------------
    # 11. 英语口语打分档案（speaking_records）与轻游戏化连胜（student_gamification）
    # ------------------------------------------------------------------
    def save_speaking_record(
        self,
        student_id: str,
        *,
        target_text: str,
        spoken_text: str,
        overall_score: float,
        pronunciation_score: float,
        fluency_score: float,
        completeness_score: float,
        unit_key: str = "",
        feedback: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = _iso(_utc_now(now))
        rid = f"spk_{uuid.uuid4().hex[:12]}"
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO speaking_records (
                    record_id, student_id, unit_key, target_text, spoken_text,
                    overall_score, pronunciation_score, fluency_score,
                    completeness_score, feedback_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    student_id,
                    unit_key,
                    target_text,
                    spoken_text,
                    round(float(overall_score), 1),
                    round(float(pronunciation_score), 1),
                    round(float(fluency_score), 1),
                    round(float(completeness_score), 1),
                    json.dumps(feedback or {}, ensure_ascii=False),
                    ts,
                ),
            )
        return {
            "record_id": rid,
            "student_id": student_id,
            "unit_key": unit_key,
            "target_text": target_text,
            "spoken_text": spoken_text,
            "overall_score": round(float(overall_score), 1),
            "pronunciation_score": round(float(pronunciation_score), 1),
            "fluency_score": round(float(fluency_score), 1),
            "completeness_score": round(float(completeness_score), 1),
            "feedback": feedback or {},
            "created_at": ts,
        }

    def list_speaking_records(self, student_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM speaking_records
                WHERE student_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (student_id, int(limit)),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "record_id": str(r["record_id"]),
                    "student_id": str(r["student_id"]),
                    "unit_key": str(r["unit_key"]),
                    "target_text": str(r["target_text"]),
                    "spoken_text": str(r["spoken_text"]),
                    "overall_score": float(r["overall_score"]),
                    "pronunciation_score": float(r["pronunciation_score"]),
                    "fluency_score": float(r["fluency_score"]),
                    "completeness_score": float(r["completeness_score"]),
                    "feedback": json.loads(r["feedback_json"] or "{}"),
                    "created_at": str(r["created_at"]),
                }
            )
        return out

    def get_gamification_profile(self, student_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM student_gamification WHERE student_id = ?",
                (student_id,),
            ).fetchone()
        if row is None:
            return {
                "student_id": student_id,
                "streak_days": 0,
                "best_streak": 0,
                "total_xp": 0,
                "stars_count": 0,
                "last_active_date": "",
                "badges": [],
                "level": 1,
            }
        total_xp = int(row["total_xp"])
        return {
            "student_id": str(row["student_id"]),
            "streak_days": int(row["streak_days"]),
            "best_streak": int(row["best_streak"]),
            "total_xp": total_xp,
            "stars_count": int(row["stars_count"]),
            "last_active_date": str(row["last_active_date"]),
            "badges": json.loads(row["badges_json"] or "[]"),
            "level": max(1, 1 + total_xp // 100),
        }

    def record_activity_xp(
        self,
        student_id: str,
        *,
        xp: int = 10,
        stars: int = 1,
        badge: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """记录一次学习活跃行为，自动计算每日连胜（Streak）、经验值、星星与勋章。"""
        ts_dt = _utc_now(now)
        today_str = ts_dt.strftime("%Y-%m-%d")
        yesterday_str = (ts_dt - timedelta(days=1)).strftime("%Y-%m-%d")
        ts = _iso(ts_dt)

        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM student_gamification WHERE student_id = ?",
                (student_id,),
            ).fetchone()
            if row is None:
                streak = 1
                best_streak = 1
                total_xp = max(0, int(xp))
                stars_count = max(0, int(stars))
                badges: list[str] = []
            else:
                last_date = str(row["last_active_date"] or "")
                old_streak = int(row["streak_days"])
                if last_date == today_str:
                    streak = max(1, old_streak)
                elif last_date == yesterday_str:
                    streak = old_streak + 1
                else:
                    streak = 1
                best_streak = max(int(row["best_streak"]), streak)
                total_xp = int(row["total_xp"]) + max(0, int(xp))
                stars_count = int(row["stars_count"]) + max(0, int(stars))
                badges = list(json.loads(row["badges_json"] or "[]"))

            if badge and badge not in badges:
                badges.append(badge)
            if streak >= 3 and "🔥 连续打卡3天" not in badges:
                badges.append("🔥 连续打卡3天")
            if stars_count >= 10 and "⭐ 摘星小能手" not in badges:
                badges.append("⭐ 摘星小能手")
            if total_xp >= 200 and "🏆 学霸进阶" not in badges:
                badges.append("🏆 学霸进阶")

            self._conn.execute(
                """
                INSERT INTO student_gamification (
                    student_id, streak_days, best_streak, total_xp, stars_count,
                    last_active_date, badges_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    streak_days = excluded.streak_days,
                    best_streak = excluded.best_streak,
                    total_xp = excluded.total_xp,
                    stars_count = excluded.stars_count,
                    last_active_date = excluded.last_active_date,
                    badges_json = excluded.badges_json,
                    updated_at = excluded.updated_at
                """,
                (
                    student_id,
                    streak,
                    best_streak,
                    total_xp,
                    stars_count,
                    today_str,
                    json.dumps(badges, ensure_ascii=False),
                    ts,
                ),
            )
        return self.get_gamification_profile(student_id)

    # ------------------------------------------------------------------
    # 12. 生产级账号、每日限流配额与持久化运行时会话（users / api_quota_usage / runtime_sessions）
    # ------------------------------------------------------------------
    def create_user(
        self,
        *,
        username: str,
        password_hash: str,
        display_name: str = "",
        student_id: str | None = None,
        role: str = "student",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        uname = (username or "").strip().lower()
        if not uname:
            raise ValueError("username 不能为空")
        ts = _iso(_utc_now(now))
        uid = f"usr_{uuid.uuid4().hex[:12]}"
        sid = (student_id or f"stu_{uname}").strip()
        dname = (display_name or uname).strip()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO users (user_id, username, display_name, student_id, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (uid, uname, dname, sid, password_hash, role, ts),
            )
            row = self._conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return dict(row)

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        uname = (username or "").strip().lower()
        if not uname:
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        return dict(row) if row is not None else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row is not None else None

    def count_users(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        return int(row["cnt"] or 0)

    def consume_daily_quota(
        self,
        subject_key: str,
        endpoint_group: str,
        daily_limit: int,
        *,
        amount: int = 1,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """原子校验并扣减按日限流额度（limit <= 0 表示不限制）。"""
        ts_dt = _utc_now(now)
        date_str = ts_dt.strftime("%Y-%m-%d")
        ts = _iso(ts_dt)
        key = (subject_key or "anonymous").strip()
        grp = (endpoint_group or "llm").strip()
        lim = int(daily_limit)
        inc = max(1, int(amount))

        with self._lock, self._conn:
            row = self._conn.execute(
                """
                SELECT count FROM api_quota_usage
                WHERE subject_key = ? AND usage_date = ? AND endpoint_group = ?
                """,
                (key, date_str, grp),
            ).fetchone()
            cur = int(row["count"]) if row is not None else 0
            if lim > 0 and cur + inc > lim:
                return {
                    "allowed": False,
                    "used": cur,
                    "limit": lim,
                    "remaining": max(0, lim - cur),
                    "usage_date": date_str,
                    "endpoint_group": grp,
                }
            new_cnt = cur + inc
            self._conn.execute(
                """
                INSERT INTO api_quota_usage (subject_key, usage_date, endpoint_group, count, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(subject_key, usage_date, endpoint_group) DO UPDATE SET
                    count = excluded.count,
                    updated_at = excluded.updated_at
                """,
                (key, date_str, grp, new_cnt, ts),
            )
        return {
            "allowed": True,
            "used": new_cnt,
            "limit": lim,
            "remaining": max(0, lim - new_cnt) if lim > 0 else -1,
            "usage_date": date_str,
            "endpoint_group": grp,
        }

    def get_daily_quota_summary(
        self,
        subject_key: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, int]:
        date_str = _utc_now(now).strftime("%Y-%m-%d")
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT endpoint_group, count FROM api_quota_usage
                WHERE subject_key = ? AND usage_date = ?
                """,
                ((subject_key or "anonymous").strip(), date_str),
            ).fetchall()
        return {str(r["endpoint_group"]): int(r["count"]) for r in rows}

    def save_runtime_session(
        self,
        session_id: str,
        session_type: str,
        student_id: str,
        payload: dict[str, Any],
        *,
        now: datetime | None = None,
    ) -> None:
        """持久化情景对话、费曼课堂与视频导出任务状态，避免重启或多请求丢状态。"""
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO runtime_sessions (session_id, session_type, student_id, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    session_type = excluded.session_type,
                    student_id = excluded.student_id,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (session_id, session_type, student_id, json.dumps(payload, ensure_ascii=False), ts),
            )

    def load_runtime_session(
        self,
        session_id: str,
        *,
        session_type: str | None = None,
    ) -> dict[str, Any] | None:
        if not session_id:
            return None
        with self._lock:
            if session_type:
                row = self._conn.execute(
                    "SELECT payload_json FROM runtime_sessions WHERE session_id = ? AND session_type = ?",
                    (session_id, session_type),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT payload_json FROM runtime_sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["payload_json"] or "{}")
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def delete_runtime_session(self, session_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM runtime_sessions WHERE session_id = ?", (session_id,))
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # 13. 分节互动微课持久化缓存（lesson_pack_cache，跨请求/跨学生/跨重启毫秒级复用）
    # ------------------------------------------------------------------
    def get_cached_lesson_pack(self, cache_key: str) -> dict[str, Any] | None:
        if not cache_key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT pack_json FROM lesson_pack_cache WHERE cache_key = ? LIMIT 1",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["pack_json"] or "{}")
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def save_cached_lesson_pack(
        self,
        cache_key: str,
        *,
        lesson_id: str,
        subject: str = "数学",
        grade: str = "",
        semester: str = "",
        generator_mode: str = "llm",
        pack_payload: dict[str, Any],
        now: datetime | None = None,
    ) -> None:
        if not cache_key:
            return
        ts = _iso(_utc_now(now))
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO lesson_pack_cache (
                    cache_key, lesson_id, subject, grade, semester,
                    generator_mode, pack_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    lesson_id = excluded.lesson_id,
                    subject = excluded.subject,
                    grade = excluded.grade,
                    semester = excluded.semester,
                    generator_mode = excluded.generator_mode,
                    pack_json = excluded.pack_json,
                    updated_at = excluded.updated_at
                """,
                (
                    cache_key,
                    lesson_id,
                    subject,
                    grade,
                    semester,
                    generator_mode,
                    json.dumps(pack_payload, ensure_ascii=False),
                    ts,
                ),
            )

    def delete_cached_lesson_pack(self, cache_key: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM lesson_pack_cache WHERE cache_key = ?", (cache_key,))
        return cur.rowcount > 0
