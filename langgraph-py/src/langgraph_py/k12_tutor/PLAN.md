# `k12_tutor` — 中小学智能学习辅导系统详细实施计划

> **定位**：基于 `doc_chunking` 通用引擎与已入库的 `data/k12_kb_data/`（42 份小学数学双库：30 篇核心概念卡 + 12 册人教版课本），分 5 个里程碑（M1 → M5）稳步落地 **「讲课 → 出题 → 改试卷 → 错题闭环 → 拓展/深研 → 学习方案 → 编排/演示」**。  
> **工程红线**：
> 1. 与 `dev_kb/` 零耦合，只单向依赖 `doc_chunking`；
> 2. 教材与向量存于 `data/k12_kb_data/`，学生成绩/错题/掌握度/方案独立存于 `data/k12_study.db`（WAL 模式 + 单实例锁防并发冲突）；
> 3. 每个里程碑都提供 **离线单测（0 API 费用，优先用标准库 `unittest` 或在 `pyproject.toml` 补齐 `pytest` 依赖）+ Notebook / Python 演示入口（直接输出 Markdown 报告）**，做完一块验收一块，不堆大泥球；
> 4. **LLM 统一注入与降级兜底**：所有 LLM 调用通过 `llm.py` 适配层分级路由（快模型做路由/轻提示，强模型做应用题 Rubric 批改与深研），单测直接注入 Fake/Mock LLM；结构化判分解析失败时重试并降级标 `needs_human_review=True`，绝不静默判 0 分。

---

## 当前已完成地基 ✅

| 资产 / 文件 | 状态 | 说明 |
| :--- | :---: | :--- |
| `data/k12_kb_data/` | ✅ 就绪 | `k12_primary_math_concepts`（30 篇，90 切片）+ `k12_primary_math_renjiao`（12 册，2,190 切片），2,488 条 `text-embedding-v4` 向量缓存，0 纯占位符噪音 |
| `data/china_textbook/` | ✅ 就绪 | 32 册小学语数英 PDF（语文 12 册、英语 8 册已下载待后续按需入库） |
| [schemas.py](./schemas.py) | ✅ 已建 | 试卷、题型、分步 Rubric、批改报告、6 类 K12 错因、错题状态机、掌握度、学习方案 Pydantic v2 模型 |
| [math_verifier.py](./math_verifier.py) | ✅ 已建 | `fractions.Fraction` 确定性验算器（精确区分满分 / 未约分 `3/6` / 漏单位 / 分母相加 `4/16` / 空白 / 选择题） |

---

## 整体模块依赖图（怎么串起所有功能）

```mermaid
flowchart TD
    KB["data/k12_kb_data/<br/>概念库(30篇) + 人教课本(12册)"]
    DB["data/k12_study.db<br/>成绩 / 错题本 / 掌握度 / 课表进度 / 学习方案"]

    subgraph M1["M1：档案 + 知识图 + 改试卷核心"]
        KM["knowledge_map.py<br/>30课关系边 + 课本单元/年级大纲映射"]
        ST["store.py<br/>SQLite 持久化 + EMA + 遗忘曲线"]
        MV["math_verifier.py ✅<br/>确定性数学验算 + sympy安全求值"]
        LLM["llm.py<br/>模型分级适配 + Mock注入 + 降级兜底"]
        PG["paper_grader.py<br/>整卷分流判分 + 双版报告 + 自动入错题本"]
    end

    subgraph M2["M2：分节讲课 + 自动出题"]
        LT["lesson_tutor.py<br/>课表生成 + 5步互动讲课 + Hint 1->3"]
        QG["question_gen.py<br/>防超纲出题 + Python验算 + 学生/教师双卷"]
    end

    subgraph M3["M3：消错 + 拓展深研 + 学习方案"]
        MC["mistake_coach.py<br/>三步消错法 + 变式题验证"]
        EX["expander.py<br/>三维拓展 + 4维深入研究"]
        PL["plan_generator.py<br/>前置拓扑补弱 + 7/14天每日计划"]
    end

    subgraph M4["M4：LangGraph 统一交互图"]
        GR["graph.py<br/>StateGraph + Checkpointer + interrupt 断点续学"]
    end

    KB --> PG & LT & QG & EX
    KM --> EX & PL & MC & LT & QG
    MV --> PG & QG
    LLM --> PG & LT & QG & MC & EX & PL
    PG --> ST
    LT --> ST
    MC <--> ST
    QG --> PG & MC
    ST --> PL
    M1 & M2 & M3 --> GR
```

