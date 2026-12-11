"""ChinaTextbook 教材精准增量同步器（支持按学段/学科/版本过滤 + 自动合并 .pdf.N 分片 + 结构化清单）。

专为对接 `doc_chunking`（KnowledgeBaseManager）设计，采用两阶段解耦：
- 阶段 1（本模块核心）：通过 GitHub Trees API 精准拉取目标教材 PDF（不 clone 43GB 历史），
  自动合并超过 50MB 的 `.pdf.1` / `.pdf.2` 分片，校验 PDF 完整性与页数，
  并在目标目录生成带年级/学科/版本元数据的 `manifest.json`（0 AI 费用，支持增量跳过与断点续传）。
- 阶段 2（后续按需触发）：读取 `manifest.json`，按年级/学科筛选后调用 `kb.add_file(kb_id=book.recommended_kb_id, ...)`。

最简用法：
    from langgraph_py.doc_chunking import ChinaTextbookSyncer, PRIMARY_CORE_PREFIXES

    syncer = ChinaTextbookSyncer(output_dir="data/china_textbook")
    summary = syncer.sync(prefixes=PRIMARY_CORE_PREFIXES)
    print(summary.summary())

命令行用法：
    uv run python -m langgraph_py.doc_chunking.textbook_sync
    uv run python -m langgraph_py.doc_chunking.textbook_sync --prefix "小学/数学/北师大版/"
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Sequence
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from .kb_manager import FileIngestReport, KnowledgeBaseManager
from .storage import compute_file_sha256

DEFAULT_REPO = "TapXWorld/ChinaTextbook"
DEFAULT_BRANCH = "master"

# 推荐起步包：小学语数英主力三科单版本（共 32 册，约 520 MB）
PRIMARY_CORE_PREFIXES: tuple[str, ...] = (
    "小学/语文/统编版/",
    "小学/数学/人教版/",
    "小学/英语/人教版（PEP）（三年级起点）（主编：吴欣）/",
)

_SPLIT_PDF_RE = re.compile(r"^(?P<base>.+\.pdf)\.(?P<part>\d+)$", re.IGNORECASE)

_GRADE_MAP: list[tuple[str, int]] = [
    ("一年级", 1),
    ("二年级", 2),
    ("三年级", 3),
    ("四年级", 4),
    ("五年级", 5),
    ("六年级", 6),
    ("七年级", 7),
    ("八年级", 8),
    ("九年级", 9),
    ("初一", 7),
    ("初二", 8),
    ("初三", 9),
    ("高一", 10),
    ("高二", 11),
    ("高三", 12),
]

_STAGE_SLUG_MAP: dict[str, str] = {
    "小学": "primary",
    "小学（五•四学制）": "primary_54",
    "初中": "middle",
    "初中（五•四学制）": "middle_54",
    "高中": "high",
    "大学": "university",
}

_SUBJECT_SLUG_MAP: dict[str, str] = {
    "语文": "chinese",
    "数学": "math",
    "英语": "english",
    "科学": "science",
    "道德与法治": "morality",
    "物理": "physics",
    "化学": "chemistry",
    "生物": "biology",
    "历史": "history",
    "地理": "geography",
    "音乐": "music",
    "美术": "art",
    "体育与健康": "pe",
    "艺术": "arts",
}

_EDITION_KEYWORD_SLUGS: list[tuple[str, str]] = [
    ("统编", "tongbian"),
    ("PEP", "pep"),
    ("人教版（精通）", "renjiao_jingtong"),
    ("人教版", "renjiao"),
    ("北师大", "beishida"),
    ("苏教", "sujiao"),
    ("译林", "yilin"),
    ("外研", "waiyan"),
    ("冀教", "jijiao"),
    ("沪教", "hujiao"),
    ("青岛", "qingdao"),
    ("北京版", "beijing"),
    ("西南大学", "xinandaxue"),
    ("教科版", "jiaoke"),
    ("闽教", "minjiao"),
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slugify_edition(edition: str) -> str:
    if not edition:
        return "default"
    for keyword, slug in _EDITION_KEYWORD_SLUGS:
        if keyword.lower() in edition.lower():
            return slug
    short_hash = hashlib.md5(edition.encode("utf-8")).hexdigest()[:6]
    return f"ed_{short_hash}"


def parse_textbook_metadata(relative_path: str) -> dict[str, Any]:
    """从仓库相对路径自动解析学段、学科、版本、年级、学期与推荐 kb_id。"""
    normalized = relative_path.strip("/")
    parts = normalized.split("/")
    stage = parts[0] if len(parts) >= 1 else ""
    subject = parts[1] if len(parts) >= 2 else ""
    edition = parts[2] if len(parts) >= 4 else ""
    filename = parts[-1] if parts else normalized

    # 先剔除“（三年级起点）/（一年级起点）”等起点标注，避免误把起点年级当成本册年级
    cleaned_filename = re.sub(r"[（(][^）)]*起点[）)]", "", filename)

    grade = ""
    grade_num: int | None = None
    for label, num in _GRADE_MAP:
        if label in cleaned_filename:
            grade = label
            grade_num = num
            break

    semester = ""
    if "上册" in filename:
        semester = "上册"
    elif "下册" in filename:
        semester = "下册"
    elif "全一册" in filename or "全册" in filename:
        semester = "全一册"

    stage_slug = _STAGE_SLUG_MAP.get(stage) or f"s_{hashlib.md5(stage.encode('utf-8')).hexdigest()[:4]}"
    subject_slug = _SUBJECT_SLUG_MAP.get(subject) or f"sub_{hashlib.md5(subject.encode('utf-8')).hexdigest()[:4]}"
    edition_slug = _slugify_edition(edition)
    recommended_kb_id = f"k12_{stage_slug}_{subject_slug}_{edition_slug}"

    return {
        "stage": stage,
        "subject": subject,
        "edition": edition,
        "grade": grade,
        "grade_num": grade_num,
        "semester": semester,
        "recommended_kb_id": recommended_kb_id,
    }


def _compute_source_fingerprint(parts: Sequence[RemotePart]) -> str:
    payload = "|".join(f"{p.remote_path}:{p.sha}:{p.size}" for p in sorted(parts, key=lambda x: x.part_index))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _verify_pdf_file(path: Path) -> tuple[bool, int | None, str]:
    """校验 PDF 文件头与可读性，返回 `(是否有效, 页数, 错误信息)`。"""
    if not path.exists() or path.stat().st_size < 16:
        return False, None, "文件不存在或体积异常"

    with path.open("rb") as f:
        header = f.read(8)
    if not header.startswith(b"%PDF-"):
        return False, None, f"无效 PDF 文件头: {header!r}"

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count <= 0:
            return False, 0, "PDF 页数为 0"
        return True, page_count, ""
    except ImportError:
        return True, None, ""
    except Exception as exc:
        return False, None, f"pypdf 校验失败: {type(exc).__name__}: {exc}"


class RemotePart(BaseModel):
    """GitHub 仓库中的单个远端文件（普通 PDF 为单分片，拆分 PDF 为多份 .pdf.1/.pdf.2）。"""

    remote_path: str
    sha: str
    size: int = Field(ge=0)
    part_index: int = Field(default=0, ge=0)


class TextbookEntry(BaseModel):
    """单本教材的完整元数据与同步状态记录（写入 manifest.json）。"""

    book_id: str
    relative_path: str
    local_path: str
    stage: str = ""
    subject: str = ""
    edition: str = ""
    grade: str = ""
    grade_num: int | None = None
    semester: str = ""
    recommended_kb_id: str = ""
    is_split: bool = False
    parts: list[RemotePart] = Field(default_factory=list)
    expected_size: int = Field(default=0, ge=0)
    actual_size: int = Field(default=0, ge=0)
    sha256: str = ""
    source_fingerprint: str = ""
    page_count: int | None = None
    status: str = "pending"  # "pending" | "ready" | "failed"
    error_msg: str = ""
    synced_at: str = ""


class TextbookManifest(BaseModel):
    """本地教材仓元数据总清单（`manifest.json`）。"""

    repo: str = DEFAULT_REPO
    branch: str = DEFAULT_BRANCH
    updated_at: str = ""
    prefixes: list[str] = Field(default_factory=list)
    books: list[TextbookEntry] = Field(default_factory=list)


class TextbookSyncSummary(BaseModel):
    """单次教材同步汇总报告。"""

    output_dir: str
    manifest_path: str
    total_books: int = 0
    downloaded: int = 0
    merged_books: int = 0
    skipped: int = 0
    failed: list[str] = Field(default_factory=list)
    total_bytes: int = 0

    def summary(self) -> str:
        mb = self.total_bytes / (1024 * 1024)
        lines = [
            f"📚 ChinaTextbook 教材同步完成 | 目录={self.output_dir}",
            f"   目标教材={self.total_books} 册 | 新下载={self.downloaded} | 合并分片={self.merged_books} "
            f"| 跳过(已就绪)={self.skipped} | 失败={len(self.failed)} | 总大小={mb:.1f} MB",
            f"   清单文件={self.manifest_path}",
        ]
        if self.failed:
            lines.append(f"   ❌ 失败明细: {'; '.join(self.failed[:5])}")
        return "\n".join(lines)


class TextbookIngestSummary(BaseModel):
    """阶段 2（按需入库 KnowledgeBaseManager）的批量执行汇总。"""

    kb_storage_dir: str
    parser_name: str
    matched_books: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: list[str] = Field(default_factory=list)
    total_docs: int = 0
    total_chunks: int = 0
    cache_hits: int = 0
    api_embedded: int = 0
    reports: list[FileIngestReport] = Field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"🧠 教材知识库入库完成 | 目录={self.kb_storage_dir} | 解析器={self.parser_name}",
            f"   匹配教材={self.matched_books} 册 | 新增={self.added} | 更新={self.updated} "
            f"| 跳过(0费用)={self.skipped} | 失败={len(self.failed)}",
            f"   产出卡片={self.total_docs} | 切片={self.total_chunks} | 向量缓存命中={self.cache_hits} | 实际调API={self.api_embedded}",
        ]
        if self.failed:
            lines.append(f"   ❌ 失败明细: {'; '.join(self.failed[:5])}")
        return "\n".join(lines)


def group_remote_blobs(
    tree_items: Sequence[dict[str, Any]],
    prefixes: Sequence[str],
) -> list[TextbookEntry]:
    """根据前缀过滤 GitHub Trees 条目，并自动把 `.pdf.1` / `.pdf.2` 归组到同一本逻辑教材。"""
    normalized_prefixes = tuple(p.lstrip("/") for p in prefixes if p and p.strip())
    grouped: dict[str, list[RemotePart]] = {}

    for item in tree_items:
        if item.get("type") != "blob":
            continue
        path = str(item.get("path", "")).lstrip("/")
        if not path:
            continue
        if normalized_prefixes and not any(path.startswith(pref) for pref in normalized_prefixes):
            continue

        sha = str(item.get("sha", ""))
        size = int(item.get("size", 0) or 0)

        split_match = _SPLIT_PDF_RE.match(path)
        if split_match:
            logical_path = split_match.group("base")
            part_idx = int(split_match.group("part"))
            grouped.setdefault(logical_path, []).append(
                RemotePart(remote_path=path, sha=sha, size=size, part_index=part_idx)
            )
        elif path.lower().endswith(".pdf"):
            grouped.setdefault(path, []).append(
                RemotePart(remote_path=path, sha=sha, size=size, part_index=0)
            )

    entries: list[TextbookEntry] = []
    for logical_path, parts in grouped.items():
        ordered_parts = sorted(parts, key=lambda p: (p.part_index, p.remote_path))
        is_split = any(p.part_index > 0 for p in ordered_parts)
        meta = parse_textbook_metadata(logical_path)
        book_id = f"tb_{hashlib.sha256(logical_path.encode('utf-8')).hexdigest()[:12]}"
        entries.append(
            TextbookEntry(
                book_id=book_id,
                relative_path=logical_path,
                local_path=logical_path,
                stage=meta["stage"],
                subject=meta["subject"],
                edition=meta["edition"],
                grade=meta["grade"],
                grade_num=meta["grade_num"],
                semester=meta["semester"],
                recommended_kb_id=meta["recommended_kb_id"],
                is_split=is_split,
                parts=ordered_parts,
                expected_size=sum(p.size for p in ordered_parts),
                source_fingerprint=_compute_source_fingerprint(ordered_parts),
            )
        )

    semester_order = {"上册": 1, "下册": 2, "全一册": 3, "": 9}
    entries.sort(
        key=lambda e: (
            e.stage,
            e.subject,
            e.edition,
            e.grade_num if e.grade_num is not None else 99,
            semester_order.get(e.semester, 9),
            e.relative_path,
        )
    )
    return entries


class ChinaTextbookSyncer:
    """从 GitHub `TapXWorld/ChinaTextbook` 按需拉取、合并并管理本地教材仓。"""

    def __init__(
        self,
        output_dir: str | Path = "data/china_textbook",
        repo: str = DEFAULT_REPO,
        branch: str = DEFAULT_BRANCH,
        github_token: str | None = None,
        raw_base_url: str | None = None,
        timeout_seconds: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.output_dir / "manifest.json"
        self.repo = repo
        self.branch = branch
        self.github_token = github_token or os.getenv("GITHUB_TOKEN")
        self.raw_base_url = (raw_base_url or f"https://raw.githubusercontent.com/{repo}/{branch}").rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._manifest_lock = threading.Lock()

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": "langgraph-py-textbook-sync/1.0"}
        if self.github_token:
            headers["Authorization"] = f"Bearer {self.github_token}"
        return headers

    def fetch_remote_tree(self) -> list[dict[str, Any]]:
        """拉取 GitHub 仓库完整目录树（单次轻量 API 请求，无需 git clone）。"""
        url = f"https://api.github.com/repos/{self.repo}/git/trees/{self.branch}?recursive=1"
        with httpx.Client(headers=self._headers(), follow_redirects=True, timeout=30.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            payload = resp.json()
        tree = payload.get("tree")
        if not isinstance(tree, list):
            raise RuntimeError(f"GitHub Trees API 返回异常: {str(payload)[:300]}")
        return tree

    def load_manifest(self) -> TextbookManifest:
        """加载本地已有 manifest.json；不存在时返回空清单。"""
        if not self.manifest_path.exists():
            return TextbookManifest(repo=self.repo, branch=self.branch)
        return TextbookManifest.model_validate_json(self.manifest_path.read_text(encoding="utf-8"))

    def save_manifest(self, manifest: TextbookManifest) -> None:
        """原子写入 manifest.json，避免中断导致清单文件损坏。"""
        manifest.updated_at = _utc_now_iso()
        tmp_path = self.manifest_path.with_suffix(".json.tmp")
        tmp_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp_path, self.manifest_path)

    def _build_raw_url(self, remote_path: str) -> str:
        encoded = quote(remote_path.lstrip("/"), safe="/")
        return f"{self.raw_base_url}/{encoded}"

    def _download_single_blob(
        self,
        client: httpx.Client,
        part: RemotePart,
        dest_path: Path,
    ) -> None:
        """下载单个远端文件（支持断点续传 + 自动重试 + 字节数校验 + 原子落盘）。"""
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest_path.with_name(dest_path.name + ".downloading")
        url = self._build_raw_url(part.remote_path)

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                existing_bytes = tmp_path.stat().st_size if tmp_path.exists() else 0
                if part.size > 0 and existing_bytes > part.size:
                    tmp_path.unlink(missing_ok=True)
                    existing_bytes = 0

                req_headers: dict[str, str] = {}
                mode = "wb"
                if existing_bytes > 0 and (part.size == 0 or existing_bytes < part.size):
                    req_headers["Range"] = f"bytes={existing_bytes}-"
                    mode = "ab"

                with client.stream("GET", url, headers=req_headers) as resp:
                    if resp.status_code == 416:
                        tmp_path.unlink(missing_ok=True)
                        continue
                    resp.raise_for_status()
                    if mode == "ab" and resp.status_code != 206:
                        # 服务器未返回 206 Partial Content 时回退为全量覆盖写入
                        mode = "wb"
                    with tmp_path.open(mode) as fp:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                            if chunk:
                                fp.write(chunk)

                actual = tmp_path.stat().st_size
                if part.size > 0 and actual != part.size:
                    raise IOError(f"下载大小不匹配: 预期 {part.size}B, 实际 {actual}B ({part.remote_path})")

                os.replace(tmp_path, dest_path)
                return
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(min(2.0 * attempt, 6.0))

        raise RuntimeError(f"下载失败 ({part.remote_path}): {last_err}")

    def _sync_one_book(
        self,
        entry: TextbookEntry,
        existing_map: dict[str, TextbookEntry],
        force: bool,
        verify_pdf: bool,
    ) -> tuple[str, TextbookEntry]:
        """同步单本教材（自动处理跳过、直下、或分片合并与 PDF 校验）。"""
        target_path = self.output_dir / entry.local_path
        prev = existing_map.get(entry.relative_path)

        # 增量跳过：指纹一致 + 本地文件存在 + 体积匹配 + 上次已校验 ready
        if (
            not force
            and prev is not None
            and prev.status == "ready"
            and prev.source_fingerprint == entry.source_fingerprint
            and target_path.exists()
            and (entry.expected_size == 0 or target_path.stat().st_size == entry.expected_size)
        ):
            return "skipped", prev

        timeout = httpx.Timeout(connect=20.0, read=self.timeout_seconds, write=30.0, pool=30.0)
        try:
            with httpx.Client(headers=self._headers(), follow_redirects=True, timeout=timeout) as client:
                if not entry.is_split and len(entry.parts) == 1:
                    self._download_single_blob(client, entry.parts[0], target_path)
                else:
                    # 拆分教材：先逐片下载到临时分片文件，再按 part_index 顺序合并
                    part_paths: list[Path] = []
                    try:
                        for part in entry.parts:
                            part_dest = target_path.with_name(f"{target_path.name}.part{part.part_index}")
                            self._download_single_blob(client, part, part_dest)
                            part_paths.append(part_dest)

                        merge_tmp = target_path.with_name(target_path.name + ".merging")
                        with merge_tmp.open("wb") as out_fp:
                            for p_path in part_paths:
                                with p_path.open("rb") as in_fp:
                                    while True:
                                        buf = in_fp.read(1024 * 1024)
                                        if not buf:
                                            break
                                        out_fp.write(buf)
                        os.replace(merge_tmp, target_path)
                    finally:
                        for p_path in part_paths:
                            p_path.unlink(missing_ok=True)

            actual_size = target_path.stat().st_size
            if entry.expected_size > 0 and actual_size != entry.expected_size:
                raise IOError(f"合并后大小不匹配: 预期 {entry.expected_size}B, 实际 {actual_size}B")

            page_count: int | None = None
            if verify_pdf:
                ok, page_count, err = _verify_pdf_file(target_path)
                if not ok:
                    raise ValueError(err)

            updated = entry.model_copy(
                update={
                    "actual_size": actual_size,
                    "sha256": compute_file_sha256(target_path),
                    "page_count": page_count,
                    "status": "ready",
                    "error_msg": "",
                    "synced_at": _utc_now_iso(),
                }
            )
            action = "merged" if entry.is_split else "downloaded"
            return action, updated
        except Exception as exc:
            failed_entry = entry.model_copy(
                update={
                    "status": "failed",
                    "error_msg": f"{type(exc).__name__}: {exc}",
                    "synced_at": _utc_now_iso(),
                }
            )
            return "failed", failed_entry

    def sync(
        self,
        prefixes: Sequence[str] = PRIMARY_CORE_PREFIXES,
        max_workers: int = 4,
        force: bool = False,
        verify_pdf: bool = True,
        tree_items: Sequence[dict[str, Any]] | None = None,
        on_progress: Callable[[str, TextbookEntry, int, int], None] | None = None,
    ) -> TextbookSyncSummary:
        """执行阶段 1 精准增量同步：过滤 -> 并发拉取/合并 -> 校验 -> 原子写 manifest.json。"""
        remote_tree = list(tree_items) if tree_items is not None else self.fetch_remote_tree()
        target_books = group_remote_blobs(remote_tree, prefixes=prefixes)

        manifest = self.load_manifest()
        existing_map = {b.relative_path: b for b in manifest.books}
        merged_prefixes = sorted(set(manifest.prefixes) | {p.lstrip("/") for p in prefixes if p and p.strip()})
        manifest.prefixes = merged_prefixes

        summary = TextbookSyncSummary(
            output_dir=str(self.output_dir.resolve()),
            manifest_path=str(self.manifest_path.resolve()),
            total_books=len(target_books),
        )

        if not target_books:
            self.save_manifest(manifest)
            return summary

        completed = 0
        workers = max(1, min(int(max_workers), len(target_books)))

        def _record_result(action: str, book: TextbookEntry) -> None:
            nonlocal completed
            with self._manifest_lock:
                completed += 1
                existing_map[book.relative_path] = book
                manifest.books = sorted(
                    existing_map.values(),
                    key=lambda e: (e.stage, e.subject, e.edition, e.grade_num or 99, e.semester, e.relative_path),
                )
                self.save_manifest(manifest)

                if action == "skipped":
                    summary.skipped += 1
                elif action == "downloaded":
                    summary.downloaded += 1
                elif action == "merged":
                    summary.downloaded += 1
                    summary.merged_books += 1
                else:
                    summary.failed.append(f"{book.relative_path}: {book.error_msg}")

                if book.status == "ready":
                    summary.total_bytes += book.actual_size

                if on_progress is not None:
                    on_progress(action, book, completed, len(target_books))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(self._sync_one_book, book, dict(existing_map), force, verify_pdf)
                for book in target_books
            ]
            for fut in as_completed(futures):
                action, book = fut.result()
                _record_result(action, book)

        return summary

    def filter_manifest_books(
        self,
        stage: str | None = None,
        subject: str | None = None,
        edition_contains: str | None = None,
        grade_num: int | None = None,
        semester: str | None = None,
        book_ids: Sequence[str] | None = None,
        only_ready: bool = True,
    ) -> list[TextbookEntry]:
        """按学段/学科/版本/年级/学期筛选本地 manifest.json 中已同步的教材。"""
        manifest = self.load_manifest()
        id_set = set(book_ids) if book_ids else None
        results: list[TextbookEntry] = []
        for b in manifest.books:
            if only_ready and b.status != "ready":
                continue
            if stage and b.stage != stage:
                continue
            if subject and b.subject != subject:
                continue
            if edition_contains and edition_contains not in b.edition:
                continue
            if grade_num is not None and b.grade_num != grade_num:
                continue
            if semester and b.semester != semester:
                continue
            if id_set is not None and b.book_id not in id_set:
                continue
            results.append(b)
        return results

    def ingest_to_kb(
        self,
        kb: KnowledgeBaseManager,
        stage: str | None = None,
        subject: str | None = None,
        edition_contains: str | None = None,
        grade_num: int | None = None,
        semester: str | None = None,
        book_ids: Sequence[str] | None = None,
        kb_id_override: str | None = None,
        force: bool = False,
        on_progress: Callable[[str, TextbookEntry, FileIngestReport | None, int, int], None] | None = None,
    ) -> TextbookIngestSummary:
        """阶段 2：按需把本地已同步教材增量导入 KnowledgeBaseManager（自动按学科/版本隔离 kb_id）。"""
        books = self.filter_manifest_books(
            stage=stage,
            subject=subject,
            edition_contains=edition_contains,
            grade_num=grade_num,
            semester=semester,
            book_ids=book_ids,
            only_ready=True,
        )
        summary = TextbookIngestSummary(
            kb_storage_dir=str(kb.storage_dir.resolve()),
            parser_name=kb.parser_name,
            matched_books=len(books),
        )

        for idx, book in enumerate(books, start=1):
            pdf_path = self.output_dir / book.local_path
            target_kb_id = kb_id_override or book.recommended_kb_id or "k12_default"
            clean_title = (
                f"{book.subject}·{book.grade}{book.semester}"
                if book.subject and book.grade
                else pdf_path.stem
            )
            try:
                report = kb.add_file(
                    kb_id=target_kb_id,
                    file_path=pdf_path,
                    page_title=clean_title,
                    force=force,
                )
                summary.reports.append(report)
                summary.total_docs += report.doc_count
                summary.total_chunks += report.chunk_count
                summary.cache_hits += report.cache_hits
                summary.api_embedded += report.api_embedded
                if report.action == "added":
                    summary.added += 1
                elif report.action == "updated":
                    summary.updated += 1
                else:
                    summary.skipped += 1
                if on_progress is not None:
                    on_progress(report.action, book, report, idx, len(books))
            except Exception as exc:
                summary.failed.append(f"{book.relative_path}: {type(exc).__name__}: {exc}")
                if on_progress is not None:
                    on_progress("failed", book, None, idx, len(books))

        return summary


def _cli() -> None:
    parser = argparse.ArgumentParser(description="精准增量同步 TapXWorld/ChinaTextbook 教材并按需入库 doc_chunking")
    parser.add_argument(
        "--output-dir",
        default="data/china_textbook",
        help="本地教材存放目录（默认 data/china_textbook）",
    )
    parser.add_argument(
        "--prefix",
        action="append",
        dest="prefixes",
        help="阶段 1 要同步的目录前缀，可多次指定；不传时默认同步小学语数英主力三科",
    )
    parser.add_argument("--workers", type=int, default=4, help="并发下载线程数（默认 4）")
    parser.add_argument("--force", action="store_true", help="强制重新下载或重新入库")
    parser.add_argument("--no-verify-pdf", action="store_true", help="跳过 pypdf 页数校验")

    # 阶段 2：按需入库参数
    parser.add_argument("--ingest", action="store_true", help="执行阶段 2：将 manifest.json 中匹配的教材导入 doc_chunking 知识库")
    parser.add_argument("--kb-dir", default="data/k12_kb_data", help="知识库存储目录（默认 data/k12_kb_data）")
    parser.add_argument("--parser", dest="parser_provider", default="docling", help="文档解析器：docling（默认本地免费）| aliyun")
    parser.add_argument("--enable-ocr", action="store_true", help="Docling 开启 OCR（原生文字层电子课本默认关闭以大幅提速）")
    parser.add_argument("--subject", default=None, help="筛选学科（如 数学 / 语文 / 英语）")
    parser.add_argument("--grade", type=int, default=None, help="筛选年级数字（如 3 表示三年级）")
    parser.add_argument("--semester", default=None, help="筛选学期（如 上册 / 下册）")
    parser.add_argument("--edition", default=None, help="筛选出版社版本关键字（如 人教版 / 统编版 / PEP）")
    args = parser.parse_args()

    syncer = ChinaTextbookSyncer(output_dir=args.output_dir)

    if args.ingest:
        parser_kwargs: dict[str, Any] = {}
        if args.parser_provider == "docling":
            parser_kwargs["enable_ocr"] = bool(args.enable_ocr)

        def _on_ingest(
            action: str,
            book: TextbookEntry,
            report: FileIngestReport | None,
            idx: int,
            total: int,
        ) -> None:
            if report is not None:
                print(
                    f"[{idx:02d}/{total:02d}] {action:8s} | kb={report.kb_id} | 卡片={report.doc_count} "
                    f"| 切片={report.chunk_count} | 缓存={report.cache_hits} | API={report.api_embedded} "
                    f"| {book.relative_path}",
                    flush=True,
                )
            else:
                print(f"[{idx:02d}/{total:02d}] ❌ failed | {book.relative_path}", flush=True)

        with KnowledgeBaseManager(
            storage_dir=args.kb_dir,
            parser_provider=args.parser_provider,
            parser_kwargs=parser_kwargs,
        ) as kb:
            ingest_summary = syncer.ingest_to_kb(
                kb=kb,
                subject=args.subject,
                edition_contains=args.edition,
                grade_num=args.grade,
                semester=args.semester,
                force=args.force,
                on_progress=_on_ingest,
            )
        print("\n" + ingest_summary.summary())
        return

    prefixes = tuple(args.prefixes) if args.prefixes else PRIMARY_CORE_PREFIXES

    def _print_progress(action: str, book: TextbookEntry, idx: int, total: int) -> None:
        mb = (book.actual_size or book.expected_size) / (1024 * 1024)
        pages = f"{book.page_count}页" if book.page_count else "-"
        icon = {"downloaded": "⬇️ ", "merged": "🧩", "skipped": "⏭️ ", "failed": "❌"}.get(action, "•")
        print(f"[{idx:02d}/{total:02d}] {icon} {action:10s} | {mb:5.1f} MB | {pages:>5s} | {book.relative_path}", flush=True)

    summary = syncer.sync(
        prefixes=prefixes,
        max_workers=args.workers,
        force=args.force,
        verify_pdf=not args.no_verify_pdf,
        on_progress=_print_progress,
    )
    print("\n" + summary.summary())


if __name__ == "__main__":
    _cli()
