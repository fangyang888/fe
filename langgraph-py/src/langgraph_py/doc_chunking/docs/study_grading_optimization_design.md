# 基于 `doc_chunking` 的多知识库总架构与中小学（K12）智能学习辅导系统 — 技术设计文档

> **文档状态**：正式设计稿 v3.0（多业务域架构 + K12 完整规划 + 已落地资产对齐版）  
> **复用底座**：`src/langgraph_py/doc_chunking`（多格式解析 + 父子结构化切片 + 4 层级联缓存 + 向量/BM25/RRF/Rerank 混合检索 + LangGraph）  
> **第一版验收方式**：Python API / Jupyter Notebook 调用，直接输出清晰的 Markdown 报告（如 `report.to_markdown()` / `.show()`），优先验证核心教学、出题与改卷质量。

---

## 1. 全局多业务域关联架构（K12 + 公司研发库 + 个人编程学习库）

本仓库以 `doc_chunking` 作为**唯一的通用文档与检索底座**，在其上同时支撑多个相互独立的业务域。核心架构原则：**「1 个通用引擎 + 按安全边界物理分库（`storage_dir`）+ 按主题逻辑分库（`kb_id`）+ 业务代码严格单向依赖」**。

```mermaid
flowchart TD
    subgraph ENGINE["共享基础设施层：src/langgraph_py/doc_chunking/（纯引擎，零业务耦合）"]
        E1["多格式解析（Docling / DocMind / Markdown / Feishu）"]
        E2["结构化父子切片 + 4 层级联缓存"]
        E3["混合检索（Milvus 向量 + BM25 + RRF + Rerank + 父子展开）"]
    end

    subgraph K12["主线产品域：src/langgraph_py/k12_tutor/"]
        K1["一节一节互动讲课 + 自动出题"]
        K2["整卷改卷 + 数学确定性验算"]
        K3["知识点三维拓展 + 深入研究"]
        K4["错题三步消错 + 个性化学习方案"]
        KDB["物理隔离存储<br/>data/k12_kb_data/ (教材与向量)<br/>data/k12_study.db (成绩/错题/计划)"]
    end

    subgraph DEV["副线提效域：dev_kb/（极轻，辅助日常编码）"]
        D1["公司研发知识库（飞书 Wiki 同步：URI 协议 / 规范）"]
        D2["个人编程学习库（JS / Python / LangGraph 笔记）"]
        D3["轻量本地 MCP Server / Agent 工具（写代码时自动查）"]
        DDB["物理隔离存储（仅本机/内网）<br/>data/dev_kb_data/"]
    end

    ENGINE --> K12
    ENGINE --> DEV
    K1 & K2 & K3 & K4 --> KDB
    D1 & D2 & D3 --> DDB
```

### 1.1 代码与数据隔离铁律

| 维度 | 划分规则 | K12 中小学辅导 | 公司研发知识库 | 个人编程学习库 |
| :--- | :--- | :--- | :--- | :--- |
| **代码依赖** | 业务层只 `import doc_chunking`；业务域之间零耦合 | `src/langgraph_py/k12_tutor/` | 极轻 `dev_kb/`（或直接复用 `build_kb_agent`） | 与公司库共用 `dev_kb/` |
| **物理目录 (`storage_dir`)** | **不同安全/部署边界必须物理隔离** | `data/k12_kb_data/`（未来可独立上云） | `data/dev_kb_data/`（**仅本机/内网，防公司资料泄密**） | `data/dev_kb_data/`（与公司库同池，方便编码联查） |
| **逻辑分库 (`kb_id`)** | **同物理目录内按学科/主题划分** | `k12_primary_math_concepts`<br>`k12_primary_math_renjiao`<br>`k12_primary_chinese_tongbian`<br>`k12_primary_english_pep` | `company_meiyou_uri`<br>`company_specs` | `study_frontend_js`<br>`study_ai_rag` |
| **同步来源** | 复用对应同步器 | `textbook_sync.py` + 本地讲义 | `feishu_sync.py`（飞书 Wiki） | 本地笔记文件夹 (`add_folder`) |
| **业务状态库** | 与知识库解耦 | `data/k12_study.db` | 无（偏只读查询） | 可选轻量自测记录 |