---

## 里程碑 1（M1）：学习档案 + 知识图谱 + 整卷改卷闭环【最先落地】

**目标**：让系统具备“真正靠谱的批改试卷 + 自动记错题 + 更新知识点画像”能力。

### 新增文件与核心设计

1. **`__init__.py`**
   - 统一导出核心模型与服务类，保持外部调用简洁。
2. **`llm.py`**（LLM 统一适配层 & 降级兜底）
   - 封装模型分级接口（`fast` 档用于意图路由/简短提示，`strong` 档用于应用题 4 步 Rubric 批改与深研），统一支持依赖注入（离线单测直接传 Mock/Fake LLM 实现 0 API 费用）；
   - 内置结构化 JSON 输出重试（最多 2 次）与兜底策略：若重试后仍解析失败，不静默判 0 分，自动标记 `needs_human_review=True` 并保留原始作答与提示信息。
3. **`math_verifier.py` 增量增强**（补齐 30 课覆盖的高频数学题型与已知边界）
   - 扩展解析与校验支持：**带余除法**（`5……2` / `5余2`）、**比与比例**（`3:4` / `3：4` 化简比）、**简单方程**（`x = 5`）、**复名数与多空填空**（`2时30分`、`1米5厘米`）、**含 $\pi$ 的圆计算**（支持 `3.14` 近似值容差或 `4π`）；
   - 修复时间单位 `"分"` 与 `"分钟"` 归一化不一致的问题（当期望单位为 `"分钟"` 时兼容 `"分"`，且不误伤货币单位 `"分"`）；
   - 新增基于已安装 `sympy` 的安全算式求值函数 `safe_eval_math_expr(expr)`（供 M2 出题验算复用，杜绝 `eval()` 风险）。
4. **`knowledge_map.py`**（30 课小学数学知识关系网 + 课本单元/年级大纲桥接）
   - 内置 `PRIMARY_MATH_TOPICS`（30 个主知识点，精准对齐 `k12_primary_math_concepts` 文件名）及三类关系边：
     - **`prereq`（前置依赖）**：例如 `06_因数倍数与质数 -> 07_分数的意义与大小 -> 08_分数加减法 -> 09_分数乘除法 -> 11_百分数与折扣 -> 12_比与比例`；`18_平面图形与周长 -> 19_平面图形面积 -> 20_圆的周长与面积 -> 21_立体图形与表面积 -> 22_体积与容积`；
     - **`contrast`（横向易混对比）**：如 `18_平面图形与周长 <-> 19_平面图形面积`、`16_时间与时刻 <-> 29_年月日与闰年`；
     - **`extension`（向上拔高迁移）**：如 `08_分数加减法 -> 26_应用题常见数量关系`。
   - **课本单元 ↔ 知识图谱 & 年级大纲映射**：内置人教版 12 册（1~6 年级上下册）主要单元到 30 课 `knowledge_key` 的映射及各年级学段上限，提供 `get_grade_allowed_keys(grade, semester)` 与 `map_unit_to_knowledge_keys(grade, semester, unit_title)`，打通“课本单元讲课/出题不超纲”与“掌握度档案自动回写”的桥梁；
   - 提供核心方法：
     - `get_prerequisites(key)` / `get_contrasts(key)` / `get_extensions(key)`
     - `topological_weakness_order(weak_keys)`：给出一组薄弱知识点时，自动按“前置基础优先”排好补弱顺序！
