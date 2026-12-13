# `k12_tutor` — 卡通动画微课与数学/英语视频教学统一实施计划

> **定位**：融合 **`wy51ai/edulab`**（按台词进度驱动数理动画 `S.at(k, f)` + Playwright 逐帧截屏 + FFmpeg 导出 1080P MP4）与 **`DozenTwelve/Papermorph`**（SVG 分层纸偶角色 + 统一舞台互动播放器）两大开源架构精华，基于你已建成的 `k12_tutor` 双学科资产与阿里云百炼 TTS（`qwen3-tts-flash`），打造一套 **「1 套分镜协议 + 2 种教学舞台（数学黑板 / 英语剧场）+ 网页互动播 & 一键导 1080P MP4」** 的极低成本动画教学视频系统。
>
> **工程红线**：
> 1. **现有 M1~M5 与 E1~E5 零回归**：53 项既有数学与英语单测持续 100% 通过，视频能力作为增量模块叠加；
> 2. **数学 0 幻觉**：所有动画中出现的算式、分数、周长、竖式等数值在生成分镜前必须经 `math_verifier.py`（`Fraction` + `sympy`）校验，绝不让 AI 自由发挥画错题；
> 3. **音频时长作为唯一时钟基准**：逐幕调用 [tts.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/tts.py) 生成/命中缓存 WAV 并读取精确 `duration_ms` 与音频音量包络（RMS 帧数组），动画与纸偶嘴型按台词进度 `progress ∈ [0, 1]` 严格同步，无论 `0.75x` 慢速还是 `1.0x` 原速永不音画漂移；
> 4. **极低成本 & 离线可测**：卡通纸偶、数学黑板与 1080P MP4 渲染全部 0 云端视频费（单节 3 分钟动画课仅需百炼配音约 3~8 分钱）；全套单测注入 `MockK12TTS`，0 API 费用。

---

## 一、当前资产盘点

| 资产 / 能力 | 当前状态 | 复用方式 |
| :--- | :---: | :--- |
| [tts.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/tts.py)（阿里云百炼 `qwen3-tts-flash` + L1/L2 缓存） | ✅ 已跑通 | 5 种中英音色（`Cherry` / `Serena` / `Ethan` / `Jennifer` / `Ryan`），原生 WAV 精确时长 + 自动修复流式头，3 分钟课程配音仅约 3~5 分钱 |
| [lesson_tutor.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/lesson_tutor.py) & [english_lesson_tutor.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/english_lesson_tutor.py) | ✅ 已就绪 | 直接提供经过大纲清洗的 5 步微课素材（概念、错例、口诀、单词卡、PEP 多角色对话） |
| [math_verifier.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/math_verifier.py) & [web_ui.html](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_ui.html) SVG 图解 | ✅ 已就绪 | 已有分数切饼、分数条、竖式、尺子、时钟、长方形/正方形 SVG 逻辑，可升级为分步动态动画 |
| [web_app.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_app.py)（Starlette + 局域网演示） | ✅ 已就绪 | 直接挂接「🎬 动画剧场」页签、音频流与 MP4 下载接口 |
| `playwright` + `ffmpeg`（V3 导出 MP4 专用） | ⏳ V3 按需安装 | V1/V2 网页互动动画播放**零新增外部依赖**；仅在 V3 导出 `.mp4` 文件时按需安装本机 `ffmpeg` 与 `playwright`（均为 0 元开源工具） |

---

## 二、整体架构与双舞台流水线

```mermaid
flowchart TD
    SRC["已有教学资产<br/>LessonTutor(数学) / EnglishLessonTutor(英语) + math_verifier"]
    SB["V1: video/schemas.py & video/storyboard.py<br/>统一分镜剧本 VideoStoryboard JSON<br/>(台词 + 表情动作 + 舞台动画指令 + 互动停顿)"]
    TTS["已有 tts.py (百炼 qwen3-tts-flash)<br/>逐幕合成 WAV + 精确 duration_ms + RMS 音量口型包络 + SRT 字幕"]

    subgraph STAGE["V2: 统一双舞台动画引擎 (video/stage.html · SVG+Canvas)"]
        PUPPET["纸偶卡通角色引擎 (借鉴 Papermorph)<br/>猫头鹰/博士熊老师 + Sarah/Mike/Miss White<br/>自然眨眼 + 5种情绪 + 音量驱动多档嘴型"]
        MATH_B["数学动态黑板 (借鉴 edulab)<br/>S.at(k, f) 台词进度驱动<br/>切饼 / 分数条 / 周长描边 / 竖式进位 / 错例红叉"]
        EN_T["英语情景剧场 (借鉴 Papermorph)<br/>双人纸偶对话高亮 + 教室/动物园背景<br/>英汉双语气泡 + 自然拼读拆词飞入 + 静音配音"]
    end

    WEB_PLAY["出口 A：网页互动播放 (web_ui.html iframe 嵌入 video/stage.html)<br/>0 秒等待 · 课中自动暂停答题/跟读配音"]
    MP4_EXP["出口 B：V3 video/exporter.py<br/>Playwright 确定性逐帧 __seekToMs(t)<br/>+ FFmpeg 混音导出 1080P MP4 (横屏/竖屏)"]
    OUT_CACHE["data/k12_videos/<br/>MP4 本地缓存 + 可选飞书云盘备份"]

    SRC --> SB
    SB --> TTS
    TTS --> STAGE
    PUPPET --> MATH_B & EN_T
    STAGE --> WEB_PLAY
    STAGE --> MP4_EXP
    MP4_EXP --> OUT_CACHE
```

