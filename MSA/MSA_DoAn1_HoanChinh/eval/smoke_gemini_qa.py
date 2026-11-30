# repo: eval/smoke_gemini_qa.py
"""Chạy thử RAG grounded với Gemini THẬT trên vài câu hỏi cố định (tốn quota: ≤ 1 lời gọi/câu, có cache riêng).

Mục đích: xem hành vi thật (trích dẫn, guard, từ chối, mâu thuẫn), KHÔNG phải số đánh giá (đó là Giai đoạn 5).
Dùng:  .venv/Scripts/python.exe eval/smoke_gemini_qa.py   → results/rag/gemini_smoke.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

from msa import paths  # noqa: E402
from msa.llm_gateway import LLMGateway  # noqa: E402
from msa.rag.grounded import GroundedQA, format_citation  # noqa: E402
from msa.rag.review_retriever import ReviewHybridRetriever  # noqa: E402
from msa.store.review_service import ReviewService  # noqa: E402
from msa.store.review_vectors import ReviewVectorStore, get_text_embedder  # noqa: E402

CASES = [  # (loại, product_id, câu hỏi)
    ("answerable", "shopee_21930029026", "dep nay chon size sao vay shop, co nen lùi size ko?"),
    ("khong_co_du_lieu_gia", "shopee_18390665755", "Áo này giá bao nhiêu và còn size XL không?"),
    ("co_the_mau_thuan", "shopee_25530152479", "Áo có bị co hay phai màu sau khi giặt không?"),
]


def main() -> None:
    rt = paths.runtime_dir()
    gw = LLMGateway(model=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite",
                    api_key=paths.env_value("GEMINI_API_KEY") or "", max_retries=1, temperature=0.0,
                    cache_path=str(rt / "cache" / "llm_cache_eval.sqlite"), log_path=str(rt / "logs" / "llm_calls.jsonl"))
    svc = ReviewService(paths.db_path(), ReviewVectorStore(get_text_embedder()))
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=gw)
    rows = []
    for kind, pid, q in CASES:
        r = qa.answer(q, pid, use_cache=False)
        rows.append({"kind": kind, "product_id": pid, "question": q, "mode": r["mode"], "refused": r["refused"],
                     "answer": r["answer"], "citations": [format_citation(c) for c in r["citations"]],
                     "guard": {k: v for k, v in (r["guard"] or {}).items()}, "llm": r["llm"],
                     "latency_ms": r["latency_ms"]})
        print(json.dumps(rows[-1], ensure_ascii=False, indent=1))
    out = {"model": gw.model, "prompt": "rag_grounded_v2.0", "label": "[Thật–thật] chạy thử, chưa chấm",
           "rows": rows, "command": "python eval/smoke_gemini_qa.py"}
    (paths.results_dir() / "rag" / "gemini_smoke.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                                                    encoding="utf-8")


if __name__ == "__main__":
    main()
