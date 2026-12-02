# Step 5 复习文档：代码精细化切片器（CodeChunker）

> **对应代码**：[chunkers/code_chunker.py](../chunkers/code_chunker.py)  
> **验收脚本**：[test_step5.py](../tests/test_step5.py)  
> **直观产物**：运行验收脚本后会导出 [step5_chunks.json](../tests/output/step5_chunks.json)

---

## 1. 这一步到底是干嘛的？（为什么代码不能跟普通文章一样切？）

如果拿普通文本切片器去切代码，会立刻翻车：
- 普通文本按“句号 `。` / `.`”切 → 碰到 `self.client.create_order()` 里的点全给切碎了！
- 普通短代码（20~50 行）如果硬切 → 函数签名在一块、函数体在另一块，大模型完全看不懂。

所以 `CodeChunker` 专门为代码设计了 **3 条分支策略**：
1. **常规代码（`≤ 800 tokens`）**：一刀不切，**整体保留**为 1 块！
2. **超长编程语言代码（`> 800 tokens`，如 Python / JS / TS / Java / Go）**：按**语言语法边界**（`class `、`def `、`function `）切，不腰斩函数，且自动抽出类/函数名写进 `[代码符号]` 增强检索！
3. **超长配置 / 日志（`> 800 tokens`，如大 JSON、YAML、报错栈）**：没有函数概念，改走**按行打包 + 行级 Overlap（默认 8 行）**兜底！

---

## 2. 看代码前必学：本节唯一的新第三方 API（3 分钟学会）

Step 5 用到了你项目里已经装好的 **`langchain-text-splitters`** 库，一共只用它的 **2 个 API**：

### API ①：`Language` 语言枚举
```python
from langchain_text_splitters import Language

# 支持 25+ 主流语言：
# Language.PYTHON, Language.JS, Language.TS, Language.JAVA,
# Language.GO, Language.CPP, Language.RUST, Language.CSHARP ...
```
因为 Markdown 里作者常写简写（如 ```` ```py ````、```` ```ts ````、```` ```golang ````），我们在代码里配了一张 `LANGUAGE_ALIAS_MAP` 字典，把简写自动翻译成对应的 `Language` 枚举。

### API ②：`RecursiveCharacterTextSplitter.from_language(...)`
```python
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter.from_language(
    language=Language.PYTHON,               # 指定语言：自动内置 Python 专属分隔符顺序
    chunk_size=550,                         # 每块目标上限
    chunk_overlap=0,                        # 语法边界切分不需要把上个函数尾巴拼进下个函数
    length_function=token_counter.count,    # 【关键！】传我们的 TokenCounter，按 Token 而不是字符数计量！
)

pieces: list[str] = splitter.split_text(long_python_code)
```

> **它底层是怎么工作的？**  
> 当你传 `Language.PYTHON` 时，它会自动按以下优先级尝试切分（从大结构到小结构）：
> `"\nclass "` → `"\ndef "` → `"\n\tdef "` → `"\n\n"` → `"\n"` → `" "`  
> 所以它会尽最大努力**沿着完整的类或函数边界下刀**！

---

## 3. 一图梳理：`CodeChunker` 的 3 条分支执行流程图

```mermaid
flowchart TD
    IN["输入: StructuredDocument (node_type = CODE)"] --> G{"守门员: indexable 且代码非空?"}
    G -- "否" --> RET0["直接返回 []"]
    G -- "是" --> LEN{"总长度 <= 800 tokens (code_keep_whole_max_tokens)?"}

    LEN -- "是 (分支1: 短/中代码)" --> WHOLE["整体保留为 1 块 (split_strategy = keep_whole)"]
    LEN -- "否 (超长代码 > 800t)" --> LANG{"language 在 LANGUAGE_ALIAS_MAP 里?"}

    LANG -- "是 (分支2: 编程语言)" --> SYN["langchain from_language() 按 class/def 语法边界切 (overlap=0)"]
    SYN --> SAFE1{"有极端超长单行没切开?"}
    SAFE1 -- "是" --> HARD1["按 Token 安全硬切兜底"]
    SAFE1 -- "否" --> WRAP
    HARD1 --> WRAP

    LANG -- "否 (分支3: JSON / YAML / 日志)" --> LINE["按行累加打包 (目标 <= 550t)"]
    LINE --> OV["相邻块保留末尾 8 行重叠 (code_fallback_overlap_lines)"]
    OV --> WRAP

    WHOLE --> WRAP["提取 [代码符号] (class/def名) + 调父类 BaseChunker.make_chunk()"]
    WRAP --> OUT["输出 list[Chunk] (全模态面包屑 + 紧邻前文 + [语言] + [代码符号])"]
