# `story_studio` — AI 绘本角色与语文故事动画工坊实施计划

> **定位**：独立于 `k12_tutor` 的全新子项目目录 `src/langgraph_py/story_studio/`，专为 **语文成语寓言（《守株待兔》《狐假虎威》《刻舟求剑》）、经典童话（《灰姑娘》《小红帽》）、古诗绘本** 打造：
> **「对话内免费生图/本地导入 + 本地 L1 / 飞书云盘 L2 持久化资产库 + 本地自动去白底透明抠图 + 2.5D 绘本动态舞台 + 百炼几分钱多音色配音 + 一键导出 1080P MP4」**。
>
> **极低成本核心策略**：
> - **生图费用 ¥0**：直接在对话中生成生动角色立绘与绘本背景，一键导入 `data/story_studio_assets/` 并同步备份至 **飞书免费 100GB 云盘**（换电脑/重装也不丢）；
> - **配音仅几分钱/部**：复用 `k12_tutor.tts`（百炼 `qwen3-tts-flash` + L1/L2 音频缓存）；
> - **百炼生图 API 作为可选插件**：默认关闭，仅在将来需要无人值守批量自动化生成新故事时按需开启。

---

## 一、美术资产来源与三级托管架构（0 元生图 + 飞书防丢）

支持 **3 种资产来源无缝共存**，按优先级自动查找：

| 优先级 | 来源 | 费用 | 适用场景 |
| :---: | :--- | :---: | :--- |
| **L1（主力）** | **本地资产库** `data/story_studio_assets/`（由对话内置生图直接生成导入，或你手工放入） | **¥0** | 毫秒级加载、断网也能播与导 MP4、单张不满意随时原地替换 |
| **L2（云端防丢）** | **飞书云盘同步**（`FEISHU_STORY_FOLDER_TOKEN`） | **¥0**（免费 100GB） | 永久云端留档；换设备时本地缺失自动从飞书云盘拉取回填 |
| **可选插件** | **阿里云百炼 API**（`qwen-image-3.0` / `wan2.7-image` / `wan2.7-image-pro`） | 约 ¥0.18~0.50/张 | 默认关闭；仅在将来需要全自动批量日更新故事时按需开启 |

> **飞书云盘同步小贴士**：
> - **云端拉取（下载）**：你的飞书应用已验证可正常列出并读取文件夹，因此把图放进飞书云盘后，代码可全自动拉取到本地 L1 缓存；
> - **自动上传（备份）**：在飞书云盘中把目标文件夹的「可编辑」协作者权限授给你的飞书应用即可一键自动上传；若暂未授权，也可以把本地生成的图片直接拖进飞书云盘，同样实现云端备份与跨设备自动拉取，**上传失败绝不阻塞本地创作**。

> **单部完整故事实际成本**（以《守株待兔》或《灰姑娘》6~8 幕为例）：
> - 角色立绘 + 表情/换装图 + 绘本背景图（对话内生成导入 + 飞书留档）：**¥0**；
> - 百炼多角色配音（`qwen3-tts-flash`）：约 **¥0.03 ~ ¥0.05 / 部**；
> - 本地 Playwright + FFmpeg 导出 1080P MP4：**¥0**。

---

## 二、如何让 AI 生成的“生动人物图”真正动起来？（核心魔法）

纯图片放 PPT 太呆板，纯 AI 视频（如 S2V/I2V）按秒烧钱且字会糊。我们采用 **「AI 高精美术资产 + 2.5D 纸偶骨骼/口型引擎」** 混合管线：

