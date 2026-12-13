# `k12_tutor` 智能学伴后续优化实施计划（v2.0 · Optimization Plan）

> **背景**：`k12_tutor` 已完成数学 M1~M5、英语 E1~E5、动画微课 V1~V4 以及 **Gemini 免费层优先 → 阿里云百炼 Qwen 兜底** 的统一 LLM 路由（79/79 单测通过）。
> 本计划整理后续 **三大优化方向（1 / 2 / 3）**，方便按节奏分步实施；其中 **方向 1（三级免费 TTS 升级）** 会自动同步惠及 `story_studio`。

---

## 优化 1：三级 TTS 语音引擎升级（Gemini 免费优先 → 百炼兜底 → macOS 离线兜底）

> **核心收益**：英语单词跟读、多角色课文对话、听写本、数学/英语微课以及 `story_studio` 故事旁白，日常全部走 **Gemini 免费层 ¥0 配音**，且英语地道度与讲故事语气更自然；触发免费层限流（429）或超时自动无感切阿里云百炼，学习与视频导出零中断。

### 1.1 已实测可用的 Gemini TTS 模型（已用当前 `.env` `GEMINI_API_KEY` 验通）
- **主力快模型**：`gemini-3.8-flash-lite-tts`（实测 **3.84s** 直接返回标准 `audio/wav`，中英双语混读自然）
- **备选高品质模型**：`gemini-2.5-flash-preview-tts`（实测 **6.45s** 返回 24kHz 16-bit PCM，补标准 WAV 文件头即可直接复用）

### 1.2 逻辑教学角色 → Gemini 预置音色映射方案
| 逻辑角色 (`voice`) | 适用场景 | Gemini 预置音色 | 百炼兜底音色 (`qwen3-tts-flash`) |
| :--- | :--- | :---: | :---: |
| `teacher_bilingual` | 双语老师讲课 / 绘本姐姐旁白 | `Kore`（温柔清晰女声） | `Cherry` |
| `kid_girl` | Sarah / Chen Jie / 小女孩角色 | `Aoede`（清甜活泼女声） | `Serena` |
| `kid_boy` | Mike / Wu Binbin / 农夫 / 小男孩 | `Puck`（阳光活泼男声） | `Ethan` |
| `narrator_us` | 标准美式英语朗读 / 听写 | `Zephyr`（自然清晰女声） | `Jennifer` |
| `narrator_uk` | 沉稳男声 / 古文长辈旁白 | `Fenrir`（沉稳清晰男声） | `Ryan` |

### 1.3 实施清单（改动集中在 `src/langgraph_py/k12_tutor/tts.py`）
1. 新增 **`GeminiTTSProvider(BaseTTSProvider)`**：
   - 调用 `generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`（`responseModalities: ["AUDIO"]`）；
   - 按 `rate` 自动注入自然语言语气指令（如 `rate <= 0.8` 时加 *"Speak slowly, clearly and articulately for primary school students"*，`rate >= 1.15` 时轻快朗读）；
   - 自动识别返回 `audio/wav` 或 `audio/L16;codec=pcm;rate=24000` 并统一标准化为 24kHz WAV 字节；
2. 新增 **`FallbackTTSProvider(BaseTTSProvider)`**：
   - 默认路由顺序：**`GeminiTTSProvider`（¥0） → `DashScopeCosyVoiceTTS`（~¥0.03/部） → `MacOSSayFallbackTTS`（离线）**；
   - 记录 `last_used_provider`、`fallback_count`、`last_error`，在 Web 端顶部状态胶囊与 `/api/audio/stats` 透明展示；
3. 升级 **`build_default_tts()`**：
   - 检测 `.env` 中的 `GEMINI_API_KEY` 与 `DASHSCOPE_API_KEY`，自动装配主备 TTS 链路（可通过 `K12_TTS_PRIMARY=gemini|bailian` 一键切换优先顺序）；
   - 保留原有 **L1 本地磁盘 + L2 飞书云盘永久缓存**：任何句子首次合成后永久复用，彻底省掉重复调用配额；
