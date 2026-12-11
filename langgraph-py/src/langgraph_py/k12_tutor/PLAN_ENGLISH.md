# `k12_tutor` — 小学英语（人教版 PEP）与语音音频系统详细实施计划

> **定位**：在不破坏现有小学数学 M1~M5 任何功能与单测的前提下，基于已下载的 8 册人教版 PEP 小学英语教材（3~6 年级上下册）与 **阿里云百炼 CosyVoice TTS**，为 `k12_tutor` 补齐 **「单词/课文点读 → 多角色对话跟读 → 听写与听力出卷 → 英语确定性/Rubric 批改 → 词汇艾宾浩斯复习与错题闭环 → 英语学习方案」** 全链路能力。
>
> **工程红线**：
> 1. **数学零回归**：现有 `test_m1` ~ `test_m5` 全部 100% 通过，所有共享接口新增 `subject` 参数默认保持 `"数学"`；
> 2. **二级音频持久化缓存（本地 + 飞书云盘）+ 0 费用离线单测**：所有 TTS 调用统一经 `tts.py` 抽象层（`BaseK12TTS`），按内容哈希做 **L1 本地磁盘（`data/k12_audio/`）+ L2 飞书云盘免费空间异步双写与跨设备回拉**（同一单词/句子永不重复计费，换电脑也不丢缓存）；离线单测注入 `MockK12TTS` 实现 0 API 费用；联网失败自动降级本地兜底；
> 3. **防剧透教学体验**：听力题与听写题在学生作答前严格隐藏 `audio_script` 原文，仅暴露播放器；批改完成后自动解锁听力原文与慢速回听；
> 4. **确定性优先校验**：拼写、大小写、标点、缩写等价（`I'm` ↔ `I am`）、连词成句、选择题全部由 `english_verifier.py` 确定性判分与精准诊断，仅阅读简答/小作文走 LLM Rubric 采分并由 Python 钳制汇总总分。

---

## 一、当前资产盘点

