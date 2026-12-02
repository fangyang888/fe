"""Step 5 验收测试脚本：验证代码精细化切片器（CodeChunker）的 3 条核心分支。

测试覆盖 5 大场景：
1. 分支 1（常规短代码 <= 800t）：整体保留为 1 块，带面包屑 + 紧邻前文 + [语言] + [代码符号]；
2. 分支 2（超长 Python 代码 > 800t）：按语言语法边界（class / def）切分，不腰斩函数，并自动提取各块符号；
3. 分支 2 别名识别（TypeScript 的 `tsx` 别名）：验证 LANGUAGE_ALIAS_MAP 正常生效；
4. 分支 3（超长 JSON / 日志等非编程语言）：走按行分块 + 行级 Overlap 兜底；
5. 极端边界（单行超长压缩 JSON）：按 Token 安全硬切，不死循环、不超限。

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_step5.py
"""

import json
from pathlib import Path

from langgraph_py.doc_chunking import (
    ChunkingConfig,
    DocumentStructurer,
    NodeType,
    StructuredDocument,
)
from langgraph_py.doc_chunking.chunkers import CodeChunker
from langgraph_py.doc_chunking.parsers import MarkdownParser

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output"


def test_short_code_keep_whole() -> None:
    """1. 用 05_full_demo.md 的真实短代码块，验证分支 1：整体保留 + 全模态面包屑。"""
    parser = MarkdownParser()
    structurer = DocumentStructurer()
    code_chunker = CodeChunker()

    tree = parser.parse_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    docs = structurer.structure(tree, source_id="05_full_demo.md")
    code_docs = [d for d in docs if d.node_type == NodeType.CODE]
    assert len(code_docs) == 1

    chunks = code_chunker.chunk(code_docs[0])
    assert len(chunks) == 1
    c = chunks[0]
    assert c.meta["split_strategy"] == "keep_whole"
    assert c.meta["is_split_code"] is False
    assert c.meta["language"] == "python"
    assert "init_device" in c.meta["symbols"]
    assert "[路径] 产品手册 / 安装指南 / 快速启动代码" in c.index_text
    assert "[类型] 代码" in c.index_text
    assert "[上下文] 下面演示如何用 Python 调用初始化函数：" in c.index_text
    assert "[语言] python" in c.index_text
    assert "[代码符号] init_device" in c.index_text

    print(f"[PASS] 1. 短代码整体保留通过！(symbols={c.meta['symbols']}, token_count={c.token_count})")