5. **`store.py`**（SQLite `data/k12_study.db`，开启 `WAL` + `busy_timeout=30000`）
   - 6 张表：`knowledge_edges`、`exam_papers`、`exam_grading_records`、`mistake_book`、`student_mastery`、`study_plans`（外加 1 张轻量 `lesson_progress` 为 M2 断点续学预留）。
   - 核心方法：
     - `save_grading_report(report, paper)`：事务内写入整卷与逐题记录 → 自动把所有 `not is_full_score` 题目写入 `mistake_book` → 按 EMA 公式（`0.6 * 新 + 0.4 * 旧`）更新 `student_mastery`；
     - `get_due_mistakes(student_id)` / `update_mistake_status(...)`：按遗忘曲线 `[1, 3, 7, 14]` 天推进复测时间；
     - `get_student_mastery(student_id)`：按掌握度升序返回薄弱知识点清单。
6. **`paper_grader.py`**（`K12PaperGrader`）
   - 内部单实例 + 线程锁复用 `KnowledgeBaseManager(storage_dir="data/k12_kb_data")`，并通过 `llm.py` 注入 LLM（离线测试可零成本运行）。
   - **分题型判分流**：
     - `CHOICE` → `verify_choice_answer`（100% 确定性）；
     - `CALCULATION` / `FILL_BLANK` → `verify_math_answer`（`Fraction` 验算 + 约分/单位/带余数/比值/方程/分母相加识别）；
     - `WORD_PROBLEM` / `READING_WRITING` → 先双库检索（概念卡 + 课本相关单元）拿证据，再用 LLM（`strong` 档）按 **4 步采分法（`P1 列式` / `P2 计算` / `P3 单位` / `P4 作答`）** 结构化打分，**最后由 Python 钳制单步分数并汇总总分**（绝不信任 LLM 算总分！）；结构化输出异常则走降级标记 `needs_human_review=True`。
   - 自动给所有非满分题挂载真实 `evidence_doc_ids` 与 `evidence_paths`（回看教材出处），产出 `ExamGradingReport`（含学生鼓励版 + 家长诊断版 Markdown）。
7. **验收交付**：
   - `tests/test_m1_grader.py`（离线 0 API 费用单测，基于标准库 `unittest` 直接可跑，全覆盖 `math_verifier` 扩展题型、`llm` 降级兜底、`knowledge_map` 单元/大纲映射、`store`、离线 `K12PaperGrader`；若需用 `pytest` 则先在 `pyproject.toml` 补入 dev 依赖）；
   - `tests/demo_m1_exam.ipynb`（跑一份 6 题《三年级分数与周长单元测试卷》，直接在 Notebook 渲染整卷批改报告 + 查看 `k12_study.db` 错题本与掌握度）。

---

## 里程碑 2（M2）：一节一节互动讲课 + 按教材自动出题

**目标**：打通“教（分节互动）”和“测（按资料自动出卷）”，并直接衔接 M1 改卷引擎。

### 新增文件与核心设计

1. **`lesson_tutor.py`**（`LessonTutor`）
   - **课表自动生成与目录清洗（`build_syllabus(grade, semester, subject="数学")`）**：
     - 匹配目标分册文件时归一化文件名空格（兼容上册 `义务教育教科书 · 数学...` 与下册 `义务教育教科书·数学...` 两种格式）；
     - 针对 `k12_primary_math_renjiao` 节点实际结构（`title` 为空、层级在 `breadcrumbs` 中、同一小节含多条重复 `heading`）：**按单元（`breadcrumbs[1]` 匹配 `^\d+\s+`）聚类 + 按 `breadcrumbs` 去重合并多条 `doc_id` 为单节卡片组**；
     - 自动过滤封面、前言（`亲爱的同学：`）、`目 录`、后记、例题题干式碎片标题及含 `参考答案 / 教师提示` 的防剧透卡片，明确区分 **正课节** 与 **练习节（如 `练习一`）**；
     - 借助 `knowledge_map.map_unit_to_knowledge_keys` 自动为每节挂载对应 `knowledge_keys`，生成干净有序的 `LessonItem` 列表。
   - **5 步短节奏互动课（`teach_lesson(student_id, lesson_id)`）**：
     - 精准读取当前节聚合后的所有 `doc_id` 及其子卡片 + 对应概念库易错点，结合 `knowledge_map.get_grade_allowed_keys` 严格锁定本节与本年级范围**不超纲**；
     - 输出结构化 5 段：`① 今日小目标与生活引入` → `② 课本核心拆解（带文字图示与出处）` → `③ 小老师找茬（展示典型错例）` → `④ 1~2 道过关微测（隐藏答案）` → `⑤ 1 句记忆口诀`。
   - **脚手架三阶提示（`give_hint(question, student_attempt, hint_level=1|2|3)`）**：
     - Level 1（方向关键词提示）→ Level 2（画图/极简类比提示）→ Level 3（分步精讲 + 追一道极简确认题），绝不一把吐答案。
   - 进度落盘 `lesson_progress` 表，支持随时断点续学。
