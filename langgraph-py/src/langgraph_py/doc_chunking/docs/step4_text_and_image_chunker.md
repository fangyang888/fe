# Step 4 复习文档：正文（页面/章节）与图片精细化切片

> **对应代码**：
> - 公共基类：[chunkers/base.py](../chunkers/base.py)
> - 正文切片器：[chunkers/text_chunker.py](../chunkers/text_chunker.py)
> - 图片切片器：[chunkers/image_chunker.py](../chunkers/image_chunker.py)
>
> **验收脚本**：[test_step4.py](../tests/test_step4.py)  
> **直观产物**：运行验收脚本后会导出 [step4_chunks.json](../tests/output/step4_chunks.json)

---

## 1. 这一步到底是干嘛的？（先建立全局画面）

Step 3 已经把文档拆成了 `StructuredDocument`（完整章节、完整表格、完整代码、完整图片）。  
但现实中，一个章节可能有 **2000 字**，直接整章去做向量化（Embedding）会太长、语义被稀释。

Step 4 正式进入**阶段三：精细化切片**，先啃下 **2 种模态**（对应你第二张架构图里的 **图 1 图片**、**图 3 页面**、**图 4 章节**）：
1. **正文切片器（`TextChunker`）**：把页面/章节正文按 `段落 → 句子 → 长度控制 + Overlap` 切成大小适中的 `Chunk`，并且**每一块都自动继承面包屑路径**。
2. **图片切片器（`ImageChunker`）**：常规图片**整体保留**，注入面包屑与紧邻前文；如果遇到包含大段 OCR 文字的超长截图，按正文逻辑切分描述文本，但**所有子块共享同一个 `image_id`**。

---

## 2. 看代码前要了解的 API / 语法（零新第三方库！）

Step 4 **没有引入任何新的第三方库**，只用到了 Python 内置的 `re`（正则表达式）+ Step 1 的 `TokenCounter`。

代码里一共只有 **3 条正则**，我们逐条用大白话拆开，看一遍就全懂了：

### 正则 ①：提取占位符 ID（在 `chunkers/base.py`）
```python
REF_PLACEHOLDER_PATTERN = re.compile(r"\{\{REF:([^|}\s]+)\|[^}]*\}\}")
```
- **作用**：从文本里找出所有像 `{{REF:doc_0003|类型=表格|摘要=...}}` 的占位符，把里面的 `doc_0003` 抓出来，填进 `Chunk.referenced_doc_ids`。
- **拆解**：
  - `\{\{REF:` → 匹配开头的字面量 `{{REF:`（花括号在正则里有特殊含义，所以用 `\` 转义）
  - `([^|}\s]+)` → **圆括号表示“抓取这部分”**，`[^|}\s]+` 表示“只要不是 `|`、`}` 或空格就一直抓”，刚好抓完 `doc_0003`！
  - `\|[^}]*\}\}` → 匹配后面的 `|类型=...|摘要=...}}`。
- **配套保序去重技巧**：
  ```python
  list(dict.fromkeys(["doc_0003", "doc_0004", "doc_0003"]))
  # 结果：["doc_0003", "doc_0004"]（既去重，又保持原本顺序！）
  ```

### 正则 ②：按自然段切分（在 `chunkers/text_chunker.py`）
```python
PARAGRAPH_SPLIT_PATTERN = re.compile(r"\n\s*\n+")
```
- **作用**：只要两行之间有至少一个空行（哪怕空行里不小心带了几个空格 `\s*`），就从这里切开成不同自然段。

### 正则 ③：按中英文句子切分，同时保留标点（在 `chunkers/text_chunker.py`）
```python
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[。！？；!?])\s*|(?<=\.)\s+|\n+")
```
- **核心语法 `(?<=...)`（正向后行断言）**：
  - 如果直接用 `re.split(r"[。！？]", "你好。世界！")`，标点会被吃掉，变成 `["你好", "世界"]`。
  - 加上 `(?<=[。！？])` 的意思是：**“切在句号/感叹号的后面，而不是把句号本身切掉！”**
  - 结果就是干干净净的 `["你好。", "世界！"]`！
- **为什么英文句号 `(?<=\.)\s+` 要求后面必须跟空格？**
  - 防止把小数 `3.14`、版本号 `v2.4.1` 或文件名 `arch.png` 里的点误当成句号给切碎！

---

## 3. 完整转换示例：现在是什么格式 → 要转成什么样子

### 例子 A：超长章节（`StructuredDocument` → 多个带 Overlap 的 `Chunk`）

假设我们设置一个小阈值方便演示：**每块正文最多 60 tokens，相邻块重叠（Overlap）最多 30 tokens**。

#### ① 输入长什么样？（Step 3 产出的 1 个 `StructuredDocument`）

先把 `content` 里用 `\n\n` 隔开的 **4 个自然段** 编号，方便追踪它们后面的去向：
- **【段 1】** `第一步：打开包装箱核对配件。`（约 18 tokens）
- **【段 2】** `第二步：接通220V电源观察指示灯。`（约 18 tokens）
- **【段 3】** `{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}`（约 22 tokens，这是一个图片占位符）
- **【段 4】** `第三步：连接网线完成初始化。`（约 17 tokens）

整章加起来约 **75 tokens > 60 tokens**，放不进 1 块，于是触发切分！

原始输入对象（1 个 `StructuredDocument`）：
```json
{
  "doc_id": "doc_0010",
  "source_id": "产品手册.md",
  "node_type": "heading",
  "parent_id": "doc_0001",
  "breadcrumbs": ["产品手册", "安装指南"],
  "content": "第一步：打开包装箱核对配件。\n\n第二步：接通220V电源观察指示灯。\n\n{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}\n\n第三步：连接网线完成初始化。",
  "surrounding_context": "",
  "indexable": true
}
```

---

#### ② 切分过程慢动作（代码后台到底干了什么？）

```text
原始 4 段:   [段1: 18t]   [段2: 18t]   [段3(占位符): 22t]   [段4: 17t]

