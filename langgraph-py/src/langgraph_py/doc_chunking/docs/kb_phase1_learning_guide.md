# 第 1 优先级学习手册：把“单文件 Demo”升级成“多文档知识库”

> **阅读目标**：动手写代码之前，先把真正线上知识库必备的 **5 个核心工程思想** 和 **2 套轻量 API（`sqlite3` + Milvus 过滤/删除）** 彻底吃透。  
> **预计阅读时间**：10~15 分钟（零前置压力，全部用大白话 + 图解说明）。

---

## 一、先看痛点：现在的单文件 Demo 为什么不能直接当知识库？

你现在已经跑通了单篇 `JavaScript学习文档.md` 的切片与检索，但如果马上往里面放第 2 篇、第 10 篇文档，立刻会撞上 **4 个致命问题**：

1. **ID 撞车覆盖**：现在每篇文档都从 `doc_0001` 开始编号。导入第 2 篇文档时，它的 `doc_0001` 会把第 1 篇的 `doc_0001` 直接覆盖掉！
2. **删不干净（幽灵数据）**：如果某份 PDF 改版重传或要下架，你没法把“属于这份旧文件的 80 个切片”精准删掉，搜索时会一直把过时内容搜出来。
3. **知识库串台**：你既想存《JavaScript 笔记》，又想存《公司报销制度》，现在全混在一个池子里，问前端问题可能会把报销制度搜出来。
4. **JSON 文件扛不住**：`docstore.json` 每次加 1 篇文档都要把整份大 JSON 全部重写一遍，文档一多既慢又容易写坏。

**第 1 优先级的全部目标，就是一次性把这 4 个问题彻底解决！**

---

## 二、必须掌握的 5 个核心工程思想（比背语法重要 10 倍！）

### 思想 1：三级数据隔离模型（`kb_id` → `file_id` → `doc_id` / `chunk_id`）

把知识库想象成一座**多馆图书馆**：
- **`kb_id`（知识库 ID）** = 哪一个分馆（比如 `"frontend_notes"` 前端知识库、`"hr_policy"` 人事知识库）
- **`file_id`（文件 ID）** = 馆里的哪一本书（全局唯一，如 `"f_8a3b2c1d"`）
- **`doc_id`（逻辑文档 ID）** = 这本书里的哪一张父子卡片（带文件前缀：`f_8a3b2c1d_doc_0001`）
- **`chunk_id`（切片 ID）** = 这张卡片切出来的哪一条检索词条（`f_8a3b2c1d_doc_0001_chunk_000`）

```mermaid
erDiagram
    KB_FILES ||--o{ KB_DOCUMENTS : "1个文件拆出多张父子卡片"
    KB_DOCUMENTS ||--o{ MILVUS_CHUNKS : "1张卡片切出多个向量切片"

    KB_FILES {
        string file_id PK "文件唯一ID"
        string kb_id "所属知识库ID"
        string file_name "文件名 (如 JS学习文档.md)"
        string content_hash "文件内容SHA-256指纹"
        string status "indexing / ready / failed"
        int chunk_count "切片总数"
    }

    KB_DOCUMENTS {
        string doc_id PK "全局唯一: {file_id}_doc_0001"
        string file_id FK "所属文件ID"
        string kb_id "所属知识库ID"
        string parent_id "父卡片ID"
        string doc_json "StructuredDocument完整JSON"
    }

    MILVUS_CHUNKS {
        string id PK "全局唯一: {file_id}_doc_0001_chunk_000"
        string kb_id "用于按知识库过滤检索"
        string file_id "用于按文件精准删除"
        string doc_id "关联回SQLite查父子关系"
        vector vector "1024维向量"
    }
```

> **记住这个核心收益**：只要每一层都带上 `kb_id` 和 `file_id`，**存 10,000 篇文档也绝对不会撞名**，而且删文件、查列表、分库隔离全部变成一行条件查询！

---

### 思想 2：幂等性与“内容指纹”（不重复花钱、不怕误点重传）

**什么是“幂等（Idempotent）”？**  
大白话：**同一个操作不小心点 1 次和连点 5 次，最终结果一模一样！**

我们给每份上传的文件算一个 **SHA-256 内容指纹（`content_hash`）**，上传时自动判断 3 种情况：