---

## 三、核心设计：统一分镜协议与音画同步机制

### 1. 同一份 `VideoStoryboard` 同时驱动数学与英语
每节动画微课对应一份 JSON 剧本，包含 `layout`（`"math_board"` 或 `"english_theater"`）、`aspect_ratio`（`"16:9"` 横屏微课或 `"9:16"` 竖屏短视频）与有序的 `scenes: list[StoryboardScene]`：

* **每幕（`StoryboardScene`）包含 4 个正交维度**：
  1. **配音与时间轴**：`speaker`、`voice`、`narration`（口播文案）、`subtitle_en` / `subtitle_cn`（双语字幕）、`rate`、`audio_cache_key`、`duration_ms`（由 `tts.py` 回填真实毫秒数）、`lip_envelope: list[float]`（按 30fps 采样好的 `[0.0~1.0]` 音量能量数组，用于精确驱动口型！）；
  2. **卡通纸偶指令（`AvatarCue`）**：`character_id`（`owl_teacher` / `bear_teacher` / `sarah` / `mike` / `miss_white`）、`mood`（`happy` / `thinking` / `surprised` / `cheer` / `explain`）、`gesture`（`idle` / `wave` / `point_board` / `nod` / `clap`）；
  3. **舞台视觉指令（`BoardAction`）**：每个动作只声明相对当前幕的进度区间 `[start_f, end_f]`（即 `edulab` 的 `S.at(k, f)` 思路，`0.0` 到 `1.0`），彻底解耦物理秒数：
     - **数学动作集**：`title_card`（课题开场）、`fraction_pie_cut`（动态等分切饼与涂色合并）、`fraction_bar_merge`（分数条滑入拼接）、`rect_perimeter_trace`（小红点沿长方形边框绕一圈并同步累加边长）、`vertical_calc_step`（竖式逐位对齐与进位红圈）、`mistake_alert`（小迷糊错例打红叉 + 弹出正确推导）、`chant_banner`（黄金口诀横幅）；
     - **英语动作集**：`scene_backdrop`（切换教室/动物园/蛋糕店/公园卡通背景）、`dialogue_bubble`（角色头顶弹出双语对话气泡，说话者微放大聚焦）、`word_card_pop`（核心单词大卡片飞入 + 音标 + 中文）、`phonics_split`（自然拼读音节拆分跳动高亮，如 `ap` + `ple` → `apple`）；
  4. **互动停顿节点（`InteractiveCheckpoint`，仅网页播放生效，导出 MP4 时自动无缝展示倒计时与揭晓答案）**：
     - 数学：播到“考考你”幕自动暂停，弹出选项/输入框，答对后猫头鹰老师鼓掌欢呼继续播放；
     - 英语：支持开启“静音某角色”开关，播到该角色台词时暂停倒计时让孩子大声配音！

### 2. 为什么用「预计算 WAV RMS 音量包络」驱动纸偶嘴型？
* **零额外模型、0 毫秒开销**：用 Python 标准库 `wave` + `struct` 对已生成的 `.wav` 按每帧 33ms（30fps）计算振幅能量 `[0.0 ~ 1.0]`，映射为 4 档卡通嘴型（`closed` / `small` / `medium` / `wide`）；
* **网页播放与 MP4 导出 100% 一致**：不需要依赖浏览器麦克风或实时音频解码，导出 MP4 时 Playwright 只要调 `window.__seekToMs(t)` 查表渲染对应帧的嘴型，**口型绝不延迟、绝不跳帧**！

---

## 四、分里程碑实施计划（V1 → V4）

### 里程碑 V1（剧本与音频时间轴底座）：`video/schemas.py` + `video/storyboard.py`

**目标**：在独立子包 `src/langgraph_py/k12_tutor/video/` 中，把任意一节数学微课或英语 PEP 课节转化为「数学验算通过 + 逐幕配音绑定 + 带 30fps 口型包络 + 自动生成 `.srt` 字幕」的完整 `VideoStoryboard` JSON。

