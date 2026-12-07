# 基于 `doc_chunking` 的智能学习、开卷改卷、不足诊断与优化系统 — 技术设计文档

> **文档状态**：设计草案 v1.0  
> **复用底座**：`src/langgraph_py/doc_chunking`（多格式解析 + 父子结构化切片 + Milvus/BM25 混合检索 + SQLite 缓存 + LangGraph Agent）  
> **核心目标**：在不破坏 `doc_chunking` 底层引擎的前提下，在其上构建一层业务系统，把“知识库问答”升级为 **「学（导学）→ 练（开卷作答）→ 评（结构化改卷打分）→ 诊（不足归因）→ 优（改写示范 + 薄弱点复练）」** 的完整闭环。

---

## 1. 背景与核心痛点

目前 `doc_chunking` 已经完成了完整的企业级 RAG 知识库能力（[kb_manager.py](../kb_manager.py)、[qa.py](../qa.py)、[agent_graph.py](../agent_graph.py)），但**“知识库问答”与“学习/改卷/提分”之间存在本质差异**：

1. **资料与答案混放风险**：如果教材、参考答案、评分标准放在同一个 `kb_id` 中，学生在开卷学习或查资料时容易直接搜出标准答案。
2. **大模型“拍脑袋打分”不可靠**：直接让 LLM 给主观题或开卷题打“85 分”，缺乏一致性与可解释性，且容易出现总分算错、漏看采分点、对“复制粘贴教材但未解题”的答案误给高分等问题。
3. **缺少知识点锚定**：传统批改只给一段泛泛的评语，无法把错误精确映射回教材的具体章节（`doc_id` / `breadcrumbs`），学生不知道该回去复习哪一页。
4. **聊完即忘，没有成长闭环**：单次对话结束后，系统不知道用户哪些知识点反复出错、上次改错后是否真正掌握，无法自动安排针对性优化与复练。

---

## 2. 现有 `doc_chunking` 能力复用与边界划分

为了保持架构清晰，**不要把教学与改卷业务代码塞进 `doc_chunking` 内部**，建议采用**分层解耦**设计：

- **底层引擎层（已有，保持稳定）**：`src/langgraph_py/doc_chunking/`
- **上层业务层（新建）**：例如 `src/langgraph_py/study_coach/`（通过组合方式调用 `KnowledgeBaseManager`）

### 2.1 可直接复用的模块清单

| `doc_chunking` 模块 | 已有能力 | 在新系统中的用途 |
| :--- | :--- | :--- |
| `KnowledgeBaseManager` | 多库隔离 (`kb_id`)、文件级增删改、SHA-256 幂等去重、本地向量缓存 | 分别管理**教材资料库**、**评分标准/题库参考库**、**范文/错题库** |
| `StructuredDocument` (`breadcrumbs`, `parent_id`, `child_refs`) | 章节路径面包屑 + 父子卡片双向关联 | `breadcrumbs` 天然作为**知识点树标签**；批改和导学时通过父子展开还原完整章节、表格与代码 |
| `StructuredRetriever` | 向量 + 免费本地 BM25 混合检索 + RRF + 可选 Reranker | 精准定位题目涉及的协议名、公式、术语与背景段落 |
| `SQLiteDocStore` | 基于 `sqlite3` 的持久化存储 | 可复用相同设计模式，新增学习档案表（题目、作答、掌握度） |
| `DoclingParser` / `AliyunDocMindParser` | PDF / Word / PPT / 图片解析 | 既用于教材入库，后续也可直接用于**上传试卷/扫描件解析** |
| `agent_tools.py` / `agent_graph.py` | LangGraph ToolNode 与 ReAct 编排范式 | 升级为带显式业务状态 (`StudyState`) 的多节点学习与批改图 |

### 2.2 底层 `doc_chunking` 仅需的 1 处轻量增强

目前 `SQLiteDocStore` 提供了 `get(doc_id)`、`list_files(kb_id)` 和 `load_chunks(...)`，但还缺少**按文件/知识库列出章节卡片目录**的方法。后续只需增加一个只读辅助方法：

- `SQLiteDocStore.list_documents(kb_id=..., file_id=..., node_type="heading") -> list[StructuredDocument]`

**用途**：让学习系统直接读取整本教材的章节大纲（`breadcrumbs` + `doc_id`），用于“按章节导学”和“按知识点抽题”，无需走向量搜索盲猜目录。

---

## 3. 系统总体架构与数据流

