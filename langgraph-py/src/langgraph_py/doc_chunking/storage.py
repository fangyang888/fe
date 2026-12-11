"""SQLite 持久化存储模块：文件台账 + 父子卡片 DocStore + 向量本地缓存（零外部依赖）。

为什么用 SQLite？
SQLite 是 Python 内置（`import sqlite3`）的单文件关系型数据库：
- 不用装 MySQL/Docker，一个 `.db` 文件就能存百万行记录；
- 支持建索引 1 毫秒按 `doc_id`/`file_id`/`kb_id` 秒查与精准删除；
- 自带事务（ACID），写到一半断电会自动回滚，不会像大 JSON 文件一样写坏；
- 以后上生产切 PostgreSQL 时，这里的 SQL 语句 95% 都能直接复用！

本文件包含 2 个核心类（可以共用同一个 `kb_meta.db` 文件）：
1. SQLiteDocStore       -> 管 2 张表：`kb_files`（文件台账 + SHA-256 指纹）与 `kb_documents`（父子卡片）
2. SQLiteEmbeddingCache -> 管 1 张表：`embedding_cache`（按 `SHA-256(model + text)` 缓存向量，永久省钱！）
"""

from array import array
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from pydantic import BaseModel

from .schemas import Chunk, StructuredDocument