2. **`question_gen.py`**（`QuestionGenerator`）
   - 支持 4 种出题模式：`micro_quiz`（2~3 题随堂过关）、`unit_exam`（6~10 题单元整卷）、`mistake_variant`（针对错题的同考点变式题）、`deep_thinking`（说理/反例/一题多解拓展题）。
   - **双层防错机制**：
     - 提示词结合 `knowledge_map.get_grade_allowed_keys(grade, semester)` 严格限定只考指定教材节与当前学段大纲，拦截跨年级超纲概念；
     - **Python 确定性验算校验**：要求 LLM 为每道计算/应用题附带可计算表达式（如 `1/7 + 3/7`、`(12 + 8) * 2`），程序调用 `math_verifier.safe_eval_math_expr`（基于 `Fraction` + `sympy` 安全求值，**禁用 `eval()`**）复算校验 `exact_answer`，算错自动重试或修正！
   - 一次产出双份结果：干净的 **学生卷 Markdown**（`render_student_paper_md`）+ 可直接传给 M1 `K12PaperGrader` 的 **`ExamPaper` 对象**（含 Rubric 与常见错因）。
3. **验收交付**：
   - `tests/test_m2_lesson_and_gen.py` + `tests/demo_m2_lesson.ipynb`（现场演示《数学·三年级上册 / 8 分数的初步认识》课表 → 第 1 节 5 步讲解 → 自动出 4 题随堂卷 → 模拟作答 → 调 M1 自动批改）。

---

## 里程碑 3（M3）：错题三步消错 + 三维拓展 & 深入研究 + 个性化学习方案

**目标**：把“改完卷的不足”真正转化成“可落地的提分优化闭环”。

### 新增文件与核心设计

1. **`mistake_coach.py`**（`MistakeCoach`）
   - 从 `store.get_due_mistakes(student_id)` 抽取到期或高频错题；
   - 完整落地 **三步消错法**：
     - Step 1：隐藏原解析，用 `LessonTutor.give_hint` 引导重做原题；若仍错，顺着 `knowledge_map.get_prerequisites` 自动提示先补前置基础；
     - Step 2：原题做对后，提炼 1 句个性化**避坑口诀**写入 `mistake_book.pitfall_note`；
     - Step 3：调用 `QuestionGenerator(mode="mistake_variant")` 生成同考点换场景变式题，经 `K12PaperGrader` 验算通过后，状态机推进至 `MASTERED` 并按 `[1, 3, 7, 14]` 天排下次复测。
2. **`expander.py`**（`KnowledgeExpander`）
   - **三维拓展（`expand(knowledge_key, direction="prereq"|"contrast"|"extension"|"all", grade=...)`）**：
     - 结合 `knowledge_map` 关系边 + 双库检索，生成“前置补基小测 / 横向易混对比表 / 向上拔高生活题”。
   - **深入研究模式（`deep_dive(topic, grade=...)`）**：
     - 按 4 维度输出深度探究报告：`① 底层原理（为什么这样算）`、`② 一题多解对比`、`③ 边界与反例实验`、`④ 出题陷阱与自查口诀`。