```mermaid
flowchart TD
    subgraph KB["底层：doc_chunking 知识库引擎 (按 kb_id 严格隔离)"]
        KB1["教材/资料库 (kb_id: course_materials)"]
        KB2["评分标准/参考答案库 (kb_id: course_rubrics)"]
        DOC["SQLiteDocStore (父子卡片 + 章节目录)"]
    end

    subgraph CORE["业务层：学习 · 改卷 · 诊断 · 优化引擎"]
        T1["1. 导学讲解器 (按章节 + 引原文)"]
        T2["2. 出题/收卷器 (基于章节或薄弱点出题 / 解析交卷)"]
        T3["3. 分层改卷引擎 (规则判分 + Rubric 逐点 LLM 核验)"]
        T4["4. 不足诊断器 (错因分类 + 绑定 doc_id/breadcrumbs)"]
        T5["5. 优化与复练生成器 (升分改写示范 + 变式巩固题)"]
    end

    subgraph DB["学习档案库 (SQLite: study_state.db)"]
        DB1["study_questions (题目与采分点)"]
        DB2["study_submissions (作答与批改明细)"]
        DB3["knowledge_mastery (知识点掌握度画像)"]
    end

    KB1 --> T1
    DOC --> T1
    DOC --> T2
    DB3 -->|"优先抽取薄弱知识点"| T2
    T2 -->|"学生提交答案"| T3
    KB1 -->|"检索事实依据"| T3
    KB2 -->|"检索评分标准"| T3
    T3 --> T4
    T4 --> T5
    T3 --> DB2
    T4 --> DB3
    T5 -->|"未达标 -> 下一轮针对性复练"| T2
```

---

## 4. 核心模块详细设计

### 4.1 知识与答案隔离规范（开卷防泄题）

为了保证“开卷查资料”时只给学习素材，不泄露标准答案和评分细则，约定 `kb_id` 命名与访问权限边界：

| `kb_id` 命名约定 | 存放内容 | 学生导学/开卷查资料阶段 | 改卷打分阶段 |
| :--- | :--- | :---: | :---: |
| `{course}_materials` | 教材、讲义、技术文档、代码示例 | 允许检索 | 允许检索（核验事实） |
| `{course}_rubrics` | 评分标准、参考答案、高分范文 | **禁止检索** | 允许检索（核对采分点） |

> **关键原则**：如果同一份 PDF 前两页是讲义、最后一页是参考答案（类似课堂讲义），入库前或切分后应在 `meta` 标记 `visibility="teacher_only"`，确保学生侧检索过滤掉答案页。

---

### 4.2 核心数据模型（Pydantic v2 Schema）

所有核心环节采用**强类型结构化输出**（配合 `llm.with_structured_output(...)`），杜绝自由文本解析不稳定和算错分问题。

