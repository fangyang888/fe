"""将 `VideoBreakdown` 转换为两份完全对齐的产物：
1. `doc_chunking.TreeNode` —— 直接喂给 `KnowledgeBaseManager.add_tree()`，100% 复用父子卡片、`ImageChunker`、`TableChunker`、`CodeChunker` 与 Milvus 混合检索；
2. 人工可读可编辑的拉片笔记 Markdown（含本地关键帧图路径与 Prompt 代码块），方便你随时手动补充批注并重新入库。
"""

from __future__ import annotations

from pathlib import Path

from langgraph_py.doc_chunking import NodeType, TreeNode

from .schemas import ShotAnalysis, ShotSegment, VideoBreakdown


def _shot_body_text(shot: ShotSegment, analysis: ShotAnalysis) -> str:
    lines = [
        f"- **时间段**：`{shot.timecode}`（时长 `{shot.duration_sec:.2f}s`）",
        f"- **景别与运镜**：{analysis.shot_scale} ｜ {analysis.camera_motion}",
        f"- **光影与特效（如一抹光/光斑）**：{analysis.lighting_and_vfx}",
        f"- **建筑与材质精装细节**：{analysis.architecture_and_material}",
        f"- **入场/出场转场**：`{analysis.transition_in}` → `{analysis.transition_out}`",
        f"- **边介绍边展示（文字/HUD动效）**：{analysis.hud_and_typography}",
        f"- **声音与节奏卡点**：{analysis.audio_and_rhythm}（动态度 `{shot.motion_score}/10` ｜ 响度 `{shot.audio_rms_db} dB`）",
        f"- **核心代入感秘诀**：{analysis.immersion_secret}",
    ]
    if analysis.style_tags:
        lines.append(f"- **风格标签**：{' / '.join(analysis.style_tags)}")
    if shot.dominant_colors:
        lines.append(f"- **画面主色调**：`{', '.join(shot.dominant_colors)}`")
    return "\n".join(lines)


