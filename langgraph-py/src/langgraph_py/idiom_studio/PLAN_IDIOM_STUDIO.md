# `idiom_studio` 实施计划：历史名人成语由来短视频工坊

> **目标**：在 `src/langgraph_py/idiom_studio/` 下新建独立子模块（默认端口 **`8098`**，独立资产目录 `data/idiom_studio_assets/`），打造一套面向**全年龄段受众**（年轻人刷历史爽点 + 家长/学生收藏成语典故）、聚焦**家喻户晓的历史名人**（项羽、曹操、诸葛亮、王羲之、韩信、勾践、廉颇/蔺相如、曹植、吕蒙、赵匡胤等）的 **9:16 竖屏国风电影级成语短视频全自动生产工坊**。

---

## 一、为什么单独建 `idiom_studio/`？（与现有工坊清晰区隔）

| 维度 | `story_studio` (`8092`) | `comedy_studio` (`8094`) | `mystery_studio` (`8096`) | **`idiom_studio` (`8098`，新建)** |
| :--- | :--- | :--- | :--- | :--- |
| **核心题材** | 低龄语文绘本 / 童话寓言 | 双人脱口秀 / 社会讽刺 | 暗黑历史阳谋 / 细思极恐 | **历史名人的成名成语由来** |
| **目标受众** | 亲子启蒙 / 低年级 | 职场与都市年轻人 | 悬疑权谋 / 深夜历史粉 | **全年龄段通吃**（泛历史 + 亲子/学生收藏） |
| **视觉调性** | 柔和童趣水彩 / 3D 卡通 | 综艺脱口秀舞台 | 炭黑暗红、冷雾压迫感 | **大气国风电影 / 青绿丹青 / 史诗鎏金** |
| **视频时长** | 60s 舒缓绘本节奏 | 35–55s 快节奏爆梗 | 36–46s 强反转压迫感 | **50–70s 电影名场面 + 成语拆解节奏** |
| **专属视觉件** | 田字格生字卡 | 综艺大字爆梗弹幕 | 暗金密档印章 | **名人印章 + 四字书法砸屏拆解 + 名人成语档案卡** |

---

## 二、内容与编剧模型（`IdiomEpisode` + 6 阶段黄金结构）

### 1. 四大高传播名人成语赛道（`IdiomCategory`）

| 赛道枚举 | 中文标签 | 代表名人与成语 | 情绪基调 |
| :--- | :--- | :--- | :--- |
| `battle_glory` | ⚔️ 名将燃战与绝境翻盘 | 项羽《破釜沉舟》、韩信《背水一战》、勾践《卧薪尝胆》、晋文公《退避三舍》 | 热血燃向、史诗张力 |
| `wit_strategy` | 🪶 智者奇谋与顶级情商 | 曹操《望梅止渴》、诸葛亮《三顾茅庐》、赵匡胤《杯酒释兵权》、毛遂《毛遂自荐》 | 机智巧妙、古今映射 |
| `literary_talent` | 🖋️ 文豪名士与风流逸事 | 王羲之《东床快婿》/《入木三分》、曹植《七步成诗》、左思《洛阳纸贵》 | 轻松反差、风雅趣闻 |
| `growth_virtue` | 🔥 逆袭成长与格局胸怀 | 廉颇/蔺相如《负荆请罪》、吕蒙《刮目相待》、祖逖《闻鸡起舞》、李白《铁杵磨针》 | 励志动人、亲子高收藏 |

### 2. 单集 6–8 幕黄金节拍（50–70 秒，兼顾完播率与知识留存）

每集由 AI 编剧（复用 `k12_tutor.llm`，Gemini 免费优先 → 百炼 Qwen 兜底）输出结构化 JSON，严格覆盖 6 个阶段：

