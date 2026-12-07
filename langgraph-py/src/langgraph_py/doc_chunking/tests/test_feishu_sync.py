"""Step 14 离线自动化测试：验证 FeishuDocParser + FeishuWikiSyncer + 增量同步 + 删除同步（0 网络费用）。"""

from __future__ import annotations

import hashlib
import math
import tempfile
from pathlib import Path
from typing import Any

from langgraph_py.doc_chunking import (
    FeishuDocParser,
    FeishuWikiSyncer,
    KnowledgeBaseManager,
    NodeType,
    extract_wiki_node_token,
)


class FakeEmbedder:
    """离线确定性 32 维伪向量生成器，用于无费用端到端测试。"""

    def __init__(self) -> None:
        self.dim = 32
        self.calls = 0
        self.last_cache_hits = 0
        self.last_api_embedded = 0

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [(b / 127.5) - 1.0 for b in digest[: self.dim]]
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return [v / norm for v in raw]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls += len(texts)
        self.last_api_embedded = len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vec(query)


def _sample_docx_blocks(extra_note: str = "初版说明") -> list[dict[str, Any]]:
    """构造覆盖标题、段落、列表、代码块、合并单元格表格、图片、高亮块的飞书 Docx blocks。"""
    return [
        {
            "block_id": "page_1",
            "block_type": 1,
            "page": {"elements": [{"text_run": {"content": "飞书研发规范"}}]},
            "children": ["h1_1", "p_1", "b_1", "code_1", "tbl_1", "img_1", "call_1"],
        },
        {
            "block_id": "h1_1",
            "block_type": 3,
            "heading1": {"elements": [{"text_run": {"content": "1. 接口协议与错误码"}}]},
        },
        {
            "block_id": "p_1",
            "block_type": 2,
            "text": {"elements": [{"text_run": {"content": f"所有服务需遵循统一鉴权规范（{extra_note}）。"}}]},
        },
        {
            "block_id": "b_1",
            "block_type": 12,
            "bullet": {"elements": [{"text_run": {"content": "必须使用 tenant_access_token 调用服务端接口"}}]},
        },
        {
            "block_id": "code_1",
            "block_type": 14,
            "code": {
                "style": {"language": 49},  # python
                "elements": [{"text_run": {"content": "def get_token(app_id: str) -> str:\n    return f'Bearer {app_id}'"}}],
            },
        },
        {
            "block_id": "tbl_1",
            "block_type": 31,
            "table": {
                "cells": ["c00", "c01", "c10", "c11", "c20", "c21"],
                "property": {
                    "row_size": 3,
                    "column_size": 2,
                    "merge_info": [
                        {"row_span": 1, "col_span": 1},
                        {"row_span": 1, "col_span": 1},
                        {"row_span": 2, "col_span": 1},  # 第 2、3 行第 1 列合并！
                        {"row_span": 1, "col_span": 1},
                        {"row_span": 1, "col_span": 1},
                        {"row_span": 1, "col_span": 1},
                    ],
                },
            },
        },
        {"block_id": "c00", "block_type": 32, "children": ["c00_t"]},
        {"block_id": "c00_t", "block_type": 2, "text": {"elements": [{"text_run": {"content": "错误分类"}}]}},
        {"block_id": "c01", "block_type": 32, "children": ["c01_t"]},
        {"block_id": "c01_t", "block_type": 2, "text": {"elements": [{"text_run": {"content": "错误码"}}]}},
        {"block_id": "c10", "block_type": 32, "children": ["c10_t"]},
        {"block_id": "c10_t", "block_type": 2, "text": {"elements": [{"text_run": {"content": "权限错误"}}]}},
        {"block_id": "c11", "block_type": 32, "children": ["c11_t"]},
        {"block_id": "c11_t", "block_type": 2, "text": {"elements": [{"text_run": {"content": "99991672"}}]}},
        {"block_id": "c20", "block_type": 32, "children": []},  # 被上方合并单元格占用的空槽
        {"block_id": "c21", "block_type": 32, "children": ["c21_t"]},
        {"block_id": "c21_t", "block_type": 2, "text": {"elements": [{"text_run": {"content": "131006"}}]}},
        {
            "block_id": "img_1",
            "block_type": 27,
            "image": {"token": "img_tok_abc123", "width": 800, "height": 450, "caption": {"content": "鉴权流程图"}},
        },
        {
            "block_id": "call_1",
            "block_type": 19,
            "children": ["call_t1"],
        },
        {
            "block_id": "call_t1",
            "block_type": 2,
            "text": {"elements": [{"text_run": {"content": "请务必发布新版本使权限生效。"}}]},
        },
    ]


