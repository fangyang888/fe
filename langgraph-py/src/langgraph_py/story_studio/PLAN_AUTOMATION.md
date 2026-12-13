# `story_studio` 全自动端到端生产流水线升级计划（v2.1 · Automation Plan）

> **目标**：把 `story_studio` 从当前的“半手动拼装工坊”升级为 **「输入一个（或一批）故事名 → 全自动生剧、按风格配方生角色定妆照、全自动批量生成 6 幕 3D / 定格动画、多角色免费配音 + BGM/SFX 混音 + 自动 QA 质检、导出 9:16 抖音竖屏 / 16:9 横屏 1080P 成品包 → 飞书归档」** 的无人值守短视频生产线。
>
> **总原则**：
> 1. **成本优先 ¥0 / 部（兜底约 ¥0.03）**：LLM 编剧走 **Gemini 免费层优先 → 百炼 Qwen 兜底**；配音已升级 **Gemini TTS 免费优先 → 百炼 `qwen3-tts-flash` 兜底**；动画支持 **Google Flow 3D（Pro 积分）+ 免费 Gemini 定格动画切片（0 积分无限日更）** 双主力；BGM/SFX 与 1080P 渲染全本地 0 元；
> 2. **默认画幅锁定 `9:16 竖屏`（抖音/视频号直发）**：一键全自动生产默认产出 `1080×1920` 竖屏成品，同时保留 `16:9 横屏` 切换开关；
> 3. **断点续传 + 单幕批注热修 + 自动 QA 质检**：基于本仓库 **LangGraph + SQLite Checkpointer** 编排，融合 `lemo-animi`（定格切片 / 拟音音效 / 单幕审片批注）、`OpenMontage`（`-14 LUFS` 响度标准 / 幕间转场 / 黑帧与音画自动质检）与 `cpp-3d-styles`（账号级视觉风格配方卡 Look Recipe）精华设计；
> 4. **抖音发布最后一公里（打包 + 半自动填表双支持）**：既自动整理 4 件套发布文件夹，又提供本机 Chrome CDP 半自动填表助手（自动上传视频、填标题/简介/话题、勾选 AI 声明，停在发布按钮前由人工确认/定时发布，避免风控）。

---

## 一、现状盘点 vs 目标全景

| 环节 | 当前状态 | 升级后目标（本 Plan） |
| :--- | :--- | :--- |
| **1. AI 编剧分镜** | ✅ 已完成（P0）：`StoryDirector`（Gemini 3.5 Flash 优先 → Qwen 兜底 + 磁盘缓存） | 保持并增强：接入 **Style Recipe 风格配方库**，支持批量故事队列与单幕批注精修 |
| **2. 免费多角色配音 + BGM + 抖音文案** | ✅ 已完成（P1 + k12 优化 1）：**Gemini TTS 免费优先 → 百炼兜底** + FFmpeg `sidechaincompress` 闪避混音 + 封面/文案包 | **🆕 A3 增强**：补齐 **Foley 拟音音效（SFX：撞击/翻页/星光）** + 抖音标准 **`-14 LUFS` 响度归一化** + 幕间柔和转场 |
| **3. 风格配方 & 角色定妆照** | ⚠️ 需对话生成或手工导入 | **🆕 A1**：内置 **Style Recipe 配方库**（3D 皮克斯 / 粘土定格 / 水墨剪纸 / 童话水彩）+ 自动调 `GeminiImageProvider` 生主角纯白底定妆照 + Pillow 抠图 + 飞书留档 |
| **4. 6 幕动画生成队列** | ⚠️ 需人工打开浏览器上传参考图并盯守 | **🆕 A2**：插件化 **三引擎 `VideoClipProvider`**：① **Google Flow Chrome CDP 自动队列**（3D 电影级，耗 Pro 积分）；② **免费 Gemini 定格动画切片引擎**（`2×2` 动作格 + Python 切片，**0 积分无限日更**）；③ 可选百炼 Wan / 可灵 API |
| **5. 端到端流水线 + 自动 QA 质检** | ⚠️ 需分步点多个按钮 | **🆕 A3**：**LangGraph 状态机 `StoryPipelineGraph`** + SQLite 断点续传 + **自动 QA 质检节点**（黑帧 `blackdetect` / 静音异常 / 音画对齐检测）+ 单幕重绘 |
| **6. 网页导演台 & 抖音最后一步** | ⚠️ 单故事操作台 | **🆕 A4**：8092 升级为“批量生产导演台”（进度条、**单幕审片批注 → 局部精准重跑**、一键打开成品包、飞书通知、可选抖音创作者后台半自动填表） |