| 情况 | 判断依据 | 系统应该怎么做？ |
| :--- | :--- | :--- |
| **1. 全新文件** | 同 `kb_id` 下没有这个 `file_name` | 分配新 `file_id` → 切分 → 写入 SQLite & Milvus |
| **2. 一字没改重复上传** | 同名文件已存在，且 `content_hash` **完全一致**，状态是 `ready` | **直接秒跳过！** 不重新调阿里云解析，也不重新花钱算 Embedding 向量 |
| **3. 文件改了内容重传** | 同名文件已存在，但 `content_hash` **变了** | **先清理该旧 `file_id` 的全部旧切片和旧卡片**，再重新切片入库（保证库里永远只有最新版，没有新旧混杂的幽灵数据！） |

---

### 思想 3：双存储一致性 & 安全删除顺序（极易踩坑！）

我们的系统有**两份存储**：
- **Milvus**（存向量，负责“找得到”）
- **SQLite / PostgreSQL**（存文件台账 + 父子卡片，负责“管得住、展得开”）

**思考一个经典面试/生产题**：删除一份文件时，应该**先删 Milvus** 还是 **先删 SQLite**？

- ❌ 如果先删 SQLite、再删 Milvus 时突然断电/报错：
  - Milvus 里还留着旧向量，用户一搜还能搜出来，但拿 `doc_id` 去 SQLite 查父章节却查不到（**悬空脏数据**）！
- ✅ **正确安全顺序（先删入口，再删明细，最后删台账）**：
  1. **第 1 步**：先删 **Milvus** 中 `file_id == "..."` 的所有向量（搜索入口立刻看不见它）；
  2. **第 2 步**：再删 **SQLite** 中 `kb_documents` 表的父子卡片；
  3. **第 3 步**：最后删 **SQLite** 中 `kb_files` 表的文件记录。

**同样，写入时的状态机也很关键**：
1. 刚收到文件 → 先在 `kb_files` 写一条记录 `status = "indexing"`；
2. 全部写进 SQLite 和 Milvus 成功 → 更新 `status = "ready"`；
3. 如果中间网络断开报错 → 更新 `status = "failed"` 并记录 `error_msg`，方便排查和重试！

---

### 思想 4：为什么把 `docstore.json` 换成 SQLite？（向 PostgreSQL 过渡的黄金桥梁）

| 对比项 | 单文件 `docstore.json`（旧） | Python 内置 `SQLite`（新） | 未来线上 `PostgreSQL` |
| :--- | :--- | :--- | :--- |
| **安装难度** | 零安装 | **零安装（Python 自带 `import sqlite3`）** | 需 Docker / 云数据库 |
| **单条查询速度** | 每次启动要把整个大文件读进内存 | 建索引后百万行里**1 毫秒**按 `doc_id` 定位 | 极快 + 高并发 |
| **按文件删除** | 遍历全内存字典再全量重写整个文件 | 一行 `DELETE FROM kb_documents WHERE file_id = ?` | **SQL 语法 95% 一模一样！** |
| **事务防损坏** | 写一半程序崩溃，整个 JSON 报废 | 自带 **ACID 事务**，写一半崩溃自动回滚不损数据 | 工业级 ACID |

> **给索引（Index）打个比方**：在 `kb_documents(file_id)` 和 `kb_files(kb_id)` 上建索引，就像给字典加上**拼音目录**——删除或查询某个知识库/文件时，不用一页页翻全表，直接跳过去！

---

### 思想 5：多租户 / 多知识库共享 1 张 Milvus 表（Metadata Filtering）

新手常犯的错：**每新建 1 个知识库，就在 Milvus 里新建 1 个 Collection（表）**。  
- ❌ 坏处：知识库建到几百个时，Milvus 内存会被几百个 Collection 元数据直接撑爆，管理极其痛苦。
- ✅ **业界标准做法**：所有知识库**共用 1 张 `doc_chunks` 表**，每条切片都多存两个元数据字段 `kb_id` 和 `file_id`；搜索时通过 **`filter` 表达式**精准圈定范围：
  - 只搜前端知识库：`filter='kb_id == "frontend_notes"'`
  - 只搜某 1 篇特定文档：`filter='kb_id == "frontend_notes" and file_id == "f_001"'`
  - 只搜代码类型切片：`filter='kb_id == "frontend_notes" and node_type == "code"'`

---

## 三、动手写代码前必学的 2 套轻量 API（5 分钟全掌握）

### API ①：Python 内置 `sqlite3`（就 4 个操作）