1. **`hook`（0–4s 名人反常识暴击）**：严禁“今天给大家讲一个…”废话开场；直接用“名人 + 反常动作/冲突”抓住注意力（例：“刚渡过河去打仗，25 岁的项羽却下令砸锅沉船！”）。
2. **`setting`（快速建场，1 幕）**：用 3 要素立住局势——**朝代 + 名人身份 + 眼前的困境/死局**。
3. **`climax`（核心名场面，2 幕）**：放大最具电影感的具体动作与经典原话（如砸锅沉船、敞腹吃烧饼、举鞭指梅林、走七步吟诗）。
4. **`turning`（震撼结局，1 幕）**：交代直接结果与历史分量（如九战九捷、全军生津、一诗震朝堂）。
5. **`decode`（成语定格拆解，1 幕）**：画面抽帧进入宣纸水墨定格，**毛笔四字砸屏 + 逐字白话注释**（如 `破釜(砸锅) · 沉舟(沉船)`），顺带点破常见误解或引申用法。
6. **`card_outro`（档案卡收尾 + 点单钩子，1 幕）**：定格弹出**「名人成语档案卡」**（朝代 / 人物 / 出处 / 原意 / 今义），配一句现代共鸣金句 + 引导评论区点单下一位历史名人。

### 3. 史实校验与权威选题库（`topics_bank.py`）

- 首批内置 **16 篇「家喻户晓名人 × 经典成语」** 高质量选题；
- 每篇自带经核实的 **`fact_notes`**（注明权威出处如《史记》《三国志》《左传》《世说新语》及关键细节），注入 System/User Prompt，防止 AI 编造野史或张冠李戴；
- 支持用户自由输入任意“历史名人 + 成语”（例如 `苏轼 胸有成竹`、`岳飞 精忠报国`）实时生成剧本并落盘缓存。

---

## 三、视觉画风、主讲人 IP 与 0 积分省钱策略

### 1. 四大国风电影视觉画风（`IdiomDirectorStyle`）

> 全部使用 **100% 纯英文视觉提示词** 注入 Google Flow，强制附带 `Strictly NO text, NO Chinese characters, NO subtitles, NO watermark`，杜绝 AI 视频出现乱码汉字。

- **`epic_crimson_gold`**（战国楚汉史诗玄红鎏金风）— 适配战争翻盘类（默认燃向主力）
- **`ink_jade_scroll`**（青绿水墨丹青画卷风）— 适配文豪名士、风流逸事（千里江山图质感）
- **`warm_court_drama`**（盛世宫廷暖光历史剧风）— 适配朝堂谋略、顶级情商
- **`dawn_hero_cinema`**（破晓山河励志电影风）— 适配逆袭成长、少年立志

### 2. 三套全年龄向历史主讲人 IP（`IdiomHostPersonaId`）

复用 `mystery_studio.host_library` 跑通的**「定妆参考图 + 4 个通用 Flow 动作槽位（一次生成，后续所有同 IP 剧集 0 积分永久复用）」**模式：

- **方案 A：`scholar_qing`（青衫讲史先生 · 全题材默认主力）** — 温润儒雅、手持折扇或竹简，老少咸宜。
- **方案 B：`storyteller_zhu`（朱袍说书名家 · 燃战/三国楚汉主力）** — 醒木拍案、眉宇生风，气势十足。
- **方案 C：`curator_danqing`（丹青藏书阁主 · 文豪逸事/考据主力）** — 书卷典雅、立于藏书画卷之间。

4 个可复用通用动作槽位（`IdiomHostActionSlot`）：
- `hook_open`（0–4s 抛钩开场：抬眸直视镜头/醒木轻拍/展卷）
- `story_tell`（娓娓道来讲述：手势舒展、微倾身代入）
- `climax_accent`（高潮强调转折：眼神骤亮、挥扇/落指点题）
- `outro_invite`（结尾点单互动：从容微笑、拱手/指屏引导评论）

### 3. 双模式出片引擎（兼顾画质与积分成本）

1. **`google_flow`（精装电影大片模式）**：直连本机 Chrome Google Flow，历史空镜幕按需生 9:16 电影镜头，主讲人出镜幕自动 **0 积分复用** 通用动作库（一集仅需生成 3–4 个历史名场面镜头，省 40%+ 积分）。
2. **`instant_scroll`（0 积分极速出片模式）**：已有 Flow 镜头自动挂载，其余幕使用国风丹青/宣纸水墨动态画布 + 镜头缓推 + 金粉/墨韵粒子 + 书法砸屏，**0 积分秒出成片**，适合快速试脚本、验证完播率。

