# repo: eval/bench_latency.py
"""Độ trễ p50/p95 cho 6 luồng của Agent (ảnh, ảnh+câu hỏi, QA, search, compare, chitchat) – ≥ 30 lượt/luồng.

- Ghim tiến trình vào 2 lõi CPU + torch 2 luồng (giả lập máy đích 2 CPU); dựng Agent bằng `build_agent` như app.
- 5 lượt warm-up/luồng (không tính), sau đó 30 lượt với đầu vào KHÁC nhau (không trúng cache trả lời).
- LLM (Gemini) được thay bằng LLM giả trả lời tức thì → số đo là độ trễ PIPELINE của hệ thống (retrieval, embedding,
  guard, FAISS, SQLite…). Độ trễ Gemini thật đo riêng từ các lời gọi thật đã ghi trong runtime/logs/llm_calls.jsonl
  (không đủ 30 lượt/luồng vì free tier 20 lời gọi/ngày – ghi rõ n).
- `--encoder torch|onnx_int8|onnx_fp32` và `--img-cache` để đo trước/sau tối ưu Visual Search.
Dùng:  .venv/Scripts/python.exe eval/bench_latency.py --encoder torch --tag before
       .venv/Scripts/python.exe eval/bench_latency.py --encoder onnx_int8 --img-cache --tag after
       # Gemini thật, 1 luồng/ngày cho vừa quota free tier (35 lời gọi gồm 5 warm-up → cần 2 ngày/luồng hoặc --n 15):
       .venv/Scripts/python.exe eval/bench_latency.py --img-cache --real-llm --flows qa --n 15 --tag real_qa_day1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import numpy as np  # noqa: E402

from msa import paths  # noqa: E402

N, WARM = 30, 5


class InstantLLM:
    """LLM giả: QA → trích review đầu tiên trong ngữ cảnh; chitchat → câu cố định; router → JSON."""

    model = "instant-stub"

    def generate(self, prompt, system=None, **kw):
        if kw.get("json_mode"):
            return {"answer": '{"route": "gemini_ood", "confidence": 0.7}', "error": None, "source": "gemini"}
        m = re.search(r"^\[([^\]]+)\] \(\d★\) (.{0,60})", prompt, re.M)
        ans = f"Theo review của khách, {m.group(2)} [{m.group(1)}]." if m else "Chào bạn, mình có thể giúp gì?"
        return {"answer": ans, "error": None, "source": "gemini", "cached": False}

    def cache_key(self, *a, **k):
        return None


def load_texts(route: str) -> list[str]:
    out = []
    for p in (paths.CHIEN / "eval" / "eval_router.jsonl", paths.TRUNG / "eval" / "eval_router_gemini_gen.jsonl",
              paths.ROUTER_PROTOS):
        for l in p.open(encoding="utf-8"):
            r = json.loads(l)
            if r.get("text") and not r.get("has_image") and r["route"] in route.split("|"):
                out.append(r["text"])
    return list(dict.fromkeys(out))


def pct(xs, q):
    return round(float(np.percentile(xs, q)), 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", default="torch", choices=["torch", "onnx_int8", "onnx_fp32"])
    ap.add_argument("--img-cache", action="store_true")
    ap.add_argument("--tag", default="run")
    ap.add_argument("--real-llm", action="store_true", help="Gemini THẬT (tắt cache) – tốn quota: n lời gọi/luồng có LLM")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--flows", default="image,image_question,qa,search,compare,chitchat")
    a = ap.parse_args()
    global N
    N = a.n
    import psutil

    proc = psutil.Process()
    proc.cpu_affinity([0, 1])
    from msa.embed.image_embedders import set_threads

    set_threads(2)
    import pandas as pd

    from msa.agent.shop_agent import build_agent
    from msa.rag.grounded import GroundedQA
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.search.visual import VisualSearcher
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    if a.encoder == "torch":
        emb = None
    else:
        from msa.embed.onnx_embedder import OnnxImageEmbedder
        emb = OnnxImageEmbedder("dinov2_s", a.encoder.split("_")[1])
    if a.img_cache:
        from msa.embed.cache import CachedImageEmbedder
        from msa.embed.image_embedders import get_embedder
        emb = CachedImageEmbedder(emb or get_embedder("dinov2_s"))
    vis = VisualSearcher.load(paths.unified_index_dir("dinov2_s"), embedder=emb)
    svc = ReviewService(paths.db_path(), ReviewVectorStore(get_text_embedder()))
    if a.real_llm:
        from msa.llm_gateway import LLMGateway
        llm = LLMGateway(model=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite",
                         api_key=paths.env_value("GEMINI_API_KEY") or "", use_cache=False, max_retries=1, temperature=0.0,
                         log_path=str(paths.runtime_dir() / "logs" / "llm_calls.jsonl"))
    else:
        llm = InstantLLM()
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=llm)
    agent = build_agent(svc, qa, llm=llm, breaker=qa.breaker, visual=vis)
    load_s = time.perf_counter() - t0
    rss_loaded = proc.memory_info().rss

    q = pd.read_csv(paths.results_dir() / "agent" / "visual_gate_per_query.csv")
    q = q[(q.source == "shopee_synth") & (q.split == "test")]
    imgs = [(paths.data_dir() / "eval" / "vimrhp_queries" / f"{r.gt_id}__{r.transform}.jpg").read_bytes()
            for r in q.itertuples()][: 2 * (N + WARM)]
    qa_rows = [json.loads(l) for l in (paths.CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8")]
    qa_rows = [r for r in qa_rows if r["answerable"]][:: 3][: N + WARM]
    search = (load_texts("search") + ["tìm giày sneaker trắng cho nam", "áo khoác nữ màu đen", "túi xách nữ màu nâu",
                                      "mũ lưỡi trai đen", "dép sandal nữ", "quần jean nam", "kính mát nam",
                                      "thắt lưng da nam", "áo sơ mi trắng nữ", "giày cao gót đỏ"])[: N + WARM]
    chat = load_texts("gemini_chitchat|gemini_ood")[: N + WARM]
    searches_for_cmp = ["tìm giày sneaker trắng cho nam", "tìm áo thun nam màu đen", "tìm túi xách nữ",
                        "tìm dép sandal nữ", "tìm mũ lưỡi trai", "tìm quần jean nam", "tìm kính mát"]
    pairs = ["so sánh cái thứ 1 và cái thứ 2", "so sánh cái thứ 2 và cái thứ 3", "so sánh cái thứ 1 và cái thứ 3",
             "so sánh cái thứ 3 và cái thứ 4", "so sánh cái thứ 1 và cái thứ 4"]

    flows = {
        "image": [lambda S, i=i: agent.handle(None, imgs[i], S) for i in range(N + WARM)],
        "image_question": [lambda S, i=i: agent.handle("sản phẩm này chất liệu có tốt không?", imgs[N + WARM + i], S)
                           for i in range(N + WARM)],
        "qa": [lambda S, r=r: agent.handle(r["question"], None, S | {"current_product_id": r["product_id"]})
               for r in qa_rows],
        "search": [lambda S, t=t: agent.handle(t, None, S) for t in search],
        "compare": [lambda S, i=i: agent.handle(pairs[i % len(pairs)], None, S) for i in range(N + WARM)],
        "chitchat": [lambda S, t=t: agent.handle(t, None, S) for t in chat],
    }
    res = {"tag": a.tag, "encoder": a.encoder, "img_cache": a.img_cache, "cpu_affinity": proc.cpu_affinity(),
           "threads": 2, "llm": (getattr(llm, "model", "?") + " THẬT, không cache") if a.real_llm else
           "InstantLLM (giả, 0 ms) – độ trễ Gemini thật xem gemini_real", "load_s": round(load_s, 1),
           "rss_start_mb": round(rss0 / 2**20), "rss_loaded_mb": round(rss_loaded / 2**20), "flows": {}}
    peak = rss_loaded
    for name, calls in flows.items():
        if name not in a.flows.split(","):
            continue
        lat, routes, stages = [], [], []
        for i, f in enumerate(calls):
            S = {}
            if name == "compare":
                agent.handle(searches_for_cmp[i % len(searches_for_cmp)], None, S)  # tạo danh sách (không tính giờ)
            r = f(S)
            peak = max(peak, proc.memory_info().rss)
            if i >= WARM:
                lat.append(r["latency_ms"])
                routes.append(r["route"])
                stages.append(r.get("stage"))
        res["flows"][name] = {"n": len(lat), "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95),
                              "mean_ms": round(float(np.mean(lat)), 1), "routes": {x: routes.count(x) for x in set(routes)}}
        print(name, res["flows"][name], flush=True)
    res["rss_peak_mb"] = round(peak / 2**20)
    if a.img_cache:
        res["img_cache_stats"] = vis.embedder.stats()
    # Gemini thật: lời gọi đơn (không phải lô đánh giá) đã ghi log hôm nay
    calls = [json.loads(l) for l in (paths.runtime_dir() / "logs" / "llm_calls.jsonl").open(encoding="utf-8")]
    since = time.time() - 24 * 3600  # chỉ lời gọi trong 24 giờ qua (log có cả lượt đo cũ của thành viên)
    real = [c["latency_ms"] for c in calls if c.get("event") == "call" and not c.get("mock") and c.get("ts", 0) >= since
            and (c.get("tokens_in") or 0) < 3000 and c.get("model", "").endswith("flash-lite")]
    res["gemini_real"] = {"n": len(real), "p50_ms": pct(real, 50) if real else None,
                          "p95_ms": pct(real, 95) if real else None,
                          "note": "lời gọi gemini-3.5-flash-lite thật 24 giờ qua, < 3.000 token vào (QA đơn, chitchat, lô router nhỏ); "
                                  "n < 30 vì free tier 20 lời gọi/ngày → CHƯA ĐỦ 30 lượt/luồng có LLM"}
    res["command"] = (f"python eval/bench_latency.py --encoder {a.encoder}" + (" --img-cache" if a.img_cache else "")
                      + (" --real-llm" if a.real_llm else "") + f" --n {a.n} --flows {a.flows} --tag {a.tag}")
    rd = paths.results_dir() / "latency"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / f"latency_{a.tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "flows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
