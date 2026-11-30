# repo: eval/eval_rag.py
"""Đánh giá RAG grounded (Module 2) trên 03_Chien/eval/eval_qa.jsonl (280 câu, file gốc không sửa).

Lệnh con (chạy theo thứ tự):
  generate  – retrieval đúng như app (BM25 theo SP + Chroma, top-5) → Gemini sinh THEO LÔ (khối user_batch của prompt v2,
              mặc định 47 câu/lời gọi ≈ 6 lời gọi) → guard bằng code y như app (msa.rag.grounded.guard).
              Kết quả: results/rag/rag_generation.jsonl + rag_eval_summary.json (mọi số kiểm bằng code).
  judge     – 50 câu (seed 42; 40 câu có trả lời + 10 câu từ chối) chấm faithfulness + answer relevance bằng
              gemini-3.5-flash (khác model sinh), theo lô 25 câu/lời gọi → rag_llm_judge.json  [LLM chấm]
  export    – xuất 50 câu đó ra CSV cho 2 người trong nhóm chấm lại (không kèm điểm LLM để tránh mỏ neo).
  agreement – sau khi người chấm điền CSV: độ đồng thuận người–người và người–LLM.
  rescore   – chấm lại bằng code từ câu trả lời thô đã lưu (không gọi LLM).
Lưu ý: sinh theo lô có thể khác một chút so với app (hỏi từng câu); guard và retrieval giống hệt app.
Nhãn đáp án/answerable: eval_qa gốc + eval_qa_corrections.jsonl (1 sửa của Chiến); in_scope theo
03_Chien/eval/ngoai_pham_vi_taxonomy_v1.csv (QUYET_DINH mục B) → số chính tính trên câu in_scope.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

from msa import paths  # noqa: E402
from msa.rag.grounded import PROMPT_V2, cited_ids, guard, split_sentences, NO_INFO_RE  # noqa: E402
from msa.rag.pipeline import load_prompt_blocks  # noqa: E402

OUT = paths.results_dir() / "rag"
GEN = OUT / "rag_generation.jsonl"
JUDGE = OUT / "rag_llm_judge.json"
HUMAN = OUT / "human_rating_50.csv"
CACHE = paths.runtime_dir() / "cache" / "llm_cache_eval.sqlite"


def gateway(model: str, **kw):
    from msa.llm_gateway import LLMGateway

    return LLMGateway(model=model, api_key=paths.env_value("GEMINI_API_KEY") or "", max_retries=1, temperature=0.0,
                      cache_path=str(CACHE), log_path=str(paths.runtime_dir() / "logs" / "llm_calls.jsonl"), **kw)


def load_eval() -> list[dict]:
    qa = [json.loads(l) for l in (paths.CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8")]
    fixes = {}
    for l in (paths.CHIEN / "eval" / "eval_qa_corrections.jsonl").open(encoding="utf-8"):
        c = json.loads(l)
        fixes[(c["product_id"], c["question"])] = c["set"]
    oos = {r["id"] for r in csv.DictReader((paths.CHIEN / "eval" / "ngoai_pham_vi_taxonomy_v1.csv").open(encoding="utf-8"))
           if r["bo_eval"] == "eval_qa"}
    for q in qa:
        f = fixes.get((q["product_id"], q["question"]))
        if f:
            q.update(f, corrected=True)
        q["in_scope"] = q["id"] not in oos
    return qa


# ------------------------------------------------------------------ generate
def cmd_generate(a) -> None:
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    qa = load_eval()
    svc = ReviewService(paths.db_path(), ReviewVectorStore(get_text_embedder()))
    retr = ReviewHybridRetriever(svc.bm25, svc.store)
    con = svc.con()
    blocks = load_prompt_blocks(PROMPT_V2)
    items = []
    for q in qa:
        p = con.execute("SELECT title FROM products WHERE product_id=?", (q["product_id"],)).fetchone()
        n = con.execute("SELECT COUNT(*) FROM reviews WHERE product_id=? AND is_deleted=0", (q["product_id"],)).fetchone()[0]
        ch = retr.search(q["question"], q["product_id"], k=5)
        items.append({**q, "title": p[0], "n_reviews": n, "contexts": [c["review_id"] for c in ch],
                      "context_texts": {c["review_id"]: c["text"][:450] for c in ch},
                      "context_ratings": {c["review_id"]: c.get("rating") for c in ch}})
    gw = gateway(a.model)
    t0 = time.perf_counter()
    meta = []
    for bi in range(0, len(items), a.batch):
        part = items[bi:bi + a.batch]
        body = []
        for it in part:
            ctx = "\n".join(f"[{rid}] ({it['context_ratings'][rid]}★) {it['context_texts'][rid]}" for rid in it["contexts"])
            body.append(f"### qid: {it['id']}\nSẢN PHẨM: {it['title']}\nSố review hiện có: {it['n_reviews']}\n"
                        f"REVIEW:\n{ctx}\nCÂU HỎI: {it['question']}")
        prompt = blocks["user_batch"].format(n=len(part), items="\n\n".join(body))
        res = gw.generate(prompt, system=blocks["system"], json_mode=True, temperature=0.0, max_output_tokens=16000)
        got = {}
        try:
            got = {str(x["qid"]): str(x.get("answer", "")) for x in json.loads(res["answer"])}
        except Exception as e:
            res["parse_error"] = str(e)[:200]
        meta.append({"batch": bi // a.batch, "n": len(part), "n_parsed": sum(it["id"] in got for it in part),
                     **{k: res.get(k) for k in ("error", "cached", "tokens_in", "tokens_out", "latency_ms", "model",
                                                "parse_error", "finish_reason")}})
        print(json.dumps(meta[-1], ensure_ascii=False), flush=True)
        for it in part:
            it["batch"] = bi // a.batch
            it["raw"] = got.get(it["id"])
    rows = [score_item(it, items) for it in items]
    with GEN.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = {"model": a.model, "prompt": "rag_grounded_v2.0 (khối user_batch)", "batch_size": a.batch,
               "n_calls": len(meta), "batches": meta, "elapsed_s": round(time.perf_counter() - t0, 1),
               "label": "[Thật–tổng hợp] [Chưa người duyệt] – mọi số dưới đây kiểm bằng code",
               "in_scope": summarize([r for r in rows if r["in_scope"]]), "all_280": summarize(rows),
               "note": "Sinh theo lô (tiết kiệm quota); app hỏi từng câu. Retrieval + guard giống hệt app.",
               "command": f"python eval/eval_rag.py generate --batch {a.batch}"}
    (OUT / "rag_eval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("in_scope", "all_280")}, ensure_ascii=False, indent=1))


def score_item(it: dict, all_items: list[dict]) -> dict:
    valid = set(it["contexts"])
    other = {rid for x in all_items if x["id"] != it["id"] for rid in x["contexts"]} - valid
    raw = it.get("raw")
    out = {k: it[k] for k in ("id", "product_id", "question", "answerable", "in_scope", "split", "type",
                              "evidence_review_ids", "contexts", "context_texts", "title")}
    out.update(batch=it.get("batch"), raw=raw, llm_missing=raw is None,
               retrieval_hit5=bool(set(it["evidence_review_ids"]) & valid) if it["answerable"] else None)
    if raw is None:
        out.update(refused=True, answer=None, citations=[], guard=None)
        return out
    g = guard(raw, valid)
    sents = split_sentences(raw)
    raw_ids = [i for s in sents for i in cited_ids(s)]
    factual = [s for s in sents if not (NO_INFO_RE.search(s) and not cited_ids(s))]
    cites = list(dict.fromkeys(i for _, ids in g["sentences"] for i in ids))
    refused = g["n_cited"] == 0
    out.update(refused=refused, citations=cites,
               answer=" ".join(s for s, _ in g["sentences"]) + (" " + " ".join(g["no_info"]) if g["no_info"] else ""),
               guard={"kept": g["n_cited"], "dropped": len(g["dropped"]), "dropped_text": g["dropped"],
                      "no_info": len(g["no_info"])},
               raw_n_sentences=len(sents), raw_n_factual=len(factual),
               raw_factual_with_valid_cite=sum(bool(set(cited_ids(s)) & valid) for s in factual),
               raw_ids=len(raw_ids), raw_ids_valid=sum(i in valid for i in raw_ids),
               raw_ids_other_item=sum(i in other for i in raw_ids),
               cited_gold=bool(set(cites) & set(it["evidence_review_ids"])) if it["answerable"] and not refused else None)
    return out


def _rate(num: int, den: int) -> dict:
    return {"value": round(num / den, 4) if den else None, "num": num, "den": den}


def summarize(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["answerable"]]
    una = [r for r in rows if not r["answerable"]]
    got = [r for r in rows if not r["llm_missing"]]
    answered = [r for r in got if not r["refused"]]
    ids = sum(r.get("raw_ids", 0) for r in got)
    return {
        "n": len(rows), "n_answerable": len(ans), "n_unanswerable": len(una),
        "llm_missing": sum(r["llm_missing"] for r in rows),
        "retrieval_hit@5_answerable": _rate(sum(bool(r["retrieval_hit5"]) for r in ans), len(ans)),
        "refusal_accuracy_unanswerable": _rate(sum(r["refused"] for r in una), len(una)),
        "false_refusal_rate_answerable": _rate(sum(r["refused"] for r in ans), len(ans)),
        "false_refusal_when_gold_retrieved": _rate(sum(r["refused"] for r in ans if r["retrieval_hit5"]),
                                                   sum(bool(r["retrieval_hit5"]) for r in ans)),
        "cited_gold_rate_answered_answerable": _rate(sum(bool(r["cited_gold"]) for r in answered if r["answerable"]),
                                                     sum(1 for r in answered if r["answerable"])),
        "citation_validity_raw_ids": _rate(sum(r.get("raw_ids_valid", 0) for r in got), ids),
        "raw_ids_from_other_batch_items": _rate(sum(r.get("raw_ids_other_item", 0) for r in got), ids),
        "raw_factual_sentences_with_valid_cite": _rate(sum(r.get("raw_factual_with_valid_cite", 0) for r in got),
                                                       sum(r.get("raw_n_factual", 0) for r in got)),
        "answers_with_guard_drop": _rate(sum(bool(r["guard"] and r["guard"]["dropped"]) for r in got), len(got)),
        "citation_validity_after_guard": _rate(sum(all(c in r["contexts"] for c in r["citations"]) for r in answered),
                                               len(answered)),
    }


def cmd_rescore(a) -> None:
    """Chấm lại bằng code từ câu trả lời thô đã lưu (vd sau khi sửa guard) – KHÔNG gọi LLM."""
    rows = [json.loads(l) for l in GEN.open(encoding="utf-8")]
    new = [score_item(r, rows) for r in rows]
    with GEN.open("w", encoding="utf-8") as f:
        for r in new:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    sp = OUT / "rag_eval_summary.json"
    summary = json.loads(sp.read_text(encoding="utf-8"))
    summary.update(in_scope=summarize([r for r in new if r["in_scope"]]), all_280=summarize(new),
                   rescored=time.strftime("%Y-%m-%d %H:%M") + " – guard cắt vế có mã không hợp lệ (qa074)")
    sp.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: {m: v["value"] for m, v in summary[k].items() if isinstance(v, dict)}
                      for k in ("in_scope", "all_280")}, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ judge
JUDGE_SYSTEM = (
    "Bạn là giám khảo đánh giá câu trả lời của trợ lý mua sắm. Với MỖI mục: đọc REVIEW (nguồn duy nhất), CÂU HỎI và "
    "CÂU TRẢ LỜI. Tách câu trả lời thành các nhận định. faithfulness = (số nhận định được REVIEW ủng hộ) / (tổng nhận "
    "định); câu trả lời chỉ nói 'chưa có review nào nói về …' thì faithfulness = 1 và claims_total = 0. relevance: 2 = "
    "trả lời đúng trọng tâm câu hỏi, 1 = liên quan một phần, 0 = lạc đề; câu từ chối được 2 nếu REVIEW thực sự không có "
    "thông tin đó, 0 nếu REVIEW có thông tin mà vẫn từ chối. Chấm nghiêm, không suy đoán thay người viết.")


def pick_50(rows: list[dict]) -> list[dict]:
    rnd = random.Random(42)
    pool = [r for r in rows if r["in_scope"] and not r["llm_missing"]]
    answered = [r for r in pool if not r["refused"]]
    refused = [r for r in pool if r["refused"]]
    return rnd.sample(answered, min(40, len(answered))) + rnd.sample(refused, min(10, len(refused)))


def cmd_judge(a) -> None:
    rows = [json.loads(l) for l in GEN.open(encoding="utf-8")]
    sample = pick_50(rows)
    gw = gateway(a.model, timeout=240.0, thinking_budget=a.thinking)
    out, meta = {}, []
    for bi in range(0, len(sample), a.batch):
        part = sample[bi:bi + a.batch]
        body = []
        for r in part:
            ctx = "\n".join(f"[{rid}] {r['context_texts'][rid]}" for rid in r["contexts"])
            body.append(f"### qid: {r['id']}\nREVIEW:\n{ctx}\nCÂU HỎI: {r['question']}\nCÂU TRẢ LỜI: {r['answer']}")
        prompt = (f"Chấm {len(part)} mục độc lập. Trả về JSON list đủ {len(part)} phần tử: "
                  '[{"qid": "...", "claims_total": n, "claims_supported": n, "faithfulness": 0..1, "relevance": 0|1|2, '
                  '"unsupported": ["nhận định không có trong review"]}]\n\n' + "\n\n".join(body))
        res = gw.generate(prompt, system=JUDGE_SYSTEM, json_mode=True, temperature=0.0, max_output_tokens=12000)
        try:
            for x in json.loads(res["answer"]):
                out[str(x["qid"])] = x
        except Exception as e:
            res["parse_error"] = str(e)[:200]
        meta.append({k: res.get(k) for k in ("error", "cached", "tokens_in", "tokens_out", "tokens_thinking",
                                            "latency_ms", "model", "parse_error")} | {"n": len(part)})
        print(json.dumps(meta[-1], ensure_ascii=False), flush=True)
    scored = [{"qid": r["id"], "answerable": r["answerable"], "refused": r["refused"], **out[r["id"]]}
              for r in sample if r["id"] in out]
    ans = [s for s in scored if not s["refused"]]
    res = {"label": "[LLM chấm] – giám khảo gemini, KHÁC model sinh; chưa có người chấm lại",
           "judge_model": a.model, "generator_model": json.loads((OUT / "rag_eval_summary.json").read_text(
               encoding="utf-8"))["model"], "n_sample": len(sample), "n_scored": len(scored), "sample_rule":
           "seed 42: 40 câu có trả lời + 10 câu từ chối, trong số câu in_scope", "batches": meta,
           "faithfulness_mean_answered": round(statistics.mean(float(s["faithfulness"]) for s in ans), 4) if ans else None,
           "answers_fully_faithful_rate": round(sum(float(s["faithfulness"]) >= 0.999 for s in ans) / len(ans), 4) if ans else None,
           "relevance_mean_0_2": round(statistics.mean(int(s["relevance"]) for s in scored), 4) if scored else None,
           "relevance_2_rate": round(sum(int(s["relevance"]) == 2 for s in scored) / len(scored), 4) if scored else None,
           "refusals_judged_appropriate": f"{sum(int(s['relevance']) == 2 for s in scored if s['refused'])}/"
                                          f"{sum(1 for s in scored if s['refused'])}",
           "items": scored, "command": f"python eval/eval_rag.py judge --model {a.model}"}
    JUDGE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("items", "batches")}, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ export / agreement
def cmd_export(a) -> None:
    rows = [json.loads(l) for l in GEN.open(encoding="utf-8")]
    sample = pick_50(rows)
    random.Random(7).shuffle(sample)  # trộn để người chấm không biết câu nào là câu từ chối được chọn riêng
    with HUMAN.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["stt", "qid", "san_pham", "cau_hoi", "review_ngu_canh", "cau_tra_loi", "review_duoc_trich",
                    "nguoi1_faithfulness_0_1", "nguoi1_relevance_0_2", "nguoi2_faithfulness_0_1",
                    "nguoi2_relevance_0_2", "ghi_chu"])
        for i, r in enumerate(sample, 1):
            ctx = "\n".join(f"[{rid}] {r['context_texts'][rid]}" for rid in r["contexts"])
            w.writerow([i, r["id"], r["title"], r["question"], ctx, r["answer"], ", ".join(r["citations"]),
                        "", "", "", "", ""])
    print(f"Đã xuất {len(sample)} câu → {HUMAN}")


def cmd_agreement(a) -> None:
    rows = list(csv.DictReader(HUMAN.open(encoding="utf-8-sig")))
    filled = [r for r in rows if r["nguoi1_relevance_0_2"].strip() and r["nguoi2_relevance_0_2"].strip()]
    if not filled:
        print("CHƯA ĐO – file người chấm chưa được điền:", HUMAN)
        return
    from sklearn.metrics import cohen_kappa_score

    j = {x["qid"]: x for x in json.loads(JUDGE.read_text(encoding="utf-8"))["items"]}
    r1 = [int(r["nguoi1_relevance_0_2"]) for r in filled]
    r2 = [int(r["nguoi2_relevance_0_2"]) for r in filled]
    f1 = [float(r["nguoi1_faithfulness_0_1"]) for r in filled]
    f2 = [float(r["nguoi2_faithfulness_0_1"]) for r in filled]
    llm = [int(j[r["qid"]]["relevance"]) for r in filled if r["qid"] in j]
    res = {"n": len(filled), "kappa_relevance_nguoi1_nguoi2": round(cohen_kappa_score(r1, r2, weights="quadratic"), 4),
           "faithfulness_mean_nguoi1": round(statistics.mean(f1), 4), "faithfulness_mean_nguoi2": round(statistics.mean(f2), 4),
           "kappa_relevance_nguoi1_llm": round(cohen_kappa_score(r1[:len(llm)], llm, weights="quadratic"), 4) if llm else None,
           "label": "[Người chấm] 2 thành viên nhóm"}
    (OUT / "rag_human_agreement.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--batch", type=int, default=47)  # noqa: E702
    g.add_argument("--model", default=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite")
    j = sub.add_parser("judge"); j.add_argument("--batch", type=int, default=25)  # noqa: E702
    j.add_argument("--model", default="gemini-3.5-flash"); j.add_argument("--thinking", type=int, default=1024)  # noqa: E702
    sub.add_parser("export"); sub.add_parser("agreement"); sub.add_parser("rescore")  # noqa: E702
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    {"generate": cmd_generate, "judge": cmd_judge, "export": cmd_export, "agreement": cmd_agreement,
     "rescore": cmd_rescore}[a.cmd](a)


if __name__ == "__main__":
    main()
