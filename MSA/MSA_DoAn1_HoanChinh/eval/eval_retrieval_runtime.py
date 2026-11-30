# repo: eval/eval_retrieval_runtime.py
"""Retrieval ĐÚNG như app chạy: BM25 theo từng SP (idf trong SP) + Chroma (HNSW) lọc product_id, RRF k=60.

Khác eval_retrieval.py (BM25 idf toàn kho, cosine numpy chính xác) → số này là số báo cáo cho hệ thống.
Kho = review active trong SQLite lúc chạy (ghi lại số review). Câu hỏi: 209 câu answerable của eval_qa.
Dùng:  .venv/Scripts/python.exe eval/eval_retrieval_runtime.py [--model e5_small]  → results/rag/retrieval_runtime.json
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402

from msa.eval.metrics import hit_at_k, mrr  # noqa: E402
from msa.paths import CHIEN, db_path, results_dir  # noqa: E402
from msa.rag.review_retriever import ReviewHybridRetriever  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.review_service import ReviewService  # noqa: E402
from msa.store.review_vectors import ReviewVectorStore, get_text_embedder  # noqa: E402


def run(retr, qs: list[dict]) -> dict:
    out, lat = {}, []
    runs = []
    for q in qs:
        t = time.perf_counter()
        runs.append([h["review_id"] for h in retr.search(q["question"], q["product_id"], k=10)])
        lat.append((time.perf_counter() - t) * 1000)
    for split in ("val", "test", "all"):
        idx = [i for i, q in enumerate(qs) if split == "all" or q.get("split") == split]
        g = [set(qs[i]["evidence_review_ids"]) for i in idx]
        out[split] = {"n": len(idx),
                      "hit@1": round(statistics.mean(hit_at_k(runs[i], gg, 1) for i, gg in zip(idx, g)), 4),
                      "hit@5": round(statistics.mean(hit_at_k(runs[i], gg, 5) for i, gg in zip(idx, g)), 4),
                      "mrr@10": round(statistics.mean(mrr(runs[i], gg, 10) for i, gg in zip(idx, g)), 4)}
    out["latency_ms"] = {"p50": round(float(np.percentile(lat, 50)), 2), "p95": round(float(np.percentile(lat, 95)), 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    emb = get_text_embedder(a.model)
    svc = ReviewService(db_path(), ReviewVectorStore(emb))
    qs = [q for q in (json.loads(l) for l in (CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8"))
          if q["answerable"] and q["evidence_review_ids"]]
    for q in qs[:5]:  # warm-up (nạp model, dựng BM25 các SP)
        svc.bm25.get(q["product_id"])
    for pid in {q["product_id"] for q in qs}:
        svc.bm25.get(pid)
    ReviewHybridRetriever(svc.bm25, svc.store).search(qs[0]["question"], qs[0]["product_id"])
    res = {"model_key": emb.key, "collection": svc.store.name,
           "n_active_reviews": db.count_active_reviews(svc.con()), "n_questions": len(qs),
           "consistency": svc.check()["ok"], "label": "[Thật–tổng hợp] [Chưa người duyệt]", "threads": 2,
           "configs": {"bm25_per_product": run(ReviewHybridRetriever(svc.bm25, None), qs),
                       "hybrid_runtime": run(ReviewHybridRetriever(svc.bm25, svc.store), qs)},
           "command": f"python eval/eval_retrieval_runtime.py --model {emb.key}"}
    rd = results_dir() / "rag"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "retrieval_runtime.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