---

## 四、声音、音效与 9:16 国风成语舞台设计

### 1. 配音方案（复用 `k12_tutor.tts`，0 成本 Gemini 演播优先）

- `epic_storyteller`（激昂史诗说书声线，1.10x）— 适配战争燃向
- `warm_historian`（温润博物讲史声线，1.08x，全年龄默认主力）— 清晰亲和，家长孩子都爱听
- `witty_scholar`（轻快风趣名士声线，1.14x）— 适配《望梅止渴》《东床快婿》等趣味反差题材

### 2. 国风专属音效包（`sfx_pack.py`，纯 Python 本地合成 WAV，零版权风险）

- `war_drum`（战鼓重击 — 开场钩子/出征）
- `gavel_clap`（惊堂木拍案 — 说书转折/高能台词）
- `blade_ring`（长剑出鞘/金铁交鸣 — 决战高潮）
- `scroll_unroll`（竹简/画卷展开 — 切换历史场景）
- `brush_gong`（毛笔疾书 + 浑厚铜锣定音 — 成语四字定格拆解）
- `guzheng_sweep`（清亮古筝滑音 — 文雅逸事/片尾档案卡）
- `horse_gallop`（远方马蹄急响 — 行军/危机）

### 3. `stage.html` 专属国风组件与抖音 4 件套导出

- **固定左上/右上印章**：`【朝代 · 名人】` 朱红方印（如 `楚汉 · 项羽`）。
- **高亮字幕条**：安全区居中偏下，自动把 `highlight_words` 渲染为鎏金/朱红放大强调词。
- **`decode` 专属四字拆解层**：屏幕中央宣纸墨迹展开，依次砸出成语四字，并在下方挂出简洁白话词义标注（如 `破釜：砸锅` / `沉舟：沉船`）。
- **`card_outro` 专属「名人成语档案卡」**：包含「成语、人物、朝代、出处、原意、今义/避坑」，视觉规整清晰，天然拉高收藏与转发。
- **抖音 4 件套发布包**（`data/idiom_studio_assets/publish/<bundle>/`）：
  - `video.mp4`（1080×1920, 30fps, H.264, -14 LUFS 广播级响度）
  - `cover.jpg`（国风大字海报封面：人物/名场面底图 + 醒目成语主标题 + 反常识副标题）
  - `subtitles.srt`（精准毫秒级字幕）
  - `douyin_post.txt`（爆款标题 + 简介 + 5 个垂类标签 + 作者置顶评论点单文案，100% 兼容 `story_studio.douyin_helper` 一键填抖音草稿）
  - `qa_report.json`（时长、分辨率、音轨、画面动态自检报告）

---

## 五、系统架构与目录规划（100% 复用底层能力）

### 复用的现有模块
- `langgraph_py.k12_tutor.llm`：Gemini 免费优先 / 百炼 Qwen 兜底编剧调用
- `langgraph_py.k12_tutor.tts`：Gemini 免费多音色配音 + 本地音频缓存
- `langgraph_py.story_studio.video_providers`：本机 Chrome CDP 直连 Google Flow 自动出片
- `langgraph_py.story_studio.douyin_helper`：抖音创作者中心自动填草稿（不自动发布）
- `langgraph_py.story_studio.exporter.verify_exported_video` & `k12_tutor.video.exporter.resolve_ffmpeg_bin`

### 独立目录结构