装第 0 块 (上限 60t):
  ├─ 塞进 [段1] -> 18t <= 60t  ✅
  ├─ 塞进 [段2] -> 36t <= 60t  ✅
  ├─ 塞进 [段3] -> 58t <= 60t  ✅
  └─ 试塞 [段4] -> 75t >  60t  ❌ 放不下了！立刻把 [段1 + 段2 + 段3] 封包为 chunk_000！

准备开第 1 块 (先拿 Overlap，上限 30t):
  ├─ 回头看 chunk_000 末尾：[段3] 是 22t <= 30t，而且和 [段4] 合起来 22+17=39t <= 60t ✅
  ├─ 再往前看 [段2]：[段2+段3] = 40t > 30t ❌ 超出重叠上限，停！
  └─ 于是把 [段3] 复制一份当开头，再接上 [段4] -> [段3 + 段4] 封包为 chunk_001！

最终切分结果对比图:
  chunk_000:  [段1]  +  [段2]  +  [段3(占位符)]
                                        │  ◀── Overlap 重叠带过来的！
  chunk_001:                      [段3(占位符)]  +  [段4]
```

---

#### ③ 输出长什么样？（Step 4 产出的 2 个 `Chunk`）

```json
[
  {
    "chunk_id": "doc_0010_chunk_000",          // 🆕 新增：切片唯一ID（原 doc_id + 序号）
    "doc_id": "doc_0010",                      // 保留：来自哪张逻辑文档卡片
    "parent_doc_id": "doc_0001",               // 🔄 改名：原 parent_id，方便检索后直接找爸爸
    "source_id": "产品手册.md",
    "node_type": "heading",
    "chunk_index": 0,                          // 🆕 新增：第 0 块
    "breadcrumbs": ["产品手册", "安装指南"],
    "index_text": "[路径] 产品手册 / 安装指南\n[类型] 章节\n---\n第一步：打开包装箱核对配件。\n\n第二步：接通220V电源观察指示灯。\n\n{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}",
    "content": "第一步：打开包装箱核对配件。\n\n第二步：接通220V电源观察指示灯。\n\n{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}",
    "token_count": 78,                         // 🆕 新增：index_text 的总 Token 数
    "referenced_doc_ids": ["doc_0003"],        // 🆕 新增：自动扫描出的占位符引用 ID
    "meta": {}
  },
  {
    "chunk_id": "doc_0010_chunk_001",          // 🆕 新增：第 1 块唯一ID
    "doc_id": "doc_0010",
    "parent_doc_id": "doc_0001",
    "source_id": "产品手册.md",
    "node_type": "heading",
    "chunk_index": 1,                          // 🆕 新增：第 1 块
    "breadcrumbs": ["产品手册", "安装指南"],
    "index_text": "[路径] 产品手册 / 安装指南\n[类型] 章节\n---\n{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}\n\n第三步：连接网线完成初始化。",
    "content": "{{REF:doc_0003|类型=图片|摘要=指示灯说明图}}\n\n第三步：连接网线完成初始化。",
    "token_count": 56,
    "referenced_doc_ids": ["doc_0003"],        // 🆕 两块都记下了 doc_0003，检索后按 ID 去重
    "meta": {}
  }
]
```

---

#### ④ 把所有“不一样的地方”直接摆出来对比（3 张对照表）

**区别 1：输入（`StructuredDocument`）vs 输出（`Chunk`）有哪些变化？**

| 对比项 | 输入：`StructuredDocument`（1 个） | 输出：`list[Chunk]`（2 个） |
| :--- | :--- | :--- |
| **数量** | 整章 1 个大对象（4 段全挤一起） | 拆成 2 个小块：`chunk_000` 和 `chunk_001` |
| **新长出来的字段** | 无 | `chunk_id`、`chunk_index`、`index_text`、`token_count`、`referenced_doc_ids` |
| **不需要的字段** | `indexable`、`child_refs`、`surrounding_context` | 已消化掉（`indexable=False` 会直接过滤；`surrounding_context` 已拼进 `index_text`） |
| **父引用字段名** | `parent_id: "doc_0001"` | `parent_doc_id: "doc_0001"`（区分自己所属的 `doc_id` 和爸爸的 `parent_doc_id`） |

**区别 2：`chunk_000` vs `chunk_001` 哪里一样、哪里不一样？**

| 字段 | `chunk_000`（第 0 块） | `chunk_001`（第 1 块） | 为什么这样？ |
| :--- | :--- | :--- | :--- |
| `breadcrumbs` | `["产品手册", "安装指南"]` | `["产品手册", "安装指南"]` | **一样**：切完的每一块都继承完整标题路径，不丢归属 |
| `content`（核心区别） | `段1` + `段2` + **`段3(占位符)`** | **`段3(占位符)`** + `段4` | **内容接力 + 重叠**：`段3` 同时出现在两块边界处，防止上下文断开 |
| `referenced_doc_ids` | `["doc_0003"]` | `["doc_0003"]` | 两块都含 `段3`，所以都记下了 `doc_0003`，检索后按集合 `set` 去重 |
| `chunk_index` | `0` | `1` | 以后同时搜到这两块时，靠序号把它们按原顺序拼回去 |

**区别 3：同一个 Chunk 里，`index_text` 和 `content` 到底差在哪几行？**

拿 `chunk_001` 把两个字段上下对齐来看，**多出来的就是顶部这 3 行**：

```text
【index_text（喂给向量模型 / BM25 搜）】       【content（最终喂给大模型读）】
+ [路径] 产品手册 / 安装指南                   （无）
+ [类型] 章节                                  （无）
+ ---                                          （无）
  {{REF:doc_0003|类型=图片|摘要=指示灯说明图}}    {{REF:doc_0003|类型=图片|摘要=指示灯说明图}}

  第三步：连接网线完成初始化。                    第三步：连接网线完成初始化。
