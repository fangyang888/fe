"""端到端自测：验证独立 `video_learning` 模块全链路（镜头切分 -> 拉片构树 -> doc_chunking入库 -> 幂等跳过 -> 混合检索）。"""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

import cv2
import numpy as np

from langgraph_py.video_learning import (
    DEFAULT_VIDEO_KB_DIR,
    VideoLearningKB,
    split_video_into_shots,
)


def _make_synthetic_two_scene_mp4(path: Path) -> Path:
    """生成 2 幕不同色调的 4.5s 自包含测试 MP4（不依赖任何外部素材路径）。"""
    w, h, fps = 640, 360, 24
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (w, h))
    # Scene 1 (0..2.2s, 53 frames): 深蓝清晨古巷 + 暖红灯笼光斑
    for i in range(53):
        img = np.full((h, w, 3), (75, 50, 35), dtype=np.uint8)
        cx = int(120 + i * 3)
        cv2.circle(img, (cx, 150), 34, (60, 120, 235), -1)
        writer.write(img)
    # Scene 2 (2.2..4.5s, 55 frames): 暖白现代建筑 + 一抹斜向暖金光幕扫过
    for i in range(55):
        img = np.full((h, w, 3), (230, 238, 245), dtype=np.uint8)
        cv2.rectangle(img, (180, 90), (460, 320), (195, 200, 205), -1)
        bx = int(40 + i * 10)
        cv2.line(img, (bx, 0), (bx - 60, h), (165, 225, 255), 26)
        writer.write(img)
    writer.release()
    return path


class _DeterministicHashEmbedder:
    """零 API 费用的确定性测试向量器，兼容 OpenAIEmbedder 鸭子类型接口。"""

    def __init__(self, dim: int = 64) -> None:
        self.dim = dim
        self.last_cache_hits = 0
        self.last_api_embedded = 0

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        vals = [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(self.dim)]
        norm = sum(v * v for v in vals) ** 0.5 or 1.0
        return [v / norm for v in vals]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.last_api_embedded = len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory(prefix="test_video_kb_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        sample_mp4 = _make_synthetic_two_scene_mp4(tmp_path / "sample_ref_light_arch.mp4")

        # 1. 验证本地切镜 + 抽关键帧 + 三联图 + 主色提取（应识别出 2 个镜头）
        meta, shots = split_video_into_shots(sample_mp4, tmp_path / "kf_check", cut_threshold=0.35, min_shot_sec=1.2)
        assert meta.width == 640 and meta.height == 360, f"分辨率异常: {meta}"
        assert len(shots) == 2, f"两幕测试片应精准切出 2 个镜头，实际 {len(shots)}"
        assert Path(shots[0].contact_strip).exists(), "三联关键帧未生成"
        assert len(meta.dominant_colors) >= 3, "未提取到主色调"
        print(f"[PASS 1] 切镜抽帧成功: {meta.file_name} ({meta.duration_sec}s -> {len(shots)} shots, 主色={meta.dominant_colors[:3]})")

        # 2. 验证完整 VideoLearningKB 入库 -> 幂等 0 费用跳过 -> 混合检索召回
        embedder = _DeterministicHashEmbedder(dim=64)
        with VideoLearningKB(
            storage_dir=tmp_path / "kb_store",
            analyzer="local",
            kb_kwargs={"embedder": embedder},
        ) as vkb:
            out1 = vkb.ingest_video(
                sample_mp4,
                title="一抹光扫过现代建筑参考片",
                user_notes="最喜欢 0:02.5 一抹暖金光扫过玻璃建筑的强代入感",
                tags=["一抹光", "现代建筑", "高级质感"],
                cut_threshold=0.35,
                min_shot_sec=1.2,
            )
            assert out1.ingest_report.action == "added", f"首次入库应为 added: {out1.ingest_report}"
            assert out1.ingest_report.chunk_count > 0
            assert Path(out1.markdown_path).exists()
            assert Path(out1.json_path).exists()
            print(f"[PASS 2] 首次入库成功:\n{out1.summary()}")

            # 3. 重复入库应命中幂等指纹 0 费用跳过
            out2 = vkb.ingest_video(
                sample_mp4,
                title="一抹光扫过现代建筑参考片",
                user_notes="最喜欢 0:02.5 一抹暖金光扫过玻璃建筑的强代入感",
                tags=["一抹光", "现代建筑", "高级质感"],
                cut_threshold=0.35,
                min_shot_sec=1.2,
            )
            assert out2.ingest_report.action == "skipped", f"二次未改动应 skipped: {out2.ingest_report}"
            print("[PASS 3] 重复入库 SHA-256 幂等 0 费用跳过验证通过")

            # 4. 混合检索（BM25 + Milvus）应精准召回刚才的批注、时间轴表与关键帧卡片
            res = vkb.search("一抹暖金光 玻璃建筑 代入感", top_k=3)
            assert len(res.hits) > 0, "混合检索未召回任何结果"
            assert "玻璃建筑" in res.assembled_context or "一抹光" in res.assembled_context
            print(f"[PASS 4] 混合检索召回 {len(res.hits)} 条，上下文 {res.total_context_tokens} tokens")

            # 5. 验证独立知识库文件台账
            files = vkb.list_videos()
            assert len(files) == 1 and files[0].status == "ready"
            print("[PASS 5] 独立知识库文件台账状态校验通过")

    # 6. 确保默认收件箱目录已就绪，方便用户随时拖入参考视频
    (DEFAULT_VIDEO_KB_DIR / "inbox").mkdir(parents=True, exist_ok=True)
    print(f"[PASS 6] 默认视频收件箱已就绪: {DEFAULT_VIDEO_KB_DIR / 'inbox'}")


if __name__ == "__main__":
    run_all_tests()
