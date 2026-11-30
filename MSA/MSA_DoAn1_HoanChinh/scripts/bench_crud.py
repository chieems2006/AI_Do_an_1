# repo: scripts/bench_crud.py
"""Đo độ trễ thao tác CRUD review (kèm đồng bộ Chroma + BM25 + cache) trên BẢN SAO dữ liệu thật.

- Sao chép data/msa.sqlite + data/chroma sang thư mục tạm → không đụng dữ liệu thật.
- Embedder thật (mặc định e5-small, 2 luồng), nạp 1 lần + warm-up 3 thao tác (không tính).
- N lượt mỗi loại: thêm → sửa nội dung → xoá, trên SP ViMRHP chọn ngẫu nhiên (seed 42).
- Ghi p50/p95 tổng và từng bước vào results/crud/bench_crud.json; kiểm SQLite ⇄ Chroma cuối cùng.
Dùng:  .venv/Scripts/python.exe scripts/bench_crud.py --n 30 --workdir <thư mục tạm>
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()  # MSA_* trong .env (không đọc key)

import numpy as np  # noqa: E402

from msa.paths import chroma_dir, db_path, results_dir  # noqa: E402


def pct(xs: list[float], q: float) -> float:
    return round(float(np.percentile(xs, q)), 2)


def summarize(rs: list[dict]) -> dict:
    keys = sorted({k for r in rs for k in r})
    out = {}
    for k in keys:
        xs = [r[k] for r in rs if k in r]
        out[k] = {"p50": pct(xs, 50), "p95": pct(xs, 95), "mean": round(statistics.mean(xs), 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--model", default=None)
    ap.add_argument("--workdir", default=None)
    a = ap.parse_args()
    work = Path(a.workdir or tempfile.mkdtemp(prefix="msa_bench_crud_"))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    shutil.copy2(db_path(), work / "msa.sqlite")
    shutil.copytree(chroma_dir(), work / "chroma")

    from msa.store import db
    from msa.store.answer_cache import AnswerCache
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    t = time.perf_counter()
    emb = get_text_embedder(a.model)
    load_s = time.perf_counter() - t
    svc = ReviewService(work / "msa.sqlite", ReviewVectorStore(emb, path=work / "chroma"),
                        answer_cache=AnswerCache(work / "ans.sqlite"))
    con = db.connect(work / "msa.sqlite")
    pids = [r[0] for r in con.execute("SELECT product_id FROM products WHERE source='vimrhp' ORDER BY product_id")]
    rnd = random.Random(42)
    texts = ["Giày đi êm, đế bám tốt, size chuẩn như bảng", "Áo mỏng hơn mong đợi, giặt lần đầu hơi phai màu",
             "Đóng gói kỹ, giao nhanh, chất vải mát mặc mùa hè ổn", "Đường may chưa chắc, có chỉ thừa ở cổ áo"]
    for _ in range(3):  # warm-up
        rid = svc.add_review(rnd.choice(pids), "Warmup", 5, rnd.choice(texts))["review"]["review_id"]
        svc.delete_review(rid)
    res = {"add": [], "update": [], "delete": []}
    ids = []
    for i in range(a.n):
        r = svc.add_review(rnd.choice(pids), f"Người đo {i}", rnd.randint(1, 5), f"{rnd.choice(texts)} (lượt {i})")
        ids.append(r["review"]["review_id"])
        res["add"].append({**r["timing_ms"], "end_to_end_ms": r["timing_ms"]["total_ms"] + r["timing_ms"]["embed_ms"]})
    for i, rid in enumerate(ids):
        r = svc.update_review(rid, f"Người đo {i}", 3, f"{rnd.choice(texts)} – đã sửa {i}")
        res["update"].append({**r["timing_ms"], "end_to_end_ms": r["timing_ms"]["total_ms"] + r["timing_ms"]["embed_ms"]})
    for rid in ids:
        r = svc.delete_review(rid)
        res["delete"].append({**r["timing_ms"], "end_to_end_ms": r["timing_ms"]["total_ms"]})
    chk = svc.check()
    out = {"n_per_op": a.n, "model": getattr(emb, "name", None), "threads": 2, "embedder_load_s": round(load_s, 2),
           "warmup_ops": 6, "ops": {k: summarize(v) for k, v in res.items()}, "consistency_after": chk,
           "note": "Đo trên bản sao data/ (SQLite WAL + Chroma persistent); end_to_end = mã hoá + SQLite + Chroma "
                   "+ BM25 + xoá cache. Máy phát triển 16 CPU, torch giới hạn 2 luồng.",
           "command": f"python scripts/bench_crud.py --n {a.n}"}
    rd = results_dir() / "crud"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "bench_crud.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: {m: v[m] for m in ("end_to_end_ms", "embed_ms", "sqlite_ms", "chroma_ms", "bm25_ms",
                                            "cache_ms") if m in v} for k, v in out["ops"].items()},
                     ensure_ascii=False, indent=1))
    print("consistency ok:", chk["ok"], chk["n_active_sqlite"], chk["n_vectors_chroma"])


if __name__ == "__main__":
    main()
