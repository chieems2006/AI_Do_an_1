# repo: eval/eval_retrieval.py
"""So sánh embedding review cho RAG: e5-small vs vietnamese-bi-encoder (pyvi), kèm BM25/TF-IDF và hybrid RRF.

Kho: 9.317 review ViMRHP trong SQLite (source='vimrhp', KỂ CẢ review đã bị xoá mềm qua UI → số tái lập được),
1 review = 1 tài liệu (đúng như hệ thống chạy). Truy vấn: 209 câu answerable của 03_Chien/eval/eval_qa.jsonl
(file gốc, không sửa), lọc theo product_id của câu hỏi; gold = evidence_review_ids.
Độ đo: Hit@1, Hit@5, MRR@10 (msa.eval.metrics), theo split val/test/all; thời gian mã hoá CPU 2 luồng:
  - kho (ms/review) đo trên 500 review cố định (seed 42) cho mọi model, + tổng thời gian mã hoá toàn kho;
  - truy vấn (ms/câu, p50/p95) trên 100 câu hỏi.
Quy tắc chọn (định trước khi chạy): trong các cấu hình HYBRID (bắt buộc giữ BM25), chọn Hit@5 val cao nhất,
hoà thì MRR@10 val, hoà tiếp thì mã hoá nhanh hơn. Báo cáo số test riêng.

Dùng:  .venv/Scripts/python.exe eval/eval_retrieval.py   → results/rag/retrieval_compare.json + .md
"""
from __future__ import annotations

import hashlib
import json
import random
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
from msa.paths import CHIEN, data_dir, db_path, results_dir  # noqa: E402
from msa.rag.retriever import BM25Retriever, DenseRetriever, HybridRetriever, TfidfRetriever  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.bm25_cache import review_chunk  # noqa: E402
from msa.store.review_vectors import TEXT_MODELS, get_text_embedder  # noqa: E402

EVAL_QA = CHIEN / "eval" / "eval_qa.jsonl"
MODELS = ["e5_small", "bkai_vi"]


def corpus_embeddings(key: str, emb, chunks: list[dict]) -> tuple[np.ndarray, float, bool]:
    """Vector toàn kho (cache .npy theo model + nội dung); trả (E, giây mã hoá, lấy từ cache?)."""
    h = hashlib.md5(("\n".join(c["text"] for c in chunks) + TEXT_MODELS[key]).encode("utf-8")).hexdigest()[:16]
    p = data_dir() / "cache" / f"review_emb_{key}_{h}.npy"
    if p.exists():
        return np.load(p), float(json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))["encode_s"]), True
    t = time.perf_counter()
    E = emb.encode_passages([c["text"] for c in chunks])
    s = time.perf_counter() - t
    p.parent.mkdir(parents=True, exist_ok=True)
    np.save(p, E)
    p.with_suffix(".json").write_text(json.dumps({"encode_s": s, "n": len(chunks), "model": TEXT_MODELS[key]}),
                                      encoding="utf-8")
    return E, s, False


def evaluate(r, qs: list[dict]) -> dict:
    out = {}
    for split in ("val", "test", "all"):
        sub = [q for q in qs if split == "all" or q.get("split") == split]
        runs = [[h["review_id"] for h in r.search(q["question"], k=10, product_id=q["product_id"])] for q in sub]
        gold = [set(q["evidence_review_ids"]) for q in sub]
        out[split] = {"n": len(sub),
                      "hit@1": round(statistics.mean(hit_at_k(x, g, 1) for x, g in zip(runs, gold)), 4),
                      "hit@5": round(statistics.mean(hit_at_k(x, g, 5) for x, g in zip(runs, gold)), 4),
                      "mrr@10": round(statistics.mean(mrr(x, g, 10) for x, g in zip(runs, gold)), 4)}
    t = time.perf_counter()
    for q in qs[:100]:
        r.search(q["question"], k=5, product_id=q["product_id"])
    out["search_ms_mean_100q"] = round((time.perf_counter() - t) * 10, 2)
    return out