| 资产 / 模块 | 当前状态 | 说明 |
| :--- | :---: | :--- |
| `data/china_textbook/manifest.json` | ✅ 已下载 | 8 册人教版 PEP（三年级起点，主编：吴欣）PDF 已就绪（3 上 ~ 6 下，约 667 页，`recommended_kb_id="k12_primary_english_pep"`） |
| `data/k12_kb_data/` | ⏳ 待入库英语 | 当前仅含数学双库（`k12_primary_math_concepts` 30 篇、`k12_primary_math_renjiao` 12 册），可直接复用 `textbook_sync.py --ingest` 导入英语 |
| `data/k12_study.db` | ✅ 可兼容扩展 | `exam_papers` / `exam_grading_records` 原生已有 `subject` 字段；英语知识点统一用 `en_` 前缀与数学 `01_~30_` 天然隔离，并增量新增 `vocab_mastery` / `audio_cache` 表 |
| 阿里云百炼凭证（`.env`） | ✅ 可复用 | 若 `EDU_EMBED_API_KEY` 已是百炼 DashScope Key，可直接复用调用 `CosyVoice`（优先读 `DASHSCOPE_API_KEY`） |
| 飞书自建应用凭证（`.env`） | ✅ 可复用 | 已配置 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` 与轻量 `FeishuClient`；免费基础版自带 **100 GB 云盘 + 100 万次/月 API 额度**，补开云盘写权限即可当 L2 云端音频防丢缓存 |
| 本机音频工具 | ✅ 已就绪 | macOS 自带 `/usr/bin/say` 与 `/usr/bin/afconvert`，可作为离线无网兜底引擎 |

---

## 二、整体架构与模块依赖图

```mermaid
flowchart TD
    KB_EN["data/k12_kb_data/<br/>PEP 英语课本(8册) + 英语核心概念卡(24篇)"]
    AUDIO["L1 本地缓存: data/k12_audio/<br/>SHA-256 持久化音频 (mp3/wav)"]
    FEISHU["L2 云端备份: 飞书云盘 Drive<br/>免费 100GB 音频文件夹 + 跨机回拉"]
    DB["data/k12_study.db<br/>成绩 / 错题本 / 掌握度 / 词汇记忆 / 音频索引"]

    subgraph E1["E1：教材入库 + 英语图谱 + CosyVoice TTS 引擎"]
        TTS["tts.py<br/>BaseK12TTS + 百炼 CosyVoice + 二级缓存 + 兜底"]
        EKM["english_knowledge_map.py<br/>24课英语图谱 + PEP 8册48单元大纲映射"]
    end

    subgraph E2["E2：英语校验器 + 听写/听力/读写批改闭环"]
        EV["english_verifier.py<br/>拼写距离 / 缩写等价 / 大小写标点 / 连词成句"]
        SC["schemas.py (增量兼容)<br/>听力/听写/连词成句题型 + audio_script 字段"]
        PG["paper_grader.py (多学科分流)<br/>英语确定性判分 + 英语4步写作Rubric"]
    end

    subgraph E3["E3：PEP 分节互动讲课 + 英语自动出卷"]
        ELT["english_lesson_tutor.py<br/>词句点读 / 多角色对话跟读 / 5步英语微课"]
        EQG["english_question_gen.py<br/>听写测 / 听力专项 / 单元综合卷 / 变式题"]
    end

    subgraph E4["E4：词汇遗忘曲线 + 消错 + 英语学习方案"]
        VT["vocab_trainer.py<br/>艾宾浩斯单词听写本 + 错拼诊断"]
        MCPL["mistake_coach.py & plan_generator.py<br/>英语三步消错 + 7/14天每日听说读写计划"]
    end

    subgraph E5["E5：Web 音频播放器 + LangGraph 多学科编排"]
        WEB["web_app.py & web_ui.html<br/>数学/英语切换 + 点读/慢速/角色静音播放器"]
        GR["graph.py<br/>K12TutorState.subject 路由 + interrupt 续学"]
    end

    KB_EN --> ELT & EQG & PG
    TTS <--> AUDIO
    AUDIO <--> FEISHU
    TTS --> ELT & EQG & VT & WEB
    EKM --> ELT & EQG & MCPL
    SC --> EV & PG & EQG
    EV --> PG & VT
    PG & VT & ELT --> DB
    DB --> MCPL
    E1 & E2 & E3 & E4 --> WEB & GR