---

## 二、端到端自动化架构图

```mermaid
flowchart TD
    IN["输入：故事名 / 批量列表 + 风格配方（Style Recipe）<br/>如：狐假虎威、曹冲称象｜画幅默认 9:16 抖音竖屏"]

    subgraph LG["A3: LangGraph 断点续传状态机（SQLite Checkpointer）"]
        N1["1. direct_script<br/>Gemini 3.5 Flash 优先 → Qwen 兜底<br/>6 幕剧本 + 角色锚点 + Flow/定格镜头词 + 抖音文案"]
        N2["2. prepare_char_refs（A1）<br/>按 Style Recipe 调 GeminiImageProvider 生成定妆照<br/>Pillow 透明抠图 + 本地 L1 / 飞书 L2"]
        N3["3. generate_video_clips（A2）<br/>VideoClipProvider 三引擎自动队列"]
        N4["4. synthesize_audio<br/>Gemini TTS 免费优先 → 百炼兜底 + L1/L2 缓存"]
        N5["5. export_and_mix<br/>Playwright + FFmpeg 1080P 渲染<br/>BGM 自动闪避 + Foley SFX 音效 + -14 LUFS 响度 + 幕间转场"]
        N6["6. qa_verify（自动质检）<br/>黑帧 blackdetect + 静音检测 + 音画时长对齐校验"]
        N7["7. archive_and_notify（A4）<br/>整理 4 件套发布包 + 飞书归档 + 可选飞书通知"]
    end

    subgraph ENG["A2: 可插拔三引擎动画生成器"]
        E1["引擎 A（3D 主力 · Pro 积分）<br/>ChromeFlowClipProvider (CDP 9222)<br/>自动传参考图 → 提交 6 幕 → 拉取 MP4"]
        E2["引擎 B（0 积分无限日更 · 粘土/剪纸定格）<br/>StopMotionSpriteProvider<br/>免费 Gemini 生 2×2 动作格 → Python 切片成 6fps MP4"]
        E3["引擎 C（可选 · 商业起量）<br/>BailianWan / Kling HTTP API"]
    end

    OUT["标准发布包 publish/&lt;story_id&gt;_9x16/<br/>video.mp4 · cover.jpg · douyin_post.txt · subtitles.srt<br/>→ 一键导入抖音 / 可选 Chrome 半自动填表停在发布前"]

    IN --> N1 --> N2 --> N3
    N3 -.3D 电影风.-> E1
    N3 -.0 积分定格风.-> E2
    N3 -.API 批产.-> E3
    E1 & E2 & E3 --> N4 --> N5 --> N6 --> N7 --> OUT
```

---

## 三、新增与改动文件规划

全部增量收敛在 `src/langgraph_py/story_studio/` 内，不引入重型 Node/Remotion 依赖，继续与 `k12_tutor` 保持零破坏解耦：