> **存储分层说明（PDF 原件不进关系型数据库）**：
> - **PDF 原始教材**：本地放 `.gitignore` 忽略的 `data/china_textbook/`，未来线上放对象存储（阿里云 OSS / MinIO）；
> - **结构化索引与缓存**：父子卡片、BM25 切片、`embedding_cache` 存 `kb_meta.db`（线上切 PostgreSQL），向量存 Milvus Lite（线上切 Milvus Standalone）；
> - **教学档案**：试卷记录、错题本、掌握度、学习方案独立存 `data/k12_study.db`（线上切 PostgreSQL）。

### 1.2 多数据源统一接入预留（本地 / 飞书 Wiki / 阿里云 OSS / GitHub）

考虑到**公司研发库准备用飞书作为文档上传与管理后台，K12 后续也可能同时接入飞书教研空间或阿里云 OSS**，必须把“数据源同步”抽象在 `doc_chunking` 底层统一管理，而不是写死在 `dev_kb` 或 `k12_tutor` 里：

```mermaid
flowchart LR
    S1["本地目录<br/>local (add_folder)"] --> ADAPTER["统一数据源同步接口<br/>SourceSpec + BaseSourceSyncer"]
    S2["飞书知识库/云文档<br/>feishu (已有 FeishuWikiSyncer)"] --> ADAPTER
    S3["GitHub 教材仓<br/>github (已有 ChinaTextbookSyncer)"] --> ADAPTER
    S4["阿里云 OSS (预留)<br/>oss (未来 OssBucketSyncer)"] --> ADAPTER
    ADAPTER -->|"统一产出 source_uri + remote_etag"| KB["KnowledgeBaseManager<br/>(幂等去重 + 切片 + 缓存 + 入库)"]
    KB --> K12D["data/k12_kb_data/"]
    KB --> DEVD["data/dev_kb_data/"]
```

#### 关键预留设计（切换存储/上传渠道时，上层业务 0 改动）

1. **统一 `source_uri` 与 3 个扩展元数据字段**（预留在 `FileRecord` / 同步清单中）：
   - `source_type`：`"local"` | `"feishu"` | `"oss"` | `"github_textbook"`
   - `source_uri`：原件全局定位地址（前端点击“查看飞书原文”或“预览 OSS 原 PDF 第 X 页”直接用它）：
     - 本地：`file:///data/china_textbook/小学/数学/人教版/...pdf`
     - 飞书：`feishu://wiki/{space_id}/{node_token}`
     - 阿里云 OSS：`oss://{bucket}/{object_key}`
   - `remote_etag`：远端变更指纹（飞书 `obj_edit_time` / OSS `ETag` / GitHub `blob sha`），用于 L1 级 **0 费用增量跳过**。
2. **阿里云 OSS 专属协同预留**：
   - **走免费 `DoclingParser` 时**：`OssBucketSyncer` 按 `ETag` 增量拉取变更文件到本地临时目录 → 解析入库 → 入库完成可选清理本地临时副本（原件永久保存在 OSS，不占服务器硬盘）；
   - **走 `AliyunDocMindParser` 时**：直接复用已有的 `parse_url(file_url=oss_signed_url, ...)`，无需中转下载；
   - **原件预览与防盗链**：K12 展示课本原页或家长查看手写试卷原图时，服务端按 `source_uri` 动态签发短期 OSS 签名 URL 返回前端。