```

---

## 三、分里程碑实施计划（E1 → E5）

### 里程碑 E1（地基）：PEP 教材入库 + 英语知识图谱 + 阿里云百炼 CosyVoice TTS 引擎

**目标**：先把英语教材入库，打通“文本 → 缓存音频（单句/慢速/多角色对话）”核心底座，并提供 0 费用离线单测。

1. **导入 8 册人教版 PEP 英语教材**
   - 复用现有同步器命令入库到 `k12_primary_english_pep`：
     ```bash
     uv run python -m langgraph_py.doc_chunking.textbook_sync \
       --ingest --subject 英语 --edition PEP --kb-dir data/k12_kb_data
     ```
   - **解析质量抽检**：先抽查三年级上册 1 册的 `kb_documents` 切片，检查对话气泡与 `Words in each unit` 单词表是否完整抽取；若发现图片型页面文字缺失，对缺失分册启用 `--enable-ocr` 或 `--parser aliyun`（项目已内置 `alibabacloud-docmind`）补采。
   - **构建英语核心概念与语法卡库（`k12_primary_english_concepts`，24 篇）**：覆盖自然拼读 Phonics、词性、名词单复数、冠词 `a/an/the`、人称与物主代词、`Be` 动词、`There be` 句型、四大时态（一般现在/现在进行/一般将来/一般过去）、情态动词 `can/should`、介词、特殊疑问词、形容词比较级与高频交际句型。

2. **新建 `tts.py`（统一语音合成抽象层 + 阿里云百炼 CosyVoice + 本地缓存）**
   - **统一契约**：
     - `AudioAsset(cache_key, file_path, mime_type, duration_ms, char_count, cached, provider, voice, rate)`
     - `DialogueTurn(speaker, text, voice="", pause_after_ms=500)`
     - `BaseK12TTS.synthesize(text, *, voice="en_teacher", rate=1.0, fmt="mp3") -> AudioAsset`
     - `BaseK12TTS.synthesize_dialogue(turns, *, rate=1.0, repeat=1) -> DialogueAudioBundle`（同时返回**分句音频列表**供前端逐句高亮/点读，以及可选的**合并 WAV/MP3** 供整题听力播放）
   - **三级实现与自动降级**：
     1. **`DashScopeCosyVoiceTTS`（主引擎，推荐使用 `dashscope` SDK）**：
        - 默认模型 `cosyvoice-v3.5-flash`（约 0.8 元/万字符，低延迟适合单词/听写），可选 `cosyvoice-v3.5-plus`（约 1.5 元/万字符，适合课文情景对话）；
        - API Key 读取优先级：`DASHSCOPE_API_KEY` →（若 `EDU_EMBED_BASE_URL` 为百炼域名则回退）`EDU_EMBED_API_KEY`；
        - 预设教学音色角色映射：
          - `teacher_bilingual`：中英双语亲和老师（用于听写指令“第一题，apple”与讲课讲解）
          - `kid_girl` / `kid_boy`：小学男女生角色（用于 PEP 课文对话如 Sarah / Mike / Chen Jie / Wu Binbin）
          - `narrator_us` / `narrator_uk`：标准美音 / 英音（用于单词对比朗读与听力短文）
        - 支持语速档位：`0.75`（慢速跟读）/ `1.0`（正常语速）/ `1.15`（进阶听力），以及听写模式自动“读两遍（间隔 1.5 秒静音）”。
     2. **`MacOSSayFallbackTTS`（本机离线兜底）**：基于 `/usr/bin/say` + `/usr/bin/afconvert`，断网或未配 Key 时可无感降级出声。
     3. **`MockK12TTS`（离线单测专用）**：0 API 费用，写入合法极小静音 WAV 头，用于全部单元测试与 CI 验证。
   - **二级持久化缓存架构（L1 本地磁盘 + L2 飞书云盘免费云端备份）**：
     - **哈希键**：`sha256(f"{provider}|{model}|{voice}|{rate:.2f}|{fmt}|{normalized_text}")`；
     - **L1 本地磁盘（`data/k12_audio/`）**：按 `data/k12_audio/<hash[:2]>/<hash>.<fmt>` 分桶落盘，同时在 `data/k12_study.db` 新增 `audio_cache` 表记录 `cache_key`、`file_path`、`feishu_file_token`、`char_count`、`hit_count`、`synced_at`，支持随时统计累计字符与估算费用；
     - **L2 飞书云盘（`FeishuDriveAudioCache`，可选插拔 `RemoteAudioCacheBackend` 接口）**：
       - **为什么用飞书云盘（Drive）而不是直接挂海量 Wiki 节点**：飞书云盘本身就是知识库底层存储，免费基础版自带 **100 GB 空间 + 100 万次/月 API 额度**，避免把几千个碎 `.mp3` 塞爆知识库左侧目录；
       - **读写流程（Local-First + Cloud-Sync）**：
         1. 请求音频 → 先查 **L1 本地磁盘**（命中则毫秒级直接返回，0 网络开销）；
         2. L1 未命中（如换电脑、清空本地目录）→ 查飞书云盘目标文件夹（环境变量 `FEISHU_AUDIO_FOLDER_TOKEN`）或本地同步的 `feishu_file_token` 映射 → 命中则通过 `GET /open-apis/drive/v1/files/{file_token}/download` 自动拉回 L1 本地目录（**0 TTS 费用**）；
         3. L1/L2 均未命中 → 调百炼 CosyVoice 合成 → 先写 L1 立即返回播放 → 后台线程池异步调用 `POST /open-apis/drive/v1/files/upload_all`（文件名 `<cache_key>.<fmt>`，单文件远小于 20MB 上限）上传备份至飞书云盘并回写 `feishu_file_token`；
       - **飞书应用权限准备**：复用现有 `.env` 的 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` 与 `httpx` 客户端（不引入重型 SDK），在飞书开放平台给同一自建应用补开云盘读写权限（`drive:drive`）并把应用加为目标云盘文件夹的「可编辑」协作者；若未配置 `FEISHU_AUDIO_FOLDER_TOKEN` 或断网，自动静默退化为纯 L1 本地缓存，绝不阻塞学习；
       - **可选知识库可读归档**：后续可按「年级 → 单元」将整单元合并后的课文/听写音频包挂入飞书知识库单元学习页，兼顾家长/孩子在飞书 App 随时点听与底层缓存整洁；同时 `RemoteAudioCacheBackend` 接口天然兼容后续切换阿里云 OSS。