```text
src/langgraph_py/story_studio/
├── PLAN_AUTOMATION.md              # 本升级计划（v2.1）
├── styles.py                       # [A1] Style Recipe 风格配方库（皮克斯 3D / 粘土定格 / 水墨剪纸 / 童话水彩）
├── image_providers.py              # [A1] GeminiImageProvider（复用 GEMINI_API_KEY）+ 降级链（百炼 / Mock）
├── video_providers.py              # [A2] VideoClipProvider 抽象层 + ChromeFlowClipProvider (CDP)
│                                   #      + StopMotionSpriteProvider（0 积分 2×2 切片定格）+ BailianWan API + Mock
├── bgm.py                          # [A3 增强] 补齐 Foley SFX 拟音音效合成与混轨 + FFmpeg -14 LUFS 响度标准
├── pipeline.py                     # [A3] LangGraph StoryPipelineGraph（SQLite 断点续传 + QA 质检 + 单幕批注重跑）
├── douyin_helper.py                # [A4] 标准 4 件套发布包整理器 + 可选抖音创作者后台半自动草稿填表（停在发布前）
├── web_app.py                      # [A4] 升级 8092 工作台：一键全自动生产面板、风格选择、单幕审片批注重绘、批量队列
└── tests/
    ├── test_a1_a2_providers.py     # 全离线 Mock 单测：Style Recipe、生图降级、Flow 队列、2×2 定格切片、积分保护
    └── test_a3_a4_pipeline.py      # 全离线 Mock 单测：LangGraph 断点续传、SFX+QA 质检、单幕批注热修、批量队列 API
```

---

## 四、分阶段实施里程碑（A1 → A4）

### 里程碑 A1：视觉风格配方库 + 主角定妆照自动生成（`styles.py` + `image_providers.py`）
* **解决的问题**：确保抖音号几十条视频画风统一高辨识度；新故事（如《狐假虎威》）写完剧本后自动产 1 张主角定妆照，用于锁定 6 幕人物外观完全一致。
* **实现要点**：
  1. 新建 **`styles.py`（Style Recipe 配方库，借鉴 `cpp-3d-styles`）**：内置 4 套锁定光影/材质/镜头参数的配方：
     - `pixar_3d_warm`（默认 · 皮克斯暖光 3D 动画电影风）
     - `clay_stopmotion`（国风手作粘土定格风，抖音爆款辨识度极高）
     - `ink_papercut`（宋代水墨剪纸/皮影绘本风）
     - `fairy_watercolor`（柔和手绘童话水彩风）
  2. 新建 **`image_providers.py`**：复用 `.env` 里的 `GEMINI_API_KEY` 封装 `GeminiImageProvider`（优先 `gemini-3.1-flash-image` / `gemini-2.5-flash-image`，失败自动降级 `BailianImageProvider` 或占位图，绝不阻塞流程）；
  3. 自动调用 `StoryAssetManager.import_character_sprite(..., cutout=True)` 完成透明抠图与飞书备份；已有缓存时 0 秒复用。
* **验收标准**：输入《狐假虎威》+ 风格配方，自动生成主角定妆照并落盘，单测全离线通过。

### 里程碑 A2：三引擎动画自动生成队列（`video_providers.py`）
* **解决的问题**：彻底告别人工传参考图、逐幕粘贴提示词与盯屏导入，并解决 Pro 积分用完后无法继续日更的瓶颈。
* **实现要点**：
  1. 抽象统一 `BaseVideoClipProvider` 接口（`generate_clip(scene, ref_images, aspect_ratio, style_recipe, review_note="") -> Path`），内置 `MockVideoClipProvider` 供全离线单测；
  2. **引擎 A（3D 主力 · Pro 积分）：`ChromeFlowClipProvider`**：
     - 提供一键启动脚本把已登录 Chrome 开启本机调试端口（`--remote-debugging-port=9222`）；
     - 本地 Playwright 通过 `connect_over_cdp` 接管——**不受 MCP 文件沙盒限制**，直接 `set_input_files()` 上传主角定妆照；
     - 自动新建项目 → 选画幅（默认 `9:16` 竖屏 / `16:9` 横屏）与模型（默认 `Omni 1.2 Flash`，12 积分/条，支持切 `Veo 3.1 Lite`）→ 逐幕附带角色图提交 → 轮询提取 `<video>.currentSrc` 下载入库 `clips/`；
     - **防浪费保护**：启动前读取剩余积分；已有对应幕缓存自动跳过；单幕失败最多重试 2 次；
  3. **引擎 B（0 积分无限日更 · 借鉴 `lemo-animi`）：`StopMotionSpriteProvider`**：
     - 无需任何视频模型积分！调用免费 `GeminiImageProvider` 结合主角参考图，为每幕生成 1 张 **`2×2`（4 帧连贯动作）** 高清分格图（粘土/剪纸/3D 定格风）；
     - Python Pillow 自动精确裁切 4 帧 + 轻微随机微抖/Ken Burns 缓推镜头，经 FFmpeg 编码成 6fps 极具手作质感的定格动画 MP4 入库——**单部耗 0 视频积分，可无限批量日更**！
  4. **引擎 C（可选商业起量）：`BailianWanVideoProvider`**：通过 `--video-provider wan` 按需开启。