def build_video_tree(breakdown: VideoBreakdown) -> TreeNode:
    """将整条视频拉片结果构建为标准 `doc_chunking.TreeNode`（0 侵入复用 doc_chunking 全链路）。

    层级结构：
    PAGE（整条参考视频总览）
     ├─ PARAGRAPH（全局风格 / 节奏 / 音画基调 / 用户批注 / 核心技法总结）
     ├─ TABLE（全片拉片分镜时间轴总表 -> 走 TableChunker）
     └─ HEADING（Shot 01 / Shot 02 ... 逐镜头深度拆解）
         ├─ PARAGRAPH（景别运镜、光影特效、精装材质细节、转场、HUD动效、代入感秘诀）
         ├─ IMAGE（镜头三联关键帧 / 高光中帧 -> 走 ImageChunker，带本地图片 url 方便召回原图）
         └─ CODE（反向提炼的可复用 Veo / 生图 Prompt 配方 -> 走 CodeChunker）
    """
    seq = 0

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"{breakdown.video_id}_n{seq:04d}"

    children: list[TreeNode] = []

    # 1. 全片导演总览段落
    overview_lines = [
        f"参考视频文件：`{breakdown.meta.file_name}`（`{breakdown.meta.width}x{breakdown.meta.height}` @ `{breakdown.meta.fps}fps`，总长 `{breakdown.meta.duration_sec:.2f}s`，共 `{len(breakdown.shots)}` 个镜头）。",
        f"全片整体风格：{breakdown.overall_style}",
        f"剪辑与节奏规律：{breakdown.pacing_summary}",
        f"声音与配乐气质：{breakdown.audio_style}",
    ]
    if breakdown.user_notes:
        overview_lines.append(f"用户重点批注与喜爱点：{breakdown.user_notes}")
    if breakdown.key_takeaways:
        overview_lines.append("核心可复刻技法：\n" + "\n".join(f"- {t}" for t in breakdown.key_takeaways))
    if breakdown.tags:
        overview_lines.append(f"全局检索标签：{' / '.join(breakdown.tags)}")

    children.append(
        TreeNode(
            node_id=next_id(),
            node_type=NodeType.PARAGRAPH,
            text="\n".join(overview_lines),
        )
    )

    # 2. 全片分镜时间轴总表（NodeType.TABLE -> TableChunker）
    by_idx = breakdown.analysis_by_index()
    headers = ["镜头", "时间段", "时长(s)", "镜头主题", "运镜", "转场/光效亮点", "动态度"]
    rows: list[list[str]] = []
    md_table_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for shot in breakdown.shots:
        ana = by_idx.get(shot.shot_index) or ShotAnalysis(shot_index=shot.shot_index)
        row = [
            f"Shot {shot.shot_index:02d}",
            shot.timecode,
            f"{shot.duration_sec:.2f}",
            ana.title.replace("|", "/"),
            ana.camera_motion.replace("|", "/")[:36],
            f"{ana.transition_in} / {ana.lighting_and_vfx}".replace("|", "/")[:42],
            f"{shot.motion_score:.1f}",
        ]
        rows.append(row)
        md_table_lines.append("| " + " | ".join(row) + " |")

    children.append(
        TreeNode(
            node_id=next_id(),
            node_type=NodeType.TABLE,
            text="\n".join(md_table_lines),
            raw_meta={"headers": headers, "rows": rows, "video_id": breakdown.video_id},
        )
    )

    # 3. 逐镜头 H2 节点 + IMAGE 关键帧 + CODE 可复用 Prompt 配方
    for shot in breakdown.shots:
        ana = by_idx.get(shot.shot_index) or ShotAnalysis(shot_index=shot.shot_index)
        shot_children: list[TreeNode] = [
            TreeNode(
                node_id=next_id(),
                node_type=NodeType.PARAGRAPH,
                text=_shot_body_text(shot, ana),
            )
        ]

        # 绑定三联关键帧 / 中帧到 ImageChunker，检索命中文字即可直接召回对应截图路径！
        img_url = shot.contact_strip or shot.keyframe_mid
        if img_url:
            img_desc = (
                f"【{breakdown.title} · Shot {shot.shot_index:02d} ({shot.timecode}) 关键帧】"
                f"{ana.title}。景别：{ana.shot_scale}；运镜：{ana.camera_motion}；"
                f"光影特效：{ana.lighting_and_vfx}；材质细节：{ana.architecture_and_material}；"
                f"代入感亮点：{ana.immersion_secret}。"
            )
            shot_children.append(
                TreeNode(
                    node_id=next_id(),
                    node_type=NodeType.IMAGE,
                    text=img_desc,
                    raw_meta={
                        "image_id": f"{breakdown.video_id}_shot_{shot.shot_index:02d}",
                        "url": img_url,
                        "keyframe_start": shot.keyframe_start,
                        "keyframe_mid": shot.keyframe_mid,
                        "keyframe_end": shot.keyframe_end,
                        "timecode": shot.timecode,
                        "video_path": breakdown.meta.video_path,
                    },
                )
            )

        # 绑定反向提炼的可复用 Veo/生图 Prompt 骨架到 CodeChunker！
        if ana.reusable_prompt.strip():
            recipe_block = (
                f"# Reusable Prompt Recipe · {breakdown.title} · Shot {shot.shot_index:02d} ({shot.timecode})\n"
                f"# Camera: {ana.camera_motion}\n"
                f"# Lighting/VFX: {ana.lighting_and_vfx}\n"
                f"# Transition: {ana.transition_in} -> {ana.transition_out}\n\n"
                f"{ana.reusable_prompt.strip()}"
            )
            shot_children.append(
                TreeNode(
                    node_id=next_id(),
                    node_type=NodeType.CODE,
                    text=recipe_block,
                    raw_meta={"language": "prompt", "shot_index": shot.shot_index, "timecode": shot.timecode},
                )
            )

        children.append(
            TreeNode(
                node_id=next_id(),
                node_type=NodeType.HEADING,
                title=f"Shot {shot.shot_index:02d} ({shot.timecode}) · {ana.title}",
                level=2,
                raw_meta={
                    "video_id": breakdown.video_id,
                    "video_path": breakdown.meta.video_path,
                    "shot_index": shot.shot_index,
                    "start_sec": shot.start_sec,
                    "end_sec": shot.end_sec,
                    "duration_sec": shot.duration_sec,
                    "motion_score": shot.motion_score,
                    "audio_rms_db": shot.audio_rms_db,
                    "dominant_colors": shot.dominant_colors,
                    "style_tags": ana.style_tags,
                },
                children=shot_children,
            )
        )

    return TreeNode(
        node_id=next_id(),
        node_type=NodeType.PAGE,
        title=f"视频拉片 · {breakdown.title}",
        level=0,
        raw_meta={
            "video_id": breakdown.video_id,
            "video_path": breakdown.meta.video_path,
            "file_sha256": breakdown.meta.file_sha256,
            "duration_sec": breakdown.meta.duration_sec,
            "resolution": f"{breakdown.meta.width}x{breakdown.meta.height}",
            "fps": breakdown.meta.fps,
            "dominant_colors": breakdown.meta.dominant_colors,
            "tags": breakdown.tags,
            "analyzer_name": breakdown.analyzer_name,
        },
        children=children,
    )


