"""文档解析器子包（统一工厂切换 + Markdown 本地 + Docling 免费开源 + 阿里云 DocMind 云端）。"""

from .aliyun_docmind_parser import AliyunDocMindParser, parse_html_table
from .base import BaseDocumentParser
from .docling_parser import DoclingParser
from .factory import ParserProvider, create_parser, resolve_parser_provider
from .feishu_parser import FeishuAPIError, FeishuClient, FeishuDocParser, extract_wiki_node_token
from .markdown_parser import MarkdownParser, format_tree

__all__ = [
    "BaseDocumentParser",
    "MarkdownParser",
    "DoclingParser",
    "AliyunDocMindParser",
    "FeishuClient",
    "FeishuAPIError",
    "FeishuDocParser",
    "extract_wiki_node_token",
    "ParserProvider",
    "create_parser",
    "resolve_parser_provider",
    "parse_html_table",
    "format_tree",
]
