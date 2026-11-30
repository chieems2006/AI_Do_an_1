# repo: eval/bench_ollama.py
"""Đo LLM cục bộ (Ollama, mặc định qwen2.5:1.5b) làm LLM phụ cho RAG – quyết định có bật hay không.

Dùng đúng prompt v2 + retrieval của app (BM25 theo SP + Chroma), câu hỏi lấy từ eval_qa (seed 42).
Đo: thời gian nạp lạnh, latency p50/p95 sau warm-up, token/s sinh, RSS tiến trình Ollama; chất lượng thô bằng code
(không LLM chấm): % câu trả lời còn ≥ 1 câu có trích dẫn hợp lệ sau guard, % câu bị guard bỏ, % từ chối,
và trên câu answerable: % trích trúng evidence_review_ids.
Dùng:  .venv/Scripts/python.exe eval/bench_ollama.py --n 30   → results/rag/bench_ollama.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402
import psutil  # noqa: E402

from msa.paths import CHIEN, db_path, results_dir  # noqa: E402
from msa.rag.grounded import GroundedQA  # noqa: E402
from msa.rag.ollama_llm import OllamaLLM  # noqa: E402
from msa.rag.review_retriever import ReviewHybridRetriever  # noqa: E402
from msa.store.review_service import ReviewService  # noqa: E402
from msa.store.review_vectors import ReviewVectorStore, get_text_embedder  # noqa: E402


def ollama_rss_mb() -> float:
    tot = 0
    for p in psutil.process_iter(["name", "memory_info"]):
        n = (p.info["name"] or "").lower()
        if "ollama" in n or "llama-server" in n:  # runner giữ trọng số là llama-server.exe
            tot += p.info["memory_info"].rss
    return round(tot / 2**20, 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--model", default="qwen2.5:1.5b")
    a = ap.parse_args()
    qa_all = [json.loads(l) for l in (CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8")]
    qs = random.Random(42).sample(qa_all, a.n + 2)
    svc = ReviewService(db_path(), ReviewVectorStore(get_text_embedder()))
    llm = OllamaLLM(a.model)
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=llm)
    # nạp lạnh: gọi 1 lần (Ollama nạp model vào RAM)
    t = time.perf_counter()
    r0 = llm.generate("Chào bạn", system="Trả lời 1 từ.", max_output_tokens=5)
    cold = {"first_call_ms": round((time.perf_counter() - t) * 1000), "load_ms": round(r0.get("load_ms", 0)),
            "error": r0.get("error")}
    qa.answer(qs[0]["question"], qs[0]["product_id"], use_cache=False)  # warm-up
    qa.answer(qs[1]["question"], qs[1]["product_id"], use_cache=False)
    rows = []
    for q in qs[2:]:
        r = qa.answer(q["question"], q["product_id"], use_cache=False)
        cited = [c["review_id"] for c in r["citations"]]
        rows.append({"id": q["id"], "answerable": q["answerable"], "latency_ms": r["latency_ms"],
                     "llm_ms": (r["llm"] or {}).get("latency_ms"), "tokens_out": (r["llm"] or {}).get("tokens_out"),
                     "mode": r["mode"], "refused": r["refused"], "error": (r["llm"] or {}).get("error"),
                     "guard_kept": (r["guard"] or {}).get("kept"), "guard_dropped": (r["guard"] or {}).get("dropped"),
                     "cited_gold": bool(set(cited) & set(q["evidence_review_ids"])) if q["answerable"] else None,
                     "answer": r["answer"], "raw": (r["guard"] or {}).get("raw_answer")})
    lat = [x["latency_ms"] for x in rows]
    tps = [x["tokens_out"] / (x["llm_ms"] / 1000) for x in rows if x["tokens_out"] and x["llm_ms"]]
    ans = [x for x in rows if x["answerable"]]
    import subprocess

    ps = subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout
    out = {"model": a.model, "n": len(rows), "threads": 2, "num_gpu": llm.num_gpu, "ollama_ps": ps.strip(), "cold": cold,
           "latency_ms": {"p50": round(float(np.percentile(lat, 50))), "p95": round(float(np.percentile(lat, 95))),
                          "max": round(max(lat))},
           "tokens_per_s_mean": round(float(np.mean(tps)), 1) if tps else None, "ollama_rss_mb": ollama_rss_mb(),
           "errors": sum(bool(x["error"]) for x in rows),
           "answered_with_valid_citation": round(sum(not x["refused"] for x in rows) / len(rows), 3),
           "answers_with_dropped_sentences": round(sum((x["guard_dropped"] or 0) > 0 for x in rows) / len(rows), 3),
           "refused_rate_on_answerable": round(sum(x["refused"] for x in ans) / max(len(ans), 1), 3),
           "refused_rate_on_unanswerable": round(sum(x["refused"] for x in rows if not x["answerable"]) /
                                                 max(sum(not x["answerable"] for x in rows), 1), 3),
           "cited_gold_rate_on_answerable": round(sum(bool(x["cited_gold"]) for x in ans) / max(len(ans), 1), 3),
           "label": "[Thật–tổng hợp] – chất lượng kiểm bằng code, không phải LLM/người chấm",
           "rows": rows, "command": f"python eval/bench_ollama.py --n {a.n}"}
    rd = results_dir() / "rag"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "bench_ollama.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