3. **新建 `english_knowledge_map.py`**
   - 定义 24 个 `en_XX_*` 主知识点与 `prereq / contrast / extension` 三类关系边；
   - 定义 PEP 3~6 年级 8 册（共 48 个正式单元 + Recycle 复习单元）的年级大纲上限函数 `get_english_grade_allowed_keys(grade, semester)`，确保三年级绝不超纲考一般过去时或比较级。

4. **E1 验收交付**：
   - `tests/test_e1_tts_and_map.py`（0 API 费用单测：覆盖 L1 哈希缓存命中、L2 飞书云盘 Mock 上传与跨机回拉降级、多角色对话结构、本地兜底链路、PEP 8 册大纲映射、数学图谱零冲突）；
   - 提供一段可手动触发的百炼 + 飞书云盘真机联调命令，验证生成真实英语 `.mp3`、异步备份到飞书云盘、删掉本地文件后自动从飞书云盘秒级回拉复用。

---

### 里程碑 E2（核心评测）：英语确定性校验器 + 听力/听写/读写改卷闭环

**目标**：像数学的 `math_verifier.py` 一样，让英语改卷做到精确、温和、不冤枉孩子，并自动沉淀错题与教材出处。

1. **扩展 `schemas.py`（全向后兼容）**
   - `K12QuestionType` 增量新增：
     - `LISTENING_CHOICE = "listening_choice"`（听录音选词 / 选图 / 选答语）
     - `DICTATION = "dictation"`（听音拼写单词 / 短语 / 句子听写）
     - `SENTENCE_ORDER = "sentence_order"`（连词成句 / 句型转换）
   - `ExamQuestion` 新增可选字段（均带安全默认值）：
     - `audio_script: str | None = None`（听力/听写播报文本或分角色脚本，学生卷严禁显示）
     - `audio_voice: str = "teacher_bilingual"`
     - `audio_rate: float = 1.0`
     - `audio_repeat: int = 2`（听写/听力默认播 2 遍）
     - `audio_play_limit: int | None = None`（练习模式 `None` 无限播，模拟考可设 `2`）
     - `accepted_answers: list[str] = Field(default_factory=list)`（等价正确表达清单）