1. **新建 `video/schemas.py`**
   - 定义 Pydantic v2 模型：`VideoLayout`（`math_board` / `english_theater`）、`AvatarMood`、`AvatarGesture`、`AvatarCue`、`BoardAction`、`InteractiveCheckpoint`、`StoryboardScene`、`VideoStoryboard`。
2. **新建 `video/storyboard.py`（`StoryboardGenerator`）**
   - **纯 Python 音频口型分析器**：`extract_wav_lip_envelope(wav_bytes, fps=30) -> list[float]`（纯标准库 `wave` + `struct`，0 第三方依赖）；
   - **数学分镜生成（`generate_math_storyboard(lesson_id, grade, semester, ...)`）**：
     - 复用 `LessonTutor` 的 5 步微课内容（引入 → 核心拆解 → 小老师找茬 → 互动微测 → 记忆口诀），内置高频小学数学动画模板（分数加减切月饼、长方形/正方形绕边周长、竖式进位加法、通用分步卡片），所有数值强制经 `math_verifier` 校验；
     - 可选注入 `llm` 将讲义润色为更有童趣的卡通老师口播稿；
   - **英语分镜生成（`generate_english_storyboard(lesson_id, grade, semester, ...)`）**：
     - 复用 `EnglishLessonTutor` 的热身 + 词卡 + PEP 多角色对话 + 纠错 + 听写微测；
     - 自动将不同人物映射到不同纸偶角色与百炼音色（`Sarah → Serena`、`Mike → Ethan`、`Miss White → Cherry`）；
   - **配音与字幕绑定（`bind_audio(storyboard, tts, synthesize=True)`）**：
     - 逐幕调用 `tts.synthesize(...)` 自动命中 L1 本地 / L2 飞书云盘缓存，回填每幕精确 `duration_ms`、`audio_cache_key`、`lip_envelope`，并一键导出标准 `.srt` 字幕文本 `render_srt(storyboard)`。
3. **V1 验收交付**：
   - `tests/test_v1_storyboard.py`（0 API 费用单测：覆盖数学/英语分镜生成、WAV 振幅包络提取、`S.at` 进度范围校验、`.srt` 字幕时间戳连续性、数学/英语现有 53 项零回归）。

---

### 里程碑 V2（双舞台卡通动画播放器）：`video/stage.html` + 纸偶角色库

**目标**：做出让人眼前一亮的 **浏览器直接可播的卡通动画微课剧场**（0 秒渲染等待，支持暂停互动答题与角色配音）。

1. **新建自包含前端舞台 `video/stage.html`（零外部构建依赖，纯 HTML5 + SVG + Canvas）**
   - **SVG 分层纸偶角色引擎（借鉴 `Papermorph`）**：
     - 内置 5 个精致矢量卡通角色：
       - `owl_teacher`（博士猫头鹰老师，数学主讲）
       - `bear_teacher`（暖心熊老师，低年级启蒙）
       - `sarah` / `mike` / `miss_white`（PEP 英语经典三人组）
     - 每个角色内置：**呼吸微动 + 定时随机眨眼 + 5 种眉眼情绪（开心/思考/惊讶汗颜/鼓掌/讲解）+ 手臂指黑板/挥手动作 + 4 档音频驱动嘴型**；
   - **数学动态黑板引擎（借鉴 `edulab` `S.at(k, f)`）**：
     - 流畅缓动曲线（easeOutCubic）驱动：切月饼等分高亮动画、分数条滑动拼接动画、红点绕长方形周长描边动画、竖式进位红圈弹出、错例抖动红叉警示、口诀金色弹幕；
   - **英语情景剧场引擎**：
     - 教室/动物园/生日派对矢量卡通背景、双角色交替放大聚焦、气泡字幕逐字浮现、自然拼读单词卡拆分跳动（`ap` - `ple`）；
   - **双模式播放控制**：
     - **交互模式**：播放/暂停、进度条拖动、0.75x/1.0x 语速切换、中英字幕开关、英语角色静音配音、课中停顿做题弹窗；
     - **确定性导出模式（`?export=1`）**：隐藏播放控制条，暴露 `window.__loadStoryboard(json)` 与 `window.__seekToMs(t_ms)` 两个确定性函数，直接给 V3 Playwright 逐帧渲染调用！
2. **V2 验收交付**：
   - 接入 [web_app.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_app.py) 提供预览入口 `/video/stage` 与 `/api/video/storyboard`；
   - 在浏览器里即可直接点播 **《三年级数学：1/8 + 3/8 分数加法》** 与 **《三年级 PEP 英语：Unit 1 Hello!》** 两节带百炼真机语音的完整卡通动画样片！

---

### 里程碑 V3（一键导出 1080P MP4 成品视频）：`video/exporter.py`

**目标**：把 V2 的互动动画舞台无损导出为 **1920×1080（横屏微课）或 1080×1920（竖屏短视频）高清 `.mp4`**，可发微信/B站/抖音/存平板离线看。