```
- **`index_text` 多加了 `[路径]` 和 `[类型]`**：当用户搜“**安装指南**里怎么**初始化**”时，单看 `content` 根本没有“安装指南”四个字，但 `index_text` 里有，所以**能稳稳搜到**！
- **`content` 保持干净**：搜到之后真正塞给大模型时，不用每个片段都重复念叨一遍 `[路径]`/`[类型]`，**更省 Token、少干扰**。

---

### 例子 B：图片（`StructuredDocument` → 整体保留的 `Chunk`）

#### ① 输入格式（Step 3 产出的图片 `StructuredDocument`）
```json
{
  "doc_id": "doc_0004",
  "source_id": "产品手册.md",
  "node_type": "image",
  "parent_id": "doc_0002",
  "breadcrumbs": ["产品手册", "安装指南"],
  "content": "设备接线示意图 - 标准接线图",
  "surrounding_context": "> 注意：户外场景请至少选择 IP65 及以上型号。",
  "indexable": true,
  "meta": { "url": "images/wiring.png", "alt": "设备接线示意图", "title": "标准接线图" }
}
```

#### ② 输出格式（Step 4 产出的图片 `Chunk`）
```json
[
  {
    "chunk_id": "doc_0004_chunk_000",
    "doc_id": "doc_0004",
    "parent_doc_id": "doc_0002",
    "source_id": "产品手册.md",
    "node_type": "image",
    "chunk_index": 0,
    "breadcrumbs": ["产品手册", "安装指南"],
    "index_text": "[路径] 产品手册 / 安装指南\n[类型] 图片\n[上下文] > 注意：户外场景请至少选择 IP65 及以上型号。\n[图片地址] images/wiring.png\n---\n设备接线示意图 - 标准接线图",
    "content": "设备接线示意图 - 标准接线图",
    "token_count": 64,
    "referenced_doc_ids": [],
    "meta": {
      "url": "images/wiring.png",
      "alt": "设备接线示意图",
      "title": "标准接线图",
      "image_id": "doc_0004",
      "is_split_description": false
    }
  }
]
```
> **重点观察**：`index_text` 注入了完整路径 + 紧邻前文（让搜“户外 IP65 接线”也能搜到这张图！），而 `content` 保持干净，且 `meta.image_id` 锁定了原图身份。

---

## 4. 一图梳理：TextChunker 内部流程 + 全局文件关系

### 图 1：`TextChunker` 内部执行流程图（对应 `text_chunker.py` 的 5 个小块）

```mermaid
flowchart TD
    IN["输入: StructuredDocument (PAGE / HEADING)"] --> G{"守门员: indexable 且正文非空?"}
    G -- "否 (空壳标题)" --> RET0["直接返回 []"]
    G -- "是" --> FAST{"快捷通道: 全文 <= max_tokens?"}
    FAST -- "是 (没超长)" --> PACK_DONE["直接作为 1 块: [cleaned]"]
    FAST -- "否 (超长, 开始拆积木)" --> P1["第1级: 按空行拆段落 (_split_into_atomic_units)"]

    P1 --> P1C{"单段是占位符 或 <= max_tokens?"}
    P1C -- "是" --> U["加入原子积木 units (带连接符)"]
    P1C -- "否 (单段超长)" --> P2["第2级: 按句末标点拆句子"]

    P2 --> P2C{"单句 <= max_tokens?"}
    P2C -- "是" --> U
    P2C -- "否 (无标点长句)" --> P3["第3级: 按 Token 安全硬切 (_hard_split_by_tokens)"]
    P3 --> U

    U --> BOX["装箱循环 (_pack_units_with_overlap)"]
    BOX --> FIT{"当前箱子 + 新积木 <= max_tokens?"}
    FIT -- "是" --> ADD["放进当前箱子 current"]
    FIT -- "否 (箱子满了)" --> SEAL["旧箱子封口 -> 放进 chunks"]
    SEAL --> OV["抓重叠料 (_build_overlap_prefix)"]
    OV --> OV1["先算安全预算: min(overlap, max - next - 2)"]
    OV1 --> OV2["策略1: 倒着拿完整句/段; 塞不下走策略2截尾(不劈占位符)"]
    OV2 --> NEWBOX["开新箱子 = 重叠料 + 新积木"]
    ADD --> MORE{"还有下一块积木?"}
    NEWBOX --> MORE
    MORE -- "有" --> BOX
    MORE -- "没有 (收尾最后1箱)" --> PACK_DONE

    PACK_DONE --> WRAP["逐块调父类 BaseChunker.make_chunk()"]
    WRAP --> OUT["输出 list[Chunk] (已注入 [路径]/[类型] + 提取 referenced_doc_ids)"]