class FakeFeishuClient:
    """完全离线模拟飞书 Wiki / Docx / Drive API，便于精准验证增量同步与删除清理。"""

    def __init__(self) -> None:
        self.docx_fetches = 0
        self.file_downloads = 0
        self.nodes: list[dict[str, Any]] = [
            {
                "node_token": "nd_docx_1",
                "obj_token": "doc_token_1",
                "obj_type": "docx",
                "title": "飞书研发规范",
                "wiki_path": "研发文档 / 飞书研发规范",
                "obj_edit_time": "1700000001",
            },
            {
                "node_token": "nd_file_1",
                "obj_token": "file_token_1",
                "obj_type": "file",
                "title": "上传测试手册.md",
                "wiki_path": "研发文档 / 上传测试手册.md",
                "obj_edit_time": "1700000002",
            },
            {
                "node_token": "nd_bitable_1",
                "obj_token": "app_token_1",
                "obj_type": "bitable",
                "title": "暂不支持的多维表格",
                "wiki_path": "暂不支持的多维表格",
                "obj_edit_time": "1700000003",
            },
        ]
        self.docx_note = "初版说明"

    def list_spaces(self) -> list[dict[str, Any]]:
        return [{"space_id": "sp_demo_001", "name": "AI测试知识库"}]

    def get_wiki_node(self, token: str, obj_type: str = "wiki") -> dict[str, Any]:
        return {"space_id": "sp_demo_001", "node_token": token}

    def list_wiki_nodes(
        self,
        space_id: str,
        parent_node_token: str | None = None,
        recursive: bool = True,
    ) -> list[dict[str, Any]]:
        assert space_id == "sp_demo_001"
        return list(self.nodes)

    def list_docx_blocks(self, document_id: str) -> list[dict[str, Any]]:
        self.docx_fetches += 1
        return _sample_docx_blocks(extra_note=self.docx_note)

    def download_drive_file(self, file_token: str, dest_path: str | Path) -> Path:
        self.file_downloads += 1
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("# 上传测试手册\n\n## 快速开始\n\n通过飞书知识库上传的 Markdown 文件可直接被 Docling/Markdown 解析入库。\n", encoding="utf-8")
        return out

    def close(self) -> None:
        pass


def test_extract_wiki_node_token() -> None:
    assert extract_wiki_node_token("https://my.feishu.cn/wiki/Dk08w8ywqiUlzhkg6LJcmEninkg?from=abc") == "Dk08w8ywqiUlzhkg6LJcmEninkg"
    assert extract_wiki_node_token("Dk08w8ywqiUlzhkg6LJcmEninkg") == "Dk08w8ywqiUlzhkg6LJcmEninkg"
    print("✅ 1) 飞书 Wiki 链接 token 提取测试通过")


def test_feishu_doc_parser_blocks() -> None:
    parser = FeishuDocParser()
    tree = parser.parse_blocks(_sample_docx_blocks(), source_id="feishu/nd_docx_1_规范")
    assert tree.node_type == NodeType.PAGE
    assert tree.title == "飞书研发规范"
    assert len(tree.children) == 1
    h1 = tree.children[0]
    assert h1.node_type == NodeType.HEADING and h1.level == 1

    child_types = [c.node_type for c in h1.children]
    assert NodeType.CODE in child_types
    assert NodeType.TABLE in child_types
    assert NodeType.IMAGE in child_types

    code_node = next(c for c in h1.children if c.node_type == NodeType.CODE)
    assert code_node.raw_meta["language"] == "python"

    table_node = next(c for c in h1.children if c.node_type == NodeType.TABLE)
    assert table_node.raw_meta["headers"] == ["错误分类", "错误码"]
    # 验证 merge_info 向下填充生效：第 2 行第 1 列自动补齐为 "权限错误"
    assert table_node.raw_meta["rows"] == [["权限错误", "99991672"], ["权限错误", "131006"]]
    print("✅ 2) FeishuDocParser 原生 blocks（含代码/图片/合并单元格表格）解析测试通过")


def test_feishu_wiki_incremental_sync() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        fake_client = FakeFeishuClient()
        fake_embedder = FakeEmbedder()

        with KnowledgeBaseManager(
            storage_dir=tmpdir,
            parser_provider="markdown",
            embedder=fake_embedder,
        ) as kb:
            syncer = FeishuWikiSyncer(kb=kb, client=fake_client)

            # 第 1 次同步：1 篇 docx + 1 篇上传 .md 新增，1 篇 bitable 标为 unsupported
            s1 = syncer.sync_space(kb_id="feishu_team", wiki_url_or_token="https://my.feishu.cn/wiki/Dk08w8ywqiUlzhkg6LJcmEninkg")
            print(s1.summary())
            assert s1.added == 2
            assert s1.skipped == 0
            assert len(s1.unsupported) == 1
            assert fake_client.docx_fetches == 1
            assert fake_client.file_downloads == 1

            # 立刻用混合检索验证数据已经入库可查
            res = kb.search(kb_id="feishu_team", query="99991672 是什么错误码？", top_k=3)
            assert "99991672" in res.assembled_context or any("99991672" in h.content for h in res.hits)

            # 第 2 次同步（飞书无变更）：连拉 blocks 和下载文件都 0 次，全部秒跳过！
            s2 = syncer.sync_space(kb_id="feishu_team")
            assert s2.added == 0 and s2.updated == 0 and s2.skipped == 2
            assert fake_client.docx_fetches == 1
            assert fake_client.file_downloads == 1

            # 第 3 次同步（模拟飞书编辑了 docx + 删掉了上传文件）
            fake_client.nodes[0]["obj_edit_time"] = "1700009999"
            fake_client.docx_note = "第二版更新说明"
            fake_client.nodes.pop(1)  # 删除 上传测试手册.md

            s3 = syncer.sync_space(kb_id="feishu_team", delete_removed=True)
            print(s3.summary())
            assert s3.updated == 1
            assert s3.deleted == 1
            assert fake_client.docx_fetches == 2
            assert len(kb.list_files(kb_id="feishu_team")) == 1

            res2 = kb.search(kb_id="feishu_team", query="第二版更新说明", top_k=2)
            assert "第二版更新说明" in res2.assembled_context or any("第二版更新说明" in h.content for h in res2.hits)

    print("✅ 3) FeishuWikiSyncer 增量同步（新增 / 0费用跳过 / 更新 / 删除清理 + 检索）全链路测试通过！")


if __name__ == "__main__":
    test_extract_wiki_node_token()
    test_feishu_doc_parser_blocks()
    test_feishu_wiki_incremental_sync()
    print("\n🎉 Step 14 全部离线测试通过！")
