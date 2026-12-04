"""Step 7 端到端总装测试：3 行代码跑通整篇综合 Markdown 文档，一键输出 documents.json 和 chunks.json！

运行方式（在项目根目录执行）：
    uv run python src/langgraph_py/doc_chunking/tests/test_step7_pipeline.py
"""

from pathlib import Path

from langgraph_py.doc_chunking import ChunkingConfig, DocumentChunkingPipeline, NodeType

SAMPLES_DIR = Path(__file__).parent / "samples"
OUTPUT_DIR = Path(__file__).parent / "output" / "final_demo"


def test_end_to_end_pipeline() -> None:
    """用 3 行核心代码跑通 05_full_demo.md（含页面、多级标题、表格、图片、代码、列表、引用）。"""
    # === 你以后真正需要记住的，就这 3 行 ===
    pipeline = DocumentChunkingPipeline()
    result = pipeline.process_file(SAMPLES_DIR / "05_full_demo.md", page_title="产品手册")
    docs_path, chunks_path = result.save_json(OUTPUT_DIR)

    # 基础断言：所有 5 类节点均完整产出，文件已落盘
    assert docs_path.exists() and chunks_path.exists()
    chunk_types = {c.node_type for c in result.chunks}
    assert {NodeType.PAGE, NodeType.HEADING, NodeType.TABLE, NodeType.IMAGE, NodeType.CODE}.issubset(chunk_types)

    # 校验每个 Chunk 都有全模态面包屑和合法 token_count
    for c in result.chunks:
        assert len(c.breadcrumbs) >= 1
        assert "[路径]" in c.index_text
        assert c.token_count > 0

    print("[PASS] 1. 05_full_demo.md 端到端全链路跑通！")
    print(result.summary())
    print(f"  导出目录: {OUTPUT_DIR}\n")


def test_complex_doc_with_all_triggers() -> None:
    """用一份综合长文档一次性验证：空壳过滤 + 长正文Overlap + 长代码按函数切 + 大表重复表头打包！"""
    complex_md = """\
# 工业网关开发与选型全书

## 选型参数总表

下表汇总了全部 10 款网关的核心功率与防护指标：

| 型号 | 功率 | 防护等级 | 适用环境 |
| --- | --- | --- | --- |
| G100 | 10 W | IP54 | 室内机房机柜 |
| G110 | 12 W | IP54 | 室内弱电井 |
| G120 | 15 W | IP65 | 半户外走廊 |
| G130 | 18 W | IP65 | 地下停车场 |
| G140 | 20 W | IP65 | 工业厂房车间 |
| G150 | 25 W | IP67 | 户外屋顶基站 |
| G160 | 28 W | IP67 | 港口高湿环境 |
| G170 | 30 W | IP67 | 矿区粉尘区域 |
| G180 | 35 W | IP68 | 极端暴雨户外 |
| G190 | 40 W | IP68 | 海洋平台专用 |

![工业网关部署拓扑图](images/topology.png "全网部署架构")

## SDK 接入指南

第一步：在服务端安装官方 Python SDK，并从控制台申请专属的 API Key 与回调密钥。请勿将生产密钥明文提交到代码仓库，统一通过环境变量注入。

第二步：初始化网关客户端时建议开启连接池与自动重连机制，默认超时时间设为 10 秒。若业务对延迟极其敏感，可根据机房网络质量微调重试次数。

第三步：上线前务必在测试环境完成断网恢复、高并发推送与异常签名校验三项压测，确认告警日志能正常上报至监控中心。

```python
class GatewayClient:
    def __init__(self, endpoint: str, api_key: str) -> None:
        self.endpoint = endpoint
        self.api_key = api_key

    def send_command(self, device_id: str, action: str) -> dict:
        return {"device_id": device_id, "action": action, "ok": True}


def batch_reboot(client: GatewayClient, device_ids: list[str]) -> list[dict]:
    results = []
    for did in device_ids:
        results.append(client.send_command(did, "reboot"))
    return results


def verify_callback(payload: str, sign: str, secret: str) -> bool:
    return sign == f"{secret}:{len(payload)}"
```
"""
    # 调小阈值触发所有拆分策略，验证协同工作
    cfg = ChunkingConfig(
        text_max_tokens=110,
        text_overlap_tokens=25,
        code_keep_whole_max_tokens=120,
        code_chunk_target_tokens=100,
        table_keep_whole_max_tokens=160,
        table_chunk_target_tokens=140,
    )
    pipeline = DocumentChunkingPipeline(config=cfg)
    result = pipeline.process_text(complex_md, source_id="工业网关全书.md", page_title="工业网关全书")

    stats = result.stats()
    # PAGE 和 H1(# 工业网关开发与选型全书) 都是空壳，应该被自动跳过 2 个
    assert stats["skipped_empty_shells"] == 2
    assert stats["chunks_by_type"]["table"] >= 2   # 大表已按多行打包
    assert stats["chunks_by_type"]["code"] >= 2    # 长代码已按语法边界切分
    assert stats["chunks_by_type"]["heading"] >= 2 # 长正文已按段+Overlap切分
    assert stats["chunks_by_type"]["image"] == 1   # 图片整体保留

    # 校验大表切出来的每一块都带表头
    for c in result.chunks:
        if c.node_type == NodeType.TABLE:
            assert c.content.startswith("| 型号 | 功率 | 防护等级 | 适用环境 |")

    print("[PASS] 2. 综合长文档全策略协同验证通过！")
    print(result.summary())


if __name__ == "__main__":
    test_end_to_end_pipeline()
    print("-" * 70)
    test_complex_doc_with_all_triggers()
    print("\n🎉 恭喜！路线 A（Step 1 ~ Step 7）全链路正式收官！")