* **验收标准**：离线单测覆盖 3 引擎接口、2×2 动作格切片转 MP4、失败重试与缓存跳过；真机单条命令跑通 Flow 自动队列或定格队列。

### 里程碑 A3：LangGraph 断点续传流水线 + Foley SFX + 自动 QA 质检（`pipeline.py` + `bgm.py` + `exporter.py`）
* **解决的问题**：将整条链路串成可中断、可单幕批注重跑、出片前自动体检的工业级状态机。
* **实现要点**：
  1. **LangGraph `StoryPipelineGraph` + `SqliteSaver`**（`data/story_studio_assets/pipeline.db`）：串联 `direct_script → prepare_char_refs → generate_video_clips → synthesize_audio → export_and_mix → qa_verify → archive_and_notify`；
  2. **Foley 拟音音效（SFX，借鉴 `lemo-animi`）**：在 `bgm.py` 中新增零版权纯 Python/FFmpeg 合成拟音库（撞击 `thud`、翻页 `page_turn`、魔法星光 `chime`、轻快提示 `pop`），根据分镜 `overlay_actions`（如 `prop_anim`、`title_banner`、`moral_scroll`）自动在对应时间点叠入音轨；
  3. **广播级后处理（借鉴 `OpenMontage`）**：导出时自动执行 FFmpeg **`loudnorm=I=-14:TP=-1.5:LRA=11`**（对齐抖音响度标准）+ 幕间柔和淡入淡出转场；
  4. **自动 QA 质检节点 `qa_verify`（借鉴 `OpenMontage`）**：出片后自动用 FFmpeg 扫描 **黑帧（`blackdetect`）、首帧封面亮度、音频静音异常、音画时长偏差（≤0.3s）**，发现首帧黑屏或异常自动修复或标红告警；
  5. **单幕批注热修**：支持 `resume_story(thread_id, regenerate_scenes=[4], review_notes={4: "动作再夸张一点"})`，仅重跑第 4 幕并秒复用其余 5 幕缓存；
  6. **CLI 一键出片**：
     ```bash
     # 单个故事一键全自动出片（默认 9:16 抖音竖屏 + Flow 3D）
     uv run python -m langgraph_py.story_studio.pipeline --story 狐假虎威 --aspect 9:16

     # 0 积分粘土定格模式无限批量生产
     uv run python -m langgraph_py.story_studio.pipeline --batch "狐假虎威,曹冲称象" --aspect 9:16 --style clay_stopmotion --video-provider stopmotion
     ```
* **验收标准**：离线 Mock 端到端测试覆盖“完整跑通 + 断点恢复 + QA 质检拦截 + 单幕批注重跑 + 批量排队”，0 失败。