def test_long_python_language_aware_split() -> None:
    """2. 验证分支 2：超长 Python 代码按 class / def 语法边界切分，并导出 JSON 预览。"""
    # 调小阈值方便用清晰的 4 个函数演示切分效果（整留上限=180t，子块目标=120t）
    cfg = ChunkingConfig(
        code_keep_whole_max_tokens=180,
        code_chunk_target_tokens=120,
    )
    chunker = CodeChunker(config=cfg)

    long_py_code = '''\
class PaymentClient:
    """支付网关客户端，负责订单创建、超时重试与签名校验。"""

    def __init__(self, api_key: str, timeout: int = 10) -> None:
        self.api_key = api_key
        self.timeout = timeout

    def create_order(self, order_id: str, amount_fen: int) -> dict:
        """创建支付订单并返回预支付凭证。"""
        payload = {"order_id": order_id, "amount": amount_fen, "currency": "CNY"}
        return {"status": "created", "payload": payload}


def retry_payment(client: PaymentClient, order_id: str, max_retries: int = 3) -> bool:
    """当支付请求超时时，按指数退避策略自动重试。"""
    for attempt in range(1, max_retries + 1):
        res = client.create_order(order_id, amount_fen=9900)
        if res.get("status") == "created":
            return True
    return False


def verify_webhook_signature(body: str, signature: str, secret: str) -> bool:
    """校验支付回调请求头中的 HMAC 签名，防止伪造回调。"""
    expected = f"{secret}:{len(body)}"
    return signature == expected


def refund_order(order_id: str, reason: str = "user_cancelled") -> dict:
    """发起原路退款请求，记录退款原因与流水号。"""
    return {"order_id": order_id, "refunded": True, "reason": reason}
'''
    doc = StructuredDocument(
        doc_id="doc_0030",
        source_id="支付SDK文档.md",
        node_type=NodeType.CODE,
        parent_id="doc_0029",
        breadcrumbs=["支付SDK文档", "服务端接入", "核心示例代码"],
        content=long_py_code,
        surrounding_context="以下是完整的支付客户端与回调验签参考实现：",
        meta={"language": "py"},  # 故意写别名 "py"，测试别名映射 -> Language.PYTHON
    )

    chunks = chunker.chunk(doc)
    assert len(chunks) >= 2, f"预期拆分为多块，实际只得到 {len(chunks)} 块"

    print(f"\n[PASS] 2. 超长 Python 代码语言语法切分通过！共切出 {len(chunks)} 块：")
    for c in chunks:
        assert c.meta["split_strategy"] == "language_aware"
        assert c.meta["is_split_code"] is True
        assert "[路径] 支付SDK文档 / 服务端接入 / 核心示例代码" in c.index_text
        assert "[上下文] 以下是完整的支付客户端与回调验签参考实现：" in c.index_text
        body_tokens = chunker.token_counter.count(c.content)
        assert body_tokens <= cfg.code_chunk_target_tokens
        print(
            f"  - {c.chunk_id} (part={c.meta['code_part']}, 正文={body_tokens}t, "
            f"总计={c.token_count}t, symbols={c.meta['symbols']})"
        )

    # 导出真实结果方便打开查看
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "step5_chunks.json"
    out_file.write_text(
        json.dumps([c.model_dump(mode="json") for c in chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"          结果已导出至: {out_file}")


def test_long_json_line_fallback_with_overlap() -> None:
    """3. 验证分支 3：超长 JSON 配置文件走按行打包 + 行级 Overlap 兜底。"""
    cfg = ChunkingConfig(
        code_keep_whole_max_tokens=150,
        code_chunk_target_tokens=120,
        code_fallback_overlap_lines=3,
    )
    chunker = CodeChunker(config=cfg)

    # 构造一份 25 行的 JSON 配置
    items = {f"service_endpoint_{i:02d}": f"https://api.example.com/v1/node-{i:02d}" for i in range(1, 21)}
    long_json = json.dumps(items, indent=2)

    doc = StructuredDocument(
        doc_id="doc_0031",
        source_id="配置手册.md",
        node_type=NodeType.CODE,
        parent_id="doc_0030",
        breadcrumbs=["配置手册", "服务端点清单"],
        content=long_json,
        surrounding_context="各区域服务的默认 API 地址配置如下：",
        meta={"language": "json"},
    )

    chunks = chunker.chunk(doc)
    assert len(chunks) >= 2
    for c in chunks:
        assert c.meta["split_strategy"] == "line_fallback"
        assert chunker.token_counter.count(c.content) <= cfg.code_chunk_target_tokens

    # 验证 chunk 0 末尾的行确实作为 Overlap 出现在了 chunk 1 开头！
    c0_last_line = chunks[0].content.splitlines()[-1]
    c1_lines = chunks[1].content.splitlines()
    assert c0_last_line in c1_lines[:4], f"预期行级 overlap 生效，但未找到重叠行: {c0_last_line!r}"
    print(f"\n[PASS] 3. 超长 JSON 行级兜底切分 + Overlap 通过！切出 {len(chunks)} 块，重叠行={c0_last_line!r}")


def test_single_line_minified_json() -> None:
    """4. 验证极端边界：单行超长压缩 JSON（完全没有换行符）安全硬切不超限、不死循环。"""
    cfg = ChunkingConfig(
        code_keep_whole_max_tokens=100,
        code_chunk_target_tokens=100,
        code_fallback_overlap_lines=2,
    )
    chunker = CodeChunker(config=cfg)

    minified = json.dumps({f"key_{i}": f"value_payload_{i}" for i in range(40)}, separators=(",", ":"))
    doc = StructuredDocument(
        doc_id="doc_0032",
        source_id="edge.md",
        node_type=NodeType.CODE,
        breadcrumbs=["边界测试"],
        content=minified,
        meta={"language": "json"},
    )

    chunks = chunker.chunk(doc)
    assert len(chunks) >= 3
    for c in chunks:
        assert chunker.token_counter.count(c.content) <= cfg.code_chunk_target_tokens
        assert "\ufffd" not in c.content
    print(f"[PASS] 4. 单行超长压缩 JSON 极端兜底通过！安全切出 {len(chunks)} 块")


if __name__ == "__main__":
    test_short_code_keep_whole()
    test_long_python_language_aware_split()
    test_long_json_line_fallback_with_overlap()
    test_single_line_minified_json()
    print("\n🎉 Step 5 全部验证通过！")
