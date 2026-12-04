"""Step 10 验收测试：SQLite 台账 + SHA-256 幂等去重 + 本地向量缓存 + KnowledgeBaseManager！

本测试使用本地确定性 MockEmbedder（零网络调用、0 费用），精准验证 5 大核心生产特性：
1. 首次入库：action="added"，status="ready"，向量写入本地 SQLiteEmbeddingCache；
2. 重复上传（一字未改）：SHA-256 指纹命中 -> action="skipped"，0 次 API 调用！
3. 修改其中 1 段内容重传：action="updated"，自动清除旧版，且【未改动的切片 100% 命中本地向量缓存】，只为改动的 1 块算向量！
4. 多知识库隔离 + 列出台账 + 按 file_id 安全删除；
5. 重启重新打开同一个 storage_dir：验证 SQLite 持久化和跨进程向量缓存生效！

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_kb_manager.py
"""

import hashlib
from pathlib import Path
import tempfile

from langgraph_py.doc_chunking import (
    KnowledgeBaseManager,
    SQLiteEmbeddingCache,
)


class _DeterministicMockEmbedder:
    """本地零费用测试用 Embedder（带与 OpenAIEmbedder 相同的缓存接入逻辑）。"""

    def __init__(self, cache: SQLiteEmbeddingCache, model: str = "mock-embed-v1") -> None:
        self.cache = cache
        self.model = model
        self.last_cache_hits = 0
        self.last_api_embedded = 0
        self.total_api_calls = 0

    @staticmethod
    def _fake_vec(text: str) -> list[float]:
        # 生成稳定的 16 维归一化向量，确保相同文本向量一致、含关键词也有区分度
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [b / 255.0 for b in digest[:16]]
        norm = sum(x * x for x in raw) ** 0.5 or 1.0
        return [x / norm for x in raw]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.last_cache_hits = 0
        self.last_api_embedded = 0
        if not texts:
            return []

        cached_map = self.cache.get_many(self.model, texts)
        keys = [self.cache.make_key(self.model, t) for t in texts]
        missing = {}
        for k, t in zip(keys, texts):
            if k not in cached_map and k not in missing:
                missing[k] = t

        self.last_cache_hits = sum(1 for k in keys if k in cached_map)
        if missing:
            pairs = [(t, self._fake_vec(t)) for t in missing.values()]
            self.cache.put_many(self.model, pairs)
            for t, v in pairs:
                cached_map[self.cache.make_key(self.model, t)] = v
            self.last_api_embedded = len(pairs)
            self.total_api_calls += len(pairs)

        return [cached_map[k] for k in keys]

    def embed_query(self, query: str) -> list[float]:
        return self._fake_vec(query)


def test_sqlite_sha256_dedup_and_embedding_cache() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        storage_dir = tmp_path / "kb_data"
        doc_path = tmp_path / "协议指南.md"
        hr_path = tmp_path / "报销制度.md"

        doc_v1 = """\
# 宝宝工具协议

## 获取宝宝月龄

调用路径为 `tools/babyFeed/getBabyMonth`，用于获取宝宝当前月龄。

## 获取宝宝列表

调用路径为 `tools/baby/list`，返回当前账号下所有宝宝列表。
"""
        hr_doc = """\
# 差旅报销制度

一线城市住宿标准每晚 600 元，餐补每日 120 元。
"""
        doc_path.write_text(doc_v1, encoding="utf-8")
        hr_path.write_text(hr_doc, encoding="utf-8")

        cache = SQLiteEmbeddingCache(storage_dir / "kb_meta.db")
        mock_embedder = _DeterministicMockEmbedder(cache=cache)

        with KnowledgeBaseManager(storage_dir=storage_dir, embedder=mock_embedder) as kb:
            # 1) 首次导入：应为 added，全部走 API 并写入缓存
            r1 = kb.add_file(kb_id="uri_kb", file_path=doc_path)
            assert r1.action == "added"
            assert r1.chunk_count == 2  # 获取宝宝月龄 + 获取宝宝列表（空壳标题自动跳过）
            assert r1.cache_hits == 0 and r1.api_embedded == 2
            print("[PASS] 1. 首次入库:", r1.summary())

            # 2) 一字未改重复导入 -> SHA-256 命中，0 费用秒跳过！
            r2 = kb.add_file(kb_id="uri_kb", file_path=doc_path)
            assert r2.action == "skipped"
            assert r2.file_id == r1.file_id
            assert r2.api_embedded == 0
            print("[PASS] 2. 重复上传:", r2.summary())

            # 3) 只修改其中 1 节（“获取宝宝月龄”），另一节（“获取宝宝列表”）一字未改！
            doc_v2 = doc_v1.replace("用于获取宝宝当前月龄。", "用于获取宝宝当前月龄（新增 9.10 版本字段）。")
            doc_path.write_text(doc_v2, encoding="utf-8")

            r3 = kb.add_file(kb_id="uri_kb", file_path=doc_path)
            assert r3.action == "updated"
            assert r3.file_id != r1.file_id
            # 【核心省钱断言】：2 块里，未改动的那 1 块 100% 命中 SQLite 本地向量缓存，只调了 1 次 API！
            assert r3.cache_hits == 1 and r3.api_embedded == 1
            print("[PASS] 3. 修改单段重传（局部缓存省钱！）:", r3.summary())

            # 验证旧 file_id 在台账和 DocStore 里已经被彻底清理
            assert kb.docstore.get_file_by_id(r1.file_id) is None
            assert len(kb.list_files(kb_id="uri_kb")) == 1

            # 4) 再导入另一个知识库 hr_kb，验证多知识库隔离 + 台账列出 + 安全删除
            r_hr = kb.add_file(kb_id="hr_kb", file_path=hr_path)
            assert r_hr.action == "added"
            assert len(kb.list_files()) == 2
            assert len(kb.list_files(kb_id="hr_kb")) == 1

            ans_uri = kb.search(kb_id="uri_kb", query="获取宝宝月龄", top_k=3)
            assert all(h.kb_id == "uri_kb" for h in ans_uri.hits)

            # 删除 hr_kb 的文件
            assert kb.delete_file(r_hr.file_id) is True
            assert len(kb.list_files(kb_id="hr_kb")) == 0
            assert len(kb.list_files(kb_id="uri_kb")) == 1
            print(f"[PASS] 4. 多库隔离 & 安全删除通过！当前向量缓存统计: {kb.cache_stats()}")

        # 5) 模拟重启后重新打开同一个 storage_dir：验证持久化和跨进程缓存复用！
        cache2 = SQLiteEmbeddingCache(storage_dir / "kb_meta.db")
        mock_embedder2 = _DeterministicMockEmbedder(cache=cache2)
        with KnowledgeBaseManager(storage_dir=storage_dir, embedder=mock_embedder2) as kb2:
            files = kb2.list_files(kb_id="uri_kb")
            assert len(files) == 1 and files[0].status == "ready"
            # 强制 force=True 重入，但因为向量缓存已持久化在 SQLite 里，依然 0 次 API 调用！
            r_force = kb2.add_file(kb_id="uri_kb", file_path=doc_path, force=True)
            assert r_force.action == "updated"
            assert r_force.cache_hits == 2 and r_force.api_embedded == 0
            print("[PASS] 5. 重启后强制重入库 -> 向量缓存 100% 跨进程命中（0 次 API 调用）:", r_force.summary())
        cache.close()
        cache2.close()


if __name__ == "__main__":
    test_sqlite_sha256_dedup_and_embedding_cache()
    print("\n🎉 Step 10（SQLite + SHA-256 幂等去重 + 本地向量缓存）全部验收通过！")