def compute_file_sha256(file_path: str | Path) -> str:
    """计算本地文件的 SHA-256 内容指纹（分块读取，大文件也不占内存）。"""
    h = hashlib.sha256()
    with Path(file_path).open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def compute_text_sha256(text: str) -> str:
    """计算任意字符串的 SHA-256 指纹。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class FileRecord(BaseModel):
    """文件台账表（`kb_files`）中的单条记录。"""

    file_id: str
    kb_id: str
    file_name: str
    file_path: str = ""
    content_hash: str
    status: str  # "indexing" | "ready" | "failed"
    doc_count: int = 0
    chunk_count: int = 0
    error_msg: str = ""
    updated_at: str = ""


class SQLiteDocStore:
    """基于 Python 内置 SQLite 的父子文档存储 + 知识库文件台账。

    接口与 LocalDocStore 完全兼容（`put_many` / `get` / `delete_by_file` / `clear`），
    可直接无缝注入 `StructuredRetriever`！
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False + WAL + busy_timeout：支持多线程并发读写不报 database is locked
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=30000")
        self._init_tables()

    def _init_tables(self) -> None:
        """首次启动自动建表和索引（IF NOT EXISTS 保证幂等、可重复执行）。"""
        with self._conn:
            # 表 1：文件台账表（记录每个上传文件的状态、SHA-256 指纹、切片数）
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_files (
                    file_id TEXT PRIMARY KEY,
                    kb_id TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    doc_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    error_msg TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_files_kb_name ON kb_files (kb_id, file_name)"
            )

            # 表 2：父子卡片表（存全部 StructuredDocument，供检索后父子双向展开）
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_documents (
                    doc_id TEXT PRIMARY KEY,
                    file_id TEXT NOT NULL,
                    kb_id TEXT NOT NULL,
                    parent_id TEXT,
                    node_type TEXT NOT NULL,
                    doc_json TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_docs_file_id ON kb_documents (file_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_docs_kb_id ON kb_documents (kb_id)"
            )

            # 表 3：切片原文表（存全部 Chunk 的 index_text 与元数据，用于免费本地 BM25 混合检索！）
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    kb_id TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    parent_doc_id TEXT,
                    node_type TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    breadcrumbs_json TEXT NOT NULL,
                    index_text TEXT NOT NULL,
                    content TEXT NOT NULL,
                    referenced_doc_ids_json TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_chunks_kb_id ON kb_chunks (kb_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_chunks_file_id ON kb_chunks (file_id)"
            )

    # -----------------------------------------------------------------
    # DocStore 核心接口（与 LocalDocStore 100% 兼容）
    # -----------------------------------------------------------------
    def put_many(self, docs: list[StructuredDocument]) -> None:
        """批量写入父子逻辑卡片（使用事务 + 参数化 `?` 占位符，高速且防 SQL 注入）。"""
        if not docs:
            return
        rows = [
            (
                doc.doc_id,
                doc.file_id,
                doc.kb_id,
                doc.parent_id,
                doc.node_type.value,
                doc.model_dump_json(),
            )
            for doc in docs
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO kb_documents
                    (doc_id, file_id, kb_id, parent_id, node_type, doc_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get(self, doc_id: str | None) -> StructuredDocument | None:
        """按 doc_id 毫秒级查出完整 StructuredDocument。"""
        if not doc_id:
            return None
        row = self._conn.execute(
            "SELECT doc_json FROM kb_documents WHERE doc_id = ?",
            (doc_id,),
        ).fetchone()
        if row is None:
            return None
        return StructuredDocument.model_validate_json(row["doc_json"])

    def list_documents(
        self,
        kb_id: str | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
    ) -> list[StructuredDocument]:
        """按过滤条件顺序读取逻辑文档卡片（用于提取教材目录大纲、按章节导学与出题）。"""
        conds: list[str] = []
        params: list[Any] = []
        if kb_id:
            conds.append("kb_id = ?")
            params.append(kb_id)
        if file_id:
            conds.append("file_id = ?")
            params.append(file_id)
        if node_type:
            conds.append("node_type = ?")
            params.append(node_type)

        where_sql = f" WHERE {' AND '.join(conds)}" if conds else ""
        rows = self._conn.execute(
            f"SELECT doc_json FROM kb_documents{where_sql} ORDER BY doc_id ASC",
            params,
        ).fetchall()
        return [StructuredDocument.model_validate_json(r["doc_json"]) for r in rows]

    def delete_by_file(self, file_id: str) -> int:
        """按 file_id 精准删除该文件的全部父子卡片及 BM25 切片，返回删除卡片条数。"""
        with self._conn:
            self._conn.execute("DELETE FROM kb_chunks WHERE file_id = ?", (file_id,))
            cur = self._conn.execute(
                "DELETE FROM kb_documents WHERE file_id = ?",
                (file_id,),
            )
        return cur.rowcount

    def put_chunks(self, chunks: list[Chunk]) -> None:
        """批量写入切片原文（供本地免费 BM25 关键词检索使用）。"""
        if not chunks:
            return
        rows = [
            (
                c.chunk_id,
                c.kb_id,
                c.file_id,
                c.doc_id,
                c.parent_doc_id or "",
                c.node_type.value,
                c.chunk_index,
                json.dumps(c.breadcrumbs, ensure_ascii=False),
                c.index_text,
                c.content,
                json.dumps(c.referenced_doc_ids, ensure_ascii=False),
            )
            for c in chunks
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO kb_chunks
                    (chunk_id, kb_id, file_id, doc_id, parent_doc_id, node_type,
                     chunk_index, breadcrumbs_json, index_text, content, referenced_doc_ids_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def load_chunks(
        self,
        kb_id: str | None = None,
        kb_ids: list[str] | None = None,
        file_id: str | None = None,
        node_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """按过滤条件读取切片记录（供 BM25 检索引擎计算关键词相关度；支持单 kb_id 或多 kb_ids 联查）。"""
        conds: list[str] = []
        params: list[Any] = []
        clean_kb_ids = [k.strip() for k in (kb_ids or []) if k and k.strip()]
        if clean_kb_ids:
            placeholders = ",".join("?" for _ in clean_kb_ids)
            conds.append(f"kb_id IN ({placeholders})")
            params.extend(clean_kb_ids)
        elif kb_id:
            conds.append("kb_id = ?")
            params.append(kb_id)
        if file_id:
            conds.append("file_id = ?")
            params.append(file_id)
        if node_type:
            conds.append("node_type = ?")
            params.append(node_type)

        where_sql = f" WHERE {' AND '.join(conds)}" if conds else ""
        rows = self._conn.execute(
            f"SELECT * FROM kb_chunks{where_sql}",
            params,
        ).fetchall()

        return [
            {
                "chunk_id": r["chunk_id"],
                "kb_id": r["kb_id"],
                "file_id": r["file_id"],
                "doc_id": r["doc_id"],
                "parent_doc_id": r["parent_doc_id"] or None,
                "node_type": r["node_type"],
                "chunk_index": int(r["chunk_index"]),
                "breadcrumbs": json.loads(r["breadcrumbs_json"]),
                "index_text": r["index_text"],
                "content": r["content"],
                "referenced_doc_ids": json.loads(r["referenced_doc_ids_json"]),
            }
            for r in rows
        ]

    def clear(self) -> None:
        """清空所有文档卡片、切片与文件台账（仅在重建全库时使用）。"""
        with self._conn:
            self._conn.execute("DELETE FROM kb_chunks")
            self._conn.execute("DELETE FROM kb_documents")
            self._conn.execute("DELETE FROM kb_files")

    def __len__(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM kb_documents").fetchone()
        return int(row["cnt"]) if row else 0

    # -----------------------------------------------------------------
    # 文件台账管理接口（供 KnowledgeBaseManager 做幂等去重与状态机追踪）
    # -----------------------------------------------------------------
    def upsert_file_record(self, record: FileRecord) -> None:
        """新增或更新文件台账记录。"""
        updated = record.updated_at or _utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO kb_files
                    (file_id, kb_id, file_name, file_path, content_hash, status,
                     doc_count, chunk_count, error_msg, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.file_id,
                    record.kb_id,
                    record.file_name,
                    record.file_path,
                    record.content_hash,
                    record.status,
                    record.doc_count,
                    record.chunk_count,
                    record.error_msg,
                    updated,
                ),
            )

    def get_file_by_id(self, file_id: str) -> FileRecord | None:
        row = self._conn.execute(
            "SELECT * FROM kb_files WHERE file_id = ?",
            (file_id,),
        ).fetchone()
        return self._row_to_file_record(row) if row else None

    def get_file_by_name(self, kb_id: str, file_name: str) -> FileRecord | None:
        """按 (kb_id, file_name) 查找同名文件，用于上传时判断是否重复或需要更新。"""
        row = self._conn.execute(
            "SELECT * FROM kb_files WHERE kb_id = ? AND file_name = ? ORDER BY updated_at DESC LIMIT 1",
            (kb_id, file_name),
        ).fetchone()
        return self._row_to_file_record(row) if row else None

    def list_files(self, kb_id: str | None = None) -> list[FileRecord]:
        """列出指定知识库（或全部知识库）的文件台账。"""
        if kb_id:
            rows = self._conn.execute(
                "SELECT * FROM kb_files WHERE kb_id = ? ORDER BY updated_at DESC",
                (kb_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM kb_files ORDER BY kb_id, updated_at DESC"
            ).fetchall()
        return [self._row_to_file_record(r) for r in rows]

    def delete_file_record(self, file_id: str) -> bool:
        """删除文件台账记录（安全删除的最后一步）。"""
        with self._conn:
            cur = self._conn.execute("DELETE FROM kb_files WHERE file_id = ?", (file_id,))
        return cur.rowcount > 0

    @staticmethod
    def _row_to_file_record(row: sqlite3.Row) -> FileRecord:
        return FileRecord(
            file_id=row["file_id"],
            kb_id=row["kb_id"],
            file_name=row["file_name"],
            file_path=row["file_path"],
            content_hash=row["content_hash"],
            status=row["status"],
            doc_count=row["doc_count"],
            chunk_count=row["chunk_count"],
            error_msg=row["error_msg"],
            updated_at=row["updated_at"],
        )

    def close(self) -> None:
        self._conn.close()


class SQLiteEmbeddingCache:
    """基于 SQLite 的本地向量缓存（省钱神器！同一模型 + 同一文本永远只算 1 次向量）。

    存储优化：
    使用 Python 标准库 `array('f')` 将 1024 维浮点数列表打包为 4KB 二进制 BLOB，
    比存 JSON 字符串体积小 4 倍、读取速度快 10 倍，且完全零外部依赖！
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=30000")
        self._init_table()

    def _init_table(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS embedding_cache (
                    cache_key TEXT PRIMARY KEY,
                    model TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector_blob BLOB NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_embed_cache_model ON embedding_cache (model)"
            )

    @staticmethod
    def make_key(model: str, text: str) -> str:
        """把模型名 + 原文一起算 SHA-256：换模型自动隔离缓存，绝不混用不同模型的向量！"""
        return compute_text_sha256(f"{model}\n{text}")

    @staticmethod
    def _pack_vector(vec: list[float]) -> bytes:
        return array("f", vec).tobytes()

    @staticmethod
    def _unpack_vector(blob: bytes) -> list[float]:
        arr = array("f")
        arr.frombytes(blob)
        return arr.tolist()

    def get_many(self, model: str, texts: list[str]) -> dict[str, list[float]]:
        """批量查缓存，返回 `{cache_key: vector}` 字典（只包含命中的项）。"""
        if not texts:
            return {}
        keys = list(dict.fromkeys(self.make_key(model, t) for t in texts))
        found: dict[str, list[float]] = {}

        # SQLite 单次 IN 参数有上限（通常 999），按 500 个一批查询确保超大文档零报错
        for start in range(0, len(keys), 500):
            batch_keys = keys[start : start + 500]
            placeholders = ",".join("?" for _ in batch_keys)
            rows = self._conn.execute(
                f"SELECT cache_key, vector_blob FROM embedding_cache WHERE cache_key IN ({placeholders})",
                batch_keys,
            ).fetchall()
            for r in rows:
                found[r["cache_key"]] = self._unpack_vector(r["vector_blob"])
        return found

    def put_many(self, model: str, text_vector_pairs: list[tuple[str, list[float]]]) -> None:
        """批量把新算出来的向量写入本地缓存。"""
        if not text_vector_pairs:
            return
        now = _utc_now_iso()
        rows = [
            (
                self.make_key(model, text),
                model,
                len(vec),
                self._pack_vector(vec),
                now,
            )
            for text, vec in text_vector_pairs
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO embedding_cache
                    (cache_key, model, dim, vector_blob, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )

    def stats(self) -> dict[str, Any]:
        """查看缓存里总共攒了多少条向量（按模型分组）。"""
        rows = self._conn.execute(
            "SELECT model, COUNT(*) AS cnt, MAX(dim) AS dim FROM embedding_cache GROUP BY model"
        ).fetchall()
        by_model = {r["model"]: {"count": r["cnt"], "dim": r["dim"]} for r in rows}
        total = sum(v["count"] for v in by_model.values())
        return {"total_cached_vectors": total, "by_model": by_model}

    def close(self) -> None:
        self._conn.close()
