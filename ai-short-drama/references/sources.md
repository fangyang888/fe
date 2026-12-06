# 资料来源与工具核对

## 调研依据

- X 搜索结果中的工作流帖按编剧、资产、分镜、生成与剪辑等用途介绍公开项目，适合作为项目线索。平台能力、效果和自动化范围以项目仓库和实测为准。 [X 工作流帖子](https://x.com/shanyanggm/status/2121844308127240499)
- ZenStory 的公开项目展示了小说分析、分集剧本、视觉设定、按镜提示词、剪辑和审查如何衔接。以其公开样片与说明核对各阶段的产物。 [ZenStory drama-skills](https://github.com/zenstory-ai/drama-skills)
- 这个 Codex Skill 示例将镜头提示词、素材生成记录、成片质检及发布包纳入同一流程，可用于对照交付项目。 [codex-short-drama-pipeline-skill](https://github.com/ouyangevan/codex-short-drama-pipeline-skill)

## 分镜与任务扩写时查到的资料

- 在 X 搜索「短剧 skill 分镜」后，核对了作者关于角色、大纲、场景、剧本和分镜的帖子，以及仓库中的开场站位说明。文档据此把「每场谁在哪」放到分镜之前，并给连续场次保留可复用的站位记录。 [作者 X 帖子](https://x.com/eternityspring/status/2088251902094135360) · [shuohao-skills 中文说明](https://github.com/eternityspring/shuohao-skills/blob/main/README.zh.md)
- 连续性分镜项目展示了多人对话里的站位、视线、道具、画外声和反应镜处理。文档把这些检查写入逐镜卡和同场对切。 [AI 连续性分镜提示词 Skill](https://github.com/wanghaho/ai-storyboard-skill/blob/main/README.md)
- ZenStory 的分镜和剪辑说明提供了关键帧、成片时间、真实素材和字幕剪辑之间的交接例子。三种时间口径、任务状态、费用示例和 45 秒剧本是本 Skill 为制片使用整理的具体方案。 [分镜 Skill](https://github.com/zenstory-ai/drama-skills/blob/main/skills/short-drama-storyboard/SKILL.md) · [剪辑 Skill](https://github.com/zenstory-ai/drama-skills/blob/main/skills/short-drama-edit/SKILL.md)

## 人物、事件和表演扩写时查到的资料

- 公开的短剧镜头制作说明把情绪戏落到触发、可见反应和行动，并提醒对白要按表演节奏安排。本文据此细化表演卡、听者反应和分镜的景别选择。 [ZenStory 镜头制作说明](https://github.com/zenstory-ai/drama-skills/blob/main/skills/short-drama-storyboard/references/production-shot-grammar.md)
- 分镜审查资料强调问题应指向具体位置和证据，检查关键手部动作与表情有没有被遮挡。本文将这一做法写进表演返修与成片验收。人物卡、转折卡和试播案例为本 Skill 的具体设计。 [ZenStory 分镜审查](https://github.com/zenstory-ai/drama-skills/blob/main/skills/short-drama-storyboard/references/review-and-fixtures.md)

## 按需求选工具

| 环节 | 优先核对的能力 | 参考 |
| --- | --- | --- |
| 编剧和分镜 | 能否保留原始对白、按镜号输出，并基于反馈修改单场或单镜。 | [ZenStory drama-skills](https://github.com/zenstory-ai/drama-skills) |
| 生图与视频 | 确认特定模型、界面和账号是否支持参考图、首帧或尾帧、目标画幅、镜头时长、输出权限，再拿代表镜头实测。 | [Google Flow 官方入门与支持功能](https://support.google.com/flow/answer/16353333) |
| 配音和口型 | 检查目标语言、情绪控制、可用声线、实际对齐质量、声音导出与使用授权。用一条正式对白试读。 | 以选定工具的官方说明和实测为准。 |
| 剪辑与导出 | 用剪辑工具试听、精修、看时间线。FFprobe 可读出容器、时长、轨道及编码信息，用于文件交付核对。 | [FFprobe 官方文档](https://ffmpeg.org/ffprobe.html) |
| 发布 | 查看目标平台当前的画幅、字幕安全区、AI 内容标识和上传要求。 | 以目标平台当前的创作后台或规则页为准。 |

核对导出文件的示例命令

```bash
ffprobe -v error -show_entries \
  format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate,sample_rate,channels \
  -of json "EP01-final.mp4"
```

文件探测校验技术参数。叙事、表演和音画同步仍需通过播放检查。
