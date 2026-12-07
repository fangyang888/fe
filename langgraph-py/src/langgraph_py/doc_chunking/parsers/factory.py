"""文档解析器统一工厂接口：一行代码或一行 .env 随时在 Docling 与 阿里云 DocMind 之间自由切换！

3 种切换方式（任选其一，其余所有切片/检索代码 0 改动）：

方式 1（代码传字符串）：
    parser = create_parser("docling")   # 本地免费开源（默认）
    parser = create_parser("aliyun")    # 随时切回阿里云文档解析（大模型版）
    parser = create_parser("markdown")  # 仅本地 Markdown

方式 2（在 .env 里全局配置，改配置不用改代码）：
    DOC_PARSER_PROVIDER=docling   # 或改成 DOC_PARSER_PROVIDER=aliyun

方式 3（在 KnowledgeBaseManager 运行过程中热切换）：
    kb.switch_parser("aliyun")
    kb.switch_parser("docling")
"""

import os
from typing import Any, Literal

from dotenv import load_dotenv

from .aliyun_docmind_parser import AliyunDocMindParser
from .base import BaseDocumentParser
from .docling_parser import DoclingParser
from .markdown_parser import MarkdownParser

ParserProvider = Literal["docling", "aliyun", "markdown"]

# 允许一些顺手的别名，防止记错名字
_PROVIDER_ALIASES: dict[str, ParserProvider] = {
    "docling": "docling",
    "local": "docling",
    "aliyun": "aliyun",
    "docmind": "aliyun",
    "aliyun_docmind": "aliyun",
    "markdown": "markdown",
    "md": "markdown",
}


def resolve_parser_provider(provider: str | None = None) -> ParserProvider:
    """解析最终生效的解析器提供方（优先级：显式传参 > .env 中的 DOC_PARSER_PROVIDER > 默认 'docling'）。"""
    load_dotenv()
    raw = (provider or os.getenv("DOC_PARSER_PROVIDER") or "docling").strip().lower()
    resolved = _PROVIDER_ALIASES.get(raw)
    if resolved is None:
        supported = sorted(set(_PROVIDER_ALIASES.values()))
        raise ValueError(
            f"不支持的解析器类型: {raw!r}。可选值: {supported}（也可在 .env 中设置 DOC_PARSER_PROVIDER）"
        )
    return resolved


def create_parser(
    provider: str | None = None,
    **kwargs: Any,
) -> BaseDocumentParser:
    """解析器统一工厂：按名称创建对应的 BaseDocumentParser 实例。

    参数说明：
        provider: "docling"（默认本地免费）| "aliyun"（阿里云文档解析大模型版）| "markdown"（纯本地 MD）
                  不传时自动读取环境变量 `DOC_PARSER_PROVIDER`（默认 "docling"）
        **kwargs: 透传给对应解析器的初始化参数，例如：
                  - create_parser("docling", enable_ocr=False)
                  - create_parser("aliyun", formula_enhancement=True)
    """
    resolved = resolve_parser_provider(provider)
    if resolved == "docling":
        return DoclingParser(**kwargs)
    if resolved == "aliyun":
        return AliyunDocMindParser(**kwargs)
    return MarkdownParser()