```text
src/langgraph_py/idiom_studio/
├── PLAN_IDIOM_STUDIO.md    # 本实施计划文档
├── __init__.py             # 包入口
├── schemas.py              # IdiomEpisode / IdiomScene / IdiomCard / 画风 / 主讲人 / 音效枚举
├── topics_bank.py          # 16 篇顶级历史名人成语选题库（含权威出处与史实 fact_notes）
├── writer.py               # AI 编剧 Agent（6 阶段节拍 + 纯英文 Flow Prompt 清洗 + 离线样板兜底）
├── sfx_pack.py             # 国风音效 & 4 套国风 BGM 本地 WAV 合成器
├── host_library.py         # 主讲人 IP 定妆管理 + 4 个通用 Flow 动作库（0 积分永久复用）
├── clip_generator.py       # 历史名场面 Flow 分镜生成队列 + 本地缓存绑定
├── stage.html              # 9:16 国风电影舞台（名人印章 / 高亮字幕 / 四字书法拆解 / 成语档案卡）
├── exporter.py             # Playwright + FFmpeg 1080×1920 渲染 + 音效混音 + 国风封面 + 抖音 4 件套
├── pipeline.py             # LangGraph 4 节点流水线（写稿 → 分镜 → 配音 → 导出打包）
└── web_app.py              # 独立导演工作台（默认端口 8098，支持逐幕微调、一键出片、填抖音草稿）

data/idiom_studio_assets/
├── episodes/               # 剧集 JSON 缓存
├── hosts/                  # 主讲人 9:16 定妆参考图
├── host_clips/             # 主讲人 4 个通用 Flow 动作片段（0 积分复用）
├── clips/                  # 单集历史名场面 Flow 镜头缓存
├── sfx/                    # 国风音效 WAV 缓存
├── bgm/                    # 国风 BGM WAV 缓存
└── publish/                # 抖音 4 件套成品发布包
```

### LangGraph 4 节点全自动流水线

```mermaid
flowchart LR
    A["write_script<br/>AI 名人成语编剧<br/>(史实 fact_notes + 6阶段分镜)"] --> B["generate_clips<br/>Chrome 直连 Flow 分镜<br/>(主讲人 0 积分复用 + 空镜缓存)"]
    B --> C["synthesize_audio<br/>Gemini 免费演播配音<br/>(回填精准毫秒时长)"]
    C --> D["export_and_mix<br/>1080×1920 舞台渲染<br/>+ 音效混音 + 封面 + 抖音4件套"]
```

---

## 六、分阶段实施路线（I1 → I4）与验收标准

- **Phase I1 — 数据模型、选题库与 AI 编剧**
  - 完成 `schemas.py`、`topics_bank.py`（首批 16 篇名人成语，首推《项羽·破釜沉舟》《曹操·望梅止渴》《诸葛亮·三顾茅庐》《王羲之·东床快婿》）、`writer.py`。
  - **验收**：离线模式与在线 LLM 模式均可稳定生成 6 幕 JSON，包含 `idiom_card`、`literal_breakdown` 及 100% 纯英文 `visual_prompt_en`，落盘缓存可复读。

- **Phase I2 — 国风音效/BGM + 主讲人动作库 + Flow 镜头管理**
  - 完成 `sfx_pack.py`、`host_library.py`、`clip_generator.py`。
  - **验收**：本地自动生成全部国风 WAV 音效与 BGM；支持绑定已有 Flow 镜头并按 `use_host_camera` 自动回退到主讲人通用动作库。

- **Phase I3 — 9:16 国风成语舞台 + 导出混音 + LangGraph 流水线**
  - 完成 `stage.html`、`exporter.py`、`pipeline.py`。
  - **验收**：跑通 0 积分极速模式全流程，输出可播放的 1080×1920 `video.mp4`（含名人印章、四字拆解动画、结尾档案卡、精准卡点音效）、国风 `cover.jpg`、`subtitles.srt`、`douyin_post.txt`、`qa_report.json`，且 `qa_report.passed == True`。

- **Phase I4 — 8098 独立导演工作台 + 单元测试 + 文档更新**
  - 完成 `web_app.py`（端口 `8098`，一键选名人成语、逐幕改台词/换画风/换音色、直连 Chrome 生成 Flow 镜头与一键填抖音草稿）、`tests/test_idiom_studio.py`，并同步更新根目录 `启动README.md`。
  - **验收**：`uv run python -m unittest tests.test_idiom_studio` 全绿；`uv run python -m langgraph_py.idiom_studio.web_app --port 8098` 正常启动，网页可预览与触发全流程出片。
