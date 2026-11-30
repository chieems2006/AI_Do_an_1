# repo: eval/calibrate_visual_gate.py
"""Hiệu chỉnh cổng "ảnh + câu hỏi → gắn product_id" của Agent: gắn khi top1 ≥ τ_v VÀ (top1 − top2) ≥ δ.

Truy vấn (index hợp nhất DINOv2-S, FPI + Shopee):
- dương (phải gắn đúng SP): eval_visual tầng instance của Khoa (ảnh FPI biến đổi; bỏ câu có SP đúng đã bị loại khi làm
  sạch) + truy vấn Shopee tổng hợp: mỗi ảnh ViMRHP 1 biến đổi ngẫu nhiên bằng `apply_transform` của Khoa (seed 42);
- âm (KHÔNG được gắn): eval_visual tầng category (SP khác cùng loại/màu – giống ảnh khách chụp món cửa hàng không có)
  + 60 ảnh ngoài phạm vi (eval_visual_ood).
δ chọn trên val: δ nhỏ nhất (lưới 0.000–0.200, bước 0.005) sao cho precision gắn ≥ 0.95; báo cáo trên test.
τ_v giữ nguyên theo tau_v_analysis.json (không chỉnh ở đây).
Dùng:  .venv/Scripts/python.exe eval/calibrate_visual_gate.py [--reuse: dùng lại điểm đã tính]   → results/agent/visual_gate.json
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image  # noqa: E402

from msa.embed.image_embedders import set_threads  # noqa: E402
from msa.paths import KHOA, data_dir, resolve_image, results_dir, unified_index_dir  # noqa: E402
from msa.search.visual import VisualSearcher  # noqa: E402

TARGET_PRECISION = 0.95


def khoa_transforms():
    spec = importlib.util.spec_from_file_location("bev", KHOA / "src" / "scripts" / "build_eval_visual.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.apply_transform, m.TRANSFORMS


def shopee_queries(meta: pd.DataFrame, seed: int = 42, val_frac: float = 0.4) -> pd.DataFrame:
    apply_transform, names = khoa_transforms()
    out_dir = data_dir() / "eval" / "vimrhp_queries"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    rows = []
    sub = meta[meta.source == "vimrhp"].reset_index(drop=True)
    order = rng.permutation(len(sub))
    n_val = int(len(sub) * val_frac)
    for rank, i in enumerate(order):
        r = sub.iloc[int(i)]
        t = names[int(rng.integers(len(names)))]
        dst = out_dir / f"{r.product_id}__{t}.jpg"
        if not dst.exists():
            im, desc = apply_transform(Image.open(resolve_image(r.image)).convert("RGB"), t, rng)
            im.save(dst, "JPEG", quality=90)
        rows.append({"query_id": f"vq_shopee_{r.product_id}", "path": str(dst), "gt_id": r.product_id, "kind": "pos",
                     "source": "shopee_synth", "split": "val" if rank < n_val else "test", "transform": t})
    return pd.DataFrame(rows)


def fpi_queries(index_ids: set[str]) -> pd.DataFrame:
    ev = pd.read_csv(KHOA / "eval" / "eval_visual.csv")
    ood = pd.read_csv(KHOA / "eval" / "eval_visual_ood.csv")
    rows = []
    for r in ev.itertuples():
        gts = str(r.gt_product_ids).split("|")
        if r.tier == "instance":
            if gts[0] not in index_ids:  # SP đúng đã bị loại khi làm sạch → không đánh giá được
                continue
            rows.append({"query_id": r.query_id, "path": str(KHOA / r.query_image), "gt_id": gts[0], "kind": "pos",
                         "source": "fpi_instance", "split": r.split, "transform": r.transform})
        else:
            rows.append({"query_id": r.query_id, "path": str(KHOA / r.query_image), "gt_id": None, "kind": "neg",
                         "source": "fpi_category", "split": r.split, "transform": None})
    for r in ood.itertuples():
        rows.append({"query_id": r.query_id, "path": str(KHOA / r.query_image), "gt_id": None, "kind": "neg",
                     "source": "ood", "split": r.split, "transform": None})
    return pd.DataFrame(rows)


def gate_stats(df: pd.DataFrame, tau: float, delta: float) -> dict:
    bind = (df.top1 >= tau) & (df.gap >= delta)
    correct = bind & (df.kind == "pos") & df.top1_correct
    pos = df.kind == "pos"
    out = {"n": int(len(df)), "n_bound": int(bind.sum()),
           "precision": round(float(correct.sum() / bind.sum()), 4) if bind.sum() else None,
           "pos_bound_correct_rate": round(float(correct[pos].mean()), 4) if pos.any() else None,
           "neg_wrongly_bound_rate": round(float(bind[~pos].mean()), 4) if (~pos).any() else None}
    for s in sorted(df.source.unique()):
        m = df.source == s
        out[s] = {"n": int(m.sum()), "bound_rate": round(float(bind[m].mean()), 4),
                  "bound_correct_rate": round(float(correct[m].mean()), 4)}
    return out


def main() -> None:
    set_threads(2)
    t0 = time.perf_counter()
    vs = VisualSearcher.load(unified_index_dir("dinov2_s"))
    ids = set(vs.meta.product_id)
    q = pd.concat([fpi_queries(ids), shopee_queries(vs.meta)], ignore_index=True)
    cache = results_dir() / "agent" / "visual_gate_per_query.csv"
    prev = pd.read_csv(cache) if cache.exists() and "--reuse" in sys.argv else None
    if prev is not None and prev.query_id.tolist() == q.query_id.tolist():
        q["top1"], q["top2"], q["top1_id"] = prev.top1.values, prev.top2.values, prev.top1_id.values
    else:
        top1, top2, top1_id = [], [], []
        for p in q.path:
            r = vs.search(p, k=2)
            top1.append(r[0]["score"]); top2.append(r[1]["score"]); top1_id.append(r[0]["product_id"])
        q["top1"], q["top2"], q["top1_id"] = top1, top2, top1_id
    q["gap"] = q.top1 - q.top2
    q["top1_correct"] = q.top1_id == q["gt_id"]
    tau = float(vs.tau_v)
    val, test = q[q.split == "val"], q[q.split == "test"]
    grid = [round(x, 3) for x in np.arange(0, 0.2001, 0.005)]
    chosen = None
    for d in grid:
        st = gate_stats(val, tau, d)
        if st["precision"] is not None and st["precision"] >= TARGET_PRECISION:
            chosen = d
            break
    res = {"model": "dinov2_s", "index": str(unified_index_dir("dinov2_s").name), "tau_v": tau,
           "tau_v_source": "04_Khoa/results/tau_v_analysis.json", "delta": chosen, "target_precision": TARGET_PRECISION,
           "rule": "gắn product_id nếu top1 ≥ τ_v và top1−top2 ≥ δ; ngược lại hiện top-3 cho khách chọn",
           "val": gate_stats(val, tau, chosen if chosen is not None else 1.0),
           "test": gate_stats(test, tau, chosen if chosen is not None else 1.0),
           "test_tau_only": gate_stats(test, tau, 0.0),
           "top1_accuracy_pos": {s: round(float(q[(q.source == s)].top1_correct.mean()), 4)
                                 for s in ("fpi_instance", "shopee_synth")},
           "gap_median": {s: round(float(q[q.source == s].gap.median()), 4) for s in q.source.unique()},
           "top1_median": {s: round(float(q[q.source == s].top1.median()), 4) for s in q.source.unique()},
           "n_queries": {f"{s}/{sp}": int(n) for (s, sp), n in q.groupby(["source", "split"]).size().items()},
           "label": "[Thật–tổng hợp] – truy vấn là ảnh thật bị biến đổi; chưa có ảnh khách chụp ngoài đời",
           "elapsed_s": round(time.perf_counter() - t0, 1), "threads": 2,
           "command": "python eval/calibrate_visual_gate.py"}
    out = results_dir() / "agent"
    out.mkdir(parents=True, exist_ok=True)
    q.drop(columns=["path"]).to_csv(out / "visual_gate_per_query.csv", index=False)
    (out / "visual_gate.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