```python
from enum import Enum
from pydantic import BaseModel, Field


class QuestionType(str, Enum):
    CHOICE = "choice"              # 客观选择题（规则判分）
    SHORT_ANSWER = "short_answer"  # 简答题（Rubric 判分）
    OPEN_BOOK = "open_book"        # 开卷综合分析/方案题（Rubric + 教材核验 + 防照抄检查）
    CODE = "code"                  # 代码题（规则/单测 + 质量点评）


class PointStatus(str, Enum):
    FULL = "full"                  # 完全命中
    PARTIAL = "partial"            # 部分命中（缺细节、缺结合题意或边界不全）
    MISSING = "missing"            # 完全遗漏
    INCORRECT = "incorrect"        # 概念/结论错误


class WeaknessCategory(str, Enum):
    CONCEPT_MISSING = "concept_missing"                    # 核心概念/要点遗漏
    MISCONCEPTION = "misconception"                        # 知识点理解偏差或张冠李戴
    OFF_TOPIC = "off_topic"                                # 审题跑偏，答非所问
    COPY_PASTE_NO_REASONING = "copy_paste_no_reasoning"    # 开卷照抄原文，未结合题目推导
    MISSING_EDGE_CASE = "missing_edge_case"                # 缺少边界条件、反例或前提限制
    POOR_STRUCTURE = "poor_structure"                      # 逻辑混乱、表达不清晰


class RubricItem(BaseModel):
    point_id: str = Field(description="采分点编号，如 P1、P2")
    criterion: str = Field(description="采分点核心要求")
    max_score: float = Field(gt=0, description="该采分点满分")
    scoring_guide: str = Field(description="给满分 / 给一半分 / 不给分的明确判定标准")
    source_doc_ids: list[str] = Field(default_factory=list, description="依据的教材 doc_id")


class Question(BaseModel):
    question_id: str
    kb_id: str
    question_type: QuestionType
    prompt: str = Field(description="题干内容")
    knowledge_path: list[str] = Field(description="锚定的知识点面包屑，如 ['JavaScript', '闭包', '内存泄漏']")
    source_doc_ids: list[str] = Field(default_factory=list)
    rubric: list[RubricItem] = Field(default_factory=list)
    reference_answer: str = Field(default="", description="高分参考答案（仅判卷与复盘展示）")
    exact_answer: str | None = Field(default=None, description="客观题标准答案（用于确定性判分）")


class PointEvaluation(BaseModel):
    point_id: str
    criterion: str
    max_score: float
    awarded_score: float = Field(ge=0)
    status: PointStatus
    student_quote: str = Field(default="", description="引用学生答案中对应的原话，若缺失则留空")
    reason: str = Field(description="具体的给分/扣分理由")


class WeaknessItem(BaseModel):
    category: WeaknessCategory
    knowledge_path: list[str] = Field(description="薄弱知识点路径")
    summary: str = Field(description="一句话概括问题本质")
    evidence_doc_ids: list[str] = Field(default_factory=list, description="建议回看的教材卡片 doc_id")


class RewriteComparison(BaseModel):
    original_excerpt: str = Field(description="学生原答案中的薄弱片段")
    improved_excerpt: str = Field(description="优化后的高分写法")
    why_better: str = Field(description="解释这样改为什么能多拿分")


class GradingReport(BaseModel):
    question_id: str
    total_score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    mastery_passed: bool = Field(description="是否达到掌握阈值（如 >= 80%）")
    point_evaluations: list[PointEvaluation]
    weaknesses: list[WeaknessItem] = Field(default_factory=list)
    rewrite_comparisons: list[RewriteComparison] = Field(default_factory=list)
    optimized_full_answer: str = Field(description="结合学生原有思路优化后的完整高分答案")
    next_practice_focus: str = Field(description="下一轮复练应重点攻克的方向")
```

---

### 4.3 分层改卷与打分机制（核心防翻车规则）

改卷引擎必须遵循**“规则优先 + 采分点拆解 + 程序算总分 + 开卷防照抄”**四条铁律：

1. **题型分流（能确定的不靠猜）**
   - **选择题 / 精确填空 / 数值计算题**：先走 Python 确定性判定（如标准化字符串比对、`fractions.Fraction` 等值判断）；LLM 只负责生成错因讲解，不负责改分数。
   - **代码题**：如有测试样例，优先沙箱运行单元测试判分；LLM 负责审查代码规范、复杂度与边界问题。
   - **简答题 / 开卷综合题**：进入 Rubric 逐点核验流程。
2. **Evidence-Grounded Grading（有据可查）**
   - 改卷前先通过 `kb.search(kb_id=..., query=question.prompt + student_answer)` 召回对应教材上下文，或按 `question.source_doc_ids` 直接从 `docstore.get(doc_id)` 取出完整父子卡片；
   - 强制要求模型在 `PointEvaluation.student_quote` 中**引用学生原话**，杜绝“幻觉扣分”或“学生没写却给分”。
3. **总分由 Python 强校验计算**
   - 模型只输出每个 `PointEvaluation.awarded_score`（且代码层强制夹紧 `0 <= awarded_score <= max_score`）；
   - `total_score = round(sum(p.awarded_score for p in point_evaluations), 2)` 由 Python 覆盖计算，绝不信任 LLM 自己做加法。
4. **开卷题专项检查：识别“照抄教材但没答题”**
   - 开卷考试最常见的伪高分现象是学生把检索到的教材整段粘进来，关键词全命中但没有回答题目问的具体场景；
   - 在改卷 Prompt 中显式加入规则：**如果学生仅复述教材定义而未结合题干条件进行分析/推理/举例，该采分点最高只能给 `PARTIAL`（不超过 50% 分值），并在 `weaknesses` 中标记 `copy_paste_no_reasoning`**。

---

### 4.4 不足诊断与双层优化闭环

系统将“不足”和“优化”做成**即时改写 + 长期追踪**两层：

#### 第一层：单次作答的即时优化（看得懂怎么改）
- **扣分定位**：列出所有 `status != FULL` 的采分点；
- **逐段改写对比（`RewriteComparison`）**：不是直接甩一份冷冰冰的标准答案，而是**基于学生自己写的内容做增量修改**，展示“原句 → 优化句 → 提分原因”；
- **一键回溯教材**：根据 `evidence_doc_ids` 从 `SQLiteDocStore` 拉出原始章节标题路径与关键段落，让学生立刻补齐知识盲区。