def render_breakdown_markdown(breakdown: VideoBreakdown) -> str:
    """渲染一份清晰美观、可直接用编辑器人工二次修改批注的拉片笔记 Markdown。"""
    by_idx = breakdown.analysis_by_index()
    lines: list[str] = [
        f"# 视频拉片 · {breakdown.title}",
        "",
        f"- **原始视频**：`{breakdown.meta.video_path}`",
        f"- **规格参数**：`{breakdown.meta.width}×{breakdown.meta.height}` · `{breakdown.meta.fps}fps` · `{breakdown.meta.duration_sec:.2f}s` · 分析器：`{breakdown.analyzer_name}`",
        f"- **全局主色调**：`{', '.join(breakdown.meta.dominant_colors)}`",
        f"- **风格标签**：{' / '.join(f'`{t}`' for t in breakdown.tags) if breakdown.tags else '无'}",
    ]
    if breakdown.user_notes:
        lines.append(f"- **用户重点批注**：{breakdown.user_notes}")

    lines.extend([
        "",
        "## 全片导演总览",
        "",
        f"**整体视觉风格**：{breakdown.overall_style}",
        "",
        f"**剪辑与节奏曲线**：{breakdown.pacing_summary}",
        "",
        f"**声音与配乐风格**：{breakdown.audio_style}",
        "",
    ])
    if breakdown.key_takeaways:
        lines.append("**最值得复刻的核心技法**：")
        for item in breakdown.key_takeaways:
            lines.append(f"- {item}")
        lines.append("")

    # 分镜时间轴总表
    lines.extend([
        "## 分镜时间轴总表",
        "",
        "| 镜头 | 时间段 | 时长(s) | 镜头主题 | 运镜方式 | 光影与转场亮点 | 动态度 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])
    for shot in breakdown.shots:
        ana = by_idx.get(shot.shot_index) or ShotAnalysis(shot_index=shot.shot_index)
        lines.append(
            f"| Shot {shot.shot_index:02d} | `{shot.timecode}` | {shot.duration_sec:.2f} | "
            f"{ana.title.replace('|', '/')} | {ana.camera_motion.replace('|', '/')} | "
            f"{(ana.transition_in + ' / ' + ana.lighting_and_vfx).replace('|', '/')} | {shot.motion_score:.1f} |"
        )
    lines.append("")

    # 逐镜头详细拉片卡片
    for shot in breakdown.shots:
        ana = by_idx.get(shot.shot_index) or ShotAnalysis(shot_index=shot.shot_index)
        lines.extend([
            f"## Shot {shot.shot_index:02d} ({shot.timecode}) · {ana.title}",
            "",
            _shot_body_text(shot, ana),
            "",
        ])
        img_url = shot.contact_strip or shot.keyframe_mid
        if img_url:
            lines.append(f"![Shot {shot.shot_index:02d} 关键帧]({img_url})")
            lines.append("")
        if ana.reusable_prompt.strip():
            lines.extend([
                "```prompt",
                ana.reusable_prompt.strip(),
                "```",
                "",
            ])

    return "\n".join(lines).strip() + "\n"


def save_breakdown_artifacts(breakdown: VideoBreakdown, breakdowns_dir: str | Path) -> tuple[Path, Path]:
    """落盘保存拉片 JSON 档案与可人工微调的 Markdown 笔记。"""
    out = Path(breakdowns_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / f"{breakdown.video_id}.json"
    md_path = out / f"{breakdown.video_id}.md"
    json_path.write_text(breakdown.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_breakdown_markdown(breakdown), encoding="utf-8")
    return md_path, json_path
