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
                    PRIMARY KEY (student_id, word)
                );
                CREATE INDEX IF NOT EXISTS idx_vocab_student_due
                    ON vocab_mastery (student_id, next_review_at);
                """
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
                        "require_unit": src_q.require_unit if src_q else None,
                        "reference_solution": src_q.reference_solution if src_q else "",
                        "knowledge_keys": k_keys,
                        "mistake_types": [m.value for m in qr.mistake_types],
                        "kid_friendly_feedback": qr.kid_friendly_feedback,
                        "rewrite_demo": qr.rewrite_demo,
                        "evidence_doc_ids": qr.evidence_doc_ids,
                        "evidence_paths": qr.evidence_paths,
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

    # ------------------------------------------------------------------
    # 3. 错题本查询与遗忘曲线状态推进（mistake_book）
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_mistake(row: sqlite3.Row) -> MistakeRecord:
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
    ) -> list[MistakeRecord]:
        with self._lock:
            if status is not None:
                rows = self._conn.execute(
                    "SELECT * FROM mistake_book WHERE student_id = ? AND status = ? ORDER BY updated_at DESC",
                    (student_id, status.value),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM mistake_book WHERE student_id = ? ORDER BY updated_at DESC",
                    (student_id,),
                ).fetchall()
        return [self._row_to_mistake(r) for r in rows]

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
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """记录一次英语听写结果并按艾宾浩斯遗忘曲线 `[1, 3, 7, 14]` 天推进复测排期。"""
        clean_word = (word or "").strip()
        if not clean_word:
            raise ValueError("word 不能为空")
        ts_dt = _utc_now(now)
        ts = _iso(ts_dt)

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
                eff_unit = unit_key
                eff_meaning = meaning_cn
            else:
                old_fam = float(row["familiarity"])
                old_attempts = int(row["attempt_count"])
                old_wrong = int(row["wrong_count"])
                old_stage = int(row["review_stage"])
                eff_unit = unit_key or str(row["unit_key"])
                eff_meaning = meaning_cn or str(row["meaning_cn"])

            score_val = 1.0 if correct else 0.0
            new_fam = round(score_val if old_attempts == 0 else (EMA_ALPHA_NEW * score_val + EMA_ALPHA_OLD * old_fam), 4)
            new_attempts = old_attempts + 1
            new_wrong = old_wrong if correct else (old_wrong + 1)
            if correct:
                days_idx = min(old_stage, len(FORGETTING_CURVE_DAYS) - 1)
                next_dt = ts_dt + timedelta(days=FORGETTING_CURVE_DAYS[days_idx])
                new_stage = min(old_stage + 1, len(FORGETTING_CURVE_DAYS))
                last_wrong = ""
            else:
                # 拼错立即归零阶段，当天需优先复练
                next_dt = ts_dt
                new_stage = 0
                last_wrong = wrong_spelling.strip()

            self._conn.execute(
                """
                INSERT INTO vocab_mastery (
                    student_id, word, unit_key, meaning_cn, familiarity,
                    attempt_count, wrong_count, review_stage, last_wrong_spelling,
                    next_review_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, word) DO UPDATE SET
                    unit_key = excluded.unit_key,
                    meaning_cn = excluded.meaning_cn,
                    familiarity = excluded.familiarity,
                    attempt_count = excluded.attempt_count,
                    wrong_count = excluded.wrong_count,
                    review_stage = excluded.review_stage,
                    last_wrong_spelling = excluded.last_wrong_spelling,
                    next_review_at = excluded.next_review_at,
                    updated_at = excluded.updated_at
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