```

---

## 4. 完整转换示例：现在是什么格式 → 要转成什么样子

### 例子：超长 Python 代码（触发分支 2：按函数边界切分）

#### ① 输入格式（Step 3 产出的 1 个代码 `StructuredDocument`）
```json
{
  "doc_id": "doc_0030",
  "source_id": "支付SDK文档.md",
  "node_type": "code",
  "parent_id": "doc_0029",
  "breadcrumbs": ["支付SDK文档", "服务端接入", "核心示例代码"],
  "content": "class PaymentClient:\n    ...\n\ndef retry_payment(...):\n    ...\n\ndef verify_webhook_signature(...):\n    ...",
  "surrounding_context": "以下是完整的支付客户端与回调验签参考实现：",
  "indexable": true,
  "meta": { "language": "py" }
}
```

#### ② 输出格式（Step 5 产出的多个 `Chunk`，这里展示前 2 块）
```json
[
  {
    "chunk_id": "doc_0030_chunk_000",
    "doc_id": "doc_0030",
    "parent_doc_id": "doc_0029",
    "node_type": "code",
    "chunk_index": 0,
    "breadcrumbs": ["支付SDK文档", "服务端接入", "核心示例代码"],
    "index_text": "[路径] 支付SDK文档 / 服务端接入 / 核心示例代码\n[类型] 代码\n[上下文] 以下是完整的支付客户端与回调验签参考实现：\n[语言] py\n[代码符号] PaymentClient, __init__, create_order\n[分段] 1/3\n---\nclass PaymentClient:\n    ...",
    "content": "class PaymentClient:\n    ...",
    "token_count": 152,
    "meta": {
      "language": "py",
      "is_split_code": true,
      "split_strategy": "language_aware",
      "code_part": "1/3",
      "symbols": ["PaymentClient", "__init__", "create_order"]
    }
  },
  {
    "chunk_id": "doc_0030_chunk_001",
    "doc_id": "doc_0030",
    "parent_doc_id": "doc_0029",
    "node_type": "code",
    "chunk_index": 1,
    "breadcrumbs": ["支付SDK文档", "服务端接入", "核心示例代码"],
    "index_text": "[路径] 支付SDK文档 / 服务端接入 / 核心示例代码\n[类型] 代码\n[上下文] 以下是完整的支付客户端与回调验签参考实现：\n[语言] py\n[代码符号] retry_payment\n[分段] 2/3\n---\ndef retry_payment(...):\n    ...",
    "content": "def retry_payment(...):\n    ...",
    "token_count": 135,
    "meta": {
      "language": "py",
      "is_split_code": true,
      "split_strategy": "language_aware",
      "code_part": "2/3",
      "symbols": ["retry_payment"]
    }
  }
]
```

#### ③ 一眼看懂：这个切片为什么好用？
| 亮点 | 具体体现 |
| :--- | :--- |
| **函数零腰斩** | `PaymentClient` 完整留在第 0 块，`retry_payment` 完整留在第 1 块，没有把函数体切碎 |
| **全模态面包屑 + 上下文不丢** | 即使切成了 3 块，**每一块**都自带 `[路径]` 和 `[上下文] 以下是完整的支付客户端...` |
| **自动抽出 `[代码符号]`** | 第 1 块顶部自带 `[代码符号] retry_payment`，搜函数名时 BM25 和向量检索直接满分命中 |
| **`content` 保持纯代码** | 真正喂给大模型看时，拿到的是干干净净的可运行代码，没有夹杂杂七杂八的标签 |

---

## 5. 代码阅读地图（[chunkers/code_chunker.py](../chunkers/code_chunker.py) 共 4 个方法）

1. **`chunk(doc)`**：总调度（判断 `<= 800t` 走分支 1；超长则查 `LANGUAGE_ALIAS_MAP` 决定走分支 2 还是分支 3）。
2. **`_split_by_language_syntax(code, language)`**：调 `langchain-text-splitters` 按语法边界切分（分支 2，不到 20 行）。
3. **`_split_by_lines_with_overlap(code)`**：按行累加打包 + 保留末尾 8 行 Overlap（分支 3，专治大 JSON/YAML/日志）。
4. **`_extract_symbols(code_piece)`**：用 1 条正则扫出子块里的 `class / def / function / interface / func` 名字，写进 `[代码符号]`。

---

## 6. 动手验证与复习自测

1. 在项目根目录运行验收脚本：
   ```bash
   uv run python src/langgraph_py/doc_chunking/tests/test_step5.py
   ```
2. 打开生成的 [step5_chunks.json](../tests/output/step5_chunks.json)，试着回答下面 3 个问题：
   - **自测 1**：为什么分支 2（编程语言语法切分）把 `chunk_overlap` 设成 `0`，而分支 3（JSON/日志按行切分）却保留了 `8 行` 重叠？
   - **自测 2**：如果在 `RecursiveCharacterTextSplitter.from_language(...)` 里**忘了传 `length_function=self.token_counter.count`**，会发生什么？
   - **自测 3**：如果 Markdown 代码块里写的是 ```` ```yaml ```` 且长度 1200 tokens，它会走哪一条分支？
