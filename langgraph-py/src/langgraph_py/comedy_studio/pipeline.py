"""`comedy_studio.pipeline` — 脱口秀/社会讽刺 5 节点 LangGraph 全自动流水线。

5 节点状态机（SQLite 持久化 + 单集容错）：
1. `write_and_review`：AI 编剧 + 自动 IP 路由（职场→方案 A，其他→方案 B）+ 合规安全脱敏门禁
2. `prepare_host_media`：绑定定妆图与 5 个通用舞台动作库（默认 0 Flow 积分秒过；可选补全 Flow 动作）
3. `synthesize_audio`：复用 Gemini 免费多音色 TTS 为逗哏/捧哏分别配音并回填精准毫秒时长
4. `export_and_mix`：9:16 1080P 综艺花字视频渲染 + 卡点音效 + BGM 自动闪避 + `-14 LUFS` 标准化
5. `qa_and_publish`：自动 QA 质检并落盘标准抖音 4 件套发布包（直接对接 `story_studio.douyin_helper`）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from ..k12_tutor.tts import K12TTSService
from .exporter import (
    DEFAULT_COMEDY_PUBLISH_DIR,
    ComedyExportResult,
    ComedyVideoExporter,
    bind_comedy_tts,
)
from .host_library import DEFAULT_HOST_CLIPS_DIR, HostMotionLibrary
from .schemas import ComedyEpisode, DuoPresetId
from .writer import ComedyWriter

ComedyStepCallback = Callable[[str, str], None]


class ComedyPipelineState(TypedDict, total=False):
    topic: str
    track: str
    duo_preset_id: str
    voice_style: str
    comedy_angle: str
    satire_level: str
    background_material: str
    aspect_ratio: str
    quality: str
    render_mode: str
    use_ai: bool
    use_tts: bool
    enable_sfx: bool
    normalize_loudness: bool
    generate_host_clips: bool
    episode: dict[str, Any]
    host_media_report: dict[str, Any]
    export_result: dict[str, Any]
    errors: list[str]
    step_logs: list[str]
    status: str


class ComedyPipelineRunner:
    """一键运行双人脱口秀/社会讽刺全自动出片流水线。"""

    def __init__(
        self,
        *,
        writer: ComedyWriter | None = None,
        host_library: HostMotionLibrary | None = None,
        exporter: ComedyVideoExporter | None = None,
        tts: K12TTSService | None = None,
        publish_root: Path | str = DEFAULT_COMEDY_PUBLISH_DIR,
    ) -> None:
        self.writer = writer or ComedyWriter()
        self.host_library = host_library or HostMotionLibrary(DEFAULT_HOST_CLIPS_DIR)
        self.publish_root = Path(publish_root)
        self.exporter = exporter or ComedyVideoExporter(
            host_library=self.host_library,
            publish_root=self.publish_root,
        )
        self.tts = tts

    def _build_graph(self, step_cb: ComedyStepCallback | None = None):
        def _emit(node: str, msg: str) -> None:
            if step_cb:
                try:
                    step_cb(node, msg)
                except Exception:
                    pass

        def write_and_review_node(state: ComedyPipelineState) -> dict[str, Any]:
            topic = str(state.get("topic") or "老板画大饼翻译器")
            _emit("write_and_review", f"✍️ 正在构思《{topic}》双人一捧一逗爆梗剧本 + 合规审查...")
            ep = self.writer.write_episode(
                topic,
                track=state.get("track") or None,
                duo_preset_id=state.get("duo_preset_id") or None,
                voice_style=str(state.get("voice_style") or "deadpan_host"),
                aspect_ratio=str(state.get("aspect_ratio") or "9:16"),
                comedy_angle=str(state.get("comedy_angle") or "reverse_thinking"),
                satire_level=str(state.get("satire_level") or "spicy"),
                background_material=str(state.get("background_material") or ""),
                use_ai=bool(state.get("use_ai", True)),
            )
            errs = list(state.get("errors") or [])
            if not ep.compliance.passed:
                errs.append(f"合规门禁拦截：{'; '.join(ep.compliance.flagged_terms)}")
                _emit("write_and_review", f"🛑 合规门禁拦截：{' / '.join(ep.compliance.flagged_terms)}")
            else:
                tag = "安全通过 ✅" if ep.compliance.risk_level == "safe" else f"已自动脱敏 {ep.compliance.rewritten_count} 处 ✅"
                _emit(
                    "write_and_review",
                    f"🎭 剧本就绪：{ep.title}（{ep.duo_name} · {len(ep.beats)} 拍 · 合规：{tag}）",
                )
            return {
                "episode": ep.model_dump(mode="json"),
                "errors": errs,
                "step_logs": list(state.get("step_logs") or []) + [f"[write_and_review] {ep.title} ({ep.duo_name})"],
            }

        def prepare_host_media_node(state: ComedyPipelineState) -> dict[str, Any]:
            ep = ComedyEpisode.model_validate(state["episode"])
            duo_id = DuoPresetId(ep.duo_preset_id)
            rmode = str(state.get("render_mode") or "3d_talkinghead")
            if state.get("generate_host_clips"):
                _emit("prepare_host_media", f"🎬 正在通过 Chrome Google Flow 补齐 {ep.duo_name} 通用舞台动作...")
                rep = self.host_library.generate_missing_slots_via_flow(
                    duo_id,
                    progress_cb=lambda cur, tot, m: _emit("prepare_host_media", m),
                )
            elif rmode == "3d_talkinghead":
                rep = {"preset_id": duo_id.value, "render_mode": "3d_talkinghead"}
                _emit("prepare_host_media", f"🕺 3D 实时对口型+手舞足蹈舞台就绪：{ep.duo_name}（Three.js 本地 WebGL 渲染，0 积分！）")
            else:
                slots = self.host_library.list_slot_status(duo_id)
                ready_n = sum(1 for s in slots if s["ready"])
                rep = {"preset_id": duo_id.value, "ready_slots": ready_n, "slots": slots}
                mode_hint = (
                    f"已复用 {ready_n}/5 个 Flow 3D 动作视频（0 积分！）"
                    if ready_n > 0
                    else "0 积分极速模式：使用高清 3D 双人定妆照 + 智能左右分镜运镜"
                )
                _emit("prepare_host_media", f"🖼️ 舞台视觉就绪：{mode_hint}")
            return {
                "host_media_report": rep,
                "step_logs": list(state.get("step_logs") or []) + [f"[prepare_host_media] {duo_id.value}"],
            }

        def synthesize_audio_node(state: ComedyPipelineState) -> dict[str, Any]:
            ep = ComedyEpisode.model_validate(state["episode"])
            if not ep.compliance.passed:
                return {"step_logs": list(state.get("step_logs") or []) + ["[synthesize_audio] skipped (blocked)"]}
            if state.get("use_tts", True):
                _emit("synthesize_audio", f"🎙️ 正在为「{ep.beats[0].speaker_name}」与搭档合成双人不同音色配音...")
                ep = bind_comedy_tts(ep, tts=self.tts, use_tts=True)
                _emit("synthesize_audio", f"🎙️ 双人配音完成：共 {len(ep.beats)} 拍，总时长 {ep.total_duration_sec:.1f} 秒")
            else:
                _emit("synthesize_audio", "⏭️ 离线无配音模式，按脱口秀语速估算节拍时长")
            return {
                "episode": ep.model_dump(mode="json"),
                "step_logs": list(state.get("step_logs") or []) + [f"[synthesize_audio] {ep.total_duration_sec}s"],
            }

        def export_and_mix_node(state: ComedyPipelineState) -> dict[str, Any]:
            ep = ComedyEpisode.model_validate(state["episode"])
            if not ep.compliance.passed:
                return {"status": "blocked"}
            _emit("export_and_mix", f"📦 正在渲染 {state.get('quality') or '1080p'} 综艺花字视频 + 卡点音效 + BGM 闪避...")
            res: ComedyExportResult = self.exporter.export_mp4(
                ep,
                quality=str(state.get("quality") or "1080p"),
                render_mode=str(state.get("render_mode") or "3d_talkinghead"),
                enable_sfx=bool(state.get("enable_sfx", True)),
                normalize_loudness=bool(state.get("normalize_loudness", True)),
                progress_cb=lambda cur, tot, m: _emit("export_and_mix", f"📦 渲染进度 {int(round(cur * 100 / max(1, tot)))}%（{cur}/{tot} 帧）"),
            )
            _emit(
                "export_and_mix",
                f"✅ 导出完成：{res.width}x{res.height}，{res.file_size_bytes / 1024 / 1024:.2f} MB，QA={'通过 ✅' if res.qa_passed else '需复核 ⚠️'}",
            )
            return {
                "export_result": res.model_dump(mode="json"),
                "status": "completed" if res.qa_passed else "completed_with_warnings",
                "step_logs": list(state.get("step_logs") or []) + [f"[export_and_mix] {res.bundle_dir}"],
            }

        g: StateGraph[ComedyPipelineState] = StateGraph(ComedyPipelineState)
        g.add_node("write_and_review", write_and_review_node)
        g.add_node("prepare_host_media", prepare_host_media_node)
        g.add_node("synthesize_audio", synthesize_audio_node)
        g.add_node("export_and_mix", export_and_mix_node)
        g.add_edge(START, "write_and_review")
        g.add_edge("write_and_review", "prepare_host_media")
        g.add_edge("prepare_host_media", "synthesize_audio")
        g.add_edge("synthesize_audio", "export_and_mix")
        g.add_edge("export_and_mix", END)
        return g.compile()

    def run_episode(
        self,
        topic: str,
        *,
        track: str | None = None,
        duo_preset_id: str | None = None,
        voice_style: str = "deadpan_host",
        comedy_angle: str = "reverse_thinking",
        satire_level: str = "spicy",
        background_material: str = "",
        aspect_ratio: str = "9:16",
        quality: str = "1080p",
        render_mode: str = "3d_talkinghead",
        use_ai: bool = True,
        use_tts: bool = True,
        enable_sfx: bool = True,
        normalize_loudness: bool = True,
        generate_host_clips: bool = False,
        step_cb: ComedyStepCallback | None = None,
    ) -> ComedyPipelineState:
        graph = self._build_graph(step_cb=step_cb)
        initial: ComedyPipelineState = {
            "topic": topic,
            "track": track or "",
            "duo_preset_id": duo_preset_id or "",
            "voice_style": voice_style or "deadpan_host",
            "comedy_angle": comedy_angle or "reverse_thinking",
            "satire_level": satire_level or "spicy",
            "background_material": background_material or "",
            "aspect_ratio": aspect_ratio,
            "quality": quality,
            "render_mode": render_mode or "3d_talkinghead",
            "use_ai": use_ai,
            "use_tts": use_tts,
            "enable_sfx": enable_sfx,
            "normalize_loudness": normalize_loudness,
            "generate_host_clips": generate_host_clips,
            "errors": [],
            "step_logs": [],
            "status": "running",
        }
        return dict(graph.invoke(initial))  # type: ignore[return-value]