2. **新建 `english_verifier.py`（确定性英语校验器）**
   - **`verify_english_spelling(student_ans, exact_answer, accepted_answers=...)`**：
     - 精确匹配 + 首尾空格清洗；
     - **专有名词/大小写检查**：如星期 `Monday`、国家 `China`、人称 `I` 小写时给部分分并标 `FORMAT_INCOMPLETE`；
     - **Levenshtein 编辑距离诊断**：距离为 1~2（如 `aple` 漏字母、`form/from` 顺序颠倒）归类为笔误并高亮差异字母位置，远距离归类为词汇未掌握（`CONCEPT_GAP`）。
   - **`verify_english_sentence(student_ans, exact_answer, accepted_answers=...)`**：
     - 内置小学高频**缩写等价归一表**（`I'm` ↔ `I am`、`don't` ↔ `do not`、`doesn't` ↔ `does not`、`can't` ↔ `cannot`、`what's` ↔ `what is`、`let's` ↔ `let us`、`they're` ↔ `they are`）；
     - 精细区分 **完全正确** vs **语序对但规范扣分（句首漏大写、句尾漏 `?`/`.`）** vs **常见语法坑（`a` + 元音音素如 `a apple`、三单动词未加 `-s`、主谓 `am/is/are` 搭配错）**。

3. **扩展 `paper_grader.py`（按 `subject` 分流）**
   - 保持 `subject="数学"` 原逻辑完全不变；当 `paper.subject == "英语"` 时：
     - `CHOICE` / `LISTENING_CHOICE` → `verify_choice_answer`
     - `DICTATION` / `FILL_BLANK` → `verify_english_spelling`
     - `SENTENCE_ORDER` → `verify_english_sentence`
     - `READING_WRITING`（阅读理解简答 / 看图写句 / 小作文）→ 走英语专属 4 步 Rubric（`E1 切题与信息点` / `E2 词汇与拼写` / `E3 语法与时态` / `E4 大小写与标点`），由 Python 钳制单步分并汇总总分；
   - 证据检索自动切到 `k12_primary_english_pep` 与 `k12_primary_english_concepts`，并在错题反馈中附上“原文对照 + 慢速重听建议”。

4. **E2 验收交付**：
   - `tests/test_e2_english_grader.py`（覆盖拼写编辑距离、缩写等价、大小写/标点部分分、`a/an` 诊断、整份含听力+听写+连词成句+阅读的小学英语模拟卷离线批改与落盘）。

---

### 里程碑 E3（教与测）：PEP 分节互动讲课（带音频点读）+ 英语自动出卷

**目标**：把 8 册 PEP 课本清洗成带语音点读的互动微课，并支持按单元一键出听力/听写/综合卷。

1. **新建 `english_lesson_tutor.py`（或统一由学科工厂调度）**
   - **PEP 目录清洗与单元结构提取（`build_english_syllabus(grade, semester)`）**：
     - 识别 PEP 固定栏目：`Unit 1 ~ Unit 6` 下的 `Part A (Let's talk / Let's learn / Let's spell)`、`Part B (Let's talk / Let's learn / Read and write)`、`Part C (Story time)` 与 `Recycle`；
     - 从课本卡片中结构化抽取本节 **核心词汇表（Word Cards：词 + 音标 + 释义 + 自然拼读拆解 + 例句）** 与 **课文角色对话（`list[DialogueTurn]`）**，并按需懒加载绑定 TTS 音频 URL；
   - **英语 5 步互动微课**：
     1. `① 情境听音热身`（先听 1 句核心对话，猜猜今天聊什么）
     2. `② 核心单词点读与自然拼读拆词`（每词支持原速 + 0.75x 慢速点读）
     3. `③ 课文对话分角色跟读`（支持逐句点击、整段连播、**角色静音配音模式**）
     4. `④ 小老师纠错（中式英语 / 拼写 / 语法避坑）`
     5. `⑤ 过关微测`（1 道听音选词 + 1 道单词听写，隐藏答案与脚本）
   - **三阶英语脚手架提示（`give_hint`）**：
     - Level 1：中文情境/语法关键词提示 + 慢速重听；
     - Level 2：给出首字母与词长骨架（如 `a _ _ l e`）或句型模板；
     - Level 3：自然拼读拆解精讲 + 追一道极简同型确认题。

