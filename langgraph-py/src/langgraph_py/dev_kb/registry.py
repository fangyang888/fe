"""公司研发与个人编程知识库注册表（支持飞书 Wiki / 本地目录 / 预留阿里云 OSS）。

设计原则：
- 数据物理隔离在 `data/dev_kb_data/`（已加入 `.gitignore`，与 K12 的 `data/k12_kb_data/` 完全分离）；
- 代码与 `k12_tutor/` 零耦合，只单向复用 `doc_chunking` 通用引擎；
- 统一 `SourceType`（`feishu` / `local` / `oss`）与 `source_uri` 契约，未来接入阿里云 OSS 无需改上层代码。
"""

from __future__ import annotations

from enum import Enum
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DEV_KB_DIR = _PROJECT_ROOT / "data" / "dev_kb_data"
DEFAULT_COMPANY_KB_ID = "company_feishu"


class SourceType(str, Enum):
    """统一数据源类型（与设计文档 v3.0 第 1.2 节对齐）。"""

    FEISHU = "feishu"  # 飞书知识库（Wiki Space / 子节点，支持 docx + 上传附件）
    LOCAL = "local"    # 本地文档/笔记目录（Markdown / TXT / PDF / DOCX）
    OSS = "oss"        # 预留：阿里云 OSS Bucket + Prefix


class KBSourceConfig(BaseModel):
    """单个知识库的数据源配置。"""

    kb_id: str = Field(description="逻辑知识库 ID，如 'company_feishu' / 'study_frontend_js'")
    source_type: SourceType = Field(default=SourceType.FEISHU)
    description: str = Field(default="", description="用途说明，便于多库路由和 Agent 识别")
    enabled: bool = Field(default=True)

    # ---- 飞书数据源参数（source_type == "feishu"）----
    space_id: str | None = Field(default=None, description="飞书知识空间 ID（可留空自动识别）")
    space_name: str | None = Field(default=None, description="飞书知识空间名称，如 'AI_REG'")
    wiki_url_or_token: str | None = Field(default=None, description="任意飞书知识库页面链接或 node_token")
    parent_node_token: str | None = Field(default=None, description="仅同步某个子目录节点下的文档")
    recursive: bool = Field(default=True)
    delete_removed: bool = Field(default=True, description="飞书删文档时是否同步清理本地索引")

    # ---- 本地目录参数（source_type == "local"）----
    local_path: str | None = Field(default=None, description="本地文件夹路径")
    extensions: list[str] = Field(
        default_factory=lambda: [".md", ".txt", ".pdf", ".docx", ".pptx"],
    )

    # ---- 阿里云 OSS 预留参数（source_type == "oss"）----
    oss_bucket: str | None = Field(default=None, description="预留：OSS Bucket 名称（默认可读 OSS_BUCKET_NAME）")
    oss_prefix: str = Field(default="", description="预留：OSS 目录前缀，如 'company/docs/'")
    oss_endpoint: str | None = Field(default=None, description="预留：OSS Endpoint（默认可读 OSS_ENDPOINT）")

    def source_uri(self) -> str:
        """返回标准化的原件来源 URI（便于溯源与后续前端跳转）。"""
        if self.source_type == SourceType.FEISHU:
            target = self.space_id or self.space_name or self.wiki_url_or_token or "auto"
            return f"feishu://wiki/{target}"
        if self.source_type == SourceType.OSS:
            bucket = self.oss_bucket or os.getenv("OSS_BUCKET_NAME") or "unset-bucket"
            prefix = self.oss_prefix.lstrip("/")
            return f"oss://{bucket}/{prefix}"
        return f"file://{self.local_path or ''}"


class DevKBConfig(BaseModel):
    """公司与个人研发知识库总配置（默认落盘于 `data/dev_kb_data/sources.json`，不入 Git）。"""

    storage_dir: str = Field(default=str(DEFAULT_DEV_KB_DIR))
    parser_provider: str = Field(default="docling", description="附件解析器：docling（默认本地免费）| aliyun")
    enable_ocr: bool = Field(default=False, description="Docling 解析 PDF 时是否开启 OCR")
    sources: list[KBSourceConfig] = Field(default_factory=list)

    def get_source(self, kb_id: str) -> KBSourceConfig | None:
        for src in self.sources:
            if src.kb_id == kb_id:
                return src
        return None

    def upsert_source(self, source: KBSourceConfig) -> None:
        for idx, existing in enumerate(self.sources):
            if existing.kb_id == source.kb_id:
                self.sources[idx] = source
                return
        self.sources.append(source)


def default_dev_kb_config(storage_dir: str | Path = DEFAULT_DEV_KB_DIR) -> DevKBConfig:
    """生成开箱即用的默认配置：预置 1 条飞书公司知识库数据源（自动识别可见空间）。"""
    return DevKBConfig(
        storage_dir=str(storage_dir),
        sources=[
            KBSourceConfig(
                kb_id=DEFAULT_COMPANY_KB_ID,
                source_type=SourceType.FEISHU,
                description="公司研发知识库（从飞书知识空间自动增量同步：协议/接口/规范文档）",
                delete_removed=True,
            )
        ],
    )


def load_dev_kb_config(
    config_path: str | Path | None = None,
    storage_dir: str | Path = DEFAULT_DEV_KB_DIR,
) -> DevKBConfig:
    """加载 `sources.json`；文件不存在时返回默认飞书配置。"""
    resolved_storage = Path(storage_dir)
    if not resolved_storage.is_absolute():
        resolved_storage = (_PROJECT_ROOT / resolved_storage).resolve()
    path = Path(config_path) if config_path else (resolved_storage / "sources.json")
    if not path.exists():
        return default_dev_kb_config(storage_dir=resolved_storage)
    cfg = DevKBConfig.model_validate_json(path.read_text(encoding="utf-8"))
    if config_path is None:
        # 显式按 storage_dir 加载时，以当前目录为准，避免拷贝/迁移目录后仍指向旧路径
        cfg.storage_dir = str(resolved_storage)
    else:
        cfg_dir = Path(cfg.storage_dir)
        if not cfg_dir.is_absolute():
            cfg.storage_dir = str((_PROJECT_ROOT / cfg_dir).resolve())
    return cfg


def save_dev_kb_config(
    config: DevKBConfig,
    config_path: str | Path | None = None,
) -> Path:
    """持久化保存知识库源配置到 `sources.json`（默认放在被 .gitignore 忽略的 data/dev_kb_data/）。"""
    path = Path(config_path) if config_path else (Path(config.storage_dir) / "sources.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return path


def describe_sources(config: DevKBConfig) -> str:
    """格式化打印当前已注册的所有数据源（用于 Notebook / 终端核对）。"""
    lines = [f"📦 研发知识库目录: {config.storage_dir} | 解析器: {config.parser_provider}"]
    for s in config.sources:
        flag = "启用" if s.enabled else "停用"
        lines.append(
            f"- [{flag}] kb_id=`{s.kb_id}` | type=`{s.source_type.value}` | uri=`{s.source_uri()}`"
            + (f" | {s.description}" if s.description else "")
        )
    return "\n".join(lines)
