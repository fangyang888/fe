# Step 6 复习文档：表格预处理归一化 & 表格精细化切片器

> **对应代码**：
> - 表格归一化器：[table_normalizer.py](../table_normalizer.py)
> - 表格切片器：[chunkers/table_chunker.py](../chunkers/table_chunker.py)
>
> **验收脚本**：[test_step6.py](../tests/test_step6.py)  
> **直观产物**：运行验收脚本后会导出 [step6_chunks.json](../tests/output/step6_chunks.json)

---

## 1. 看代码前：需要学什么新 API 吗？

**零新第三方 API！** `table_normalizer.py` 和 `table_chunker.py` 100% 是纯 Python + 你前面已经熟透的 `BaseChunker` 和 `TextChunker`。

---

## 2. 为什么要先做“表格预处理归一化（TableNormalizer）”？

现实文档（尤其是 PDF、Word、Excel 导出的表格）经常藏着两种最毁 RAG 效果的坑：

### 坑 ①：多级表头（跨列合并 `colspan`）
```text
原始两行表头：
| 系列 | 型号 | 电气参数      |       |   ◀── “电气参数”跨了两列，第4格是空的 ""
| 系列 | 型号 | 功率          | 电压  |

经过 flatten_multi_level_headers() 压平后：
| 系列 | 型号 | 电气参数-功率 | 电气参数-电压 |
```
**压平两步曲**：① 每行先横向向右补齐空洞（`["电气参数", ""]` → `["电气参数", "电气参数"]`）；② 每列再纵向用 `"-"` 拼接并去掉相邻重复词（`系列-系列` → `系列`）。

### 坑 ②：数据列合并单元格留空（跨行合并 `rowspan`）
```text
原始数据行：
| 户外防水系列 | A200 | 20 W |
|              | A300 | 30 W |   ◀── 第 0 列合并留空！一旦拆到下一块，A300 就丢了“户外防水系列”！

经过 forward_fill_columns(rows, [0]) 向下填充后：
| 户外防水系列 | A200 | 20 W |
| 户外防水系列 | A300 | 30 W |   ◀── 独立看这一行也语义完整！
```

---

## 3. 一图梳理：`TableChunker` 的 3 条分支执行流程图

```mermaid
flowchart TD
    IN["输入: StructuredDocument (node_type = TABLE)"] --> G{"守门员: indexable 且非空?"}
    G -- "否" --> RET0["直接返回 []"]
    G -- "是" --> NORM["第0步: TableNormalizer 归一化 (压平表头 + 补齐列数 + 填充合并空洞)"]

    NORM --> SMALL{"整张表 <= 600 tokens (table_keep_whole_max_tokens)?"}
    SMALL -- "是 (分支1: 小表整留)" --> WHOLE["整张表保留为 1 块 (方便回答对比/聚合类问题!)"]

    SMALL -- "否 (大表 > 600t, 逐行扫描打包)" --> LOOP["遍历每一行 row_i"]
    LOOP --> WIDE{"表头 + 单行 row_i 就 > 550 tokens (超宽巨无霸行)?"}

    WIDE -- "是 (分支3: 超宽单行兜底)" --> FLUSH1["先封包前面攒着的正常行"]
    FLUSH1 --> KV["把该行转为 '列名: 值' KV 清单 -> 复用 TextChunker 安全切分"]
    KV --> MORE

    WIDE -- "否 (分支2: 正常行多行打包)" --> FIT{"表头 + 当前批次 + row_i <= 550 tokens?"}
    FIT -- "是" --> ADD["把 row_i 加入当前批次"]
    FIT -- "否 (当前批次满了)" --> SEAL["封包当前批次 (带表头!) -> 以 row_i 开新批次 (再次重复表头!)"]
    ADD --> MORE{"还有下一行?"}
    SEAL --> MORE
    MORE -- "有" --> LOOP
    MORE -- "没有 (封包最后一批)" --> WRAP

    WHOLE --> WRAP["注入全模态 [路径] + [类型] 表格 + [上下文] + [表格信息(列/行范围)]"]
    WRAP --> OUT["输出 list[Chunk]"]
```

---

## 4. 完整转换示例：大表多行打包长什么样？（为什么不每行切 1 块？）

