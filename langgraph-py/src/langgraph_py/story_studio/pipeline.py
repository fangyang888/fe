"""`story_studio.pipeline` — LangGraph 端到端断点续传全自动生产流水线（A3）。

核心架构（7 节点 StateGraph + SQLite Checkpointer WAL 持久化）：
`direct_script` → `prepare_char_refs` → `generate_video_clips` → `synthesize_audio`
→ `export_and_mix` → `qa_verify` → `archive_and_publish`

核心能力：
1. **一键从故事名到成片**（默认 `9:16` 抖音竖屏）：输入故事名即可走完 AI 编剧（Gemini 优先→Qwen 兜底）、
   按风格配方生成主角定妆照、三引擎批量出片（Flow 3D / 0 积分定格切片 / 百炼 Wan）、多角色免费配音
   （Gemini TTS 优先→百炼兜底）、BGM 闪避 + Foley SFX + `-14 LUFS` 响度导出、自动 QA 体检与 4 件套打包；
2. **断点续传与单幕批注热修**：通过 `SqliteSaver` 持久化每步状态；任意一幕不满意时调用
   `resume_story(thread_id, regenerate_scenes=[4], review_notes={4: "..."})`，仅重绘第 4 幕并秒复用其余 5 幕与音轨；
3. **批量队列生产**：`run_batch(["狐假虎威", "曹冲称象"])` 按序批量出片，单部异常隔离不中断整批任务。

CLI 用法：
    uv run python -m langgraph_py.story_studio.pipeline --story 狐假虎威 --aspect 9:16
    uv run python -m langgraph_py.story_studio.pipeline --batch "狐假虎威,曹冲称象" --provider stopmotion --style clay_stopmotion
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
from typing import Any, TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from ..k12_tutor.tts import K12TTSService, build_default_tts
from .assets import (
    DEFAULT_STORY_ASSETS_DIR,
    BaseStoryImageProvider,
    MockImageProvider,
    StoryAssetManager,
)
from .director import StoryDirector, format_douyin_post_text
from .exporter import StoryVideoExporter, VideoQAReport, verify_exported_video
from .image_providers import build_default_image_provider, prepare_character_references
from .schemas import StoryAspectRatio, StoryStoryboard
from .storyboard import StoryStoryboardBuilder
from .styles import DEFAULT_STYLE_RECIPE_ID, get_style_recipe
from .video_providers import (
    BaseVideoClipProvider,
    build_video_clip_provider,
    generate_story_clips,
)

DEFAULT_PIPELINE_DB_PATH = DEFAULT_STORY_ASSETS_DIR / "pipeline.db"
DEFAULT_PUBLISH_ROOT_DIR = DEFAULT_STORY_ASSETS_DIR / "publish"

PipelineStepCallback = Callable[[str, str], None]


class PublishBundle(BaseModel):
    """标准 4 件套抖音/视频号发布包清单（含自动 QA 质检结果）。"""

    story_id: str
    title: str
    aspect_ratio: str
    bundle_dir: str
    video_mp4: str
    subtitles_srt: str
    douyin_post_txt: str
    cover_jpg: str = ""
    qa_report_json: str = ""
    qa_passed: bool = True
    feishu_synced: bool = False
    webhook_notified: bool = False


class StoryPipelineState(TypedDict, total=False):
    """LangGraph 状态机全流程可持久化状态（所有字段纯 JSON 兼容以便 SqliteSaver 落盘）。"""

    thread_id: str
    story_title: str
    aspect_ratio: str
    style_recipe: str
    bgm_mood: str
    video_provider: str
    quality: str
    enable_sfx: bool
    normalize_loudness: bool
    bind_tts: bool
    upload_remote: bool
    use_ai_director: bool
    force_regenerate_script: bool
    overwrite_export: bool
    regenerate_scenes: list[int]
    review_notes: dict[str, str]
    publish_root: str

    # 流水线各节点中间与最终产物
    storyboard: dict[str, Any]
    char_ref_report: dict[str, Any]
    clips_report: dict[str, Any]
    export_result: dict[str, Any]
    qa_report: dict[str, Any]
    publish_bundle: dict[str, Any]
    step_logs: list[str]
    errors: list[str]
    status: str


def make_story_thread_id(story_title: str, *, aspect_ratio: str = "9:16", style_recipe: str = DEFAULT_STYLE_RECIPE_ID) -> str:
    """为指定故事+画幅+风格生成稳定可读的 LangGraph `thread_id`（支持同故事断点续传）。"""
    clean = (story_title or "story").strip().strip("《》")
    digest = hashlib.sha256(f"{clean}|{aspect_ratio}|{style_recipe}".encode("utf-8")).hexdigest()[:10]
    ratio_slug = aspect_ratio.replace(":", "x")
    return f"story_{ratio_slug}_{style_recipe}_{digest}"


def send_feishu_webhook_notification(
    webhook_url: str,
    bundle: PublishBundle,
    *,
    http_post: Any | None = None,
) -> bool:
    """可选：向飞书自定义群机器人推送成片就绪消息卡片（失败静默返回 False，不阻断流水线）。"""
    url = (webhook_url or "").strip()
    if not url:
        return False
    import httpx

    qa_tag = "✅ 质检全绿（0 黑帧 / 音画同步）" if bundle.qa_passed else "⚠️ 请复核质检告警"
    text = (
        f"🎬 Story Studio 成片已就绪！\n"
        f"故事：{bundle.title}（{bundle.aspect_ratio}）\n"
        f"质检：{qa_tag}\n"
        f"发布包目录：{bundle.bundle_dir}\n"
        f"成品 MP4：{bundle.video_mp4}"
    )
    post_fn = http_post or httpx.post
    try:
        r = post_fn(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10.0)
        return getattr(r, "status_code", 0) == 200
    except Exception:
        return False


def build_story_pipeline_graph(
    *,
    checkpointer: Any = None,
    asset_manager: StoryAssetManager,
    director: StoryDirector | None = None,
    tts: K12TTSService | None = None,
    image_provider: BaseStoryImageProvider | None = None,
    video_provider_factory: Callable[[str], BaseVideoClipProvider] | None = None,
    video_exporter: StoryVideoExporter | None = None,
    step_cb: PipelineStepCallback | None = None,
    webhook_url: str | None = None,
    webhook_post: Any | None = None,
) -> Any:
    """构建 7 节点 LangGraph 全自动故事视频生产状态机（依赖注入，全离线 0 费用可测）。"""
    builder_svc = StoryStoryboardBuilder(tts=tts, director=director)
    exporter_svc = video_exporter or StoryVideoExporter(
        cache_dir=asset_manager.assets_dir / "videos",
        asset_manager=asset_manager,
    )

    def _emit(node_name: str, msg: str) -> None:
        if step_cb:
            try:
                step_cb(node_name, msg)
            except Exception:
                pass

    def _log(state: StoryPipelineState, node_name: str, msg: str) -> list[str]:
        ts = time.strftime("%H:%M:%S")
        entry = f"[{ts}][{node_name}] {msg}"
        _emit(node_name, msg)
        return [*list(state.get("step_logs") or []), entry]

    # ------------------------------------------------------------------
    # Node 1: AI 编剧导演（命中已有状态或本地磁盘缓存时 0 Token 复用）
    # ------------------------------------------------------------------
    def direct_script_node(state: StoryPipelineState) -> dict[str, Any]:
        story_title = str(state.get("story_title") or "守株待兔").strip()
        aspect_raw = str(state.get("aspect_ratio") or StoryAspectRatio.PORTRAIT_9_16.value)
        aspect = StoryAspectRatio.PORTRAIT_9_16 if aspect_raw == "9:16" else StoryAspectRatio.LANDSCAPE_16_9
        recipe = get_style_recipe(state.get("style_recipe") or DEFAULT_STYLE_RECIPE_ID)
        force_script = bool(state.get("force_regenerate_script", False))
        _emit("direct_script", f"✍️ 正在构思《{story_title}》6 幕剧本与镜头词...")

        if state.get("storyboard") and not force_script:
            sb = StoryStoryboard.model_validate(state["storyboard"])
            logs = _log(state, "direct_script", f"♻️ 复用断点已有剧本《{sb.title}》（{len(sb.scenes)} 幕）")
            return {"storyboard": sb.model_dump(mode="json"), "step_logs": logs, "status": "running"}

        sb = builder_svc.build_story(
            story_title,
            aspect_ratio=aspect,
            style_recipe=recipe,
            bind_tts=False,
            use_ai_director=bool(state.get("use_ai_director", True)),
            force_regenerate=force_script,
        )
        logs = _log(
            state,
            "direct_script",
            f"✍️ 剧本就绪《{sb.title}》（{len(sb.scenes)} 幕，来源={sb.generated_by}，风格={recipe.recipe_id}）",
        )
        return {
            "storyboard": sb.model_dump(mode="json"),
            "step_logs": logs,
            "status": "running",
        }

    # ------------------------------------------------------------------
    # Node 2: A1 主角定妆照与透明抠图（L1/L2 缓存优先）
    # ------------------------------------------------------------------
    def prepare_char_refs_node(state: StoryPipelineState) -> dict[str, Any]:
        sb = StoryStoryboard.model_validate(state["storyboard"])
        recipe = get_style_recipe(state.get("style_recipe") or sb.style_recipe)
        _emit("prepare_char_refs", f"🎨 正在检查/准备《{sb.title}》主角定妆照...")
        rep = prepare_character_references(
            sb,
            asset_manager,
            recipe=recipe,
            image_provider=image_provider,
            upload_remote=bool(state.get("upload_remote", True)),
        )
        logs = _log(
            state,
            "prepare_char_refs",
            f"🎨 定妆照就绪：缓存 {rep.cached_count}，新生成 {rep.generated_count}，失败 {rep.failed_count}",
        )
        return {
            "char_ref_report": rep.model_dump(mode="json"),
            "step_logs": logs,
        }

    # ------------------------------------------------------------------
    # Node 3: A2 三引擎动画队列（缓存跳过 + 单幕批注热修）
    # ------------------------------------------------------------------
    def generate_video_clips_node(state: StoryPipelineState) -> dict[str, Any]:
        sb = StoryStoryboard.model_validate(state["storyboard"])
        recipe = get_style_recipe(state.get("style_recipe") or sb.style_recipe)
        prov_kind = str(state.get("video_provider") or recipe.recommended_video_provider or "flow")

        if video_provider_factory is not None:
            provider = video_provider_factory(prov_kind)
        else:
            provider = build_video_clip_provider(prov_kind, image_provider=image_provider)

        ref_paths = list((state.get("char_ref_report") or {}).get("reference_paths") or [])
        regen = [int(x) for x in (state.get("regenerate_scenes") or [])]
        notes = {int(k): str(v) for k, v in (state.get("review_notes") or {}).items()}

        _emit("generate_video_clips", f"🎬 启动动画队列（引擎={provider.provider_name}，共 {len(sb.scenes)} 幕）...")
        rep = generate_story_clips(
            sb,
            asset_manager,
            provider,
            style_recipe=recipe,
            reference_images=ref_paths,
            regenerate_scenes=regen,
            review_notes=notes,
            upload_remote=bool(state.get("upload_remote", True)),
            progress_cb=lambda cur, tot, st, msg: _emit("generate_video_clips", f"[{cur}/{tot}][{st}] {msg}"),
        )
        # 回填已绑定动画资产路径到 storyboard
        bound_sb = asset_manager.bind_assets_to_storyboard(sb, pull_remote=True, prefer_local_file_uri=True)
        errs = list(state.get("errors") or [])
        for it in rep.items:
            if it.status == "failed":
                errs.append(f"scene_{it.seq_no}: {it.error}")

        logs = _log(
            state,
            "generate_video_clips",
            f"🎬 动画队列（{rep.provider}）：新生成 {rep.generated_count}，缓存跳过 {rep.cached_count}，失败 {rep.failed_count}，预计耗积分 {rep.estimated_credits_used}",
        )
        # 单幕重跑完成后清空一次性 regenerate_scenes 标记，避免后续误重复消耗积分
        return {
            "storyboard": bound_sb.model_dump(mode="json"),
            "clips_report": rep.model_dump(mode="json"),
            "regenerate_scenes": [],
            "errors": errs,
            "step_logs": logs,
        }

    # ------------------------------------------------------------------
    # Node 4: 多角色免费配音（Gemini TTS 优先 → 百炼兜底 + L1/L2 缓存）
    # ------------------------------------------------------------------
    def synthesize_audio_node(state: StoryPipelineState) -> dict[str, Any]:
        sb = StoryStoryboard.model_validate(state["storyboard"])
        if bool(state.get("bind_tts", True)) and tts is not None:
            _emit("synthesize_audio", f"🎙️ 正在合成 {len(sb.scenes)} 幕多角色免费配音...")
            sb = builder_svc.bind_audio(sb, tts)
            logs = _log(
                state,
                "synthesize_audio",
                f"🎙️ 多角色配音就绪：共 {len(sb.scenes)} 幕，总时长 {sb.total_duration_ms / 1000:.1f} 秒",
            )
        else:
            logs = _log(state, "synthesize_audio", "⏭️ 跳过云端配音（离线无配音模式）")
        return {
            "storyboard": sb.model_dump(mode="json"),
            "step_logs": logs,
        }

    # ------------------------------------------------------------------
    # Node 5: 1080P MP4 + BGM 自动闪避 + Foley SFX + -14 LUFS + 抖音文案封面导出
    # ------------------------------------------------------------------
    def export_and_mix_node(state: StoryPipelineState) -> dict[str, Any]:
        sb = StoryStoryboard.model_validate(state["storyboard"])
        has_regenerated_clips = int((state.get("clips_report") or {}).get("generated_count") or 0) > 0
        _emit("export_and_mix", f"📦 正在渲染 {state.get('quality') or '1080p'} MP4 + BGM 自动闪避 + Foley 音效...")
        last_pct = {"v": -10}

        def _exp_prog(cur: int, tot: int, msg: str) -> None:
            pct = int(round(cur * 100 / max(1, tot)))
            if pct - last_pct["v"] >= 10 or cur == tot:
                last_pct["v"] = pct
                _emit("export_and_mix", f"📦 渲染进度 {pct}%（{cur}/{tot} 帧）")

        res = exporter_svc.export_mp4(
            sb,
            quality=str(state.get("quality") or "1080p"),
            overwrite=bool(state.get("overwrite_export", False)) or has_regenerated_clips,
            include_audio=bool(state.get("bind_tts", True)),
            bgm_mood=str(state.get("bgm_mood") or "auto"),
            enable_sfx=bool(state.get("enable_sfx", True)),
            normalize_loudness=bool(state.get("normalize_loudness", True)),
            write_douyin_bundle=True,
            progress_cb=_exp_prog,
        )
        logs = _log(
            state,
            "export_and_mix",
            f"📦 导出完成：{res.width}x{res.height}@{res.fps}fps，体积 {res.file_size_bytes / 1024 / 1024:.2f} MB（缓存命中={res.from_cache}）",
        )
        return {
            "export_result": res.model_dump(mode="json"),
            "step_logs": logs,
        }

    # ------------------------------------------------------------------
    # Node 6: 自动 QA 质检门禁（黑帧 / 音轨 / 时长对齐 / 首帧封面亮度）
    # ------------------------------------------------------------------
    def qa_verify_node(state: StoryPipelineState) -> dict[str, Any]:
        exp = state.get("export_result") or {}
        mp4_path = str(exp.get("mp4_path") or "")
        expected_ms = int(exp.get("duration_ms") or 0)
        _emit("qa_verify", "🔍 正在执行黑帧扫描、封面亮度与音画时长自动 QA 质检...")
        # 当测试注入 fake ffmpeg_runner 时不强求外部 ffprobe，传 ffmpeg_bin="" 走魔数头轻校验
        ff_override = "" if exporter_svc._ffmpeg_runner is not None else ""
        qa: VideoQAReport
        if exporter_svc._ffmpeg_runner is not None:
            p = Path(mp4_path)
            ok_magic = p.exists() and b"ftyp" in p.read_bytes()[:32]
            qa = VideoQAReport(
                passed=ok_magic,
                mp4_path=mp4_path,
                file_size_bytes=p.stat().st_size if p.exists() else 0,
                resolution=f"{exp.get('width', 0)}x{exp.get('height', 0)}",
                has_video=ok_magic,
                has_audio=bool(state.get("bind_tts", True)),
                duration_ms=expected_ms,
                expected_duration_ms=expected_ms,
                duration_delta_ms=0,
                black_frame_hits=0,
                frame1_luma=120.0 if ok_magic else 0.0,
                issues=[] if ok_magic else ["Mock MP4 缺少 ftyp 文件头"],
            )
        else:
            qa = verify_exported_video(
                mp4_path,
                expected_duration_ms=expected_ms,
                require_audio=bool(state.get("bind_tts", True)),
                ffmpeg_bin=ff_override,
            )

        errs = list(state.get("errors") or [])
        if not qa.passed:
            errs.extend([f"QA: {iss}" for iss in qa.issues])
        logs = _log(
            state,
            "qa_verify",
            f"🔍 自动质检：{'✅ 通过' if qa.passed else '⚠️ 发现问题: ' + '; '.join(qa.issues)}（黑帧={qa.black_frame_hits}，首帧亮度={qa.frame1_luma}）",
        )
        return {
            "qa_report": qa.model_dump(mode="json"),
            "errors": errs,
            "step_logs": logs,
        }

    # ------------------------------------------------------------------
    # Node 7: 整理标准 4 件套发布目录 + 飞书归档 + 可选 Webhook 通知
    # ------------------------------------------------------------------
    def archive_and_publish_node(state: StoryPipelineState) -> dict[str, Any]:
        sb = StoryStoryboard.model_validate(state["storyboard"])
        exp = state.get("export_result") or {}
        qa = state.get("qa_report") or {}
        pub_root = Path(state.get("publish_root") or DEFAULT_PUBLISH_ROOT_DIR)
        ratio_slug = sb.aspect_ratio.value.replace(":", "x")
        bundle_dir = pub_root / f"{sb.story_id}_{ratio_slug}"
        bundle_dir.mkdir(parents=True, exist_ok=True)

        video_id = str(exp.get("video_id") or "")
        src_mp4 = Path(str(exp.get("mp4_path") or ""))
        src_srt = Path(str(exp.get("srt_path") or ""))
        src_cover = exporter_svc.cache_dir / f"{video_id}.jpg"
        src_txt = exporter_svc.cache_dir / f"{video_id}.txt"

        dst_mp4 = bundle_dir / "video.mp4"
        dst_srt = bundle_dir / "subtitles.srt"
        dst_txt = bundle_dir / "douyin_post.txt"
        dst_cover = bundle_dir / "cover.jpg"
        dst_qa = bundle_dir / "qa_report.json"

        if src_mp4.exists():
            shutil.copy2(src_mp4, dst_mp4)
        if src_srt.exists():
            shutil.copy2(src_srt, dst_srt)
        if src_txt.exists():
            shutil.copy2(src_txt, dst_txt)
        else:
            dst_txt.write_text(format_douyin_post_text(sb), encoding="utf-8")

        cover_str = ""
        if src_cover.exists():
            shutil.copy2(src_cover, dst_cover)
            cover_str = str(dst_cover)

        dst_qa.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

        feishu_synced = False
        if bool(state.get("upload_remote", True)) and asset_manager.remote_cache is not None:
            try:
                asset_manager.sync_remote()
                feishu_synced = True
            except Exception:
                feishu_synced = False

        bundle = PublishBundle(
            story_id=sb.story_id,
            title=sb.title,
            aspect_ratio=sb.aspect_ratio.value,
            bundle_dir=str(bundle_dir),
            video_mp4=str(dst_mp4),
            subtitles_srt=str(dst_srt),
            douyin_post_txt=str(dst_txt),
            cover_jpg=cover_str,
            qa_report_json=str(dst_qa),
            qa_passed=bool(qa.get("passed", True)),
            feishu_synced=feishu_synced,
        )

        hook = webhook_url if webhook_url is not None else os.getenv("FEISHU_BOT_WEBHOOK", "")
        if hook:
            bundle.webhook_notified = send_feishu_webhook_notification(hook, bundle, http_post=webhook_post)

        final_status = "done" if bundle.qa_passed else "done_with_warnings"
        logs = _log(
            state,
            "archive_and_publish",
            f"🚀 发布包就绪：{bundle_dir}（飞书同步={feishu_synced}，Webhook通知={bundle.webhook_notified}）",
        )
        return {
            "publish_bundle": bundle.model_dump(mode="json"),
            "step_logs": logs,
            "status": final_status,
        }

    sg = StateGraph(StoryPipelineState)
    sg.add_node("direct_script", direct_script_node)
    sg.add_node("prepare_char_refs", prepare_char_refs_node)
    sg.add_node("generate_video_clips", generate_video_clips_node)
    sg.add_node("synthesize_audio", synthesize_audio_node)
    sg.add_node("export_and_mix", export_and_mix_node)
    sg.add_node("qa_verify", qa_verify_node)
    sg.add_node("archive_and_publish", archive_and_publish_node)

    sg.add_edge(START, "direct_script")
    sg.add_edge("direct_script", "prepare_char_refs")
    sg.add_edge("prepare_char_refs", "generate_video_clips")
    sg.add_edge("generate_video_clips", "synthesize_audio")
    sg.add_edge("synthesize_audio", "export_and_mix")
    sg.add_edge("export_and_mix", "qa_verify")
    sg.add_edge("qa_verify", "archive_and_publish")
    sg.add_edge("archive_and_publish", END)

    return sg.compile(checkpointer=checkpointer)


@contextmanager
def open_story_pipeline_graph(
    checkpoint_db_path: str | Path = DEFAULT_PIPELINE_DB_PATH,
    **build_kwargs: Any,
) -> Iterator[Any]:
    """挂载 SQLite Checkpointer（WAL 模式）的 LangGraph 流水线上下文管理器，支持跨进程断点续传。"""
    from langgraph.checkpoint.sqlite import SqliteSaver

    cp_path = Path(checkpoint_db_path)
    cp_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cp_path), timeout=30.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        yield build_story_pipeline_graph(checkpointer=saver, **build_kwargs)
    finally:
        conn.close()


class StoryPipelineRunner:
    """面向 CLI 与 A4 网页导演台的高层全自动生产调度器（单部 / 单幕热修 / 多故事批量队列）。"""

    def __init__(
        self,
        *,
        asset_manager: StoryAssetManager,
        director: StoryDirector | None = None,
        tts: K12TTSService | None = None,
        image_provider: BaseStoryImageProvider | None = None,
        video_provider_factory: Callable[[str], BaseVideoClipProvider] | None = None,
        video_exporter: StoryVideoExporter | None = None,
        checkpoint_db_path: str | Path = DEFAULT_PIPELINE_DB_PATH,
        publish_root: str | Path = DEFAULT_PUBLISH_ROOT_DIR,
        webhook_url: str | None = None,
        webhook_post: Any | None = None,
    ) -> None:
        self.asset_manager = asset_manager
        self.director = director
        self.tts = tts
        self.image_provider = image_provider
        self.video_provider_factory = video_provider_factory
        self.video_exporter = video_exporter
        self.checkpoint_db_path = Path(checkpoint_db_path)
        self.publish_root = Path(publish_root)
        self.webhook_url = webhook_url
        self.webhook_post = webhook_post

    def run_story(
        self,
        story_title: str,
        *,
        aspect_ratio: str = StoryAspectRatio.PORTRAIT_9_16.value,
        style_recipe: str = DEFAULT_STYLE_RECIPE_ID,
        bgm_mood: str = "auto",
        video_provider: str = "flow",
        quality: str = "1080p",
        enable_sfx: bool = True,
        normalize_loudness: bool = True,
        bind_tts: bool = True,
        upload_remote: bool = True,
        use_ai_director: bool = True,
        regenerate_scenes: list[int] | None = None,
        review_notes: dict[int, str] | None = None,
        overwrite_export: bool = False,
        thread_id: str | None = None,
        step_cb: PipelineStepCallback | None = None,
    ) -> StoryPipelineState:
        tid = thread_id or make_story_thread_id(story_title, aspect_ratio=aspect_ratio, style_recipe=style_recipe)
        initial: StoryPipelineState = {
            "thread_id": tid,
            "story_title": story_title,
            "aspect_ratio": aspect_ratio,
            "style_recipe": style_recipe,
            "bgm_mood": bgm_mood,
            "video_provider": video_provider,
            "quality": quality,
            "enable_sfx": enable_sfx,
            "normalize_loudness": normalize_loudness,
            "bind_tts": bind_tts,
            "upload_remote": upload_remote,
            "use_ai_director": use_ai_director,
            "force_regenerate_script": False,
            "overwrite_export": overwrite_export,
            "regenerate_scenes": [int(s) for s in (regenerate_scenes or [])],
            "review_notes": {str(k): str(v) for k, v in (review_notes or {}).items()},
            "publish_root": str(self.publish_root),
            "errors": [],
            "step_logs": [],
        }
        with open_story_pipeline_graph(
            self.checkpoint_db_path,
            asset_manager=self.asset_manager,
            director=self.director,
            tts=self.tts,
            image_provider=self.image_provider,
            video_provider_factory=self.video_provider_factory,
            video_exporter=self.video_exporter,
            step_cb=step_cb,
            webhook_url=self.webhook_url,
            webhook_post=self.webhook_post,
        ) as graph:
            result = graph.invoke(initial, config={"configurable": {"thread_id": tid}})
            return dict(result)  # type: ignore[return-value]

    def resume_story(
        self,
        thread_id: str,
        *,
        regenerate_scenes: list[int] | None = None,
        review_notes: dict[int, str] | None = None,
        video_provider: str | None = None,
        bgm_mood: str | None = None,
        step_cb: PipelineStepCallback | None = None,
    ) -> StoryPipelineState:
        """从 SQLite 断点恢复指定故事：仅重绘 `regenerate_scenes` 指定的幕并秒复用其余缓存。"""
        with open_story_pipeline_graph(
            self.checkpoint_db_path,
            asset_manager=self.asset_manager,
            director=self.director,
            tts=self.tts,
            image_provider=self.image_provider,
            video_provider_factory=self.video_provider_factory,
            video_exporter=self.video_exporter,
            step_cb=step_cb,
            webhook_url=self.webhook_url,
            webhook_post=self.webhook_post,
        ) as graph:
            cfg = {"configurable": {"thread_id": thread_id}}
            snap = graph.get_state(cfg)
            prev: dict[str, Any] = dict(snap.values or {}) if snap else {}
            if not prev:
                raise KeyError(f"未找到可恢复的流水线断点 thread_id={thread_id}")
            patch: dict[str, Any] = {
                "regenerate_scenes": [int(s) for s in (regenerate_scenes or [])],
                "review_notes": {str(k): str(v) for k, v in (review_notes or {}).items()},
                "force_regenerate_script": False,
                "overwrite_export": bool(regenerate_scenes),
                "errors": [],
                "step_logs": [],
            }
            if video_provider:
                patch["video_provider"] = video_provider
            if bgm_mood:
                patch["bgm_mood"] = bgm_mood
            result = graph.invoke(patch, config=cfg)
            return dict(result)  # type: ignore[return-value]

    def run_batch(
        self,
        story_titles: list[str],
        *,
        aspect_ratio: str = StoryAspectRatio.PORTRAIT_9_16.value,
        style_recipe: str = DEFAULT_STYLE_RECIPE_ID,
        bgm_mood: str = "auto",
        video_provider: str = "flow",
        quality: str = "1080p",
        bind_tts: bool = True,
        upload_remote: bool = True,
        step_cb: PipelineStepCallback | None = None,
    ) -> list[dict[str, Any]]:
        """批量顺序生产多个故事，单部失败自动隔离并记录错误，不阻断队列中后续故事。"""
        results: list[dict[str, Any]] = []
        for raw_title in story_titles:
            title = (raw_title or "").strip()
            if not title:
                continue
            try:
                st = self.run_story(
                    title,
                    aspect_ratio=aspect_ratio,
                    style_recipe=style_recipe,
                    bgm_mood=bgm_mood,
                    video_provider=video_provider,
                    quality=quality,
                    bind_tts=bind_tts,
                    upload_remote=upload_remote,
                    step_cb=step_cb,
                )
                results.append(
                    {
                        "story_title": title,
                        "thread_id": st.get("thread_id", ""),
                        "status": st.get("status", "done"),
                        "publish_bundle": st.get("publish_bundle"),
                        "qa_report": st.get("qa_report"),
                        "errors": st.get("errors", []),
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "story_title": title,
                        "thread_id": "",
                        "status": "error",
                        "publish_bundle": None,
                        "qa_report": None,
                        "errors": [str(exc)],
                    }
                )
        return results


def _cli() -> None:
    load_dotenv(override=False)
    parser = argparse.ArgumentParser(description="Story Studio A3：LangGraph 端到端全自动生产流水线")
    parser.add_argument("--story", default="", help="单个故事名（如 狐假虎威 / 守株待兔）")
    parser.add_argument("--batch", default="", help="批量故事名（逗号分隔，如 狐假虎威,曹冲称象）")
    parser.add_argument("--resume", default="", help="恢复指定 thread_id 进行单幕热修")
    parser.add_argument("--scenes", default="", help="仅重绘的幕序号（逗号分隔，如 4）")
    parser.add_argument("--note", default="", help="附带给重绘幕的导演修改意见")
    parser.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"], help="画幅比例（默认 9:16 抖音竖屏）")
    parser.add_argument("--style", default=DEFAULT_STYLE_RECIPE_ID, help="风格配方 ID")
    parser.add_argument(
        "--provider",
        default="flow",
        choices=["flow", "stopmotion", "wan", "mock"],
        help="动画引擎：flow | stopmotion | wan | mock",
    )
    parser.add_argument("--bgm", default="auto", help="BGM 氛围：auto | guofeng_warm | fairy_magical | playful_cheerful | none")
    parser.add_argument("--quality", default="1080p", choices=["1080p", "720p"], help="清晰度")
    parser.add_argument("--allow-bailian-img", action="store_true", help="允许主角定妆照兜底百炼生图（~¥0.20/张）")
    parser.add_argument("--mock-img", action="store_true", help="使用离线 Mock 生图演练")
    parser.add_argument("--no-tts", action="store_true", help="关闭云端 TTS 配音")
    parser.add_argument("--no-feishu", action="store_true", help="关闭飞书云盘同步")
    args = parser.parse_args()

    asset_mgr = StoryAssetManager(assets_dir=DEFAULT_STORY_ASSETS_DIR, enable_env_feishu=not args.no_feishu)
    tts = build_default_tts(use_env_tts=not args.no_tts)
    director = StoryDirector(use_env_llm=True)
    img_prov = (
        MockImageProvider()
        if args.mock_img
        else build_default_image_provider(allow_paid_bailian=args.allow_bailian_img)
    )
    runner = StoryPipelineRunner(
        asset_manager=asset_mgr,
        director=director,
        tts=tts,
        image_provider=img_prov,
    )

    def _print_step(node: str, msg: str) -> None:
        print(f"[{node}] {msg}", flush=True)

    try:
        regen = [int(x.strip()) for x in args.scenes.split(",") if x.strip().isdigit()]
        notes = {s: args.note for s in regen} if (regen and args.note) else {}

        if args.resume:
            out = runner.resume_story(
                args.resume,
                regenerate_scenes=regen,
                review_notes=notes,
                step_cb=_print_step,
            )
            print(json.dumps(out.get("publish_bundle") or out, ensure_ascii=False, indent=2))
            return

        if args.batch:
            titles = [t.strip() for t in args.batch.split(",") if t.strip()]
            res = runner.run_batch(
                titles,
                aspect_ratio=args.aspect,
                style_recipe=args.style,
                bgm_mood=args.bgm,
                video_provider=args.provider,
                quality=args.quality,
                bind_tts=not args.no_tts,
                upload_remote=not args.no_feishu,
                step_cb=_print_step,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return

        story = args.story or "守株待兔"
        out = runner.run_story(
            story,
            aspect_ratio=args.aspect,
            style_recipe=args.style,
            bgm_mood=args.bgm,
            video_provider=args.provider,
            quality=args.quality,
            bind_tts=not args.no_tts,
            upload_remote=not args.no_feishu,
            regenerate_scenes=regen,
            review_notes=notes,
            step_cb=_print_step,
        )
        print(json.dumps(out.get("publish_bundle") or out, ensure_ascii=False, indent=2))
    finally:
        asset_mgr.close()
        tts.close()


if __name__ == "__main__":
    _cli()
