# repo: scripts/build_review_vectors.py
"""Mã hoá toàn bộ review chưa xoá trong SQLite và nạp vào ChromaDB (collection reviews__<model>).

- 1 review = 1 vector, id = review_id; collection dựng lại từ đầu (reset) để không còn vector mồ côi.
- torch 2 luồng (ràng buộc máy 2 CPU); đo thời gian mã hoá thật → results/data/review_vectors_<model>.json.
Dùng:  .venv/Scripts/python.exe scripts/build_review_vectors.py [--model e5_small]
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

from msa.paths import db_path, results_dir  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.review_vectors import ReviewVectorStore, get_text_embedder, review_doc  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="e5_small | bkai_vi | dummy (mặc định MSA_REVIEW_EMBEDDER)")
    a = ap.parse_args()
    t0 = time.perf_counter()
    emb = get_text_embedder(a.model)
    load_s = time.perf_counter() - t0
    con = db.connect(db_path())
    revs = db.active_reviews(con)
    t = time.perf_counter()
    E = emb.encode_passages([review_doc(r) for r in revs])
    enc_s = time.perf_counter() - t
    store = ReviewVectorStore(emb)
    store.reset()
    t = time.perf_counter()
    store.upsert(revs, embeddings=E)
    up_s = time.perf_counter() - t
    res = {"model_key": emb.key, "model": getattr(emb, "name", None), "collection": store.name,
           "n_reviews_sqlite_active": len(revs), "n_vectors_chroma": store.count(), "dim": int(E.shape[1]),
           "embedder_load_s": round(load_s, 2), "encode_s": round(enc_s, 2),
           "encode_ms_per_review": round(enc_s * 1000 / max(len(revs), 1), 2), "chroma_upsert_s": round(up_s, 2),
           "threads": 2, "command": f"python scripts/build_review_vectors.py --model {emb.key}"}
    out = results_dir() / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"review_vectors_{emb.key}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
