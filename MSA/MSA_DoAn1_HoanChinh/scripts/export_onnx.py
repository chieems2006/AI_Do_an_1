# repo: scripts/export_onnx.py
"""Xuất encoder ảnh (mặc định DINOv2-S của Khoa, CLS token) sang ONNX fp32 rồi lượng tử hoá động int8 (weight-only).

Kiểm tra: mã hoá 16 ảnh catalog bằng torch và ONNX → cosine giữa hai vector (fp32 phải ≈ 1, int8 ghi lại).
Ghi: data/models/<model>_{fp32,int8}.onnx + results/opt/onnx_export_<model>.json
Dùng:  .venv/Scripts/python.exe scripts/export_onnx.py --model dinov2_s
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402

from msa.embed.image_embedders import get_embedder  # noqa: E402
from msa.embed.onnx_embedder import OnnxImageEmbedder, onnx_path  # noqa: E402
from msa.paths import resolve_image, results_dir, unified_index_dir  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="dinov2_s")
    a = ap.parse_args()
    import pandas as pd
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic

    emb = get_embedder(a.model)
    fp32, int8 = onnx_path(a.model, "fp32"), onnx_path(a.model, "int8")
    fp32.parent.mkdir(parents=True, exist_ok=True)

    class Wrap(torch.nn.Module):
        def __init__(self, fn):
            super().__init__()
            self.m = emb.model
            self.fn = fn

        def forward(self, x):
            return self.fn(x)

    x = emb._to_batch([str(resolve_image(p)) for p in pd.read_parquet(unified_index_dir(a.model) / "meta.parquet").image[:2]])
    t = time.perf_counter()
    torch.onnx.export(Wrap(emb._img_fn).eval(), (x,), str(fp32), input_names=["pixel_values"], output_names=["emb"],
                      dynamic_axes={"pixel_values": {0: "n"}, "emb": {0: "n"}}, opset_version=17, dynamo=False)
    export_s = time.perf_counter() - t
    t = time.perf_counter()
    quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8)
    quant_s = time.perf_counter() - t
    imgs = [str(resolve_image(p)) for p in pd.read_parquet(unified_index_dir(a.model) / "meta.parquet").image.sample(16, random_state=42)]
    ref = emb.embed(imgs)
    cos = {}
    for prec, path in (("fp32", fp32), ("int8", int8)):
        e = OnnxImageEmbedder(a.model, prec, path=path).embed(imgs)
        c = (e * ref).sum(1)
        cos[prec] = {"min": round(float(c.min()), 5), "mean": round(float(c.mean()), 5)}
    res = {"model": a.model, "opset": 17, "export_s": round(export_s, 1), "quantize_s": round(quant_s, 1),
           "size_mb": {"fp32": round(fp32.stat().st_size / 2**20, 1), "int8": round(int8.stat().st_size / 2**20, 1)},
           "cosine_vs_torch_16_images": cos, "quantization": "onnxruntime quantize_dynamic, weight QInt8",
           "command": f"python scripts/export_onnx.py --model {a.model}"}
    out = results_dir() / "opt"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"onnx_export_{a.model}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