```mermaid
flowchart TD
    PROMPT["故事设定 StorySpec<br/>题材：守株待兔 / 灰姑娘<br/>画风：国风水墨绘本 / 柔和童话水彩"]

    subgraph IMG["S2: image_gen.py（百炼最新图像模型 + 本地/飞书缓存）"]
        CHAR_BASE["1. 生成主角纯白底定妆照<br/>(wan2.7-image)"]
        CHAR_VAR["2. 传入定妆照做一致性编辑<br/>生成 开心/惊讶/沮丧/换装 变体<br/>(wan2.7-image-pro)"]
        MATTING["3. 本地纯 Python 自动去白底抠图<br/>输出带 Alpha 透明通道 PNG 角色立绘"]
        BG_GEN["4. 生成 16:9 / 9:16 绘本场景背景<br/>(qwen-image-3.0)"]
    end

    SCRIPT["S1: storyboard.py<br/>故事分镜 + 多角色台词 + 生字田字格 + 成语/寓意卷轴"]
    TTS["复用 k12_tutor.tts<br/>百炼多角色配音 + 30fps RMS 音量口型包络"]

    subgraph STAGE["S3: stage.html（2.5D 绘本动态舞台引擎）"]
        KB["背景层：Ken Burns 电影级缓推/平移镜头 + 落叶/星光粒子"]
        SPRITE["角色层：透明 PNG 生动立绘 + 呼吸起伏 + 说话微晃/聚焦放大<br/>+ 音量驱动口型动画 / 多表情切帧 + 魔法换装闪光转场"]
        CN_EDU["语文教学浮层：田字格生字卡 + 古风卷轴原文 + 故事寓意弹窗"]
    end

    OUT1["出口 A：独立 Web 绘本剧场（交互看故事 + 课中提问）"]
    OUT2["出口 B：复用 exporter 导出 1080P MP4 + SRT 字幕"]

    PROMPT --> CHAR_BASE --> CHAR_VAR --> MATTING
    PROMPT --> BG_GEN
    PROMPT --> SCRIPT --> TTS
    MATTING & BG_GEN & TTS --> STAGE
    STAGE --> OUT1 & OUT2
```

### 关键细节设计（防坑保障）
1. **自动去底变透明立绘**：生成角色时在 Prompt 中固定要求 *“纯白无阴影背景、完整站姿、居中无裁切”*，生成后通过 Pillow 边缘泛洪算法 + 柔化羽化（anti-aliasing）自动抠出透明背景 PNG，**0 额外云端抠图费**，完美融入任意水墨/城堡背景；
2. **角色一致性锁定**：每个角色先生成 1 张 `anchor.png`（定妆锚点图），后续生成 `happy.png` / `surprised.png` / `sad.png` / `gown.png`（如灰姑娘魔法换装）全部把 `anchor.png` 经 Base64 传给百炼多模态编辑接口，确保从头到尾是**同一个人**；
3. **离线 0 费用调试模式**：内置 `MockImageProvider`（自动生成带标签的精美占位 SVG/PNG 绘本图），未开启 `--use-image-ai` 时所有测试与页面调试 **0 元秒跑**；确认剧本满意后再一键生成真机高清美术图！

---

## 三、全新独立目录结构设计

在 `src/langgraph_py/` 下新建完全独立的 `story_studio/` 包，资产统一落在 `data/story_studio_assets/`：

```text
src/langgraph_py/story_studio/
├── PLAN_STORY_STUDIO.md        # 本实施计划文档
├── __init__.py                 # 对外统一导出
├── schemas.py                  # S1: 故事剧本、角色表、表情立绘、语文卡片（田字格/成语/卷轴）模型
├── assets.py                   # S2: 资产托管与抠图中心（本地 L1 + 飞书云盘 L2 双向同步 + Pillow 自动去白底透明抠图
│                               #     + 可选百炼生图插件接口 + 离线 Mock 占位图）
├── presets/                    # S1/S2: 首批示范题材剧本库（后续可无限扩充或由 LLM 动态创作）
│   ├── __init__.py
│   ├── shou_zhu_dai_tu.py      # 示范 1：《守株待兔》（国风水墨寓言 · 农夫/小兔 + 田字格生字 + 韩非子卷轴）
│   └── cinderella.py           # 示范 2：《灰姑娘》（水彩童话 · 灰姑娘换装/仙女教母/王子 + 午夜时钟 + 好词卡）
├── storyboard.py               # S1: 故事剧本编译器（支持预设 & 任意新故事 LLM 生成 + 复用 k12_tutor.tts 绑音）
├── stage.html                  # S3: 2.5D 绘本动画剧场（Ken Burns 镜头 + 透明立绘呼吸/说话聚焦/换装特效
│                               #     + 田字格生字卡/古风卷轴 + ?export=1 确定性导出钩子）
├── exporter.py                 # S4: 复用 Playwright + FFmpeg 一键导出 1080P MP4（横屏/竖屏）与 SRT
├── web_app.py                  # S4: 独立轻量化绘本工坊 Web（port 8092，支持预览、一键生图、替换单张图、导出）
└── tests/
    ├── test_s1_story_schemas.py
    ├── test_s2_image_gen_and_matting.py
    └── test_s3_s4_stage_and_web.py

data/story_studio_assets/       # 持久化美术与成片缓存（不进 Git，可选备份飞书云盘）
├── characters/<story_id>/      # 主角 anchor.png + 各表情透明立绘 *_cutout.png
├── backgrounds/<story_id>/     # 各场景高精绘本背景图 .png
└── videos/                     # 导出的 1080P MP4 与 SRT
```

---