```python
import sqlite3

# 1. 连接本地单文件数据库（文件不存在会自动创建）
conn = sqlite3.connect("./kb_meta.db")
# 让查询结果可以像字典一样按列名取值（如 row["file_name"]）
conn.row_factory = sqlite3.Row

# 2. 用 `with conn:` 开启事务：代码跑完自动提交(commit)，中途报错自动回滚(rollback)！
with conn:
    # 建表（IF NOT EXISTS 保证重复运行不报错）
    conn.execute("""
        CREATE TABLE IF NOT EXISTS kb_files (
            file_id TEXT PRIMARY KEY,
            kb_id TEXT NOT NULL,
            file_name TEXT NOT NULL,
            status TEXT NOT NULL
        )
    """)

    # 3. 插入或覆盖（⚠️ 铁律：永远用 ? 占位符传参，绝对不要用 f-string 拼 SQL 防注入！）
    conn.execute(
        "INSERT OR REPLACE INTO kb_files (file_id, kb_id, file_name, status) VALUES (?, ?, ?, ?)",
        ("f_001", "frontend_notes", "JS学习文档.md", "ready"),
    )

# 4. 查询（fetchone 取 1 条，fetchall 取列表）
rows = conn.execute("SELECT * FROM kb_files WHERE kb_id = ?", ("frontend_notes",)).fetchall()
for r in rows:
    print(r["file_id"], r["file_name"], r["status"])

# 5. 删除
with conn:
    conn.execute("DELETE FROM kb_files WHERE file_id = ?", ("f_001",))
```

---

### API ②：Milvus `MilvusClient` 的 2 个新武器（过滤检索 + 条件删除）

你之前已经用过 `create_collection`、`upsert`、`load_collection`，现在只需要再记住这 **2 个参数/方法**：

#### 1) 带过滤条件检索（`filter` 参数）
```python
raw_res = client.search(
    collection_name="doc_chunks",
    data=[query_vec],
    limit=3,
    filter='kb_id == "frontend_notes"',   # 🆕 只在这个知识库里搜！
    output_fields=["doc_id", "file_id", "kb_id", "content", ...],
)
```

#### 2) 按文件精准批量删除（`delete` 方法）
```python
# 🆕 一行代码把某篇旧文档在 Milvus 里的所有切片（不管有 8 条还是 500 条）全清干净！
client.delete(
    collection_name="doc_chunks",
    filter='file_id == "f_001"',
)
```

> **⚠️ Milvus 小细节提醒**：在 Milvus 的 `filter` 字符串里，字段值如果是字符串，**必须用双引号或单引号包起来**（如 `file_id == "f_001"`）；如果 `kb_id` 或 `file_id` 来自外部输入，要做转义防止引号破坏表达式。

---

## 四、升级完成后，你将拥有怎样顺手的知识库用法？

等我们按上面的思想实现好 `KnowledgeBaseManager` 后，你在 Notebook 或未来的 FastAPI 里用起来依然极其简洁：

```python
from langgraph_py.doc_chunking import KnowledgeBaseManager

kb = KnowledgeBaseManager(storage_dir="./my_kb_data")

# 1. 导入单篇文档 / 整个文件夹（自动去重，改了内容自动更新覆盖旧切片！）
kb.add_file(kb_id="frontend", file_path="assets/JavaScript学习文档.md")
kb.add_folder(kb_id="frontend", folder_path="assets/")

# 2. 查看知识库里都有哪些文件、各切了多少块、状态是不是 ready
kb.list_files(kb_id="frontend")

# 3. 精准删除某篇文档（自动同步清理 Milvus + SQLite！）
kb.delete_file(file_id="f_xxx")

# 4. 按知识库隔离检索 + 父子展开 + 一键精美展示！
ans = kb.search(kb_id="frontend", query="在 Web Worker 里可以操作 DOM 吗？", top_k=3)
ans.show()
```

---

## 五、复习自测清单（能顺口答出这 5 题，就说明你完全吃透了！）

1. 为什么要给 `doc_id` 加上 `{file_id}_` 前缀，而不是继续用 `doc_0001`？
2. 同一个文件一字未改被重复上传，靠什么机制让它 0 费用秒跳过？
3. 删除一份文档时，为什么必须**先删 Milvus，再删 SQLite**，而不能反过来？
4. 为什么不建议“每新建 1 个知识库就在 Milvus 里新建 1 张表”，而是共用 1 张表 + `filter='kb_id == "..."'`？
5. 在 `sqlite3` 里写 SQL 时，为什么必须用 `?` 占位符传值，而不能用 `f"WHERE file_id = '{file_id}'"`？