def main() -> None:
    con = db.connect(db_path())
    revs = [dict(r) for r in con.execute("SELECT * FROM reviews WHERE source='vimrhp' ORDER BY review_id")]
    chunks = [review_chunk(r) for r in revs]
    qa = [json.loads(l) for l in EVAL_QA.open(encoding="utf-8")]
    qs = [q for q in qa if q["answerable"] and q["evidence_review_ids"]]
    rnd = random.Random(42)
    sample = rnd.sample([c["text"] for c in chunks], 500)
    qsample = [q["question"] for q in rnd.sample(qa, 100)]

    res: dict = {"n_reviews_corpus": len(chunks), "n_questions_answerable": len(qs),
                 "split_counts": {s: sum(q.get("split") == s for q in qs) for s in ("val", "test")},
                 "eval_file": "03_Chien/eval/eval_qa.jsonl (gốc, không sửa)", "label": "[Thật–tổng hợp] [Chưa người duyệt]",
                 "threads": 2, "encode": {}, "configs": {}}
    bm25 = BM25Retriever(chunks)
    res["configs"]["bm25"] = evaluate(bm25, qs)
    res["configs"]["tfidf_char"] = evaluate(TfidfRetriever(chunks), qs)
    print("bm25", res["configs"]["bm25"]["all"], flush=True)
    for key in MODELS:
        t = time.perf_counter()
        emb = get_text_embedder(key)
        load_s = time.perf_counter() - t
        emb.encode_passages(sample[:16])  # warm-up
        t = time.perf_counter()
        emb.encode_passages(sample)
        per_rev = (time.perf_counter() - t) * 1000 / len(sample)
        qlat = []
        for q in qsample:
            t = time.perf_counter()
            emb.encode_queries([q])
            qlat.append((time.perf_counter() - t) * 1000)
        E, enc_s, cached = corpus_embeddings(key, emb, chunks)
        res["encode"][key] = {"model": TEXT_MODELS[key], "dim": int(E.shape[1]), "load_s": round(load_s, 2),
                              "passage_ms_per_review_500": round(per_rev, 2),
                              "query_ms_p50": round(float(np.percentile(qlat, 50)), 2),
                              "query_ms_p95": round(float(np.percentile(qlat, 95)), 2),
                              "full_corpus_encode_s": round(enc_s, 1), "full_corpus_from_cache": cached,
                              "needs_word_segmentation": key == "bkai_vi"}
        dense = DenseRetriever(chunks, emb, embeddings=E)
        res["configs"][f"dense_{key}"] = evaluate(dense, qs)
        res["configs"][f"hybrid_bm25_{key}"] = evaluate(HybridRetriever([bm25, dense]), qs)
        print(key, res["encode"][key], res["configs"][f"hybrid_bm25_{key}"]["all"], flush=True)
        del emb, dense
    hyb = [f"hybrid_bm25_{k}" for k in MODELS]
    best = max(hyb, key=lambda c: (res["configs"][c]["val"]["hit@5"], res["configs"][c]["val"]["mrr@10"],
                                   -res["encode"][c.removeprefix("hybrid_bm25_")]["passage_ms_per_review_500"]))
    res["selection_rule"] = "hybrid có Hit@5 val cao nhất → MRR@10 val → mã hoá nhanh hơn"
    res["selected"] = {"config": best, "model_key": best.removeprefix("hybrid_bm25_")}
    res["command"] = "python eval/eval_retrieval.py"
    out = results_dir() / "rag"
    out.mkdir(parents=True, exist_ok=True)
    (out / "retrieval_compare.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "retrieval_compare.md").write_text(to_md(res), encoding="utf-8")
    print(to_md(res))


def to_md(res: dict) -> str:
    f = lambda x: f"{x:.3f}".replace(".", ",")  # noqa: E731
    L = ["# So sánh retrieval review cho RAG " + res["label"], "",
         f"Kho {res['n_reviews_corpus']} review; {res['n_questions_answerable']} câu answerable "
         f"(val {res['split_counts']['val']}, test {res['split_counts']['test']}); lọc theo product_id; CPU 2 luồng.", "",
         "| Cấu hình | Hit@5 val | MRR@10 val | Hit@1 test | Hit@5 test | MRR@10 test | Hit@5 all | MRR@10 all | ms/truy vấn |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["configs"].items():
        L.append(f"| {k} | {f(v['val']['hit@5'])} | {f(v['val']['mrr@10'])} | {f(v['test']['hit@1'])} | "
                 f"{f(v['test']['hit@5'])} | {f(v['test']['mrr@10'])} | {f(v['all']['hit@5'])} | {f(v['all']['mrr@10'])} | "
                 f"{v['search_ms_mean_100q']} |")
    L += ["", "| Model | Chiều | ms/review (500) | Truy vấn p50 / p95 ms | Mã hoá toàn kho (s) | Tách từ |", "|---|---|---|---|---|---|"]
    for k, e in res["encode"].items():
        L.append(f"| {e['model']} | {e['dim']} | {e['passage_ms_per_review_500']} | {e['query_ms_p50']} / {e['query_ms_p95']} | "
                 f"{e['full_corpus_encode_s']} | {'pyvi' if e['needs_word_segmentation'] else 'không'} |")
    L += ["", f"**Chọn:** `{res['selected']['config']}` – quy tắc: {res['selection_rule']}.", "",
          f"Tái lập: `{res['command']}`"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