3. **声明式知识库注册配置（`dev_kb` 与 `k12_tutor` 共用同一套配置模型）**：
   ```json
   {
     "storage_dir": "data/dev_kb_data",
     "sources": [
       {"kb_id": "company_meiyou_uri", "source_type": "feishu", "wiki_url": "https://xxx.feishu.cn/wiki/..."},
       {"kb_id": "study_frontend_js",  "source_type": "local",  "path": "notes/frontend/"}
     ]
   }
   ```
   未来 K12 新增飞书教研库或阿里云 OSS 教材库时，只需在 K12 的注册清单里加一条 `{"kb_id": "k12_primary_math_oss", "source_type": "oss", "bucket": "...", "prefix": "math/"}` 即可无缝接入。

### 1.3 副线 `dev_kb/` 极简代码目录规划（与 `k12_tutor/` 平级）

```text
src/langgraph_py/dev_kb/
├── __init__.py
├── registry.py     # 管理公司库 & 个人学习库清单（支持 local / feishu / oss 来源配置）
├── sync.py         # 一键按清单触发增量同步（复用 FeishuWikiSyncer / add_folder / 未来 OssSyncer）
└── mcp_server.py   # 暴露检索工具给 IDE / Agent，写代码时自动查公司协议与学习笔记
```

---

## 2. 当前已落地资产与底座现状（截至当前进度）

以下地基模块和数据已全部跑通并验收：

1. **教材源同步（阶段 1 ✅）**：
   - 模块：[textbook_sync.py](../textbook_sync.py) + 离线单测 [test_textbook_sync.py](../tests/test_textbook_sync.py)
   - 资产：`data/china_textbook/` 已拉取并校验 **32 册小学语数英主力教材**（519.5 MB，3,733 页，0 失败），含结构化 `manifest.json`（自动提取学段/学科/版本/年级/学期/推荐 `kb_id`）。
2. **小学数学双知识库入库（阶段 2 ✅）**：
   - 目录：`data/k12_kb_data/`，共 **42 份文档全部 `ready`**、**2,271 张父子卡片**、**2,280 个精细切片**、**2,488 条 `text-embedding-v4`（1024 维）本地缓存向量**、**0 条纯占位符噪音切片**：
     - `k12_primary_math_concepts`：30 篇小学数学核心知识点卡（权威规则 + 例题 + 易错点，作为跨 1~6 年级统一知识点主标签）；
     - `k12_primary_math_renjiao`：12 册人教版小学数学（一~六年级上下册，用于同步单元目录、课本例题与课后练习）。
3. **底层 `doc_chunking` 增强（已完成 ✅）**：
   - [storage.py](../storage.py) / [kb_manager.py](../kb_manager.py)：新增 `list_documents(...)` 顺序读取章节卡片大纲；
   - [docling_parser.py](../parsers/docling_parser.py)：修复 macOS `< 15` CPU 兼容与子进程隔离（彻底解决 Milvus Lite 同进程 SIGSEGV）；新增教材平级标题 H1/H2/H3 还原与 `.txt` 小标题识别；
   - [text_chunker.py](../chunkers/text_chunker.py)：自动过滤仅含 `{{REF:...}}` 的纯占位符噪音切片。
4. **K12 业务包起手地基（已建目录，暂停扩展待按阶段推进）**：
   - `src/langgraph_py/k12_tutor/schemas.py`：Pydantic v2 核心数据模型；
   - `src/langgraph_py/k12_tutor/math_verifier.py`：确定性 Python 数学与选择题验算器（`fractions.Fraction` 等值分数 / 约分检查 / 单位归一化 / 分母相加错因检测）。
5. **底座已具备的 4 层级联缓存 & 混合检索体系**：
   - **4 层缓存**：L1 远端指纹（`manifest.json` / 飞书时间戳）→ L2 文件级 SHA-256 台账（`kb_files`）→ L3 文档解析磁盘缓存（`.docling_cache/` / `.docmind_cache/`）→ L4 切片与查询级二进制向量缓存（`embedding_cache`，Key 为 `SHA-256(model + text)`）。
   - **混合检索**：Milvus 向量（语义）+ SQLite 本地 BM25（关键词）→ RRF 倒数排名融合 → 可选 Cross-Encoder Rerank → 父子双向展开 + 去重 + Token 预算控制。

---

## 3. K12 辅导系统 7 大核心能力规划

