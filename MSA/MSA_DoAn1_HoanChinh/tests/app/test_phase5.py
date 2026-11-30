"""Giai đoạn 5 – cache embedding theo hash ảnh, encoder ONNX, chấm RAG bằng code (eval/eval_rag.py)."""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]


def _img(seed: int) -> bytes:
    im = Image.new("RGB", (80, 96), "white")
    ImageDraw.Draw(im).ellipse((5 + seed, 10, 70, 90), fill=(seed * 20 % 255, 40, 90))
    b = io.BytesIO()
    im.save(b, "JPEG")
    return b.getvalue()


class CountingEmbedder:
    name, dim, has_text = "count", 4, False

    def __init__(self):
        self.calls = 0

    def embed(self, images, batch_size=16):
        self.calls += len(images)
        return np.stack([np.full(4, len(i) % 7, dtype=np.float32) for i in images])


def test_image_cache_hits_by_content_and_evicts_lru(tmp_path):
    from msa.embed.cache import CachedImageEmbedder

    inner = CountingEmbedder()
    c = CachedImageEmbedder(inner, max_items=2)
    a, b, d = _img(1), _img(2), _img(3)
    c.embed([a]); c.embed([a])  # noqa: E702
    assert inner.calls == 1 and c.stats()["hits"] == 1
    p = tmp_path / "a.jpg"
    p.write_bytes(a)
    c.embed([str(p)])  # cùng nội dung, khác dạng (đường dẫn) → vẫn trúng
    assert inner.calls == 1
    c.embed([b, d])  # vượt 2 phần tử → a bị đẩy ra
    c.embed([a])
    assert inner.calls == 4 and c.stats()["size"] == 2


def test_onnx_embedder_matches_torch_if_exported():
    from msa.embed.onnx_embedder import onnx_path

    if not onnx_path("dinov2_s", "fp32").exists():
        pytest.skip("chưa xuất ONNX (scripts/export_onnx.py)")
    from msa.embed.onnx_embedder import OnnxImageEmbedder

    e = OnnxImageEmbedder("dinov2_s", "fp32").embed([_img(1), _img(4)])
    assert e.shape == (2, 384) and np.allclose(np.linalg.norm(e, axis=1), 1, atol=1e-4)


def _eval_rag():
    spec = importlib.util.spec_from_file_location("eval_rag", ROOT / "eval" / "eval_rag.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_rag_scoring_counts_cross_batch_ids_and_refusals():
    m = _eval_rag()
    base = {"product_id": "p", "question": "q", "in_scope": True, "split": "test", "type": "x", "title": "t",
            "context_texts": {}}
    a = {**base, "id": "q1", "answerable": True, "evidence_review_ids": ["r1"], "contexts": ["r1", "r2"],
         "raw": "Vải dày [r1]. Màu đẹp [r9]. Giao nhanh."}
    b = {**base, "id": "q2", "answerable": False, "evidence_review_ids": [], "contexts": ["r9"],
         "raw": "Hiện chưa có review nào nói về bảo hành."}
    rows = [m.score_item(x, [a, b]) for x in (a, b)]
    s = m.summarize(rows)
    assert rows[0]["citations"] == ["r1"] and rows[0]["cited_gold"] and not rows[0]["refused"]
    assert rows[0]["raw_ids_other_item"] == 1 and rows[0]["guard"]["dropped"] == 2
    assert rows[1]["refused"] and s["refusal_accuracy_unanswerable"]["value"] == 1.0
    assert s["citation_validity_after_guard"]["value"] == 1.0 and s["false_refusal_rate_answerable"]["value"] == 0.0