1. **新建 `video/exporter.py`（借鉴 `edulab` Playwright + FFmpeg 管线）**
   - **确定性逐帧渲染（非实时屏幕录制，慢机器也 0 掉帧！）**：
     1. 启动本地无头 Chromium（`playwright`）加载 `video/stage.html?export=1`，注入 `VideoStoryboard` JSON；
     2. 按 `fps=30` 计算总帧数 `N = ceil(total_duration_ms * fps / 1000)`，逐帧调用 `page.evaluate("window.__seekToMs(t)")` 并以内存 JPEG/PNG 管道流式喂给 `ffmpeg`（无需落盘几千张临时 PNG 图片）；
     3. 用标准库 `wave` 拼接各幕 WAV 音轨（含幕间自然停顿静音）形成整节主音轨，交给 `ffmpeg` 一次性混流编码为 H.264 + AAC 兼容性拉满的 `.mp4`（支持微信/iOS/安卓/平板直接播放）；
     4. 同时输出配套 `.srt` 字幕文件。
   - **视频本地缓存 & 飞书云盘可选备份**：
     - 成品按分镜 SHA-256 缓存到 `data/k12_videos/<hash>.mp4`（同一分镜不重复渲染）；
     - 2~3 分钟的 1080P 卡通矢量视频因画面简洁压缩率极高，通常仅 **5~15 MB**，直接小于飞书云盘 `upload_all` 20MB 限制，可选一键备份到飞书云盘防丢！
   - **优雅依赖检测**：封装 `check_export_prerequisites()`，检测本机 `playwright` 与 `ffmpeg` 状态；未安装时返回明确的一行安装指令（如 `brew install ffmpeg && uv add playwright && uv run playwright install chromium`），绝不影响 V1/V2 网页播放。
2. **V3 验收交付**：
   - `tests/test_v3_exporter.py`（离线单测：验证音频轨合并、SRT 导出、FFmpeg 命令构造、缓存键与依赖缺失优雅报错；附真机一键导出样片 CLI：`uv run python -m langgraph_py.k12_tutor.video_exporter --subject 数学 --grade 3 --output demo_math.mp4`）。

---

### 里程碑 V4（Web 剧场整合 & 选配进阶）

1. **[web_app.py](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_app.py) & [web_ui.html](file:///Users/yang/fe/fe/langgraph-py/src/langgraph_py/k12_tutor/web_ui.html) 全面打通**：
   - 左侧导航新增 **「🎬 动画微课剧场」** 页签（支持数学/英语一键切课、横屏/竖屏预览、点击「▶ 播放卡通动画课」、点击「⬇️ 导出 1080P MP4」后台任务进度条）；
   - 在现有「📘 课表导学」每节微课顶部增加快捷按钮 **「🎬 看本节卡通动画视频」**，直接跳转到动画剧场播放本节内容！
2. **可选高阶扩展（二期按需开启）**：
   - **片头 5 秒电影级高光插件**：预留 `IntroClipProvider` 接口，如将来想做对外爆款宣传片，可只对前 5 秒按需调用阿里云百炼 `wan2.2-s2v`（480P 约 2.5 元/5秒，并永久缓存复用），正课主体继续用 0 元纸偶 + 动态黑板。

---

## 五、依赖与成本总表

| 项目 | 方案 | 费用 |
| :--- | :--- | :--- |
| **V1 & V2（剧本 + 网页互动动画剧场）** | 零新增依赖（复用现有 Python + Starlette + `tts.py`） | **0 元**（离线）/ **约 3~5 分钱/节**（开启百炼真机配音） |
| **V3（导出 1080P MP4）** | 本机 `ffmpeg` + `playwright`（Chromium） | **0 元**（本地开源免费渲染） |
| **视频/音频防丢存储** | 本地 `data/k12_audio/` & `data/k12_videos/` + 飞书免费 100GB 云盘 | **0 元** |
| **自动化单元测试** | `MockK12TTS` + 离线剧本校验 | **0 元** |

---

## 六、推荐推进节奏

建议按 **V1 → V2 → V3 → V4** 逐个里程碑稳步落地并验收：
1. **第一站（V1 + V2 联调最直观）**：先做 **V1（`video_schemas.py` + `storyboard_gen.py` + 口型包络）**，验收后马上做 **V2（`video_stage.html` 双舞台卡通播放器）**——做完 V2 你就能在浏览器里亲眼看到「猫头鹰老师边眨眼对口型边切月饼讲分数」和「Sarah & Mike 纸偶双人英语情景剧」；
2. **第二站（V3 + V4）**：再补齐 **Playwright + FFmpeg 一键导出 1080P MP4** 并集成进 `k12_tutor` 主界面，彻底打通“看互动课 + 导成品视频”。
