# `video_learning` — 独立视频拉片学习库

完全独立于 `doc_chunking` 的新模块，**零改动 `src/langgraph_py/doc_chunking/` 任何一行源码**，通过组合调用 `KnowledgeBaseManager.add_tree()` 完整复用其：
- 三级隔离（独立目录 `data/video_kb_data/` + 独立库 `kb_id="video_learning"`）
- 父子结构卡片（整片总览 `PAGE` ↔ 分镜时间轴 `TABLE` ↔ 单个镜头 `HEADING` ↔ 关键帧 `IMAGE` / 可复用 Prompt `CODE`）
- SHA-256 幂等去重 + SQLite 本地向量缓存 + Milvus Lite / BM25 混合检索

## 目录结构

```
src/langgraph_py/video_learning/
├── schemas.py        # 镜头切分与导演拉片结构化模型
├── scene_splitter.py # 本地 OpenCV + FFmpeg 转场切镜、三联关键帧抽取、主色与响度分析
├── analyzer.py       # 多模态视觉拉片器（DashScope Qwen-VL / Gemini / OpenAI / 离线 local）
├── tree_builder.py   # VideoBreakdown -> doc_chunking.TreeNode & 人工可编辑拉片 Markdown
├── service.py        # VideoLearningKB 总入口与 CLI
└── tests/            # 端到端自测脚本

data/video_kb_data/   # 独立数据目录（自动创建）
├── inbox/            # 把喜欢的参考视频 .mp4/.mov 直接拖到这里
├── keyframes/        # 按视频归档的每个镜头首/中/尾关键帧 & 三联图
├── breakdowns/       # 自动生成的拉片笔记 .md（支持人工微调后再入库）与 .json
├── kb_meta.db        # 独立 SQLite 台账与向量缓存
└── kb_milvus.db      # 独立 Milvus Lite 向量库
```

## 快速上手

### 1. 命令行直接把参考视频入库学习
```bash
# 单条参考视频入库（默认 auto 自动调用已配置的 Qwen-VL / Gemini 视觉模型拉片）
.venv/bin/python -m langgraph_py.video_learning.service \
  --ingest data/video_kb_data/inbox/你的参考视频.mp4 \
  --notes "最喜欢 0:05 一抹暖金光扫过玻璃建筑的质感" \
  --tags "一抹光,现代建筑,高级质感"

# 或者批量把 inbox/ 目录下所有新视频一键增量入库（重复跑 0 费用跳过）
.venv/bin/python -m langgraph_py.video_learning.service --ingest-inbox

# 检索参考镜头、关键帧与可复用 Prompt 配方
.venv/bin/python -m langgraph_py.video_learning.service --search "一抹光 现代建筑 转场"

# 让导演助手结合库里参考片给方案
.venv/bin/python -m langgraph_py.video_learning.service --ask "参考库里最有代入感的开场镜头，怎么设计福州现代建筑一抹光开篇？"
```

### 2. Python 代码调用
```python
from langgraph_py.video_learning import VideoLearningKB

with VideoLearningKB() as vkb:
    out = vkb.ingest_video(
        "data/video_kb_data/inbox/apple_arch_ref.mp4",
        user_notes="最喜欢0:04-0:09的镜头推进和建筑反光细节",
        tags=["苹果风", "现代建筑", "一抹光"],
    )
    print(out.summary())

    hits = vkb.search("建筑反光 推进镜头 一抹光", top_k=3)
    print(hits.to_markdown())
```