围绕 `data/k12_kb_data` 双数学库（后续无缝扩展语文/英语），构建 **「学 → 测 → 改 → 诊 → 拓 → 研 → 消错 → 规划」** 全闭环：

| 核心能力 | 对应模块（规划） | 核心设计要点 |
| :--- | :--- | :--- |
| **1. 一节一节互动讲课** | `lesson_tutor.py` | 调 `kb.list_documents` 生成有序单元课表（过滤参考答案页）；按 `doc_id` 精准取当前节防超纲；采用 **5 步短节奏互动课**（定目标+生活引入 → 教材核心+图示 → 小老师找茬排雷 → 1~2 题过关微测+Hint 1→3 脚手架 → 口诀存档+断点续学）；支持随时切入深研/拓展旁路 |
| **2. 按资料自动出题** | `question_gen.py` | 严格锚定指定教材章节与概念卡防超纲；数理题必须经 **Python 验算答案** 杜绝 AI 算错；一次产出**学生卷（干净题面）+ 教师改卷卷（分步 Rubric + 常见错因预设）**；支持随堂微测、单元整卷、错题变式题、拓展说理题 |
| **3. 整卷改试卷** | `paper_grader.py`<br>`math_verifier.py` | 分题型判分：选择/填空/计算走 `math_verifier.py`（精准区分“未约分 `3/6`”、“漏单位”、“分母相加 `4/16`”）；应用题按 **4 步采分法（列式 / 计算 / 单位 / 作答）** 由 LLM 逐点核验 + **Python 强制汇总校验总分**；输出学生鼓励版 + 家长诊断版 Markdown 报告；低置信度手写/扫描题标记 `needs_human_review=True` |
| **4. 知识点三维拓展** | `knowledge_map.py`<br>`expander.py` | 基于轻量关系边（`prereq` 前置依赖 / `contrast` 横向对比 / `extension` 向上拔高）：<br>• **向前补基础**：如异分母通分错 → 自动回溯 `06_因数倍数与质数`（最小公倍数）与 `07_分数的意义与大小`<br>• **横向辨析**：易混概念对比表（同分母 vs 异分母、周长 vs 面积）<br>• **向上拔高**：掌握度 `>= 0.85` 时推送生活应用与跨章综合变式 |
| **5. 深入研究模式** | `expander.py` | 针对难点或学生好奇的问题进行 4 维追问深挖：**底层原理（Why）** + **一题多解对比** + **边界反例实验**（如“大蛋糕的 1/2 等于小蛋糕的 1/2 吗？”）+ **出题人陷阱图谱** |
| **6. 错题处理闭环** | `mistake_coach.py`<br>`store.py` | 改卷非满分题自动入 `mistake_book`，按 6 类 K12 错因打标（`concept_gap` / `prerequisite_weak` / `careless_calculation` / `misread_condition` / `strategy_stuck` / `format_incomplete`）；走 **三步消错法**（Step 1 Hint 1→3 提示重做 → Step 2 总结避坑口诀 → Step 3 生成同类变式题验证）；通过后按 **艾宾浩斯遗忘曲线 `[1天, 3天, 7天, 14天]`** 排复测 |
| **7. 个性化学习方案** | `plan_generator.py` | 融合整卷失分 + `student_mastery`（EMA 掌握度）+ 到期错题 + `knowledge_edges` **前置依赖拓扑排序（先补前置，再攻当前，后做拔高）**，生成 **7/14 天每日可执行任务清单** + 家长在家抽查建议 |

---

## 4. 学习档案数据库设计（`data/k12_study.db`）

独立于 `doc_chunking` 的 `kb_meta.db`，由 6 张轻量 SQLite 表支撑长期记忆（未来上生产 95% SQL 可直接迁 PostgreSQL）：