```

### 图 2：目前已写完的全部代码文件协作图（Step 1 ~ Step 4 全景）

```mermaid
flowchart LR
    subgraph S1["Step 1: 地基工具"]
        CFG["config.py (阈值配置)"]
        SCH["schemas.py (3大数据模型)"]
        TOK["tokenizer.py (Token计数/截尾)"]
    end

    subgraph S2["Step 2: 阶段一解析"]
        MD["原始 .md 文件"] --> PARSER["parsers/markdown_parser.py"]
        PARSER --> TREE["TreeNode 标准结构树"]
    end

    subgraph S3["Step 3: 阶段二拆解"]
        TREE --> STRU["structurer.py"]
        STRU --> DOCS["list[StructuredDocument] (父引用 + 子占位 + 紧邻前文)"]
    end

    subgraph S4["Step 4: 阶段三精细切片 (已实现2种)"]
        BASE["chunkers/base.py (公共面包屑 + REF提取)"]
        DOCS -- "PAGE / HEADING" --> TCHK["chunkers/text_chunker.py"]
        DOCS -- "IMAGE" --> ICHK["chunkers/image_chunker.py"]
        ICHK -. "超长OCR时借用 split_text" .-> TCHK
        BASE -. "继承复用 make_chunk" .-> TCHK
        BASE -. "继承复用 make_chunk" .-> ICHK
        TCHK --> CHUNKS["list[Chunk] (index_text / content 分离)"]
        ICHK --> CHUNKS
    end

    S1 -. "全局支撑" .-> S2
    S1 -. "全局支撑" .-> S3
    S1 -. "全局支撑" .-> S4
