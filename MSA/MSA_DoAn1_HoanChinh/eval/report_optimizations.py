# repo: eval/report_optimizations.py
"""Bảng Trước / Sau / Δ cho tối ưu Visual Search + Router (+ cache câu trả lời), ghép từ file kết quả đã đo.

Nguồn:
- results/opt/visual_opt.json (eval/bench_visual_opt.py): encoder torch vs ONNX fp32/int8, cache hash ảnh, FashionCLIP.
- Router TRƯỚC = Gemini làm router: 02_TuanDat/results/bench_llm_router_gemini35flashlite.jsonl (14 lời gọi thật của Đạt);
  SAU = IntentRouter (luật → LR → LLM khi < τ) chạy lại trên ĐÚNG 14 câu đó + số trên tập held-out (router_eval.json).
- Cache câu trả lời QA: đo ở đây (30 câu eval_qa, LLM giả để tách phần cache; trượt cache thật = pipeline + Gemini).
Dùng:  .venv/Scripts/python.exe eval/report_optimizations.py   → results/opt/optimizations.json + .md
"""
from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402

from msa import paths  # noqa: E402


def router_part() -> dict:
    from msa.agent.intent_clf import IntentRouter, LRIntentClassifier, seed_session

    before = [json.loads(l) for l in (paths.TUANDAT / "results" / "bench_llm_router_gemini35flashlite.jsonl").open(encoding="utf-8")]
    gold = {json.loads(l)["id"]: json.loads(l) for l in (paths.CHIEN / "eval" / "eval_router.jsonl").open(encoding="utf-8")}
    r = IntentRouter(clf=LRIntentClassifier())  # không LLM: đo phần chạy cục bộ
    lat, ok, unsure = [], 0, 0
    for b in before:
        ex = gold[b["id"]]
        t = time.perf_counter()
        out = r.route(ex.get("text"), b"img" if ex.get("has_image") else None, seed_session(ex))
        lat.append((time.perf_counter() - t) * 1000)
        ok += out["route"] == b["gold"]
        unsure += out["stage"] in ("rule_fallback", "lr_fallback")
    ev = json.loads((paths.results_dir() / "agent" / "router_eval.json").read_text(encoding="utf-8"))
    tiered = ev["configs"].get("rules+lr+llm", ev["configs"]["rules+lr"])
    return {
        "before": {"what": "Gemini 3.5 flash-lite làm router cho mọi tin nhắn (Đạt, đo thật)", "n": len(before),
                   "accuracy_same14": round(sum(b["correct"] for b in before) / len(before), 4),
                   "latency_ms_p50": round(statistics.median(b["latency_ms"] for b in before), 1),
                   "latency_ms_p95": round(float(np.percentile([b["latency_ms"] for b in before], 95)), 1),
                   "llm_calls_per_100_msgs": 100,
                   "tokens_in_per_call": round(statistics.mean(b["tokens_in"] for b in before), 1)},
        "after": {"what": "luật → TF-IDF char + LR → Gemini chỉ khi < τ_intent (0,6)", "n": len(before),
                  "accuracy_same14_without_llm_tier": round(ok / len(before), 4),
                  "same14_would_call_llm": unsure,
                  "latency_ms_p50_local": round(statistics.median(lat), 2),
                  "latency_ms_p95_local": round(float(np.percentile(lat, 95)), 2),
                  "llm_calls_per_100_msgs_heldout": round(100 * tiered["heldout"]["llm_call_rate"], 1),
                  "accuracy_heldout_49": tiered["heldout"]["accuracy"], "accuracy_tuning_78": tiered["tuning"]["accuracy"]},
    }