2. **新建 `english_question_gen.py`**
   - 支持 4 种出题模式（严格遵循当前 PEP 年级大纲不超纲）：
     - `vocab_dictation`（本单元核心词听写 5~10 词，自动生成“读两遍 + 间隔静音”音频）
     - `listening_quiz`（纯听力专项：听音选词、听问句选答语、听对话判断正误）
     - `unit_exam`（标准单元综合卷：听力 40% + 听写拼写 20% + 选择/连词成句 25% + 阅读理解 15%）
     - `mistake_variant`（针对错题生成同考点换场景变式题）
   - **防幻觉与出题自检**：
     - 连词成句题强制校验“打乱词袋 == 标答分词集合”（Python 确定性校验，杜绝少词/多词废题）；
     - 听力/听写题强制校验 `audio_script` 非空且与标准答案一致，学生卷渲染时自动屏蔽 `audio_script`。

3. **E3 验收交付**：
   - `tests/test_e3_english_lesson_and_gen.py`（验证 PEP 课表清洗、5 步微课与词汇/对话结构、4 种英语出卷模式、连词成句词袋校验、防剧透输出）。

---

### 里程碑 E4（提分闭环）：词汇艾宾浩斯听写本 + 错题消错 + 英语学习方案

**目标**：把“练过的单词和错过的语法”沉淀为长期记忆与可执行每日计划。

1. **升级 `store.py` + 新建 `vocab_trainer.py`**
   - 在 `data/k12_study.db` 增量新增两张表（不影响现有 7 张表）：
     - `audio_cache`（音频磁盘缓存索引与字符用量统计）
     - `vocab_mastery`（`student_id, word, unit_key, meaning_cn, familiarity, wrong_count, last_wrong_spelling, next_review_at`）
   - 每次听写或单词微测自动回写 `vocab_mastery`，按 `[1, 3, 7, 14]` 天艾宾浩斯遗忘曲线推送“今日到期复习词单”，一键生成今日听写小测。
2. **复用并扩展 `mistake_coach.py` & `expander.py` & `plan_generator.py`**
   - **英语三步消错**：重听重拼/重做 → 提炼拼读或语法口诀 → 同考点变式验证通过；
   - **英语三维拓展**：前置补自然拼读/基础词形、横向易混对比表（如 `am/is/are`、`how many/how much`）、向上情境对话迁移；
   - **英语 7/14 天学习方案**：每日默认 25 分钟拆分为 `5 分钟到期单词听写 + 10 分钟课文点读跟读 + 10 分钟语法/听力微测`，附带**家长手机端一键播音抽查指南**（家长无需自己念英文）。

3. **E4 验收交付**：
   - `tests/test_e4_vocab_and_plan.py`（验证词汇遗忘曲线推进、英语错题闭环、拓扑补弱排序与 7 天英语方案生成）。

---

### 里程碑 E5（交互与编排）：Web 音频体验升级 + LangGraph 多学科状态机

**目标**：让孩子在浏览器/手机/平板局域网打开即可听、读、写、测一体完成。

1. **后端接口扩展（[web_app.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_app.py)）**
   - 新增音频相关路由：
     - `POST /api/tts/synthesize`：合成单句/单词音频（命中缓存直接返回）
     - `POST /api/tts/dialogue`：合成多角色课文对话（返回逐句 `audio_url` 列表 + 可选合并音频）
     - `GET /api/audio/{cache_key}`：返回本地缓存音频流（L1 缺失时自动触发 L2 飞书云盘回拉，支持 `Range` 拖动与浏览器缓存头）
     - `GET /api/audio/stats` & `POST /api/audio/sync`：查看音频缓存命中率、估算 TTS 费用及一键触发本地↔飞书云盘双向增量同步
     - `GET /api/english/vocab/due` & `POST /api/english/vocab/review`：今日到期单词听写本
   - 现有 `/api/syllabus`、`/api/lesson/teach`、`/api/exam/generate`、`/api/exam/grade`、`/api/mistakes`、`/api/expand`、`/api/plan/generate` 增加 `subject` 参数路由分发。

