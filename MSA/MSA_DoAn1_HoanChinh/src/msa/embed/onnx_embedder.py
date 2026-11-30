# repo: src/msa/embed/onnx_embedder.py
"""Encoder ảnh chạy bằng ONNX Runtime (fp32 hoặc int8 lượng tử hoá động) – tối ưu CPU 2 luồng cho Visual Search.

- Xuất từ đúng model + tiền xử lý của Khoa (`TorchEmbedder`: pad vuông nền trắng → resize bicubic → chuẩn hoá
  mean/std → DINOv2 CLS token) bằng `scripts/export_onnx.py` → data/models/<model>_{fp32,int8}.onnx.
- Giao diện giống ImageEmbedder: `embed(images) -> np.ndarray (N, D)` đã L2-normalize; có `has_text=False`.
- Vector truy vấn int8 so với vector catalog fp32 (index không đổi) – độ chính xác đo ở eval/bench_visual_opt.py.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence

import numpy as np

from msa.embed.image_embedders import REGISTRY, ImageLike, common_preprocess, l2n
from msa.paths import data_dir


def onnx_path(model: str = "dinov2_s", precision: str = "int8") -> Path:
    return Path(os.environ.get("MSA_ONNX_DIR", data_dir() / "models")) / f"{model}_{precision}.onnx"


class OnnxImageEmbedder:
    has_text = False

    def __init__(self, model: str = "dinov2_s", precision: str = "int8", threads: int = 2, path: str | Path | None = None):
        import onnxruntime as ort

        cfg = REGISTRY[model]
        self.name = f"{model}-onnx-{precision}"
        self.size = cfg["size"]
        self._mean = np.array(cfg["mean"], dtype=np.float32).reshape(1, 3, 1, 1)
        self._std = np.array(cfg["std"], dtype=np.float32).reshape(1, 3, 1, 1)
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.path = Path(path or onnx_path(model, precision))
        self.sess = ort.InferenceSession(str(self.path), so, providers=["CPUExecutionProvider"])
        self.input = self.sess.get_inputs()[0].name
        self.dim = int(self.sess.get_outputs()[0].shape[-1])

    def _to_batch(self, images: Sequence[ImageLike]) -> np.ndarray:
        arr = np.stack([np.asarray(common_preprocess(im, self.size), dtype=np.float32) / 255.0 for im in images])
        return ((arr.transpose(0, 3, 1, 2) - self._mean) / self._std).astype(np.float32)

    def embed(self, images: Sequence[ImageLike], batch_size: int = 16) -> np.ndarray:
        images = list(images)
        out = [self.sess.run(None, {self.input: self._to_batch(images[i:i + batch_size])})[0]
               for i in range(0, len(images), batch_size)]
        return l2n(np.concatenate(out)) if out else np.zeros((0, self.dim), dtype=np.float32)

    def embed_text(self, texts):  # pragma: no cover - DINOv2 không có text tower
        raise NotImplementedError