4. **验收测试**：补充 `test_e6_gemini_tts_fallback.py`（全离线 Mock：验证 WAV/PCM 封装、Gemini 优先命中、429 自动降级百炼、L1/L2 缓存不重复请求）。

---

## 优化 2：统一 LLM 智能分级路由与额度观测（`k12_tutor/llm.py` + `web_app.py`）

> **当前进展**：已完成 `FallbackK12LLM` 底座（`gemini-3.5-flash-lite` / `gemini-3.5-flash` 优先 → `qwen-turbo` / `qwen-plus` 兜底 → `openai` 兜底）及 `reasoning_effort="low"` 提速（响应从 60s 降至 1~4s）。

### 后续精细化优化清单
1. **按教学场景精准分层（兼顾速度与批改精度）**：
   - `ModelTier.FAST`（`gemini-3.5-flash-lite`，~1.3s）：意图识别、三阶脚手架轻提示、鼓励语、单词拼写纠错；
   - `ModelTier.STRONG`（`gemini-3.5-flash`，~3.9s）：数学应用题 4 步 Rubric 精细判分、小学英语短文批改、知识点四维深度拓展；
2. **冷却熔断器（Cooldown Circuit Breaker）**：
   - 当 Gemini 触发 `429 RESOURCE_EXHAUSTED` 时，自动进入短冷却窗口（如 60 秒内直接走百炼 Qwen，不再每次请求都等一次 429 报错再兜底），冷却结束后自动恢复探测 Gemini；
3. **Web 状态观测卡片（`/api/llm/stats`）**：
   - 在 `k12_tutor` 页面右上角显示今日 Gemini / Qwen 调用次数、降级次数与平均耗时，方便家长/开发者掌握免费额度消耗情况。

---

## 优化 3：教学体验与家长陪伴高价值扩展（按需迭代）

1. **拍照批改纸质试卷 / 作业本（复用免费 Gemini 视觉多模态）**：
   - 在「📝 在线交卷批改」页签新增“上传作业/试卷照片”入口；
   - 调用 `gemini-3.5-flash` 多模态直接识别题目与手写答案 → 自动转成标准 `ExamPaper` → 送入现有 **SymPy 确定性数学验算 + 英语拼写/语法校验 + 教材出处定位 + 错题入库** 闭环（彻底免手工打字录题）。
2. **小学英语口语跟读实时打分（复用 Gemini 音频多模态）**：
   - 网页端支持按住麦克风跟读单词/课文句子，把录音发给 `gemini-3.5-flash` 音频理解接口，返回发音准确度、重音/连读提醒与鼓励评语，写入学情档案。
3. **家长每周学习复盘推送（飞书定时通知）**：
   - 汇总本周错题消灭率、艾宾浩斯到期复习单词、薄弱知识点拓扑建议，生成 1 张「家长 3 分钟抽查清单」，自动同步飞书云文档或推送飞书群机器人。
4. **动画微课剧场体验统一升级**：
   - `k12_tutor/video/` 的数学/英语动画微课自动享受优化 1 的免费 Gemini 双语配音，并补充柔和学习轻音乐 BGM 选项（复用 `story_studio/bgm.py` 自动闪避能力）。

---

## 推荐实施优先级

| 顺序 | 模块 | 预计工作量 | 价值 |
| :---: | :--- | :---: | :--- |
| **第 1 步** | **优化 1：Gemini TTS 免费优先 → 百炼兜底** | 1 轮（短平快） | `k12_tutor` + `story_studio` 双项目同时降为 ¥0 配音，英语发音更地道 |
| **第 2 步** | **优化 2：429 冷却熔断 + LLM/TTS 用量看板** | 0.5 轮 | 限流时零卡顿，额度透明可控 |
| **第 3 步** | **优化 3.1：拍照自动批改纸质作业（Gemini 视觉 + SymPy）** | 1~2 轮 | 对真实辅导孩子写作业最刚需的杀手级功能 |
| **第 4 步** | **优化 3.2~3.4：英语口语跟读打分 + 飞书周报** | 按需迭代 | 形成“听、说、读、写、练、复盘”完整学习闭环 |