2. **前端播放器与多学科界面（[web_ui.html](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_ui.html)）**
   - 顶部增加 **学科切换栏：`📐 小学数学` / `🔤 小学英语 (PEP)`**（切到英语自动切换 3~6 年级课表与英语功能文案）；
   - **教学音频组件**：
     - 单词卡片：🔊 常速 / 🐢 0.75x 慢速点读；
     - 课文对话：▶ 全部连播（逐句高亮）/ 点击任意一句复读 / 🎭 隐藏某角色声音让学生跟读配音；
     - 听力/听写题：内置播放器（支持模拟考限播 2 遍计数），交卷后展示“展开听力原文”按钮；
     - **离线前端兜底**：当启动参数未开启真实 TTS 时，自动回退浏览器 `window.speechSynthesis` 点读，保证纯离线演示也能发声。
   - 新增启动参数 `--use-tts`（默认关闭走缓存/离线兜底，开启后调用阿里云百炼 CosyVoice）。

3. **LangGraph 状态机整合（[graph.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/graph.py)）**
   - `K12TutorState` 新增 `subject: str`（默认 `"数学"`），`intent_router` 自动识别英语相关请求（如“学三年级英语 Unit 1 / 帮我听写单词 / 出套英语听力卷”）并无缝复用 `interrupt()` 断点续学。

4. **E5 验收交付**：
   - `tests/test_e5_english_web_and_graph.py`（覆盖所有新增音频/英语 Web API 与 LangGraph 多学科路由单测）+ 全量回归运行 `test_m1` ~ `test_m5` 确保数学零回归。

---

## 四、依赖与成本控制

| 项目 | 方案与估算 |
| :--- | :--- |
| **新增依赖** | `uv add dashscope`（阿里云百炼官方 SDK，支持 CosyVoice 同步/流式合成；无需强依赖 `ffmpeg`） |
| **音频合成成本** | `cosyvoice-v3.5-flash` 约 **0.8 元 / 万字符**；配合 L1 本地 + L2 飞书云盘双层永久缓存，全套 8 册核心词句预合成约 **3~5 元**，日常家庭听写/听力练习每月通常 **< 1~2 元** |
| **云端音频存储成本** | **0 元**：使用飞书基础免费版云盘（自带 **100 GB 存储 + 100 万次/月 API 额度**），全套 8 册小学英语 MP3 合计仅约 200~500 MB（占比 < 0.5%）；后续如需多人公网 CDN 直链可无缝切换阿里云 OSS |
| **单测成本** | `MockK12TTS` + `MockK12LLM`，全套自动化单测 **0 API 费用** |
| **二期演进预留（可选）** | 后续如需**口语跟读打分 / 纠音**，可在前端用浏览器 `MediaRecorder` 录音上传，后端复用同一个百炼 Key 接入 `Paraformer` / `Qwen-Audio` 做语音识别与发音对比 |

---

## 五、推荐推进节奏

建议按 **E1 → E2 → E3 → E4 → E5** 逐个里程碑落地并单测验收：
1. **第一站（E1）**：先把 8 册 PEP 英语教材导入 `data/k12_kb_data/`，建好 `tts.py`（百炼 CosyVoice + 磁盘缓存 + Mock/本机兜底）和 `english_knowledge_map.py`，跑通真机英语音频生成与缓存命中；
2. **第二站（E2）**：落地 `english_verifier.py` 与 `paper_grader.py` 英语分流，跑通一套含听写/听力/连词成句的英语卷自动批改；
3. **第三站（E3~E5）**：逐步打通带点读的 PEP 分节微课、自动出卷、词汇艾宾浩斯听写本与 Web 音频播放器。