```mermaid
erDiagram
    KNOWLEDGE_EDGES ||--o{ STUDENT_MASTERY : "前置/横向/拔高依赖引导补弱"
    EXAM_PAPERS ||--o{ EXAM_GRADING_RECORDS : "1份试卷包含多题批改明细"
    EXAM_GRADING_RECORDS ||--o| MISTAKE_BOOK : "非满分题自动沉淀入错题本"
    STUDENT_MASTERY ||--o{ STUDY_PLANS : "掌握度+错题驱动学习方案"

    KNOWLEDGE_EDGES {
        string from_key PK "源知识点 (如 06_因数倍数与质数)"
        string to_key PK "目标知识点 (如 08_分数加减法)"
        string relation_type PK "prereq / contrast / extension"
        string note "关系说明"
    }

    EXAM_PAPERS {
        string paper_id PK "试卷ID"
        string student_id "学生ID"
        string subject "学科"
        string grade "年级"
        string title "试卷名称"
        float total_score "程序校验总分"
        float max_score "满分"
        string report_json "完整 ExamGradingReport"
        string created_at "批改时间"
    }

    EXAM_GRADING_RECORDS {
        string record_id PK "单题批改ID"
        string paper_id FK "所属试卷ID"
        string question_id "题目ID"
        string student_answer "学生作答"
        float awarded_score "实得分"
        float max_score "满分"
        string mistake_types_json "错因标签列表"
        string knowledge_keys_json "知识点列表"
    }

    MISTAKE_BOOK {
        string mistake_id PK "错题ID"
        string student_id "学生ID"
        string paper_id "来源试卷ID"
        string question_id "原题ID"
        string knowledge_key "主归属知识点"
        string mistake_type "主要错因"
        string status "new / retrying / verifying / mastered"
        int review_stage "遗忘曲线阶段 0~4"
        string next_review_at "下次复测日期"
        string pitfall_note "避坑口诀"
        string question_snapshot_json "原题与参考解析快照"
    }

    STUDENT_MASTERY {
        string student_id PK "学生ID"
        string knowledge_key PK "知识点Key"
        float mastery_score "掌握度 0.0~1.0 (EMA=0.6*新+0.4*旧)"
        int attempt_count "累计做题数"
        int wrong_count "累计未满分次数"
        string last_practiced_at "最近练习时间"
    }

    STUDY_PLANS {
        string plan_id PK "方案ID"
        string student_id "学生ID"
        int horizon_days "计划天数 7/14"
        string plan_json "完整 StudyPlan JSON"
        string status "active / completed / archived"
        string created_at "生成时间"
    }
```

### 错题状态机与掌握度更新规则

```mermaid
stateDiagram-v2
    [*] --> NEW : 改卷/练习未满分自动入库
    NEW --> RETRYING : Step1 脚手架提示重做原题
    RETRYING --> NEW : 重做仍错 (沿 prereq 边补前置基础)
    RETRYING --> VERIFYING : 原题做对 + 总结避坑口诀
    VERIFYING --> RETRYING : Step2 同类变式题做错
    VERIFYING --> MASTERED : Step3 变式题通过 (排 1/3/7/14 天复测)
    MASTERED --> RETRYING : 到期复测再错 (复活重练)
    MASTERED --> [*] : 跨周期复测连续通过 (彻底消灭)
```

掌握度采用指数滑动平均（EMA），让最近表现占更高权重：

$$\text{mastery}_{\text{new}} = 0.6 \times \text{score\_ratio}_{\text{current}} + 0.4 \times \text{mastery}_{\text{old}}$$

---

## 5. `k12_tutor` 目录规划与渐进式开发路线

第一版全部面向 **Python 脚本 / Jupyter Notebook 直接调用并输出 Markdown 报告** 设计，每一小步都可独立运行和肉眼验收，避免一口气堆砌大而全。