#### 第二层：跨题次的学习画像与复练优化（越练越强）
每次交卷后，自动更新 `knowledge_mastery` 表中的知识点掌握度（采用指数滑动平均 EMA，最近表现权重更高）：

$$\text{mastery}_{\text{new}} = 0.6 \times \text{score\_ratio}_{\text{current}} + 0.4 \times \text{mastery}_{\text{old}}$$

下次用户进入“优化/复练”模式时，系统按以下优先级自动排课和出题：
1. 历史上出现过 `misconception`（概念错误）且 `mastery < 0.7` 的知识点；
2. 遗漏次数最多（`miss_count` 最高）的知识点；
3. 超过 N 天未复习且上次得分刚过及格线的知识点。

且复练出题时，明确要求生成**变式题（换场景/换角度/增加边界条件）**，防止学生死背上一题的参考答案。

---

## 5. 学习档案数据库设计（SQLite）

建议独立存放为 `study_state.db`（与 `doc_chunking` 的 `kb_meta.db` 解耦，避免迁移冲突），包含 3 张核心表：

```mermaid
erDiagram
    STUDY_QUESTIONS ||--o{ STUDY_SUBMISSIONS : "1道题可有多次作答与复练记录"
    KNOWLEDGE_MASTERY ||--o{ STUDY_QUESTIONS : "按 knowledge_key 聚合薄弱点"

    STUDY_QUESTIONS {
        string question_id PK "题目唯一ID"
        string kb_id "所属知识库ID"
        string question_type "choice / short_answer / open_book / code"
        string knowledge_key "标准化知识点路径 (breadcrumbs拼接)"
        string prompt "题干"
        string rubric_json "RubricItem 列表 JSON"
        string source_doc_ids_json "关联教材 doc_id 列表"
        string created_at "创建时间"
    }

    STUDY_SUBMISSIONS {
        string submission_id PK "作答记录ID"
        string user_id "学习者ID (默认 local_user)"
        string question_id FK "题目ID"
        string student_answer "学生作答原文"
        float total_score "程序校验后的总分"
        float max_score "满分"
        int mastery_passed "是否达标 (0/1)"
        string report_json "完整 GradingReport JSON"
        string created_at "提交时间"
    }

    KNOWLEDGE_MASTERY {
        string user_id PK "学习者ID"
        string kb_id PK "知识库ID"
        string knowledge_key PK "知识点路径 (如 JS / 闭包)"
        float mastery_score "掌握度 (0.0 ~ 1.0)"
        int attempt_count "累计作答次数"
        int miss_count "未达标次数"
        string top_weakness_tags_json "高频错误类型统计"
        string last_practiced_at "最近练习时间"
    }
```

---

## 6. LangGraph 学习与改卷状态机设计

在 [agent_graph.py](../agent_graph.py) 之外，新增一条面向教学闭环的 `StateGraph`（借助 LangGraph 的 `Checkpointer` + `interrupt()`，支持随时暂停等待用户作答，提交后无缝恢复）：

```mermaid
flowchart TD
    START(["START"]) --> PLAN["plan_session<br/>查档案选章节/薄弱点"]
    PLAN -->|"模式=先学习"| TEACH["teach_section<br/>检索教材+父子展开讲重点"]
    PLAN -->|"模式=直接测验/改卷"| GEN["prepare_question<br/>基于章节与薄弱点出题+生成Rubric"]
    TEACH --> GEN
    GEN --> WAIT["wait_submission (interrupt)<br/>展示题目，暂停等待用户提交答案"]
    WAIT --> EVID["retrieve_evidence<br/>按 doc_id / hybrid 召回教材与评分依据"]
    EVID --> GRADE["grade_submission<br/>分层判分 + Rubric逐点打分 + Python核验总分"]
    GRADE --> DIAG["diagnose_and_optimize<br/>归因不足 + 写SQLite档案 + 生成改写示范"]
    DIAG -->|"未达标且用户选择复练"| REMEDIAL["generate_remedial_question<br/>针对缺失采分点生成变式复练题"]
    REMEDIAL --> WAIT
    DIAG -->|"已达标或结束本轮"| END(["END"])
```

### `StudyState` 核心字段

```python
class StudyState(TypedDict, total=False):
    user_id: str
    kb_id: str
    mode: Literal["learn_and_test", "direct_grade", "review_weakness"]
    target_topic: str | None
    lesson_summary: str
    current_question: dict[str, Any]
    student_answer: str
    retrieved_evidence: str
    grading_report: dict[str, Any]
    round_index: int
    max_rounds: int
    continue_remedial: bool
```

