# Step 10 使用说明书：SQLite + SHA-256 幂等去重 + 向量本地缓存

> **核心代码**：
> - SQLite 存储与向量缓存：[storage.py](../storage.py)
> - 知识库总管家：[kb_manager.py](../kb_manager.py)
> - 验收测试：[test_kb_manager.py](../tests/test_kb_manager.py)

---

## 1. SQLite 是什么？（3 句话彻底秒懂）

- **大白话**：SQLite 就是把一整套 MySQL / PostgreSQL 数据库**装进了电脑里的 1 个本地 `.db` 文件**里。
- **为什么超适合我们？** Python 自带（`import sqlite3`，**不用装任何软件和 Docker**），比单文件 JSON 快百倍、断电不会写坏数据，而且以后真要上生产切 PostgreSQL 时，95% 的 SQL 代码都不用重写！
- **在这里它干 3 件活（1 个 `kb_meta.db` 文件里存 3 张表）**：
  1. `kb_files`（文件台账表）：记着每个文件的 `file_id`、`kb_id`、SHA-256 指纹、状态（`indexing / ready / failed`）；
  2. `kb_documents`（父子卡片表）：取代了旧的 `docstore.json`，按 `doc_id` 毫秒级查父子章节；
  3. `embedding_cache`（向量本地缓存表）：按 `SHA-256(模型名 + 切片文本)` 把算过的向量存成紧凑二进制，**同一段话永远只花 1 次钱**！

---

## 2. 以后在 Notebook 里就用这 5 行（最省钱、最稳！）

```python
from pathlib import Path
from langgraph_py.doc_chunking import KnowledgeBaseManager

base = Path().resolve().parents[0] / "assets"

# 用 with 自动管理连接，运行完自动释放 Milvus 文件锁，再也不报错！
with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
    # 1. 导入任意多篇文档（重复跑自动 0 费用跳过；改了其中几段只重算改动那几段的向量！）
    print(kb.add_file("meiyou_uri", base / "美柚URI协议大全.md").summary())
    print(kb.add_file("frontend",   base / "JavaScript学习文档.md").summary())

    # 2. 查看台账 & 本地向量缓存省了多少条
    for f in kb.list_files():
        print(f.kb_id, f.file_name, f.status, f"chunks={f.chunk_count}")
    print("向量缓存统计:", kb.cache_stats())

    # 3. 隔离检索 + 精美排版展示
    ans = kb.search("meiyou_uri", "获取宝宝月龄用哪个协议？", top_k=3)
    ans.show()
```

---

## 3. 它的 3 个“省钱+防错”超能力

1. **同一文件重复跑 → 0 费用秒跳过**：`add_file` 先算文件 SHA-256 指纹，如果库里已有同名文件且指纹一致、状态为 `ready`，直接返回 `skipped`，不调解析也不调 Embedding。
2. **大文档只改了 2 段话重传 → 只花 2 段的钱**：旧版本自动清空，重切出的几千块里，未改动的那 99% 全部命中 `SQLiteEmbeddingCache` 缓存，只把改动的 2 块发给远端 API！
3. **自动释放文件锁**：搭配 `with KnowledgeBaseManager(...) as kb:`，执行完自动关闭 Milvus Lite 与 SQLite，彻底告别 `BlockingIOError` 文件锁报错。