```

---

## 5. 本步最核心的 4 个算法细节（复习必看）

### ① 三级降级拆解（`_split_into_atomic_units`）
处理超长文本时，永远遵循**“能保段落就不拆句子，能保句子就不硬切字”**的原则：
1. **第 1 级（段落）**：按空行切。凡是 `<= max_tokens` 的自然段、或者独立的 `{{REF:...}}` 占位符，原封不动保留。
2. **第 2 级（句子）**：只对超长的那个自然段，按句末标点切分成句子。
3. **第 3 级（Token 强制控长）**：只对极端没打标点的超长单句，调 `TokenCounter.truncate_head` 按 Token 硬切（自带 UTF-8 防中文乱码）。

### ② Overlap 重叠的“两级策略 + 防撑爆保护”（`_build_overlap_prefix`）
上一块封包后，准备开下一块时，如何拿上一块的尾部做重叠？
1. **先算安全预算**：`budget = min(overlap_tokens, max_tokens - next_unit_tokens - 2)` —— **确保“重叠部分 + 下一个新单元”加起来绝对不会超过 `max_tokens`！**
2. **优先拿完整单元**：从上一块末尾往前拿完整的句子或段落（读起来最自然）。
3. **兜底截尾**：如果上一块最后一句本身就比 `budget` 还长，再用 `TokenCounter.take_tail` 安全截尾（但如果最后一个单元是 `{{REF:...}}` 占位符，绝不从中间截断！）。

### ③ `BaseChunker` 统一底座的好处
把 `build_index_text()`、`extract_ref_doc_ids()`、`make_chunk()` 抽进 [chunkers/base.py](../chunkers/base.py) 后：
- Step 4 的 `TextChunker` / `ImageChunker` 直接调用 `self.make_chunk(...)`；
- 接下来的 Step 5（`CodeChunker`）和 Step 6（`TableChunker`）也全部复用它，保证**所有 5 种模态的面包屑格式 100% 统一**！

### ④ 为什么 `ImageChunker` 还要考虑超长 OCR 拆分？
- 普通插图描述只有几十个字，走“整体保留”分支，直接出 1 个 Chunk。
- 但在真实业务里（比如软件操作手册的全屏长截图、思维导图、财务报表截图），VLM/OCR 提取出来的文字可能高达 **1500+ tokens**。
- 如果不兜底，会撑爆 Embedding 窗口；如果拆了但不标 `image_id`，检索回来不知道它们是同一张图。
- 我们复用了 `TextChunker.split_text(...)` 把超长描述切开，并在每个子块的 `meta` 里写上同一个 `image_id` 和 `description_part: "1/3"`，完美兼顾精准检索和原图溯源！

---

## 6. 代码阅读地图（按顺序读，共 3 个小文件）

1. 先读 [chunkers/base.py](../chunkers/base.py)（约 120 行）—— 看懂 `build_index_text` 和 `make_chunk` 是怎么把“全模态面包屑 + 引用提取”统一封装好的。
2. 再读 [chunkers/image_chunker.py](../chunkers/image_chunker.py)（约 70 行，最短最直观！）—— 看懂 `<= 600t` 整留和超长复用的逻辑。
3. 最后读 [chunkers/text_chunker.py](../chunkers/text_chunker.py)（约 180 行）—— 重点看 `split_text` 里串联的两个方法：`_split_into_atomic_units`（拆）和 `_pack_units_with_overlap`（拼）。

---

## 7. 动手验证与复习自测

1. 在项目根目录运行验收脚本：
   ```bash
   uv run python src/langgraph_py/doc_chunking/tests/test_step4.py
   ```
2. 打开生成的 [step4_chunks.json](../tests/output/step4_chunks.json)，试试自己回答下面 3 个问题：
   - **自测 1**：为什么 `index_text` 的 `token_count` 会比正文 `content` 的 token 数多出二三十个？（提示：看看头部加了什么）
   - **自测 2**：如果一段英文里写了 `Python 3.13 is fast. Next sentence.`，我们的断句正则会不会在 `3.13` 那里误切？为什么？
   - **自测 3**：如果把 `test_long_text_with_overlap` 里的 `text_overlap_tokens` 改成 `0`，再跑一次测试，输出会有什么变化？