---

## 7. 改卷质量评测与校准方案（上线前必做）

在把系统用于真实学习或考试前，需要准备一份小型**校准样卷集（Golden Set，15~20 份）**，覆盖以下 6 种典型作答：

| 样本类型 | 预期系统行为 |
| :--- | :--- |
| **1. 满分标准答卷** | 采分点全 `FULL`，得分 >= 95%，无幻觉扣分 |
| **2. 漏点部分答卷** | 精准指出漏掉的 `point_id`，其余点给满分，总分精确 |
| **3. 概念错误答卷** | 准确识别 `misconception`，并给出教材正确原文出处 |
| **4. 开卷照抄原文（未结合题意）** | 不给满分，触发 `copy_paste_no_reasoning` 提醒与改写示范 |
| **5. 答非所问 / 偏题** | 给低分或 0 分，标记 `off_topic`，不乱送“同情分” |
| **6. 空白 / 极短敷衍作答** | 直接 0 分，给出最小起步提示与教材入口，不崩溃 |

**核心验收指标**：
- **打分误差（MAE）**：与人工标注分数的平均绝对误差 `<= 10%`；
- **重复稳定性**：同一份答卷在 `temperature=0` 下连续评 3 次，分数波动 `<= 5%`；
- **出处真实性**：报告中引用的 `evidence_doc_ids` 100% 真实存在于 `SQLiteDocStore`。

---

## 8. 分阶段落地路线（推荐目录与里程碑）

建议新建独立业务包 `src/langgraph_py/study_coach/`：

```text
src/langgraph_py/study_coach/
├── __init__.py
├── schemas.py          # Question / RubricItem / GradingReport / WeaknessItem
├── store.py            # SQLite 学习档案库 (questions / submissions / mastery)
├── question_gen.py     # 基于 doc_chunking 章节卡片自动出题 + 生成 Rubric
├── grader.py           # 分层改卷打分 + 证据核验 + 总分校验 + 改写优化
├── graph.py            # LangGraph 学习-改卷-复练状态机 (支持 interrupt)
└── tests/
    ├── golden_samples.json
    ├── test_grader.py
    └── test_study_graph.py
```

### 4 个实施阶段

| 阶段 | 做什么 | 产出文件 | 验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 1：数据契约与最小改卷引擎** | 定义 Pydantic 模型；实现输入“题目 + Rubric + 作答”→ 调 `KnowledgeBaseManager` 查教材 → 输出结构化 `GradingReport` | `schemas.py`<br>`grader.py`<br>`test_grader.py` | 跑通 6 类典型作答样本，总分由 Python 精确计算，输出带 `doc_id` 出处与改写对比 |
| **Phase 2：自动出题与知识库目录联动** | 给 `SQLiteDocStore` 补 `list_documents`；实现按章节或主题自动生成开卷题 + Rubric，支持导学讲解 | `question_gen.py`<br>(`storage.py` 轻量新增 1 方法) | 选任意已入库文档章节，一键生成带采分点的题目与章节讲解 |
| **Phase 3：学习档案与 LangGraph 闭环** | 建 `study_state.db` 存作答与掌握度；编排 `StudyState` 状态机，串联“学 → 答 → 改 → 诊 → 变式复练” | `store.py`<br>`graph.py`<br>`test_study_graph.py` | 完整跑通两轮闭环：第 1 轮答错后，档案记入薄弱点，第 2 轮自动出变式题并更新掌握度 |
| **Phase 4：校准评测与入口封装** | 跑 Golden Set 校准 Prompt 与打分误差；按需接入多模态收卷（PDF/拍照试卷解析）及 CLI / FastAPI / LangGraph Studio | `golden_samples.json`<br>CLI 或 API 入口 | 打分 MAE 达标、零幻觉引用，可在本地或 `langgraph dev` 交互体验 |

---

## 9. 启动 Phase 1 前待确认的 3 个业务问题

在动手写 `schemas.py` 和 `grader.py` 之前，确认以下 3 点即可把模型和 Prompt 一次定准：

1. **目标学习场景**：优先用于技术文档/面试知识（如库里现有的 `JavaScript学习文档.md`、`美柚URI协议大全.md`），还是学科/考证类开卷考试？
2. **交卷输入形式**：第一版是否先做**纯文本/代码提交**，后续 Phase 4 再扩展拍照/PDF 扫描试卷？
3. **题目与评分标准来源**：第一版是以**“根据教材自动出题并生成 Rubric”**为主，还是以**“导入你已有的试卷题目 + 标准答案来批改”**为主？
