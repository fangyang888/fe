"""离线自动化测试：验证 ChinaTextbookSyncer 元数据解析、分片归组/合并、增量跳过与校验逻辑（0 外网依赖）。"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
from urllib.parse import unquote

from pypdf import PdfWriter

from langgraph_py.doc_chunking import (
    ChinaTextbookSyncer,
    KnowledgeBaseManager,
    MarkdownParser,
    PRIMARY_CORE_PREFIXES,
    TextbookEntry,
    TextbookManifest,
    group_remote_blobs,
    parse_textbook_metadata,
)


def _make_valid_pdf_bytes(num_pages: int = 2) -> bytes:
    """用 pypdf 在内存中生成合法 PDF 字节流，用于测试单文件下载与分片合并校验。"""
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    import io

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_textbook_metadata() -> None:
    m1 = parse_textbook_metadata("小学/数学/人教版/义务教育教科书 · 数学三年级上册.pdf")
    assert m1["stage"] == "小学"
    assert m1["subject"] == "数学"
    assert m1["edition"] == "人教版"
    assert m1["grade"] == "三年级"
    assert m1["grade_num"] == 3
    assert m1["semester"] == "上册"
    assert m1["recommended_kb_id"] == "k12_primary_math_renjiao"

    m2 = parse_textbook_metadata(
        "小学/英语/人教版（PEP）（三年级起点）（主编：吴欣）/义务教育教科书·英语（PEP）（三年级起点）五年级下册.pdf"
    )
    assert m2["grade_num"] == 5
    assert m2["semester"] == "下册"
    assert m2["recommended_kb_id"] == "k12_primary_english_pep"

    m3 = parse_textbook_metadata("小学/语文/统编版/义务教育教科书·语文一年级上册.pdf")
    assert m3["recommended_kb_id"] == "k12_primary_chinese_tongbian"


def test_group_remote_blobs_handles_split_and_filter() -> None:
    tree = [
        {"type": "blob", "path": "小学/数学/人教版/数学三年级上册.pdf", "sha": "aaa", "size": 100},
        # 故意乱序放 .pdf.2 和 .pdf.10，验证按数字序排列
        {"type": "blob", "path": "小学/数学/人教版/数学四年级上册.pdf.2", "sha": "b2", "size": 40},
        {"type": "blob", "path": "小学/数学/人教版/数学四年级上册.pdf.10", "sha": "b10", "size": 10},
        {"type": "blob", "path": "小学/数学/人教版/数学四年级上册.pdf.1", "sha": "b1", "size": 50},
        # 非目标目录应被过滤
        {"type": "blob", "path": "初中/数学/人教版/七年级上册.pdf", "sha": "ccc", "size": 200},
        # 非 PDF 应被忽略
        {"type": "blob", "path": "小学/数学/人教版/README.md", "sha": "ddd", "size": 10},
    ]

    books = group_remote_blobs(tree, prefixes=("小学/数学/人教版/",))
    assert len(books) == 2

    g3, g4 = books[0], books[1]
    assert g3.grade_num == 3 and g3.is_split is False and g3.expected_size == 100
    assert g4.grade_num == 4 and g4.is_split is True and g4.expected_size == 100
    assert [p.part_index for p in g4.parts] == [1, 2, 10]


def test_sync_download_merge_and_incremental_skip() -> None:
    pdf_single = _make_valid_pdf_bytes(num_pages=2)
    pdf_split = _make_valid_pdf_bytes(num_pages=3)
    cut = len(pdf_split) // 2
    part1, part2 = pdf_split[:cut], pdf_split[cut:]

    path_single = "小学/语文/统编版/义务教育教科书·语文一年级上册.pdf"
    path_p1 = "小学/数学/人教版/义务教育教科书·数学三年级上册.pdf.1"
    path_p2 = "小学/数学/人教版/义务教育教科书·数学三年级上册.pdf.2"

    files_by_path = {
        path_single: pdf_single,
        path_p1: part1,
        path_p2: part2,
    }
    request_hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            rel = unquote(self.path.lstrip("/"))
            request_hits.append(rel)
            blob = files_by_path.get(rel)
            if blob is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    tree_items = [
        {"type": "blob", "path": path_single, "sha": "s1", "size": len(pdf_single)},
        {"type": "blob", "path": path_p1, "sha": "m1", "size": len(part1)},
        {"type": "blob", "path": path_p2, "sha": "m2", "size": len(part2)},
    ]

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            syncer = ChinaTextbookSyncer(
                output_dir=tmpdir,
                raw_base_url=f"http://127.0.0.1:{port}",
            )

            # 第 1 次同步：1 本直下 + 1 本合并分片
            s1 = syncer.sync(
                prefixes=PRIMARY_CORE_PREFIXES,
                max_workers=2,
                verify_pdf=True,
                tree_items=tree_items,
            )
            assert s1.total_books == 2
            assert s1.downloaded == 2
            assert s1.merged_books == 1
            assert s1.skipped == 0
            assert not s1.failed

            manifest = syncer.load_manifest()
            assert len(manifest.books) == 2
            by_subj = {b.subject: b for b in manifest.books}
            assert by_subj["语文"].page_count == 2
            assert by_subj["数学"].page_count == 3
            assert (Path(tmpdir) / by_subj["数学"].local_path).read_bytes() == pdf_split
            # 确认临时分片已清理干净
            assert not list(Path(tmpdir).rglob("*.part*"))
            assert not list(Path(tmpdir).rglob("*.downloading"))

            # 第 2 次重复同步：应 0 网络请求全部秒跳过
            hits_before = len(request_hits)
            s2 = syncer.sync(
                prefixes=PRIMARY_CORE_PREFIXES,
                max_workers=2,
                verify_pdf=True,
                tree_items=tree_items,
            )
            assert s2.skipped == 2
            assert s2.downloaded == 0
            assert len(request_hits) == hits_before
    finally:
        server.shutdown()
        server.server_close()


def test_ingest_to_kb_and_list_documents() -> None:
    import hashlib
    import math

    class _FakeEmbedder:
        def __init__(self) -> None:
            self.last_cache_hits = 0
            self.last_api_embedded = 0

        def _vec(self, text: str) -> list[float]:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            raw = [(b / 127.5) - 1.0 for b in digest[:16]]
            norm = math.sqrt(sum(v * v for v in raw)) or 1.0
            return [v / norm for v in raw]

        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            self.last_api_embedded = len(texts)
            return [self._vec(t) for t in texts]

        def embed_query(self, query: str) -> list[float]:
            return self._vec(query)

    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        textbook_dir = base / "textbooks"
        kb_dir = base / "kb_data"

        rel = "小学/数学/人教版/数学三年级上册.md"
        sample_file = textbook_dir / rel
        sample_file.parent.mkdir(parents=True, exist_ok=True)
        sample_file.write_text(
            "# 分数的初步认识\n\n把一个整体平均分成若干份，每份是它的几分之一。\n\n## 同分母分数加法\n\n分母不变，分子相加。\n",
            encoding="utf-8",
        )

        syncer = ChinaTextbookSyncer(output_dir=textbook_dir)
        syncer.save_manifest(
            TextbookManifest(
                prefixes=["小学/数学/人教版/"],
                books=[
                    TextbookEntry(
                        book_id="tb_demo_math_g3",
                        relative_path=rel,
                        local_path=rel,
                        stage="小学",
                        subject="数学",
                        edition="人教版",
                        grade="三年级",
                        grade_num=3,
                        semester="上册",
                        recommended_kb_id="k12_primary_math_renjiao",
                        status="ready",
                    )
                ],
            )
        )

        with KnowledgeBaseManager(
            storage_dir=kb_dir,
            parser=MarkdownParser(),
            embedder=_FakeEmbedder(),
        ) as kb:
            s1 = syncer.ingest_to_kb(kb=kb, subject="数学", grade_num=3, semester="上册")
            assert s1.matched_books == 1
            assert s1.added == 1
            assert s1.total_chunks > 0
            assert not s1.failed

            docs = kb.list_documents(kb_id="k12_primary_math_renjiao", node_type="heading")
            assert any("分数的初步认识" in d.breadcrumb_path() for d in docs)

            # 幂等重跑应 0 费用跳过
            s2 = syncer.ingest_to_kb(kb=kb, subject="数学", grade_num=3, semester="上册")
            assert s2.skipped == 1
            assert s2.added == 0


if __name__ == "__main__":
    test_parse_textbook_metadata()
    test_group_remote_blobs_handles_split_and_filter()
    test_sync_download_merge_and_incremental_skip()
    test_ingest_to_kb_and_list_documents()
    print("✅ test_textbook_sync 全部断言通过！")
