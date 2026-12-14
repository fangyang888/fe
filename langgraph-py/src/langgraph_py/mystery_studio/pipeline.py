"""`mystery_studio.pipeline` — 暗黑历史阳谋 & 细思极恐 LangGraph 4 节点全自动出片流水线。

4 阶段流水线：
1. `write_script`：调用 Gemini 优先 AI 编剧生成 36~46 秒 6 幕强钩子剧本；
2. `generate_clips`：可选直连本机 Chrome Google Flow 逐幕生成暗黑电影镜头（已有缓存自动跳过）；
3. `synthesize_audio`：调用 Gemini 免费暗黑悬疑说书人配音并回填精准毫秒时长；
4. `export_and_mix`：渲染 1080×1920 暗黑鎏金电影 MP4 + 混音 + 绘制海报封面 + 输出抖音 4 件套发布包。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import json
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..story_studio.douyin_helper import parse_douyin_post_txt
from .clip_generator import MysteryClipManager
from .exporter import MysteryExportResult, MysteryVideoExporter, bind_mystery_tts
from .schemas import (
    DEFAULT_MYSTERY_CLIPS_DIR,
    DEFAULT_MYSTERY_EPISODES_DIR,
    DEFAULT_MYSTERY_PUBLISH_DIR,
    DirectorStyle,
    MysteryCategory,
    MysteryEpisode,
    MysteryVoicePreset,
)
from .writer import MysteryWriter

PipelineLogCb = Callable[[str, str], None]


class MysteryPipelineState(TypedDict, total=False):
    topic: str
    category: str
    host_persona: str | None
    director_style: str
    voice_preset: str
    source_notes: str
    video_mode: str  # "google_flow" | "instant_cinema"
    use_tts: bool
    force_refresh_script: bool
    cdp_url: str | None
    episode: dict[str, Any] | None
    clip_report: dict[str, Any] | None
    export_result: dict[str, Any] | None
    step_logs: list[str]
    errors: list[str]


def build_mystery_graph(
    *,
    writer: MysteryWriter | None = None,
    clip_manager: MysteryClipManager | None = None,
    exporter: MysteryVideoExporter | None = None,
    log_cb: PipelineLogCb | None = None,
):
    wr = writer or MysteryWriter()
    cm = clip_manager or MysteryClipManager()
    ex = exporter or MysteryVideoExporter()

    def _log(stage: str, msg: str, logs: list[str]) -> list[str]:
        entry = f"[{stage}] {msg}"
        logs.append(entry)
        if log_cb:
            log_cb(stage, msg)
        return logs

    def node_write_script(state: MysteryPipelineState) -> MysteryPipelineState:
        logs = list(state.get("step_logs") or [])
        _log("write_script", f"✍️ 正在构思 40 秒悬疑脚本：{state['topic']}…", logs)
        ep = wr.write(
            state["topic"],
            category=state.get("category", MysteryCategory.YANGMOU.value),
            host_persona=state.get("host_persona"),
            director_style=state.get("director_style", DirectorStyle.DARK_INK_CINEMA.value),
            voice_preset=state.get("voice_preset", MysteryVoicePreset.DEEP_STORYTELLER.value),
            source_notes=state.get("source_notes", ""),
            force_refresh=bool(state.get("force_refresh_script", False)),
        )
        ep = cm.bind_existing_clips(ep)
        _log(
            "write_script",
            f"✅ 剧本就绪：{ep.title}（{len(ep.scenes)} 幕，预估 {ep.total_duration_sec} 秒）",
            logs,
        )
        return {"episode": ep.model_dump(), "step_logs": logs}

    def node_generate_clips(state: MysteryPipelineState) -> MysteryPipelineState:
        logs = list(state.get("step_logs") or [])
        errors = list(state.get("errors") or [])
        ep = MysteryEpisode.model_validate(state["episode"])
        mode = str(state.get("video_mode") or "instant_cinema")

        if mode == "google_flow":
            _log("generate_clips", "🎬 启动 Chrome 直连 Google Flow 暗黑电影分镜队列…", logs)
            rep = cm.generate_clips_via_flow(
                ep,
                cdp_url=state.get("cdp_url"),
                progress_cb=lambda i, n, m: _log("generate_clips", m, logs),
            )
            ep = cm.bind_existing_clips(ep)
            wr.save_episode(ep)
            if rep.get("failed"):
                for f in rep["failed"]:
                    errors.append(f"Flow 分镜 {f['scene_id']} 失败：{f['error']}")
            return {"episode": ep.model_dump(), "clip_report": rep, "step_logs": logs, "errors": errors}

        ep = cm.bind_existing_clips(ep)
        ready_cnt = sum(1 for s in ep.scenes if s.clip_path)
        _log(
            "generate_clips",
            f"⚡ 0 积分极速模式：已自动挂载 {ready_cnt}/{len(ep.scenes)} 个已有 Flow 镜头，其余幕使用暗黑水墨电影画布",
            logs,
        )
        return {"episode": ep.model_dump(), "clip_report": {"mode": "instant_cinema", "ready": ready_cnt}, "step_logs": logs}

    def node_synthesize_audio(state: MysteryPipelineState) -> MysteryPipelineState:
        logs = list(state.get("step_logs") or [])
        ep = MysteryEpisode.model_validate(state["episode"])
        use_tts = bool(state.get("use_tts", True))
        if use_tts:
            _log("synthesize_audio", "🎙️ 正在合成低沉悬疑说书人配音（Gemini 免费演播优先）…", logs)
            ep = bind_mystery_tts(ep, use_tts=True)
            wr.save_episode(ep)
            _log("synthesize_audio", f"✅ 悬疑配音完成：共 {len(ep.scenes)} 幕，精准总时长 {ep.total_duration_sec} 秒", logs)
        else:
            _log("synthesize_audio", "⏭️ 已跳过云端配音，使用预估时长", logs)
        return {"episode": ep.model_dump(), "step_logs": logs}

    def node_export_and_mix(state: MysteryPipelineState) -> MysteryPipelineState:
        logs = list(state.get("step_logs") or [])
        ep = MysteryEpisode.model_validate(state["episode"])
        _log("export_and_mix", "📦 开始渲染 1080×1920 暗黑鎏金电影成片与抖音 4 件套…", logs)
        res: MysteryExportResult = ex.export(
            ep,
            progress_cb=lambda cur, tot, msg: _log("export_and_mix", msg, logs),
        )
        return {"export_result": res.model_dump(), "step_logs": logs}

    graph = StateGraph(MysteryPipelineState)
    graph.add_node("write_script", node_write_script)
    graph.add_node("generate_clips", node_generate_clips)
    graph.add_node("synthesize_audio", node_synthesize_audio)
    graph.add_node("export_and_mix", node_export_and_mix)

    graph.add_edge(START, "write_script")
    graph.add_edge("write_script", "generate_clips")
    graph.add_edge("generate_clips", "synthesize_audio")
    graph.add_edge("synthesize_audio", "export_and_mix")
    graph.add_edge("export_and_mix", END)
    return graph.compile()


def run_mystery_pipeline(
    topic: str,
    *,
    category: str = MysteryCategory.YANGMOU.value,
    host_persona: str | None = None,
    director_style: str = DirectorStyle.DARK_INK_CINEMA.value,
    voice_preset: str = MysteryVoicePreset.DEEP_STORYTELLER.value,
    source_notes: str = "",
    video_mode: str = "instant_cinema",
    use_tts: bool = True,
    force_refresh_script: bool = False,
    cdp_url: str | None = None,
    log_cb: PipelineLogCb | None = None,
) -> dict[str, Any]:
    app = build_mystery_graph(log_cb=log_cb)
    init: MysteryPipelineState = {
        "topic": topic,
        "category": category,
        "host_persona": host_persona,
        "director_style": director_style,
        "voice_preset": voice_preset,
        "source_notes": source_notes,
        "video_mode": video_mode,
        "use_tts": use_tts,
        "force_refresh_script": force_refresh_script,
        "cdp_url": cdp_url,
        "step_logs": [],
        "errors": [],
    }
    return app.invoke(init)


def list_mystery_publish_bundles(publish_dir: Path | str = DEFAULT_MYSTERY_PUBLISH_DIR) -> list[dict[str, Any]]:
    root = Path(publish_dir)
    if not root.exists():
        return []
    rows: list[dict[str, Any]] = []
    for sub in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not sub.is_dir():
            continue
        mp4 = sub / "video.mp4"
        if not mp4.exists():
            continue
        post_txt = sub / "douyin_post.txt"
        qa_json = sub / "qa_report.json"
        parsed = parse_douyin_post_txt(post_txt) if post_txt.exists() else {}
        qa_passed = True
        if qa_json.exists():
            try:
                qa_passed = bool(json.loads(qa_json.read_text(encoding="utf-8")).get("passed", True))
            except Exception:
                pass
        rows.append(
            {
                "bundle_name": sub.name,
                "bundle_dir": str(sub),
                "title": parsed.get("title") or sub.name,
                "description": parsed.get("description") or "",
                "hashtags": parsed.get("hashtags") or [],
                "cover_headline": parsed.get("cover_headline") or "",
                "size_mb": round(mp4.stat().st_size / 1024 / 1024, 1),
                "qa_passed": qa_passed,
                "updated_at": datetime.fromtimestamp(mp4.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "video_url": f"/mystery_assets/publish/{sub.name}/video.mp4",
                "cover_url": f"/mystery_assets/publish/{sub.name}/cover.jpg",
                "post_text": post_txt.read_text(encoding="utf-8") if post_txt.exists() else "",
            }
        )
    return rows
