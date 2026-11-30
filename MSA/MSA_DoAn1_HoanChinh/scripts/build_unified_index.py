# repo: scripts/build_unified_index.py
"""Index FAISS IndexFlatIP hợp nhất cho app: mọi SP có ảnh trong SQLite (4.385 FPI + 428 ViMRHP).

- Dùng lại embedding FPI đã có trong index của Khoa (`--reuse-from`, khớp theo product_id) → không mã hoá lại
  4.385 ảnh; chỉ mã hoá ảnh còn thiếu (ViMRHP) bằng đúng embedder + tiền xử lý của Khoa (`get_embedder`).
- Kiểm tra tính nhất quán: mã hoá lại `--check-n` ảnh FPI và so cosine với vector dùng lại (phải ≈ 1).
- τ_v đọc từ 04_Khoa/results/tau_v_analysis.json (quy tắc b_max_ood_val+0.01), không hard-code.
- Ghi: <out>/{index.faiss, embeddings.npy, meta.parquet, config.json} + results/data/unified_index_<model>.json.
Index chỉ đọc khi chạy app (build offline).

Dùng:  .venv/Scripts/python.exe scripts/build_unified_index.py --model dinov2_s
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
load_env_paths()  # MSA_* trong .env (không đọc key)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from msa.api.searchers import tau_v_from_analysis  # noqa: E402
from msa.embed.image_embedders import get_embedder, set_threads  # noqa: E402
from msa.paths import KHOA, TAU_V_RULE, db_path, resolve_image, results_dir, unified_index_dir  # noqa: E402
from msa.store import db  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="dinov2_s")
    ap.add_argument("--reuse-from", default=None, help="index cũ để lấy lại vector (mặc định 04_Khoa/indexes/<model>)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--check-n", type=int, default=20)
    a = ap.parse_args()
    set_threads(2)
    import faiss

    out = Path(a.out) if a.out else unified_index_dir(a.model)
    out.mkdir(parents=True, exist_ok=True)
    con = db.connect(db_path())
    meta = pd.DataFrame([dict(r) for r in con.execute(
        "SELECT product_id, product_type, sub_category, title, image_path AS image, source FROM products "
        "WHERE image_path IS NOT NULL ORDER BY source, product_id")])
    t_all = time.perf_counter()
    X = np.zeros((len(meta), 0), dtype=np.float32)
    reuse_dir = Path(a.reuse_from) if a.reuse_from else KHOA / "indexes" / a.model
    reused = {}
    if (reuse_dir / "embeddings.npy").exists():
        old = pd.read_parquet(reuse_dir / "meta.parquet")
        E_old = np.load(reuse_dir / "embeddings.npy")
        pos = {pid: i for i, pid in enumerate(old.product_id)}
        reused = {pid: E_old[pos[pid]] for pid in meta.product_id if pid in pos}
    t = time.perf_counter()
    emb = get_embedder(a.model)
    load_s = time.perf_counter() - t
    todo = [i for i, pid in enumerate(meta.product_id) if pid not in reused]
    t = time.perf_counter()
    E_new = emb.embed([str(resolve_image(meta.image[i])) for i in todo], batch_size=a.batch) if todo else None
    embed_s = time.perf_counter() - t
    dim = (E_new.shape[1] if E_new is not None else len(next(iter(reused.values()))))
    X = np.zeros((len(meta), dim), dtype=np.float32)
    for i, pid in enumerate(meta.product_id):
        if pid in reused:
            X[i] = reused[pid]
    if todo:
        X[todo] = E_new
    # kiểm tra vector dùng lại khớp với embedder hiện tại
    chk = [i for i, pid in enumerate(meta.product_id) if pid in reused][: a.check_n]
    cos = []
    if chk:
        E_chk = emb.embed([str(resolve_image(meta.image[i])) for i in chk], batch_size=a.batch)
        cos = (E_chk * X[chk]).sum(1).tolist()
    index = faiss.IndexFlatIP(dim)
    index.add(np.ascontiguousarray(X))
    faiss.write_index(index, str(out / "index.faiss"))
    np.save(out / "embeddings.npy", X)
    meta.to_parquet(out / "meta.parquet", index=False)
    tau_v = tau_v_from_analysis(a.model)
    cfg = {"model": a.model, "n_items": int(len(X)), "dim": int(dim), "index": "IndexFlatIP", "tau_v": tau_v,
           "tau_v_rule": TAU_V_RULE, "tau_v_source": "04_Khoa/results/tau_v_analysis.json",
           "tau_v_note": "τ_v hiệu chỉnh trên OOD là ảnh studio FPI; ảnh Shopee chưa có trong tập hiệu chỉnh",
           "gate_tau": 0.0, "by_source": meta.source.value_counts().to_dict(), "image_path_format": "<root>:<rel>"}
    (out / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    res = {**cfg, "n_reused": len(reused), "n_embedded": len(todo), "embedder_load_s": round(load_s, 2),
           "embed_new_s": round(embed_s, 2), "embed_ms_per_image": round(embed_s * 1000 / max(len(todo), 1), 1),
           "reuse_check": {"n": len(cos), "cos_min": round(min(cos), 5) if cos else None,
                           "cos_mean": round(float(np.mean(cos)), 5) if cos else None},
           "build_total_s": round(time.perf_counter() - t_all, 2), "threads": 2,
           "command": f"python scripts/build_unified_index.py --model {a.model}"}
    rd = results_dir() / "data"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / f"unified_index_{a.model}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