3. **`plan_generator.py`**（`StudyPlanGenerator`）
   - 输入：`student_id`、`horizon_days`（默认 7 天）、`daily_minutes`（默认 25 分钟）；
   - 算法步骤：
     1. 汇总 `student_mastery` 薄弱点 + 最近整卷 `mistake_type_distribution` + `mistake_book` 到期错题；
     2. 调用 `knowledge_map.topological_weakness_order` 排定学习先后顺序（**严守“先补前置，再攻当前，最后拔高”**）；
     3. 按错因配比任务结构（概念弱多配讲义与例题，粗心弱配限时基础验算与检查清单）；
     4. 输出结构化 `StudyPlan` 与可直接打印/发给家长的 Markdown 计划表（含每日任务、验收标准、家长在家 3 分钟抽查话术）。
4. **验收交付**：
   - `tests/test_m3_coach_and_plan.py` + `tests/demo_m3_plan.ipynb`（从 M1 沉淀的真实错题出发，完整跑通消错 + 拓展深研 + 7 天学习方案输出）。

---

## 里程碑 4（M4）：LangGraph 统一交互状态机（支持 Studio 调试与断点续学）

**目标**：把 M1~M3 的 6 个能力统一编排成一条支持 `interrupt()` 暂停/恢复、可持久化会话状态的 LangGraph 状态机。

- **文件**：`src/langgraph_py/k12_tutor/graph.py` + 注册 `"k12_tutor_agent"` 到根目录 `langgraph.json`。
- **依赖补齐**：在 `pyproject.toml` 补入 `langgraph-checkpoint-sqlite`（当前环境尚未安装），供本地/Web 持久化会话使用。
- **核心设计**：
  - `K12TutorState` 统一承载 `student_id`、`grade`、`intent`、`active_lesson`、`active_paper`、`active_mistake`、`hint_level`、`latest_report`、`study_plan`；
  - 顶层 `intent_router` 分发 5 大分支：`改试卷` / `一节一节讲课` / `知识点拓展与深研` / `错题攻坚` / `生成学习方案`；
  - **Checkpointer 工厂模式（兼容 Studio 与本地运行）**：提供 `build_graph(checkpointer=None)`；注册到 `langgraph.json` 供 `langgraph dev`（Studio）加载的默认 `graph` **不传入自定义 checkpointer**（由平台托管），本地 Python / Web 入口再显式传入 `SqliteSaver`，在“等待学生提交答案 / 确认是否复练”节点配合 `interrupt()` 实现隔天断点续学；
  - 复用 `dev_kb` 已验证的**单实例管理器 + 线程锁**机制，杜绝并发锁冲突。

---

## 里程碑 5（M5）：产品化扩展（按实际需求选做）

完成 M1~M4 核心教学与评测闭环后，可按需逐步叠加上层体验与学科广度：

1. **K12 局域网演示网页（`k12_tutor/web_app.py`）**：复用 `dev_kb/web_app.py` 同款 Starlette + 自包含单页前端架构，提供「课表导学 / 在线交卷批改 / 错题本 / 7 天学习方案」四个演示页签；
2. **拍照 / PDF 扫描手写试卷收卷**：接入多模态 VLM 拆题与识别手写算式，置信度 `< 0.85` 标 `needs_human_review=True` 请家长/老师复核；
3. **扩展语文（12 册）& 英语（8 册）**：用已有 `textbook_sync.py --ingest --subject 语文/英语` 导入已同步好的课本，补齐语文阅读理解/作文 Rubric 与英语词汇/句型校验器；
4. **接入飞书教研空间 & 阿里云 OSS**：复用设计文档 v3.0 预留的 `SourceType` / `source_uri` / `OssBucketSyncer` 契约，支持老师在线上传新试卷与讲义。

---

## 推荐推进节奏

建议按 **M1 → M2 → M3 → M4 → M5** 顺序，每次只开发并验收 1 个里程碑：
- **下一站（M1）**：新建 `llm.py`、`knowledge_map.py`、`store.py`、`paper_grader.py`，补齐 `math_verifier.py` 高频题型与 `sympy` 安全求值，配 1 份单测 + Notebook 演示，即可亲眼看到“6 题模拟卷改分 + 精确识别 `3/6` 未约分和 `4/16` 分母相加 + 真实教材出处 + 自动入错题本”的完整效果！
