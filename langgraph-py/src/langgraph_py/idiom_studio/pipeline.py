"""`idiom_studio.pipeline` — 历史名人成语由来 LangGraph 4 节点全自动出片流水线。

4 阶段流水线：
1. `write_script`：调用 Gemini 优先 AI 编剧生成 50~70 秒 6~7 幕历史名人成语剧本（含四字拆解与权威档案卡）；
2. `generate_clips`：可选直连本机 Chrome Google Flow 逐幕生成国风电影镜头（主讲人幕 0 积分复用通用动作库，已有缓存自动跳过）；
3. `synthesize_audio`：调用 Gemini 免费国风讲史配音并回填精准毫秒时长；
4. `export_and_mix`：渲染 1080×1920 国风成语成片 + 混音 + 绘制海报封面 + 输出抖音 4 件套发布包。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import json
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..story_studio.douyin_helper import parse_douyin_post_txt
from .clip_generator import IdiomClipManager
from .exporter import IdiomExportResult, IdiomVideoExporter, bind_idiom_tts
from .schemas import (
    DEFAULT_IDIOM_PUBLISH_DIR,
    IdiomCategory,
    IdiomDirectorStyle,
    IdiomEpisode,
    IdiomVoicePreset,
)
from .writer import IdiomWriter

PipelineLogCb = Callable[[str, str], None]


class IdiomPipelineState(TypedDict, total=False):
    topic: str
    category: str
    host_persona: str | None
    director_style: str
    voice_preset: str
    source_notes: str
    video_mode: str  # "google_flow" | "instant_scroll"
    use_tts: bool
    force_refresh_script: bool
    cdp_url: str | None
    episode: dict[str, Any] | None
    clip_report: dict[str, Any] | None
    export_result: dict[str, Any] | None
    step_logs: list[str]
    errors: list[str]


def build_idiom_graph(
    *,
    writer: IdiomWriter | None = None,
    clip_manager: IdiomClipManager | None = None,
    exporter: IdiomVideoExporter | None = None,
    log_cb: PipelineLogCb | None = None,
):
    wr = writer or IdiomWriter()
    cm = clip_manager or IdiomClipManager()
    ex = exporter or IdiomVideoExporter()

    def _log(stage: str, msg: str, logs: list[str]) -> list[str]:
        entry = f"[{stage}] {msg}"
        logs.append(entry)
        if log_cb:
            log_cb(stage, msg)
        return logs

    def node_write_script(state: IdiomPipelineState) -> IdiomPipelineState:
        logs = list(state.get("step_logs") or [])
        _log("write_script", f"✍️ 正在编写 60 秒名人成语剧本：{state['topic']}…", logs)
        ep = wr.write(
            state["topic"],
            category=state.get("category", IdiomCategory.BATTLE_GLORY.value),
            host_persona=state.get("host_persona"),
            director_style=state.get("director_style", IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value),
            voice_preset=state.get("voice_preset", IdiomVoicePreset.WARM_HISTORIAN.value),
            source_notes=state.get("source_notes", ""),
            force_refresh=bool(state.get("force_refresh_script", False)),
        )
        ep = cm.bind_existing_clips(ep)
        _log(
            "write_script",
            f"✅ 剧本就绪：{ep.title}（{ep.celebrity} · {ep.idiom}，{len(ep.scenes)} 幕，预估 {ep.total_duration_sec} 秒）",
            logs,
        )
        return {"episode": ep.model_dump(), "step_logs": logs}

    def node_generate_clips(state: IdiomPipelineState) -> IdiomPipelineState:
        logs = list(state.get("step_logs") or [])
        errors = list(state.get("errors") or [])
        ep = IdiomEpisode.model_validate(state["episode"])
        mode = str(state.get("video_mode") or "instant_scroll")

        if mode == "google_flow":
            _log("generate_clips", "🎬 启动 Chrome 直连 Google Flow 国风名场面分镜队列…", logs)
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
            f"⚡ 0 积分极速模式：已自动挂载 {ready_cnt}/{len(ep.scenes)} 个已有 Flow 镜头，其余幕使用国风丹青山水动态画布",
            logs,
        )
        return {
            "episode": ep.model_dump(),
            "clip_report": {"mode": "instant_scroll", "ready": ready_cnt},
            "step_logs": logs,
        }

    def node_synthesize_audio(state: IdiomPipelineState) -> IdiomPipelineState:
        logs = list(state.get("step_logs") or [])
        ep = IdiomEpisode.model_validate(state["episode"])
        use_tts = bool(state.get("use_tts", True))
        if use_tts:
            _log("synthesize_audio", "🎙️ 正在合成国风讲史演播配音（Gemini 免费演播优先）…", logs)
            ep = bind_idiom_tts(ep, use_tts=True)
            wr.save_episode(ep)
            _log("synthesize_audio", f"✅ 配音完成：共 {len(ep.scenes)} 幕，精准总时长 {ep.total_duration_sec} 秒", logs)
        else:
            _log("synthesize_audio", "⏭️ 已跳过云端配音，使用预估时长", logs)
        return {"episode": ep.model_dump(), "step_logs": logs}

    def node_export_and_mix(state: IdiomPipelineState) -> IdiomPipelineState:
        logs = list(state.get("step_logs") or [])
        ep = IdiomEpisode.model_validate(state["episode"])
        _log("export_and_mix", "📦 开始渲染 1080×1920 国风成语成片与抖音 4 件套…", logs)
        res: IdiomExportResult = ex.export(
            ep,
            progress_cb=lambda cur, tot, msg: _log("export_and_mix", msg, logs),
        )
        return {"export_result": res.model_dump(), "step_logs": logs}

    graph = StateGraph(IdiomPipelineState)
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


def run_idiom_pipeline(
    topic: str,
    *,
    category: str = IdiomCategory.BATTLE_GLORY.value,
    host_persona: str | None = None,
    director_style: str = IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value,
    voice_preset: str = IdiomVoicePreset.WARM_HISTORIAN.value,
    source_notes: str = "",
    video_mode: str = "instant_scroll",
    use_tts: bool = True,
    force_refresh_script: bool = False,
    cdp_url: str | None = None,
    log_cb: PipelineLogCb | None = None,
) -> dict[str, Any]:
    app = build_idiom_graph(log_cb=log_cb)
    init: IdiomPipelineState = {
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


def list_idiom_publish_bundles(publish_dir: Path | str = DEFAULT_IDIOM_PUBLISH_DIR) -> list[dict[str, Any]]:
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
                "video_url": f"/idiom_assets/publish/{sub.name}/video.mp4",
                "cover_url": f"/idiom_assets/publish/{sub.name}/cover.jpg",
                "post_text": post_txt.read_text(encoding="utf-8") if post_txt.exists() else "",
            }
        )
    return rows
