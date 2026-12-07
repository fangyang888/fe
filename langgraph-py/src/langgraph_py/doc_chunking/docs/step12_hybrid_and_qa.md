# Step 12 使用说明书：第 2 优先级（免费 BM25 混合检索 + 大模型带出处精准问答）

> **对应代码**：
> - 免费 BM25 + RRF 融合 + 可插拔 Reranker：[hybrid.py](../hybrid.py)
> - 大模型 RAG 问答与精美卡片渲染：[qa.py](../qa.py)
> - 验收测试：[test_phase2_hybrid_and_qa.py](../tests/test_phase2_hybrid_and_qa.py)

---

## 1. 最简 3 行体验完整 RAG 问答（Notebook 直接跑！）

```python
from langgraph_py.doc_chunking import KnowledgeBaseManager

with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
    qa = kb.ask("meiyou_uri", "获取宝宝月龄用哪个协议？需要传哪些参数，返回哪些字段？", top_k=5)
    qa.show()                    # 一键渲染：AI 精准回答 + 代码/表格 + 参考来源路径！
    # qa.show(show_context=True) # 想顺便看底层召回和父子展开原文，传 show_context=True
```

> **⚠️ 老库小提示**：如果你之前用旧代码建的 `./my_kb_data` 里还没生成新的 `kb_chunks` 表（BM25 关键词索引），只需给已有文件传一次 `force=True`：
> `kb.add_file("meiyou_uri", base / "美柚URI协议大全.md", force=True)`  
> **别担心花钱！** 因为向量已经在 SQLite 本地缓存里了，重跑是 **0 费用秒写完 BM25 表**！

---

## 2. 三种检索模式随时切（`search_mode`）

| 模式 | 写法 | 原理与适用场景 |
| :--- | :--- | :--- |
| **`"hybrid"`（默认，最强！）** | `kb.ask(..., search_mode="hybrid")` | **Milvus 向量语义 + SQLite 免费本地 BM25 关键词**双路召回 + RRF 融合，既懂人话又能 100% 锁死精确接口路径和参数名！ |
| **`"bm25"`（0 费用断网可用）** | `kb.search(..., search_mode="bm25")` | 纯本地关键词检索，不调 Embedding API，毫秒级响应 |
| **`"vector"`** | `kb.search(..., search_mode="vector")` | 纯向量语义检索 |

---

## 3. 流式打字机输出（方便对接网页 / 终端实时输出）

```python
with KnowledgeBaseManager(storage_dir="./my_kb_data") as kb:
    retrieval, stream = kb.ask_stream("meiyou_uri", "goback 协议怎么直接返回原生页面？")
    for text_piece in stream:
        print(text_piece, end="", flush=True)
```

---

## 4. 可选开启 Rerank 重排（进一步冲极限准度）

以后如果你想叠加硅基流动免费的 `BAAI/bge-reranker-v2-m3` 或其他 `/rerank` 接口，只需在 `.env` 配 3 行：
```env
RERANK_API_URL=https://api.siliconflow.cn/v1/rerank
RERANK_API_KEY=你的Key
RERANK_MODEL=BAAI/bge-reranker-v2-m3
```
然后初始化时注入即可：
```python
from langgraph_py.doc_chunking import HTTPReranker, KnowledgeBaseManager

with KnowledgeBaseManager(storage_dir="./my_kb_data", reranker=HTTPReranker()) as kb:
    qa = kb.ask("meiyou_uri", "你的问题")
    qa.show()
```