### 里程碑 A4：网页全自动导演台 & 抖音发布助手（`web_app.py` + `douyin_helper.py`）
* **解决的问题**：在浏览器 `http://127.0.0.1:8092/` 里可视化发起批量生产、按幕批注修改、一键拿发布包发抖音。
* **实现要点**：
  1. **「🚀 一键全自动生产」控制台**：输入 1 个或多个故事名、选风格配方（3D 皮克斯 / 粘土定格 / 水墨剪纸）、画幅（默认 `9:16`）、引擎（Flow 3D / 0 积分定格）、BGM 氛围，实时显示 7 步进度条与 QA 质检绿灯结果；
  2. **单幕审片批注循环（借鉴 `lemo-animi`）**：每幕卡片下新增「修改意见输入框 + 🔁 仅重绘本幕」按钮，写一句“小狐狸笑得更狡黠一点”即可原地重跑该幕并秒合成新版 MP4；
  3. **标准 4 件套发布包** `data/story_studio_assets/publish/<story_id>_<aspect>/`：`video.mp4`、`cover.jpg`、`douyin_post.txt`、`subtitles.srt`；
  4. **抖音创作者后台半自动填表（`douyin_helper.py`）**：通过本机 Chrome CDP 打开抖音上传页 → 自动上传视频与封面 → 填入标题/简介/标签 → 勾选「内容由 AI 生成」声明 → **停在发布按钮前由你人工确认/定时发布**；
  5. **飞书云盘归档 + 可选 Webhook 通知**：配置 `FEISHU_BOT_WEBHOOK` 后，每部成片质检通过自动推送飞书卡片通知收片。

---

## 五、单部故事全自动生产耗时与成本预估

| 步骤 | 使用引擎 | 预估耗时 | 单部费用（6 幕约 70 秒） |
| :--- | :--- | :---: | :---: |
| 1. AI 编剧 6 幕 + 镜头词 + 抖音文案 | Gemini 3.5 Flash（兜底 Qwen） | ~4 秒 | **¥0**（兜底 ~¥0.01） |
| 2. 主角定妆照 + 透明抠图 | Gemini Image + Pillow | ~6 秒 | **¥0** |
| 3A. 6 幕 3D 动画（模式 A：Flow 3D） | Google Flow (`Omni 1.2 Flash`) | ~5~7 分钟 | **¥0**（耗 72 Pro 积分；月约 14 部） |
| 3B. 6 幕定格动画（模式 B：0 积分定格） | Gemini `2×2` 动作格 + Python 切片 | ~40 秒 | **¥0（0 积分，无限日更！）** |
| 4. 6 幕多角色配音（已落地 ✅） | Gemini TTS 免费优先（兜底百炼） | ~15 秒 | **¥0**（兜底 ~¥0.03） |
| 5. BGM+SFX 混音 + `-14 LUFS` + QA + 1080P 导出 | 本地 Chrome + FFmpeg | ~2.5 分钟 | **¥0** |
| **合计** | **全程无人值守** | **定格 ~3.5 分钟 / Flow ~9 分钟** | **¥0（兜底 ~¥0.03 / 部）** |

---

## 六、已确认的默认配置约定

1. **一键全自动默认画幅**：锁定 **`9:16 竖屏`（`1080×1920`，适配抖音/视频号）**，Web 面板与 CLI 保留 `--aspect 16:9` 随时切换横屏。
2. **双主力 0 元动画引擎并存**：追求电影级流畅表演用 **Flow 3D（默认）**；追求 0 积分高频日更或粘土/剪纸差异化画风一键切 **StopMotion 定格切片**。
3. **抖音发布最后一公里（A4 双模式内置）**：自动产出 4 件套发布目录 + 内置 `douyin_helper.py` Chrome CDP 半自动填表助手（停在发布前人工确认/定时发布）。
4. **配音联动已完成 ✅**：`k12_tutor/tts.py` 已升级为 Gemini TTS 免费优先 → 百炼自动兜底（82/82 测试通过），全链路单部现金成本已压降至 **¥0**。

> 下一步执行顺序：**A1（风格配方库 + 主角定妆照自动生成） → A2（Flow Chrome CDP + 0 积分定格切片三引擎） → A3（LangGraph 断点续传 + SFX + `-14 LUFS` + 自动 QA 质检） → A4（网页审片导演台 & 抖音半自动助手）**。