def answer_cache_part() -> dict:
    import psutil

    psutil.Process().cpu_affinity([0, 1])
    from msa.rag.grounded import GroundedQA
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store.answer_cache import AnswerCache
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    sys.path.insert(0, str(ROOT / "eval"))
    from bench_latency import InstantLLM

    svc = ReviewService(paths.db_path(), ReviewVectorStore(get_text_embedder()))
    cache = AnswerCache(Path(tempfile.mkdtemp()) / "ans.sqlite")
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=InstantLLM(), answer_cache=cache)
    rows = [json.loads(l) for l in (paths.CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8")][1::9][:35]
    miss, hit = [], []
    for i, r in enumerate(rows):
        a = qa.answer(r["question"], r["product_id"])
        b = qa.answer(r["question"], r["product_id"])
        if i >= 5:
            miss.append(a["latency_ms"]); hit.append(b["latency_ms"])  # noqa: E702
            assert b.get("cached")
    return {"n": len(hit), "miss_pipeline_ms_p50": round(statistics.median(miss), 1),
            "hit_ms_p50": round(statistics.median(hit), 2), "hit_ms_p95": round(float(np.percentile(hit, 95)), 2),
            "note": "trượt cache thật = pipeline + 1 lời gọi Gemini (p50 thật xem results/latency/latency_final.json)"}


def main() -> None:
    v = json.loads((paths.results_dir() / "opt" / "visual_opt.json").read_text(encoding="utf-8"))["results"]
    lat = json.loads((paths.results_dir() / "latency" / "latency_final.json").read_text(encoding="utf-8"))
    res = {"visual": v, "router": router_part(), "answer_cache": answer_cache_part(), "gemini_real": lat["gemini_real"],
           "label": "[Thật–tổng hợp]; Router TRƯỚC là số đo thật của Đạt (02_TuanDat), không gọi lại Gemini",
           "command": "python eval/report_optimizations.py"}
    out = paths.results_dir() / "opt"
    (out / "optimizations.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "optimizations.md").write_text(to_md(res), encoding="utf-8")
    print(to_md(res))


def to_md(r: dict) -> str:
    v, ro, ac = r["visual"], r["router"], r["answer_cache"]
    t, o8, of, fc, ca = v["torch_fp32"], v["onnx_int8"], v["onnx_fp32"], v["fashionclip"], v["cache"]
    f = lambda x, d=3: (f"{x:.{d}f}").replace(".", ",") if isinstance(x, (int, float)) else str(x)  # noqa: E731
    d = lambda a, b, d=1: ("+" if b - a >= 0 else "") + f(b - a, d)  # noqa: E731
    L = ["# Tối ưu cho máy 2 CPU / 7 GB – Trước / Sau / Δ", "",
         "Mỗi phép đo: tiến trình ghim 2 lõi CPU + 2 luồng; truy vấn ảnh = 488 ảnh test (FPI instance + Shopee tổng hợp). "
         "[Thật–tổng hợp]", "",
         "## 1. Encoder ảnh: torch fp32 → ONNX Runtime int8 (KHÔNG áp dụng)", "",
         "| Chỉ số | Trước: torch fp32 | ONNX fp32 | Sau: ONNX int8 | Δ (int8 − torch) |", "|---|---|---|---|---|",
         f"| Mã hoá 1 ảnh p50 (ms) | {f(t['embed_ms_p50'],1)} | {f(of['embed_ms_p50'],1)} | {f(o8['embed_ms_p50'],1)} | {d(t['embed_ms_p50'], o8['embed_ms_p50'])} |",
         f"| RAM model tăng thêm (MB) | {f(t['rss_model_mb'],1)} | {f(of['rss_model_mb'],1)} | {f(o8['rss_model_mb'],1)} | {d(t['rss_model_mb'], o8['rss_model_mb'])} |",
         f"| Thời gian nạp (s) | {f(t['load_s'],2)} | {f(of['load_s'],2)} | {f(o8['load_s'],2)} | {d(t['load_s'], o8['load_s'], 2)} |",
         f"| R@1 FPI instance | {f(t['R@1_fpi_instance'])} | {f(of['R@1_fpi_instance'])} | {f(o8['R@1_fpi_instance'])} | {d(t['R@1_fpi_instance'], o8['R@1_fpi_instance'], 3)} |",
         f"| R@5 FPI instance | {f(t['R@5_fpi_instance'])} | {f(of['R@5_fpi_instance'])} | {f(o8['R@5_fpi_instance'])} | {d(t['R@5_fpi_instance'], o8['R@5_fpi_instance'], 3)} |",
         f"| R@1 Shopee tổng hợp | {f(t['R@1_shopee_synth'])} | {f(of['R@1_shopee_synth'])} | {f(o8['R@1_shopee_synth'])} | {d(t['R@1_shopee_synth'], o8['R@1_shopee_synth'], 3)} |",
         f"| Top-1 trùng torch | 1,000 | {f(of.get('top1_agree_with_torch'))} | {f(o8.get('top1_agree_with_torch'))} | – |", "",
         f"Mã hoá lại cả catalog bằng int8 (onnx_int8_reindex, {f(v['onnx_int8_reindex'].get('reindex_s'),1)} s) chỉ đưa R@1 FPI "
         f"lên {f(v['onnx_int8_reindex']['R@1_fpi_instance'])}. **Kết luận:** trên CPU này torch (oneDNN) nhanh hơn ORT; int8 chỉ "
         "tiết kiệm RAM nhưng giảm chất lượng → giữ torch fp32, để tuỳ chọn `MSA_VISUAL_ENCODER=onnx_int8` cho máy khác.", "",
         "## 2. Cache embedding theo hash ảnh (ÁP DỤNG)", "",
         "| Chỉ số | Trước (không cache) | Sau (gửi lại cùng ảnh) | Δ |", "|---|---|---|---|",
         f"| Mã hoá ảnh p50 (ms) | {f(ca['miss_ms_p50'],1)} | {f(ca['hit_ms_p50'],3)} | {d(ca['miss_ms_p50'], ca['hit_ms_p50'],1)} |", "",
         "Chỉ có lợi khi ảnh lặp lại (khách gửi lại ảnh, hỏi tiếp); ảnh mới vẫn tốn như cũ. LRU 512 ảnh × 384 chiều ≈ 0,8 MB.", "",
         "## 3. Chọn model ảnh: DINOv2-S thay vì FashionCLIP (ÁP DỤNG – xác nhận bằng số đo)", "",
         "| Chỉ số | FashionCLIP | DINOv2-S | Δ |", "|---|---|---|---|",
         f"| RAM model tăng thêm (MB) | {f(fc['rss_model_mb'],1)} | {f(t['rss_model_mb'],1)} | {d(fc['rss_model_mb'], t['rss_model_mb'])} |",
         f"| Thời gian nạp (s) | {f(fc['load_s'],2)} | {f(t['load_s'],2)} | {d(fc['load_s'], t['load_s'], 2)} |",
         f"| Mã hoá 1 ảnh p50 (ms) | {f(fc['embed_ms_p50'],1)} | {f(t['embed_ms_p50'],1)} | {d(fc['embed_ms_p50'], t['embed_ms_p50'])} |", "",
         "Chất lượng: Bảng F (01_Trung/results/weighted_scoring.md) xếp DINOv2-S hạng 1; FashionCLIP không đo lại trên index hợp nhất.", "",
         "## 4. Router: Gemini cho mọi tin nhắn → luật + LR, Gemini chỉ khi chưa chắc (ÁP DỤNG)", "",
         "| Chỉ số | Trước: Gemini router | Sau: phân tầng | Δ |", "|---|---|---|---|",
         f"| Latency p50 (ms) | {f(ro['before']['latency_ms_p50'],1)} | {f(ro['after']['latency_ms_p50_local'],2)} (cục bộ) | {d(ro['before']['latency_ms_p50'], ro['after']['latency_ms_p50_local'])} |",
         f"| Lời gọi LLM / 100 tin nhắn | 100 | {f(ro['after']['llm_calls_per_100_msgs_heldout'],1)} (held-out) | {d(100, ro['after']['llm_calls_per_100_msgs_heldout'])} |",
         f"| Accuracy trên đúng 14 câu Đạt đo | {f(ro['before']['accuracy_same14'])} | {f(ro['after']['accuracy_same14_without_llm_tier'])} (chưa cần LLM; {ro['after']['same14_would_call_llm']}/14 sẽ gọi LLM) | {d(ro['before']['accuracy_same14'], ro['after']['accuracy_same14_without_llm_tier'], 3)} |",
         f"| Accuracy held-out 49 | CHƯA ĐO (Đạt chỉ đo 14 câu) | {f(ro['after']['accuracy_heldout_49'])} | – |", "",
         "Câu chưa chắc (~16%) vẫn gọi Gemini: cộng thêm ~1 lời gọi (p50 Gemini thật bên dưới). **Lưu ý thiên lệch:** 14 câu "
         "của Đạt lấy từ eval_router (78) – tập ĐÃ dùng để chỉnh luật của Trung – nên dòng accuracy 14 câu có lợi cho luật; "
         "số khách quan hơn là held-out 49.", "",
         "## 5. Cache câu trả lời QA theo (product_id, câu hỏi chuẩn hoá) (ÁP DỤNG từ Giai đoạn 2–3)", "",
         "| Chỉ số | Trước: trượt cache | Sau: trúng cache | Δ |", "|---|---|---|---|",
         f"| QA p50 (ms) | {f(ac['miss_pipeline_ms_p50'],1)} + Gemini {f(r['gemini_real']['p50_ms'],1)} (n={r['gemini_real']['n']}) | {f(ac['hit_ms_p50'],2)} | ≈ −{f(ac['miss_pipeline_ms_p50'] + r['gemini_real']['p50_ms'] - ac['hit_ms_p50'],0)} |", "",
         "Cache bị xoá theo SP khi review của SP thay đổi (Giai đoạn 2) → không trả câu trả lời cũ.", "",
         f"Tái lập: `{r['command']}` (+ `python eval/bench_visual_opt.py`, `python eval/bench_latency.py ...`)"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
