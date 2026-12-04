# Step 7 使用说明书：3 行代码用起整个 `doc_chunking`（总开关）

> **一句话定位**：忘记前面那十几个内部文件吧！以后你要用这套文档切片系统，只需要看这一页文档、记住下面 **3 行代码**。

---

## 1. 最简用法（日常 99% 场景就这 3 行）

```python
from langgraph_py.doc_chunking import DocumentChunkingPipeline

pipeline = DocumentChunkingPipeline()
result = pipeline.process_file("你的文档.md")          # 或 pipeline.process_text(md_str, source_id="demo.md")
result.save_json("./output")                          # 一键导出 documents.json 和 chunks.json
```

拿到 `result` 后，你手里直接有 3 样现成的东西：
- **`result.documents`**：完整的父子逻辑卡片（存 SQLite / PostgreSQL / JSON 当作 DocStore，检索后回溯父章节、展开占位符用）
- **`result.chunks`**：全模态精细切片（把 `chunk.index_text` 算向量存入 Milvus，把 `chunk.content` 留着喂给大模型）
- **`result.summary()`**：一键打印统计报表（共几张卡片、跳过几个空壳、每种模态切出几块、最大块多少 tokens）

---

## 2. 想微调切片大小怎么办？（改配置就行，不用改源码）

```python
from langgraph_py.doc_chunking import ChunkingConfig, DocumentChunkingPipeline

cfg = ChunkingConfig(
    text_max_tokens=400,              # 正文每块上限
    text_overlap_tokens=50,           # 正文重叠（想要“零重叠+邻居扩展”就设为 0）
    code_keep_whole_max_tokens=800,   # 代码整留上限
    table_keep_whole_max_tokens=600,  # 小表整留上限
)
pipeline = DocumentChunkingPipeline(config=cfg)
```

---

## 3. 动手跑一遍全链路收官测试

```bash
uv run python src/langgraph_py/doc_chunking/tests/test_step7_pipeline.py
```

跑完后直接打开生成的两份成品 JSON 看看效果：
- [tests/output/final_demo/documents.json](../tests/output/final_demo/documents.json)
- [tests/output/final_demo/chunks.json](../tests/output/final_demo/chunks.json)

---

## 4. 下一步怎么让它真正“活起来”？

现在你已经拥有了一套生产级文档切片底座！接下来最能让你有成就感的 2 个进阶玩法：
1. **接入 Milvus Lite（你项目已装好）+ 父子展开检索**：把 `result.chunks` 写进本地 Milvus，提一个真实问题，亲眼看到“搜出切片 → 回溯父章节 / 展开占位符表格 → 大模型精准回答”。
2. **接入真实 PDF / VLM**：只需在最前面加一个 `PDFParser`（Docling/MinerU）或 `vision.py`，通过 `DocumentChunkingPipeline(parser=PDFParser())` 一行插上即可。