- **每行切 1 块的缺点**：用户问“这批网关里**功率最大的型号**是哪款？”或“**IP67 的型号有哪些**？”，单行切分很容易被 Top-K 截断漏答。
- **咱们的最优方案**：小表（≤600t）整留；大表按 **550 tokens 批量打包多行**，且每块都重复首行表头！

### 输出真实预览（以 12 行网关表按批打包为例，摘录前 2 块）

```json
[
  {
    "chunk_id": "doc_0040_chunk_000",
    "doc_id": "doc_0040",
    "parent_doc_id": "doc_0039",
    "node_type": "table",
    "chunk_index": 0,
    "breadcrumbs": ["设备选型手册", "全系列参数对比"],
    "index_text": "[路径] 设备选型手册 / 全系列参数对比\n[类型] 表格\n[上下文] 下表汇总了 2026 款全部 12 个工业网关型号的核心电气与防护参数：\n[表格信息] 列: 型号 / 功率 / 防护等级 / 适用场景 | 行范围: 第 1-4 行 (共 12 行)\n[分段] 1/3\n---\n| 型号 | 功率 | 防护等级 | 适用场景 |\n| --- | --- | --- | --- |\n| M110 | 15 W | IP67 | 工业厂房/户外走廊区域-01 |\n...",
    "content": "| 型号 | 功率 | 防护等级 | 适用场景 |\n| --- | --- | --- | --- |\n| M110 | 15 W | IP67 | 工业厂房/户外走廊区域-01 |\n...",
    "meta": {
      "is_split_table": true,
      "split_strategy": "row_batch_repeat_header",
      "table_part": "1/3",
      "row_range": [1, 4]
    }
  },
  {
    "chunk_id": "doc_0040_chunk_001",
    "chunk_index": 1,
    "index_text": "[路径] 设备选型手册 / 全系列参数对比\n[类型] 表格\n[上下文] 下表汇总了 2026 款全部 12 个工业网关型号的核心电气与防护参数：\n[表格信息] 列: 型号 / 功率 / 防护等级 / 适用场景 | 行范围: 第 5-8 行 (共 12 行)\n[分段] 2/3\n---\n| 型号 | 功率 | 防护等级 | 适用场景 |\n| --- | --- | --- | --- |\n| M150 | 35 W | IP67 | 工业厂房/户外走廊区域-05 |\n...",
    "meta": {
      "table_part": "2/3",
      "row_range": [5, 8]
    }
  }
]
```

> **重点观察**：每一块都有重复的表头、完整的面包屑、紧邻前文，以及清晰的 `行范围: 第 5-8 行 (共 12 行)`！

---

## 5. 代码阅读地图（2 个小文件，逻辑非常线性）

1. 先读 [table_normalizer.py](../table_normalizer.py)：
   - `flatten_multi_level_headers(...)`：多级表头横向填补 + 纵向拼接去重；
   - `forward_fill_columns(...)`：数据列合并单元格向下补齐；
   - `render_markdown_table(...)` / `parse_markdown_table(...)`：Markdown 表格渲染与兜底反解析。
2. 再读 [chunkers/table_chunker.py](../chunkers/table_chunker.py)：
   - `chunk(doc)`：归一化 → 分支 1（小表整留）→ 分支 2/3（大表打包）；
   - `_pack_table_rows(table)`：逐行试探累加、满批封包、遇超宽单行立刻转 KV；
   - `_split_wide_row_as_kv(...)`：单行转 `列名: 值` 并复用 `TextChunker.split_text`。

---

## 6. 动手验证与复习自测

1. 运行验收测试：
   ```bash
   uv run python src/langgraph_py/doc_chunking/tests/test_step6.py
   ```
2. 打开 [step6_chunks.json](../tests/output/step6_chunks.json)，试着回答下面 3 个问题：
   - **自测 1**：为什么表格切片我们默认把行间 Overlap 设为 `0`（不重复上一批的最后一行）？
   - **自测 2**：如果一张大表的第 2 行是个 500 字的超宽说明行，为什么 `_pack_table_rows` 在处理第 2 行之前要先调用一次 `flush_current_batch()`？
   - **自测 3**：如果单元格里原本就包含一个竖线符号（例如 `A | B`），`render_markdown_table` 是怎么防止它把列数撑乱的？