## 四、分里程碑实施计划（S1 → S4）

### 里程碑 S1（故事剧本底座 + 首批 2 部语文示范剧本）
- 创建 `schemas.py`、`storyboard.py`、`presets/shou_zhu_dai_tu.py`、`presets/cinderella.py`；
- 完整设计两部示范故事的 **角色设定 + 画风 Prompt + 6~8 幕分镜台词 + 生字田字格（如 株/待/耕/释）+ 成语寓意/好词好句卡 + 课中互动提问**；
- 支持复用 `k12_tutor.tts` 绑定多角色配音与 30fps 口型包络；
- 验收：`test_s1_story_schemas.py` 全离线 0 费用通过。

### 里程碑 S2（资产库托管 + 飞书云盘 L2 同步 + 本地自动透明抠图）
- 创建 `assets.py`：
  - **统一资产解析器（`StoryAssetManager`）**：按 `asset_id` 优先命中本地 L1（`data/story_studio_assets/`），本地缺失时自动从飞书云盘 L2 拉取；导入新图片时自动执行去白底透明抠图并尝试异步备份到飞书云盘；
  - **纯 Python（Pillow）边缘白底透明抠图 + 柔化羽化** `remove_white_background()`：把对话里生成的纯白底角色图自动抠成边缘顺滑的透明 PNG 立绘（支持批处理命令行一键导入 + 抠图 + 同步飞书）；
  - **可选生图插件**：内置 `MockImageProvider`（0 费用测试）与可选 `BailianImageProvider`（默认不调用，显式开启 `--use-image-ai` 时才调用）；
- 验收：`test_s2_assets_and_matting.py` 全离线通过（验证透明抠图、L1 本地读取、L2 飞书拉取与上传容错）。

### 里程碑 S3（2.5D 绘本动态剧场 `stage.html`）
- 创建自包含前端舞台 `story_studio/stage.html`：
  - **支持真实 PNG 透明立绘 + 绘本高清背景**（无真图时优雅降级显示内置卡通占位立绘）；
  - **电影感动效**：背景 Ken Burns 慢速推拉/平移、前景环境粒子（水墨落叶 / 魔法星光 / 飘雪）、角色自然呼吸浮动 + 说话者聚焦微放大 + 音量驱动微动/表情切换 + 魔法闪光换装转场；
  - **语文教学专属组件**：田字格生字卡（带拼音/部首/组词）、古风卷轴原文/寓意展开、故事对话气泡、课中互动暂停答题；
  - 完整保留 `?export=1` 与 `window.__loadStoryboard` / `window.__seekToMs(ms)` 确定性接口。

### 里程碑 S4（独立绘本工坊 Web + MP4 导出器）
- 创建 `story_studio/web_app.py`（独立端口如 `8092`，不干扰 `k12_tutor` 的 `8090`）与 `story_studio/exporter.py`：
  - 可在网页上预览故事动画、查看每个角色的生成素材、**单独点击重绘某一张角色/背景图**（不用整部重画）、自由输入新故事标题（如《狐假虎威》《卖火柴的小女孩》）让 LLM 一键编剧出分镜、并按需导出 1080P 横/竖屏 MP4。

---

## 五、环境变量配置（复用现有 `.env`，零额外费用）

```env
# 复用你已有的百炼 Key（配音约 3~5 分钱/部；图像 API 默认关闭不扣费）
DASHSCOPE_API_KEY=sk-...

# 飞书云盘故事图片文件夹 Token（不填则可复用 FEISHU_AUDIO_FOLDER_TOKEN 或纯本地模式）
FEISHU_STORY_FOLDER_TOKEN=

# 可选：仅当你显式启用自动化生图 API 时生效
STORY_IMAGE_BG_MODEL=qwen-image-3.0
STORY_IMAGE_CHAR_MODEL=wan2.7-image
STORY_IMAGE_EDIT_MODEL=wan2.7-image-pro
```

---

## 六、推进建议

1. **先评审本 `PLAN_STORY_STUDIO.md`**：确认目录名（`story_studio`）、默认模型选择（百炼 `qwen-image-3.0` + `wan2.7-image` / `wan2.7-image-pro`）和首批两部示范题材（《守株待兔》+《灰姑娘》）；
2. **可选先看“视觉样图效果”**：如果你希望在写代码前，我也可以先用内置生图能力给你现场生成 2 张示范角色/场景概念图看看画风合不合心意；
3. 确认后按 **S1 → S2 → S3 → S4** 稳步落地，默认全程 0 费用离线单测，真机生图与 MP4 导出都由你手动触发确认后再执行。
