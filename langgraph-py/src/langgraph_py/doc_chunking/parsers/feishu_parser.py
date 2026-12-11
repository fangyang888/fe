"""Step 14：飞书开放平台轻量客户端（FeishuClient）与原生文档结构解析器（FeishuDocParser）。

核心设计亮点：
1. 【零重型 SDK 依赖】：直接用已安装的 `httpx` 调用飞书开放平台官方 REST API（v1/v2/v3），
   代码透明、调试直观，遇到权限/门禁报错还会直接给出精确排查链接。
2. 【原生 Block 树直出 TreeNode】：
   飞书新版云文档（Docx）本身就是结构化的 `blocks` JSON（标题/段落/列表/代码块/表格/图片），
   直接映射成咱们统一的标准结构树 `TreeNode`，无需“先转 Markdown 再二次解析”造成表格或嵌套丢失！
3. 【自动表格还原】：
   原生解析飞书 `block_type=31`（table）与 `block_type=32`（table_cell），支持 `merge_info` 合并单元格
   （row_span / col_span），并复用 `render_markdown_table` 产出干净的标准表格节点。

所需最小只读权限（在飞书开放平台「权限管理 -> 应用身份权限」开通并发布版本）：
- wiki:wiki:readonly      （读取知识空间与目录节点）
- docx:document:readonly  （读取新版云文档 blocks 内容）
- drive:drive:readonly    （下载知识库里上传的 PDF / Word / Markdown / 图片附件）
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from ..schemas import NodeType, TreeNode
from ..table_normalizer import render_markdown_table
from .base import BaseDocumentParser

FEISHU_OPEN_API_BASE = "https://open.feishu.cn/open-apis"

# 飞书 Docx v1 官方代码语言枚举（常用语言映射表，用于给 CodeChunker 提供精确语法树语言）
FEISHU_CODE_LANGUAGES: dict[int, str] = {
    1: "text",
    7: "bash",
    8: "csharp",
    9: "cpp",
    10: "c",
    12: "css",
    18: "dockerfile",
    22: "go",
    24: "html",
    28: "json",
    29: "java",
    30: "javascript",
    32: "kotlin",
    39: "markdown",
    43: "php",
    49: "python",
    53: "rust",
    56: "sql",
    57: "scala",
    60: "shell",
    61: "swift",
    63: "typescript",
    66: "xml",
    67: "yaml",
}

# 飞书 Docx v1 标题块映射（block_type -> (JSON字段名, 标题层级)）
_HEADING_BLOCK_MAP: dict[int, tuple[str, int]] = {
    3: ("heading1", 1),
    4: ("heading2", 2),
    5: ("heading3", 3),
    6: ("heading4", 4),
    7: ("heading5", 5),
    8: ("heading6", 6),
    9: ("heading7", 6),
    10: ("heading8", 6),
    11: ("heading9", 6),
}


class FeishuAPIError(RuntimeError):
    """飞书开放平台接口调用错误（附带错误码与新手友好排查指引）。"""

    def __init__(self, code: int, msg: str, path: str = "", log_id: str = "") -> None:
        self.code = code
        self.msg = msg
        self.path = path
        self.log_id = log_id

        hint = ""
        if code == 99991672:
            hint = (
                "\n👉 原因：应用尚未开通对应只读权限（或开通后未发布新版本）。"
                "\n👉 解决：在飞书开放平台「权限管理 -> 应用身份权限」开通 "
                "wiki:wiki:readonly、docx:document:readonly、drive:drive:readonly，"
                "然后去「版本管理与发布」创建新版本并发布。"
            )
        elif code == 21001:
            hint = (
                "\n👉 原因：当前应用所属账号触发了飞书平台策略拦截（例如个人版/豆包账号）。"
                "\n👉 解决：请切换到标准飞书企业/团队下的自建应用并更新 .env 中的 FEISHU_APP_ID / FEISHU_APP_SECRET。"
            )
        elif code in (131006, 131008, 1770032, 1061004):
            hint = (
                "\n👉 原因：自建应用还没有进入目标知识库/云盘文件夹的协作者名单，或缺少对应读写权限。"
                "\n👉 解决：在飞书云盘/知识库中把该自建应用加为目标目录的「可阅读/可编辑」协作者，"
                "并在开放平台确认已开通并发布 drive:drive 等权限。"
            )

        extra = f" (log_id={log_id})" if log_id else ""
        super().__init__(f"飞书接口调用失败 [{path}] code={code}: {msg}{extra}{hint}")


def extract_wiki_node_token(url_or_token: str) -> str:
    """从飞书知识库链接或纯 token 中提取 node_token。

    示例：
        'https://my.feishu.cn/wiki/Dk08w8ywqiUlzhkg6LJcmEninkg?from=...' -> 'Dk08w8ywqiUlzhkg6LJcmEninkg'
        'Dk08w8ywqiUlzhkg6LJcmEninkg'                                   -> 'Dk08w8ywqiUlzhkg6LJcmEninkg'
    """
    raw = url_or_token.strip()
    m = re.search(r"/wiki/([A-Za-z0-9_-]+)", raw)
    if m:
        return m.group(1)
    return raw.split("?")[0].split("#")[0].strip("/")


class FeishuClient:
    """轻量级飞书开放平台客户端（自动管理 tenant_access_token 与分页）。"""

    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        base_url: str = FEISHU_OPEN_API_BASE,
        timeout: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        load_dotenv(override=False)
        self.app_id = (app_id or os.getenv("FEISHU_APP_ID") or "").strip()
        self.app_secret = (app_secret or os.getenv("FEISHU_APP_SECRET") or "").strip()
        if not self.app_id or not self.app_secret:
            raise ValueError(
                "未配置飞书凭证：请在 .env 中设置 FEISHU_APP_ID 和 FEISHU_APP_SECRET，"
                "或在初始化 FeishuClient(app_id=..., app_secret=...) 时显式传入。"
            )

        self.base_url = base_url.rstrip("/")
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout)
        self._tenant_token: str | None = None
        self._token_expires_at: float = 0.0

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "FeishuClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def get_tenant_access_token(self, force_refresh: bool = False) -> str:
        """获取并缓存 tenant_access_token（过期前 5 分钟自动刷新）。"""
        now = time.time()
        if not force_refresh and self._tenant_token and now < self._token_expires_at:
            return self._tenant_token

        path = "/auth/v3/tenant_access_token/internal"
        resp = self._client.post(
            f"{self.base_url}{path}",
            json={"app_id": self.app_id, "app_secret": self.app_secret},
        )
        payload = resp.json()
        code = int(payload.get("code", -1))
        if code != 0:
            raise FeishuAPIError(
                code=code,
                msg=str(payload.get("msg", "")),
                path=path,
                log_id=resp.headers.get("x-tt-logid", ""),
            )

        token = str(payload["tenant_access_token"])
        expire_sec = int(payload.get("expire", 7200))
        self._tenant_token = token
        # 提前 300 秒刷新，防止边界失效
        self._token_expires_at = now + max(60, expire_sec - 300)
        return token

    def _request_json(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """发送带 tenant_access_token 的 JSON 请求并校验返回码。"""
        token = self.get_tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        resp = self._client.request(
            method=method,
            url=f"{self.base_url}{path}",
            params=params,
            json=json_body,
            headers=headers,
        )
        payload = resp.json()
        code = int(payload.get("code", -1))
        if code != 0:
            raise FeishuAPIError(
                code=code,
                msg=str(payload.get("msg", "")),
                path=path,
                log_id=resp.headers.get("x-tt-logid", ""),
            )
        return payload.get("data") or {}

    def list_spaces(self, page_size: int = 50) -> list[dict[str, Any]]:
        """列出当前自建应用有权限访问的所有飞书知识空间。"""
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": page_size}
            if page_token:
                params["page_token"] = page_token
            data = self._request_json("GET", "/wiki/v2/spaces", params=params)
            items.extend(data.get("items") or [])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        return items

    def get_wiki_node(self, token: str, obj_type: str = "wiki") -> dict[str, Any]:
        """根据知识库节点链接或 node_token 获取节点元信息（含 space_id、obj_type、obj_token）。"""
        clean_token = extract_wiki_node_token(token)
        data = self._request_json(
            "GET",
            "/wiki/v2/spaces/get_node",
            params={"token": clean_token, "obj_type": obj_type},
        )
        return data.get("node") or {}

    def list_wiki_nodes(
        self,
        space_id: str,
        parent_node_token: str | None = None,
        recursive: bool = True,
        page_size: int = 50,
    ) -> list[dict[str, Any]]:
        """获取指定知识空间下的节点列表（默认递归展开所有子目录，并在节点中附加 `wiki_path` 路径）。"""
        collected: list[dict[str, Any]] = []

        def _walk(parent_tok: str | None, prefix_parts: list[str]) -> None:
            page_token: str | None = None
            while True:
                params: dict[str, Any] = {"page_size": page_size}
                if parent_tok:
                    params["parent_node_token"] = parent_tok
                if page_token:
                    params["page_token"] = page_token

                data = self._request_json(
                    "GET",
                    f"/wiki/v2/spaces/{space_id}/nodes",
                    params=params,
                )
                batch = data.get("items") or []
                for node in batch:
                    title = str(node.get("title") or node.get("node_token") or "未命名文档").strip()
                    path_parts = [*prefix_parts, title]
                    enriched = dict(node)
                    enriched["wiki_path"] = " / ".join(path_parts)
                    collected.append(enriched)
                    if recursive and node.get("has_child") and node.get("node_token"):
                        _walk(str(node["node_token"]), path_parts)

                if not data.get("has_more"):
                    break
                page_token = data.get("page_token")
                if not page_token:
                    break

        _walk(parent_node_token, [])
        return collected

    def get_docx_document(self, document_id: str) -> dict[str, Any]:
        """获取飞书新版云文档基础信息（标题、修订版本号 revision_id 等）。"""
        data = self._request_json("GET", f"/docx/v1/documents/{document_id}")
        return data.get("document") or {}

    def list_docx_blocks(self, document_id: str, page_size: int = 500) -> list[dict[str, Any]]:
        """分页拉取飞书新版云文档的所有结构化 blocks。"""
        blocks: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": page_size}
            if page_token:
                params["page_token"] = page_token
            data = self._request_json(
                "GET",
                f"/docx/v1/documents/{document_id}/blocks",
                params=params,
            )
            blocks.extend(data.get("items") or [])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        return blocks

    def download_drive_file(self, file_token: str, dest_path: str | Path) -> Path:
        """下载飞书云空间/知识库中上传的原始文件（PDF / Word / Markdown / 图片等）。"""
        token = self.get_tenant_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        path = f"/drive/v1/files/{file_token}/download"
        out_path = Path(dest_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        with self._client.stream("GET", f"{self.base_url}{path}", headers=headers, follow_redirects=True) as resp:
            content_type = resp.headers.get("content-type", "")
            if resp.status_code >= 400 or "application/json" in content_type.lower():
                raw_body = resp.read().decode("utf-8", errors="replace")
                try:
                    err_json = json.loads(raw_body)
                    raise FeishuAPIError(
                        code=int(err_json.get("code", resp.status_code)),
                        msg=str(err_json.get("msg", raw_body)),
                        path=path,
                        log_id=resp.headers.get("x-tt-logid", ""),
                    )
                except json.JSONDecodeError as exc:
                    raise FeishuAPIError(
                        code=resp.status_code,
                        msg=raw_body[:300],
                        path=path,
                        log_id=resp.headers.get("x-tt-logid", ""),
                    ) from exc

            with out_path.open("wb") as f:
                for chunk in resp.iter_bytes():
                    if chunk:
                        f.write(chunk)
        return out_path

    def list_drive_folder_files(
        self,
        folder_token: str,
        *,
        page_size: int = 200,
    ) -> list[dict[str, Any]]:
        """分页列出飞书云盘指定文件夹下的所有文件清单（用于音频/附件云端缓存索引）。"""
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "folder_token": folder_token,
                "page_size": min(max(1, page_size), 200),
            }
            if page_token:
                params["page_token"] = page_token
            data = self._request_json("GET", "/drive/v1/files", params=params)
            items.extend(data.get("files") or [])
            if not data.get("has_more"):
                break
            page_token = data.get("next_page_token") or data.get("page_token")
            if not page_token:
                break
        return items

    def upload_drive_file(
        self,
        file_path: str | Path,
        parent_folder_token: str,
        *,
        file_name: str | None = None,
    ) -> dict[str, Any]:
        """上传单个文件（≤20MB）至飞书云盘指定文件夹（POST /drive/v1/files/upload_all）。

        需在飞书开放平台开通应用身份权限 `drive:drive`（或 `drive:file:upload`），
        并将自建应用设为目标文件夹的「可编辑」协作者。
        """
        src = Path(file_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"待上传文件不存在：{src}")
        raw_bytes = src.read_bytes()
        if not raw_bytes:
            raise ValueError(f"飞书云盘不支持上传空文件：{src}")
        if len(raw_bytes) > 20 * 1024 * 1024:
            raise ValueError(f"单文件直传不得超过 20MB，当前大小：{len(raw_bytes)} bytes")

        upload_name = (file_name or src.name).strip() or src.name
        token = self.get_tenant_access_token()
        path = "/drive/v1/files/upload_all"
        resp = self._client.post(
            f"{self.base_url}{path}",
            headers={"Authorization": f"Bearer {token}"},
            data={
                "file_name": upload_name,
                "parent_type": "explorer",
                "parent_node": parent_folder_token,
                "size": str(len(raw_bytes)),
            },
            files={"file": (upload_name, raw_bytes, "application/octet-stream")},
        )
        payload = resp.json()
        code = int(payload.get("code", -1))
        if code != 0:
            raise FeishuAPIError(
                code=code,
                msg=str(payload.get("msg", "")),
                path=path,
                log_id=resp.headers.get("x-tt-logid", ""),
            )
        return payload.get("data") or {}


def _extract_elements_text(elements: list[dict[str, Any]] | None) -> str:
    """把飞书 Docx 文本块里的 `elements` 富文本数组提取为干净纯文本/行内公式。"""
    if not elements:
        return ""
    parts: list[str] = []
    for elem in elements:
        if not isinstance(elem, dict):
            continue
        if "text_run" in elem and isinstance(elem["text_run"], dict):
            content = str(elem["text_run"].get("content") or "")
            style = elem["text_run"].get("text_element_style") or {}
            link = style.get("link") or {}
            url = link.get("url")
            if url and content.strip():
                parts.append(f"[{content}]({url})")
            else:
                parts.append(content)
        elif "equation" in elem and isinstance(elem["equation"], dict):
            eq = str(elem["equation"].get("content") or "").strip()
            if eq:
                parts.append(f"${eq}$")
        elif "mention_doc" in elem and isinstance(elem["mention_doc"], dict):
            title = str(elem["mention_doc"].get("title") or "").strip()
            url = str(elem["mention_doc"].get("url") or "").strip()
            if title:
                parts.append(f"[{title}]({url})" if url else title)
        elif "mention_user" in elem and isinstance(elem["mention_user"], dict):
            uid = str(elem["mention_user"].get("user_id") or "").strip()
            if uid:
                parts.append(f"@{uid}")
        elif "file" in elem and isinstance(elem["file"], dict):
            name = str(elem["file"].get("name") or elem["file"].get("file_token") or "").strip()
            if name:
                parts.append(f"[附件: {name}]")
    return "".join(parts)


class FeishuDocParser(BaseDocumentParser):
    """飞书新版云文档（Docx blocks JSON）原生结构化解析器 -> 标准 TreeNode。"""

    def __init__(self, client: FeishuClient | None = None) -> None:
        self._client = client

    def parse(
        self,
        content: str,
        source_id: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """解析飞书 Docx blocks JSON 字符串为 TreeNode（兼容直接传 JSON 列表或 {"blocks": [...]}）。"""
        raw = json.loads(content)
        if isinstance(raw, dict):
            blocks = raw.get("blocks") or raw.get("items") or (raw.get("data") or {}).get("items") or []
        elif isinstance(raw, list):
            blocks = raw
        else:
            raise ValueError("FeishuDocParser.parse 仅接受 blocks JSON 列表或包含 blocks/items 字段的 JSON 对象。")
        return self.parse_blocks(blocks=blocks, source_id=source_id, page_title=page_title)

    def parse_docx(
        self,
        document_id: str,
        page_title: str | None = None,
        source_id: str | None = None,
        client: FeishuClient | None = None,
    ) -> TreeNode:
        """直接根据飞书 document_id 拉取远程 blocks 并解析为标准 TreeNode。"""
        active_client = client or self._client
        if active_client is None:
            active_client = FeishuClient()
            self._client = active_client

        blocks = active_client.list_docx_blocks(document_id)
        resolved_title = page_title
        if not resolved_title:
            doc_info = active_client.get_docx_document(document_id)
            resolved_title = str(doc_info.get("title") or "").strip() or None
        return self.parse_blocks(
            blocks=blocks,
            source_id=source_id or f"feishu://docx/{document_id}",
            page_title=resolved_title,
        )

    def parse_blocks(
        self,
        blocks: list[dict[str, Any]],
        source_id: str,
        page_title: str | None = None,
    ) -> TreeNode:
        """核心转换逻辑：将飞书 Docx `blocks` 数组无损还原为带标题层级的标准 `TreeNode` 树。"""
        block_map: dict[str, dict[str, Any]] = {}
        page_block: dict[str, Any] | None = None

        for blk in blocks:
            bid = str(blk.get("block_id") or "")
            if bid:
                block_map[bid] = blk
            if blk.get("block_type") == 1 and page_block is None:
                page_block = blk

        # 自动提取文档根标题（优先显式 page_title，其次 page block 正文，最后 source_id）
        extracted_page_title = ""
        if page_block:
            page_elems = (page_block.get("page") or {}).get("elements")
            extracted_page_title = _extract_elements_text(page_elems).strip()
        resolved_title = (page_title or extracted_page_title or Path(source_id).stem or "未命名飞书文档").strip()

        counter = 0

        def next_id() -> str:
            nonlocal counter
            counter += 1
            return f"node_{counter:03d}"

        root = TreeNode(
            node_id=next_id(),
            node_type=NodeType.PAGE,
            title=resolved_title,
            level=0,
            raw_meta={"source_id": source_id, "parser": "feishu_docx"},
        )
        # 标题层级栈，确保 H1 -> H2 -> H3 与正文/表格/代码/图片挂载关系和 MarkdownParser 完全一致
        heading_stack: list[TreeNode] = [root]

        def current_parent() -> TreeNode:
            return heading_stack[-1]

        def collect_subtree_text(block_ids: list[str], depth: int = 0) -> list[str]:
            """递归提取单元格、高亮块（callout）或引用容器内部的纯文本行。"""
            lines: list[str] = []
            indent = "  " * depth
            for cid in block_ids:
                cblk = block_map.get(cid)
                if not cblk:
                    continue
                btype = int(cblk.get("block_type", 0))
                txt = self._extract_simple_block_text(cblk, btype)
                if txt:
                    lines.append(f"{indent}{txt}")
                nested = cblk.get("children") or []
                if nested and btype not in (31,):
                    lines.extend(collect_subtree_text(nested, depth=depth + (1 if txt else 0)))
            return lines

        def parse_table_block(blk: dict[str, Any]) -> TreeNode | None:
            """解析飞书原生 Table Block（支持合并单元格 merge_info -> 标准表头 + 数据行）。"""
            tbl = blk.get("table") or {}
            prop = tbl.get("property") or {}
            row_size = int(prop.get("row_size") or 0)
            col_size = int(prop.get("column_size") or 0)
            cell_ids: list[str] = list(tbl.get("cells") or blk.get("children") or [])
            if row_size <= 0 or col_size <= 0 or not cell_ids:
                return None

            merge_infos: list[dict[str, Any]] = list(prop.get("merge_info") or [])
            grid: list[list[str]] = [["" for _ in range(col_size)] for _ in range(row_size)]

            # 1) 按行列填充每个单元格文本
            for idx, cid in enumerate(cell_ids):
                r = idx // col_size
                c = idx % col_size
                if r >= row_size or c >= col_size:
                    break
                cell_blk = block_map.get(cid)
                if not cell_blk:
                    continue
                cell_lines = collect_subtree_text(cell_blk.get("children") or [])
                cell_text = " ".join(line.strip() for line in cell_lines if line.strip())
                grid[r][c] = cell_text

            # 2) 按 merge_info 展开合并单元格（把左上角值向前/向下填充到被合并的空槽，防止表格信息断层）
            for idx, minfo in enumerate(merge_infos):
                if not isinstance(minfo, dict):
                    continue
                r = idx // col_size
                c = idx % col_size
                if r >= row_size or c >= col_size:
                    continue
                r_span = max(1, int(minfo.get("row_span") or 1))
                c_span = max(1, int(minfo.get("col_span") or 1))
                val = grid[r][c]
                if not val or (r_span == 1 and c_span == 1):
                    continue
                for dr in range(r_span):
                    for dc in range(c_span):
                        nr, nc = r + dr, c + dc
                        if nr < row_size and nc < col_size and not grid[nr][nc]:
                            grid[nr][nc] = val

            # 去掉完全为空的行
            non_empty_rows = [row for row in grid if any(cell.strip() for cell in row)]
            if not non_empty_rows:
                return None

            headers = [cell.strip() or f"列{i + 1}" for i, cell in enumerate(non_empty_rows[0])]
            body_rows = non_empty_rows[1:]
            md_table = render_markdown_table(headers, body_rows)
            return TreeNode(
                node_id=next_id(),
                node_type=NodeType.TABLE,
                level=0,
                text=md_table,
                raw_meta={
                    "headers": headers,
                    "rows": body_rows,
                    "row_count": len(body_rows),
                    "col_count": len(headers),
                    "feishu_block_id": blk.get("block_id", ""),
                },
            )

        visited: set[str] = set()

        def visit_block(bid: str) -> None:
            if bid in visited:
                return
            visited.add(bid)
            blk = block_map.get(bid)
            if not blk:
                return

            btype = int(blk.get("block_type", 0))
            children_ids: list[str] = list(blk.get("children") or [])

            # 1) 页面根节点：只递归遍历它的 children
            if btype == 1:
                for cid in children_ids:
                    visit_block(cid)
                return

            # 2) 标题块（H1 ~ H9）
            if btype in _HEADING_BLOCK_MAP:
                field_name, level = _HEADING_BLOCK_MAP[btype]
                elems = (blk.get(field_name) or {}).get("elements")
                title_text = _extract_elements_text(elems).strip()
                if title_text:
                    while len(heading_stack) > 1 and heading_stack[-1].level >= level:
                        heading_stack.pop()
                    h_node = TreeNode(
                        node_id=next_id(),
                        node_type=NodeType.HEADING,
                        title=title_text,
                        level=level,
                        raw_meta={"feishu_block_id": bid},
                    )
                    current_parent().children.append(h_node)
                    heading_stack.append(h_node)
                for cid in children_ids:
                    visit_block(cid)
                return

            # 3) 代码块（block_type == 14）
            if btype == 14:
                code_obj = blk.get("code") or {}
                code_text = _extract_elements_text(code_obj.get("elements")).rstrip("\n")
                lang_id = int((code_obj.get("style") or {}).get("language") or 1)
                language = FEISHU_CODE_LANGUAGES.get(lang_id, "text")
                if code_text.strip():
                    current_parent().children.append(
                        TreeNode(
                            node_id=next_id(),
                            node_type=NodeType.CODE,
                            level=0,
                            text=code_text,
                            raw_meta={
                                "language": language,
                                "feishu_language_id": lang_id,
                                "feishu_block_id": bid,
                            },
                        )
                    )
                return

            # 4) 表格块（block_type == 31）
            if btype == 31:
                t_node = parse_table_block(blk)
                if t_node is not None:
                    current_parent().children.append(t_node)
                return

            # 5) 表格单元格（已由 table block 消费，直接跳过防止重复）
            if btype == 32:
                return

            # 6) 图片块（block_type == 27）
            if btype == 27:
                img = blk.get("image") or {}
                token = str(img.get("token") or "")
                caption = str((img.get("caption") or {}).get("content") or "").strip()
                alt = caption or f"飞书图片({token[:10]})" if token else "飞书图片"
                current_parent().children.append(
                    TreeNode(
                        node_id=next_id(),
                        node_type=NodeType.IMAGE,
                        level=0,
                        text=f"图片：{alt}",
                        raw_meta={
                            "url": f"feishu://media/{token}" if token else "",
                            "image_token": token,
                            "alt": alt,
                            "width": img.get("width"),
                            "height": img.get("height"),
                            "feishu_block_id": bid,
                        },
                    )
                )
                return

            # 7) 高亮块（callout=19）与引用容器（quote_container=34）：合并内部子段落
            if btype in (19, 34):
                sub_lines = collect_subtree_text(children_ids)
                if sub_lines:
                    prefix = "> [提示] " if btype == 19 else "> "
                    merged = "\n".join(f"{prefix}{line}" for line in sub_lines)
                    current_parent().children.append(
                        TreeNode(
                            node_id=next_id(),
                            node_type=NodeType.PARAGRAPH,
                            level=0,
                            text=merged,
                            raw_meta={"feishu_block_id": bid, "feishu_block_type": btype},
                        )
                    )
                return

            # 8) 分栏容器（grid=24, grid_column=25）或同步块：按阅读顺序透传子节点
            if btype in (24, 25):
                for cid in children_ids:
                    visit_block(cid)
                return

            # 9) 普通文本、列表、待办、引用、文件附件等块
            simple_text = self._extract_simple_block_text(blk, btype)
            if simple_text:
                current_parent().children.append(
                    TreeNode(
                        node_id=next_id(),
                        node_type=NodeType.PARAGRAPH,
                        level=0,
                        text=simple_text,
                        raw_meta={"feishu_block_id": bid, "feishu_block_type": btype},
                    )
                )
            for cid in children_ids:
                visit_block(cid)

        # 启动遍历：优先从 page block 出发；如果没有 page block 则按数组顺序遍历顶层块
        if page_block and page_block.get("block_id"):
            visit_block(str(page_block["block_id"]))
        else:
            for blk in blocks:
                bid = str(blk.get("block_id") or "")
                if bid and bid not in visited:
                    visit_block(bid)

        return root

    @staticmethod
    def _extract_simple_block_text(blk: dict[str, Any], btype: int) -> str:
        """提取文本/列表/待办/引用/文件附件块的单段文字。"""
        if btype == 2:  # text
            return _extract_elements_text((blk.get("text") or {}).get("elements")).strip()
        if btype == 12:  # bullet
            txt = _extract_elements_text((blk.get("bullet") or {}).get("elements")).strip()
            return f"- {txt}" if txt else ""
        if btype == 13:  # ordered
            txt = _extract_elements_text((blk.get("ordered") or {}).get("elements")).strip()
            return f"1. {txt}" if txt else ""
        if btype == 15:  # quote
            txt = _extract_elements_text((blk.get("quote") or {}).get("elements")).strip()
            return f"> {txt}" if txt else ""
        if btype == 17:  # todo
            todo = blk.get("todo") or {}
            txt = _extract_elements_text(todo.get("elements")).strip()
            done = bool((todo.get("style") or {}).get("done", False))
            mark = "[x]" if done else "[ ]"
            return f"- {mark} {txt}" if txt else ""
        if btype == 23:  # embedded file
            file_obj = blk.get("file") or {}
            name = str(file_obj.get("name") or file_obj.get("token") or "").strip()
            return f"[飞书嵌入附件: {name}]" if name else ""
        # 兜底：部分未知块可能带有 text.elements
        if isinstance(blk.get("text"), dict) and "elements" in blk["text"]:
            return _extract_elements_text(blk["text"].get("elements")).strip()
        return ""
