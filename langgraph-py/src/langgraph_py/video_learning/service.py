"""视频学习库门面服务（VideoLearningKB）：零侵入组合复用 `doc_chunking.KnowledgeBaseManager`。

独立存储目录：默认 `data/video_kb_data/`（内含 inbox/、keyframes/、breakdowns/、kb_meta.db、kb_milvus.db），
完全不改动也不污染 `src/langgraph_py/doc_chunking` 与已有文档知识库。

最简 4 行用法：
    from langgraph_py.video_learning import VideoLearningKB

    with VideoLearningKB() as vkb:
        vkb.ingest_video("data/video_kb_data/inbox/reference.mp4", user_notes="喜欢0:05一抹光扫过建筑的感觉")
        res = vkb.search("一抹光 扫屏 现代建筑 运镜")
        print(res.to_markdown())

命令行用法：
    uv run python -m langgraph_py.video_learning.service --ingest path/to/ref.mp4 --notes "喜欢第5秒光效"
    uv run python -m langgraph_py.video_learning.service --ingest-inbox
    uv run python -m langgraph_py.video_learning.service --search "一抹光 现代建筑 转场"
    uv run python -m langgraph_py.video_learning.service --ask "总结库里最有高级感的一抹光建筑开场怎么拍？"
    uv run python -m langgraph_py.video_learning.service --list
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from langgraph_py.doc_chunking import (
    FileIngestReport,
    FileRecord,
    KnowledgeBaseManager,
    QAResult,
    RetrievalResult,
    build_kb_agent,
    compute_file_sha256,
    compute_text_sha256,
)

from .analyzer import BaseVideoAnalyzer, create_video_analyzer
from .scene_splitter import split_video_into_shots
from .schemas import VideoBreakdown
from .tree_builder import build_video_tree, save_breakdown_artifacts

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VIDEO_KB_DIR = REPO_ROOT / "data" / "video_kb_data"
DEFAULT_VIDEO_KB_ID = "video_learning"
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}

VIDEO_DIRECTOR_SYSTEM_PROMPT = """你是一位资深的商业建筑宣传片与动态视觉导演助手，配备团队的「视频拉片学习库」检索与深读工具。
工作规则：
1. 回答如何设计分镜、光效（「一抹光」等）、3D 材质质感、转场手法、空间文字排版或 Veo Prompt 时，必须先检索视频学习库，引用真实入库过的参考镜头；
2. 看到 `{{REF:doc_id|...}}` 占位符时，按需展开对应的关键帧图片卡片和可复用 Prompt 代码块；
3. 输出面向实战落地：给出具体镜头时长（秒）、景别运镜、光影材质细节、转场机制与可直接复制的英文 Veo / 生图 Prompt 骨架，并附参考镜头出处与本地关键帧路径。"""


def _safe_video_id(video_path: Path, sha256_hex: str) -> str:
    stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", video_path.stem).strip("_") or "video"
    return f"{stem[:36]}_{sha256_hex[:8]}"


class VideoIngestOutcome(BaseModel):
    """单条参考视频拉片入库结果。"""

    video_id: str
    video_path: str
    shot_count: int
    analyzer_name: str
    markdown_path: str = ""
    json_path: str = ""
    keyframes_dir: str = ""
    ingest_report: FileIngestReport

    def summary(self) -> str:
        return (
            f"🎬 视频入库完成：{self.video_id}（{self.shot_count} 镜头 | 分析器={self.analyzer_name}）\n"
            f"   {self.ingest_report.summary()}\n"
            f"   拉片笔记：{self.markdown_path}\n"
            f"   关键帧目录：{self.keyframes_dir}"
        )


class BatchVideoIngestSummary(BaseModel):
    """目录批量同步汇总结果。"""

    folder: str
    kb_id: str
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: list[str] = Field(default_factory=list)
    outcomes: list[VideoIngestOutcome] = Field(default_factory=list)

    def summary(self) -> str:
        return (
            f"📦 视频目录同步完成：{self.folder} (kb={self.kb_id})\n"
            f"   新增={self.added} | 更新={self.updated} | 跳过(0费用)={self.skipped} | 失败={len(self.failed)}"
        )


class VideoLearningKB:
    """独立视频拉片学习库服务（组合复用 `doc_chunking.KnowledgeBaseManager`，零修改 doc_chunking）。"""

    def __init__(
        self,
        storage_dir: str | Path = DEFAULT_VIDEO_KB_DIR,
        kb_id: str = DEFAULT_VIDEO_KB_ID,
        analyzer: BaseVideoAnalyzer | str = "auto",
        analyzer_kwargs: dict[str, Any] | None = None,
        kb: KnowledgeBaseManager | None = None,
        kb_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.storage_dir = Path(storage_dir).resolve()
        self.kb_id = kb_id
        self.inbox_dir = self.storage_dir / "inbox"
        self.keyframes_root = self.storage_dir / "keyframes"
        self.breakdowns_dir = self.storage_dir / "breakdowns"
        for d in (self.storage_dir, self.inbox_dir, self.keyframes_root, self.breakdowns_dir):
            d.mkdir(parents=True, exist_ok=True)

        self.analyzer: BaseVideoAnalyzer = (
            analyzer
            if isinstance(analyzer, BaseVideoAnalyzer)
            else create_video_analyzer(analyzer, **(analyzer_kwargs or {}))
        )
        self._owns_kb = kb is None
        self.kb = kb or KnowledgeBaseManager(
            storage_dir=self.storage_dir,
            parser_provider="markdown",
            collection_name="video_learning_chunks",
            **(kb_kwargs or {}),
        )

    def close(self) -> None:
        if self._owns_kb:
            self.kb.close()

    def __enter__(self) -> VideoLearningKB:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def ingest_video(
        self,
        video_path: str | Path,
        *,
        title: str | None = None,
        user_notes: str = "",
        tags: list[str] | None = None,
        cut_threshold: float = 0.42,
        min_shot_sec: float = 1.6,
        max_shot_sec: float = 7.5,
        max_shots: int = 24,
        force: bool = False,
        kb_id: str | None = None,
    ) -> VideoIngestOutcome:
        """将单条参考视频自动拉片并幂等入库到 Milvus + SQLite。

        若视频指纹、用户批注与分析器未变且非 force，则 0 费用直接跳过（连 VLM 和 Embedding 都不重复调！）。
        """
        vpath = Path(video_path).resolve()
        if not vpath.exists():
            raise FileNotFoundError(f"找不到参考视频: {vpath}")

        target_kb = kb_id or self.kb_id
        file_sha = compute_file_sha256(vpath)
        video_id = _safe_video_id(vpath, file_sha)
        file_name = f"{vpath.name}::video_breakdown"
        composite_hash = compute_text_sha256(
            f"{file_sha}|{self.analyzer.name}|{user_notes.strip()}|{','.join(sorted(tags or []))}"
        )

        # 幂等前置校验：内容、批注、分析器完全没变 -> 连抽帧和 VLM 都 0 费用跳过！
        existing = self.kb.docstore.get_file_by_name(kb_id=target_kb, file_name=file_name)
        kf_dir = self.keyframes_root / video_id
        md_path = self.breakdowns_dir / f"{video_id}.md"
        json_path = self.breakdowns_dir / f"{video_id}.json"

        if existing and existing.status == "ready" and existing.content_hash == composite_hash and not force:
            skipped_report = FileIngestReport(
                action="skipped",
                kb_id=target_kb,
                file_id=existing.file_id,
                file_name=file_name,
                content_hash=composite_hash,
                doc_count=existing.doc_count,
                chunk_count=existing.chunk_count,
                cache_hits=0,
                api_embedded=0,
            )
            shot_count = 0
            if json_path.exists():
                try:
                    shot_count = len(VideoBreakdown.model_validate_json(json_path.read_text(encoding="utf-8")).shots)
                except Exception:
                    pass
            return VideoIngestOutcome(
                video_id=video_id,
                video_path=str(vpath),
                shot_count=shot_count,
                analyzer_name=self.analyzer.name,
                markdown_path=str(md_path) if md_path.exists() else "",
                json_path=str(json_path) if json_path.exists() else "",
                keyframes_dir=str(kf_dir),
                ingest_report=skipped_report,
            )

        # 1. 本地镜头切分 + 关键帧抽帧 + 音轨能量与主色提取
        meta, shots = split_video_into_shots(
            vpath,
            kf_dir,
            cut_threshold=cut_threshold,
            min_shot_sec=min_shot_sec,
            max_shot_sec=max_shot_sec,
            max_shots=max_shots,
        )

        # 2. 多模态视觉拉片拆解（或离线启发式兜底）
        breakdown = self.analyzer.analyze(
            meta,
            shots,
            video_id=video_id,
            title=title or vpath.stem,
            user_notes=user_notes,
            extra_tags=tags,
        )

        # 3. 落盘保存可人工微调的拉片 Markdown + JSON 档案
        md_saved, json_saved = save_breakdown_artifacts(breakdown, self.breakdowns_dir)

        # 4. 构建 doc_chunking.TreeNode 并直接调用现有 KnowledgeBaseManager.add_tree() 入库！
        tree = build_video_tree(breakdown)
        report = self.kb.add_tree(
            kb_id=target_kb,
            tree=tree,
            file_name=file_name,
            content_hash=composite_hash,
            file_path=str(vpath),
            force=force,
        )

        return VideoIngestOutcome(
            video_id=video_id,
            video_path=str(vpath),
            shot_count=len(shots),
            analyzer_name=breakdown.analyzer_name,
            markdown_path=str(md_saved),
            json_path=str(json_saved),
            keyframes_dir=str(kf_dir),
            ingest_report=report,
        )

    def ingest_breakdown_markdown(
        self,
        md_path: str | Path,
        *,
        force: bool = False,
        kb_id: str | None = None,
    ) -> FileIngestReport:
        """如果你人工修改了 `breakdowns/*.md` 拉片笔记，可直接用此方法重新入库（走现有 MarkdownParser）！"""
        return self.kb.add_file(kb_id=kb_id or self.kb_id, file_path=md_path, force=force)

    def ingest_folder(
        self,
        folder: str | Path | None = None,
        *,
        user_notes: str = "",
        tags: list[str] | None = None,
        force: bool = False,
        kb_id: str | None = None,
    ) -> BatchVideoIngestSummary:
        """批量扫描目录（默认 `data/video_kb_data/inbox/`）中的所有参考视频并增量入库。"""
        target_dir = Path(folder).resolve() if folder else self.inbox_dir
        target_kb = kb_id or self.kb_id
        summary = BatchVideoIngestSummary(folder=str(target_dir), kb_id=target_kb)
        if not target_dir.exists():
            return summary

        video_files = sorted(
            p for p in target_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTS
        )
        for vf in video_files:
            try:
                outcome = self.ingest_video(vf, user_notes=user_notes, tags=tags, force=force, kb_id=target_kb)
                summary.outcomes.append(outcome)
                act = outcome.ingest_report.action
                if act == "added":
                    summary.added += 1
                elif act == "updated":
                    summary.updated += 1
                else:
                    summary.skipped += 1
            except Exception as exc:
                summary.failed.append(f"{vf.name}: {type(exc).__name__}: {exc}")
        return summary

    def list_videos(self, kb_id: str | None = None) -> list[FileRecord]:
        return self.kb.list_files(kb_id=kb_id or self.kb_id)

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        kb_id: str | None = None,
        **kwargs: Any,
    ) -> RetrievalResult:
        """按视觉风格、运镜、光效、转场或建筑材质检索参考镜头与配方。"""
        return self.kb.search(kb_id=kb_id or self.kb_id, query=query, top_k=top_k, **kwargs)

    def ask(
        self,
        question: str,
        *,
        top_k: int = 5,
        kb_id: str | None = None,
        **kwargs: Any,
    ) -> QAResult:
        """基于已入库参考视频回答导演策划问题（带出处与参考镜头路径）。"""
        return self.kb.ask(
            kb_id=kb_id or self.kb_id,
            question=question,
            top_k=top_k,
            system_prompt=VIDEO_DIRECTOR_SYSTEM_PROMPT,
            **kwargs,
        )

    def create_director_agent(self, model: Any = None, kb_id: str | None = None) -> Any:
        """构建一个绑定本视频学习库的 LangGraph 导演 Agent（复用 doc_chunking.build_kb_agent）。"""
        return build_kb_agent(
            kb=self.kb,
            kb_id=kb_id or self.kb_id,
            model=model,
            system_prompt=VIDEO_DIRECTOR_SYSTEM_PROMPT,
        )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="独立视频拉片学习库（VideoLearningKB）CLI")
    parser.add_argument("--storage", default=str(DEFAULT_VIDEO_KB_DIR), help="视频学习库数据目录")
    parser.add_argument("--kb-id", default=DEFAULT_VIDEO_KB_ID, help="知识库 ID")
    parser.add_argument("--analyzer", default="auto", choices=["auto", "gemini", "dashscope", "openai", "local"])
    parser.add_argument("--ingest", help="单条参考视频路径（.mp4/.mov）")
    parser.add_argument("--ingest-inbox", action="store_true", help="扫描 inbox 目录批量增量入库")
    parser.add_argument("--ingest-dir", help="扫描指定目录批量增量入库")
    parser.add_argument("--notes", default="", help="用户重点批注（如：最喜欢0:05的光效）")
    parser.add_argument("--tags", default="", help="逗号分隔的自定义风格标签")
    parser.add_argument("--force", action="store_true", help="强制重新拉片并覆盖旧记录")
    parser.add_argument("--search", help="语义+关键词混合检索参考镜头")
    parser.add_argument("--ask", help="向视频学习库提问（生成带出处的导演参考方案）")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--list", action="store_true", help="列出已入库的全部参考视频")
    args = parser.parse_args()

    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    with VideoLearningKB(storage_dir=args.storage, kb_id=args.kb_id, analyzer=args.analyzer) as vkb:
        if args.ingest:
            out = vkb.ingest_video(args.ingest, user_notes=args.notes, tags=tags, force=args.force)
            print(out.summary())
        if args.ingest_inbox:
            res = vkb.ingest_folder(user_notes=args.notes, tags=tags, force=args.force)
            print(res.summary())
        if args.ingest_dir:
            res = vkb.ingest_folder(args.ingest_dir, user_notes=args.notes, tags=tags, force=args.force)
            print(res.summary())
        if args.list:
            files = vkb.list_videos()
            if not files:
                print("（视频学习库当前为空，把参考视频放入 data/video_kb_data/inbox/ 后运行 --ingest-inbox）")
            for f in files:
                print(f"- [{f.status}] {f.file_name} | docs={f.doc_count} chunks={f.chunk_count} | {f.file_path}")
        if args.search:
            ans = vkb.search(args.search, top_k=args.top_k)
            print(ans.to_markdown(clean_refs=True, show_trace=True))
        if args.ask:
            qa = vkb.ask(args.ask, top_k=args.top_k)
            print(qa.to_markdown())


if __name__ == "__main__":
    _cli()
