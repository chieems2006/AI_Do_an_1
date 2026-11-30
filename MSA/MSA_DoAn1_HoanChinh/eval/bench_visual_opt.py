# repo: eval/bench_visual_opt.py
"""Tối ưu Visual Search cho máy 2 CPU / 7 GB – đo TRƯỚC / SAU trên cùng truy vấn, mỗi biến thể một tiến trình riêng.

Biến thể encoder truy vấn (index catalog = DINOv2-S fp32 torch của data/indexes/unified_dinov2_s, trừ khi ghi khác):
  torch_fp32 (trước) · onnx_fp32 · onnx_int8 · onnx_int8_reindex (catalog cũng mã hoá lại bằng int8)
  · fashionclip (chỉ đo thời gian + RAM; chất lượng lấy từ benchmark của Khoa, khác index).
Mỗi tiến trình: ghim 2 lõi CPU (psutil cpu_affinity) + 2 luồng; đo thời gian nạp, RSS tăng thêm, latency mã hoá
1 ảnh (p50/p95, 60 ảnh sau 5 ảnh warm-up), Recall@1/@5 trên truy vấn test của results/agent/visual_gate_per_query.csv
(FPI instance + Shopee tổng hợp) và tỉ lệ top-1 trùng với torch_fp32. Cache theo hash ảnh: latency lần 2 cùng ảnh.
Dùng:  .venv/Scripts/python.exe eval/bench_visual_opt.py   → results/opt/visual_opt.json + .md
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402

from msa.paths import KHOA, data_dir, resolve_image, results_dir, unified_index_dir  # noqa: E402

VARIANTS = ["torch_fp32", "onnx_fp32", "onnx_int8", "onnx_int8_reindex", "fashionclip"]


def queries() -> tuple[list[str], list[str], list[str]]:
    import pandas as pd

    q = pd.read_csv(results_dir() / "agent" / "visual_gate_per_query.csv")
    q = q[(q.split == "test") & (q.kind == "pos")]
    paths = []
    for r in q.itertuples():
        if r.source == "shopee_synth":
            paths.append(str(data_dir() / "eval" / "vimrhp_queries" / f"{r.gt_id}__{r.transform}.jpg"))
        else:
            paths.append(str(KHOA / "eval" / "queries" / f"{r.query_id}.jpg"))
    return paths, q.gt_id.tolist(), q.source.tolist()


def run_variant(name: str) -> dict:
    import psutil

    p = psutil.Process()
    p.cpu_affinity(list(range(min(2, psutil.cpu_count()))))
    from msa.embed.image_embedders import set_threads

    set_threads(2)
    import faiss
    import pandas as pd

    rss0 = p.memory_info().rss
    t = time.perf_counter()
    if name == "torch_fp32":
        from msa.embed.image_embedders import get_embedder
        emb = get_embedder("dinov2_s")
    elif name == "fashionclip":
        from msa.embed.image_embedders import get_embedder
        emb = get_embedder("fashionclip")
    else:
        from msa.embed.onnx_embedder import OnnxImageEmbedder
        emb = OnnxImageEmbedder("dinov2_s", "int8" if "int8" in name else "fp32")
    load_s = time.perf_counter() - t
    rss_model = p.memory_info().rss - rss0
    qp, gold, src = queries()
    for x in qp[:5]:
        emb.embed([x])
    lat = []
    for x in qp[5:65]:
        t = time.perf_counter()
        emb.embed([x])
        lat.append((time.perf_counter() - t) * 1000)
    out = {"variant": name, "model": getattr(emb, "name", name), "load_s": round(load_s, 2),
           "rss_model_mb": round(rss_model / 2**20, 1), "embed_ms_p50": round(float(np.percentile(lat, 50)), 1),
           "embed_ms_p95": round(float(np.percentile(lat, 95)), 1), "n_latency": len(lat), "cpu_affinity": p.cpu_affinity()}
    if name == "fashionclip":
        out["quality"] = "không đo trên index hợp nhất (khác không gian vector) – xem 04_Khoa/results/bench_image_embed.csv"
        out["rss_peak_mb"] = round(p.memory_info().rss / 2**20, 1)
        return out
    d = unified_index_dir("dinov2_s")
    meta = pd.read_parquet(d / "meta.parquet")
    X = np.load(d / "embeddings.npy")
    if name == "onnx_int8_reindex":
        t = time.perf_counter()
        X = emb.embed([str(resolve_image(i)) for i in meta.image], batch_size=16)
        out["reindex_s"] = round(time.perf_counter() - t, 1)
    index = faiss.IndexFlatIP(X.shape[1])
    index.add(np.ascontiguousarray(X, dtype=np.float32))
    Q = emb.embed(qp, batch_size=16)
    _, I = index.search(np.ascontiguousarray(Q, dtype=np.float32), 5)
    ids = meta.product_id.to_numpy()
    top = [[ids[j] for j in row] for row in I]
    for s in ("fpi_instance", "shopee_synth", "all"):
        m = [i for i in range(len(qp)) if s == "all" or src[i] == s]
        out[f"R@1_{s}"] = round(sum(top[i][0] == gold[i] for i in m) / len(m), 4)
        out[f"R@5_{s}"] = round(sum(gold[i] in top[i] for i in m) / len(m), 4)
        out[f"n_{s}"] = len(m)
    out["top1"] = [t[0] for t in top]
    out["rss_peak_mb"] = round(p.memory_info().rss / 2**20, 1)
    return out


def cache_bench() -> dict:
    import psutil

    psutil.Process().cpu_affinity([0, 1])
    from msa.embed.cache import CachedImageEmbedder
    from msa.embed.onnx_embedder import OnnxImageEmbedder

    emb = CachedImageEmbedder(OnnxImageEmbedder("dinov2_s", "int8"))
    qp, _, _ = queries()
    data = [Path(x).read_bytes() for x in qp[:35]]
    for b in data[:5]:
        emb.embed([b])
    miss, hit = [], []
    for b in data[5:]:
        t = time.perf_counter(); emb.embed([b]); miss.append((time.perf_counter() - t) * 1000)  # noqa: E702
        t = time.perf_counter(); emb.embed([b]); hit.append((time.perf_counter() - t) * 1000)  # noqa: E702
    return {"n": len(miss), "miss_ms_p50": round(float(np.percentile(miss, 50)), 2),
            "hit_ms_p50": round(float(np.percentile(hit, 50)), 3), "hit_ms_p95": round(float(np.percentile(hit, 95)), 3),
            "stats": emb.stats()}


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--one":
        print("RESULT " + json.dumps(cache_bench() if sys.argv[2] == "cache" else run_variant(sys.argv[2]),
                                     ensure_ascii=False))
        return
    res = {}
    for v in VARIANTS + ["cache"]:
        env = {**os.environ, "PYTHONUTF8": "1"}
        if v == "fashionclip":
            env.pop("HF_HUB_OFFLINE", None)  # lần đầu cần tải trọng số
        cp = subprocess.run([sys.executable, __file__, "--one", v], capture_output=True, text=True, env=env,
                            encoding="utf-8", errors="replace")
        line = next((l for l in cp.stdout.splitlines() if l.startswith("RESULT ")), None)
        res[v] = json.loads(line[7:]) if line else {"error": cp.stderr[-800:]}
        print(v, {k: x for k, x in res[v].items() if k != "top1"}, flush=True)
    base = res["torch_fp32"].get("top1")
    for v in VARIANTS:
        if base and res[v].get("top1"):
            res[v]["top1_agree_with_torch"] = round(sum(a == b for a, b in zip(base, res[v]["top1"])) / len(base), 4)
        res[v].pop("top1", None)
    out = {"label": "[Thật–tổng hợp] – truy vấn là ảnh thật bị biến đổi (test split)",
           "machine_note": "máy phát triển 16 CPU, mỗi tiến trình ghim 2 lõi + 2 luồng", "results": res,
           "command": "python eval/bench_visual_opt.py"}
    rd = results_dir() / "opt"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "visual_opt.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
