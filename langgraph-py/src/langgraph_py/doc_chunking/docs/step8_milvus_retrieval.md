# Step 8 使用说明书：Milvus Lite 真实向量检索 + 父子展开

> **对应代码**：[retriever.py](../retriever.py)  
> **实测脚本**：[test_step8_milvus_retrieval.py](../tests/test_step8_milvus_retrieval.py)

---

## 1. 最简 5 行代码（切片 → 入库 → 搜出展开后的完美上下文）

```python
from langgraph_py.doc_chunking import DocumentChunkingPipeline, StructuredRetriever

# 1) 切分文档
result = DocumentChunkingPipeline().process_file("你的文档.md")

# 2) 一键向量化写入本地 Milvus Lite + DocStore
retriever = StructuredRetriever(db_path="./milvus.db", docstore_path="./docstore.json")
retriever.index_result(result, reset_collection=True)

# 3) 真实提问：自动向量检索 + 向上回溯父章节 + 向下展开表格/代码占位符 + 去重！
ans = retriever.search("户外场景选哪款型号？功率是多少？", top_k=3)
print(ans.assembled_context)   # 直接丢给大模型即可！
retriever.close()
```

---

## 2. 本节用到的 2 个真实外部 API（超简速查）

### API ①：OpenAI 兼容 Embedding API（读取 `.env` 里的 `EDU_EMBED_*`）
```python
from openai import OpenAI

client = OpenAI(base_url=EDU_EMBED_BASE_URL, api_key=EDU_EMBED_API_KEY)
resp = client.embeddings.create(model=EDU_EMBED_MODEL, input=["文本1", "文本2"])
vec = resp.data[0].embedding  # 1024 维浮点数列表
```

### API ②：Milvus Lite 本地单文件向量库（`pymilvus.MilvusClient`）
不需要装 Docker！传入一个本地 `.db` 文件路径就能用，核心就 **3 个方法**：
1. **`client.create_collection(collection_name=..., dimension=1024, metric_type="COSINE", ...)`**：建表（按余弦相似度检索）。
2. **`client.upsert(collection_name=..., data=[{"id": ..., "vector": ..., "content": ...}])`**：写入或更新切片向量与元数据。
3. **`client.search(collection_name=..., data=[query_vec], limit=3, output_fields=[...])`**：拿问题向量搜 Top-K 最相似切片。

---

## 3. 前面折腾半天的 `parent_id` 和 `{{REF:...}}`，在这里怎么发挥威力？

- **向上回溯（搜到代码 / 表格 / 图片时）**：自动拿 `parent_doc_id` 去 `LocalDocStore` 取出所属父章节的前后文字说明，补全业务背景！
- **向下展开（搜到父章节且正文带 `{{REF:doc_0003|...}}` 时）**：自动把占位符里的表格/代码/图片真实内容拉出来拼进去，让大模型既看到文字又看到具体数值！
- **全局去重 + 预算保护**：用 `seen_doc_ids` 集合记录已放进上下文的 `doc_id`，哪怕父子交叉命中或 Overlap 重复引用，同一个文档也**绝不塞两遍**，并且严格控制在 `max_context_tokens` 以内。