```text
src/langgraph_py/k12_tutor/
├── __init__.py
├── schemas.py             # ✅ 已建：试卷、评分、错题、掌握度、学习方案模型
├── math_verifier.py       # ✅ 已建：确定性分数/约分/单位/选择题验算器
├── store.py               # ⬜ 阶段 A：SQLite 6 表持久化 + EMA 掌握度 + 遗忘曲线
├── knowledge_map.py       # ⬜ 阶段 A：30 个小学数学核心知识点的前置/横向/拔高边
├── paper_grader.py        # ⬜ 阶段 A：整卷分流改卷 + 检索教材出处 + 自动入错题本
├── question_gen.py        # ⬜ 阶段 B：按教材章节自动出题 + Python 验算 + 双卷输出
├── lesson_tutor.py        # ⬜ 阶段 B：课表生成 + 5 步短节奏互动讲课 + Hint 1→3
├── expander.py            # ⬜ 阶段 C：知识点三维拓展 + 4 维深入研究模式
├── mistake_coach.py       # ⬜ 阶段 C：错题三步消错法 + 同类变式题生成
├── plan_generator.py      # ⬜ 阶段 C：前置拓扑排序 + 7/14 天个性化学习方案
├── graph.py               # ⬜ 阶段 D：LangGraph 统一调度图（支持 interrupt 断点续学）
└── tests/                 # ⬜ 每阶段配套离线单测 + Notebook/脚本演示入口
```

### 分阶段实施与验收计划

| 阶段 | 包含模块 | 核心验收演示（Python 脚本 / Notebook 看 Markdown 报告） |
| :--- | :--- | :--- |
| **阶段 A：改试卷 + 档案 + 错题沉淀** | `store.py`<br>`knowledge_map.py`<br>`paper_grader.py` | 喂入一份模拟《三年级分数与周长单元测试卷》（含满分、`3/6` 未约分、`1/8+3/8=4/16`、应用题漏单位、空白题），输出学生/家长双版 Markdown 报告（带真实教材出处）、自动写入 `k12_study.db` 错题本与掌握度 |
| **阶段 B：一节一节讲课 + 自动出题** | `lesson_tutor.py`<br>`question_gen.py` | 从 `k12_primary_math_renjiao` 读取三年级上册单元课表，输出第 1 节 5 步互动讲解 + 自动出 1 份带 Python 验算和 Rubric 的随堂测验（学生卷与教师卷分离） |
| **阶段 C：拓展 + 深入研究 + 消错 + 学习方案** | `expander.py`<br>`mistake_coach.py`<br>`plan_generator.py` | 针对阶段 A 沉淀的错题，演示三步消错与变式题验证；演示“分数加减法”前置回溯 + 原理深研；输出一份 7 天可执行 Markdown 学习方案 |
| **阶段 D：LangGraph 编排 + 副线 `dev_kb` + 扩展** | `graph.py`<br>`dev_kb`（公司库+学习库 MCP）<br>语文/英语入库 + 拍照试卷 | 串起带 `interrupt()` 的多轮断点续学图；顺手补齐 `doc_chunking` 多 `kb_ids` 检索与 `dev_kb` 编码检索 MCP；按需扩展语文/英语与 VLM 拍照交卷 |

---

## 6. 质量与安全红线（中小学场景 + 多库隔离必守）

1. **绝不跨安全边界混库**：公司内部资料放 `data/dev_kb_data/`，K12 产品放 `data/k12_kb_data/`，物理目录严格分离。
2. **绝不编造教材出处**：所有引用路径和 `doc_id` 必须来自 `doc_chunking` 的真实检索结果。
3. **计算题不纯靠 LLM 心算**：数值、等值分数、约分、单位优先由 `math_verifier.py` 确定性判定，整卷总分由 Python 强校验计算。
4. **辅助学习与错题重做不直接吐答案**：默认走 Hint 1→2→3 脚手架启发引导，学生完成尝试或切换家长模式后才展示完整解析。
5. **鼓励式正向反馈**：面向中小学生的评语坚持先肯定已做对的步骤，再温和给出可改进方向与规范示范。
6. **生产扩展预留**：线上高频固定讲解稿建议在业务层补一层 Redis/SQLite LLM 输出缓存；多实例部署时把本地缓存与 SQLite 平滑迁移至 Redis + PostgreSQL + OSS。
