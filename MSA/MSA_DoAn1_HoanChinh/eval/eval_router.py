# repo: eval/eval_router.py
"""Đánh giá bộ phân loại ý định của Agent (msa.agent.intent_clf.IntentRouter) – accuracy + confusion matrix.

Tập (KHÔNG sửa file gốc):
- `tuning`  = 03_Chien/eval/eval_router.jsonl (78 câu) – ĐÃ dùng để chỉnh luật router v1 của Trung và để chọn τ_intent
  ở đây → không phải held-out.
- `heldout` = 01_Trung/eval/eval_router_gemini_gen.jsonl (49 câu, Gemini sinh, nhãn chưa người duyệt) – không dùng
  để chỉnh gì.
- `train`   = 01_Trung/eval/eval_router_seed.jsonl (45 câu) – dữ liệu huấn luyện LR (chỉ báo để tham khảo).
Cấu hình: rules (= router v1 của Trung), lr, rules+lr (quét τ_intent, chọn trên tuning), rules+lr+llm (--llm: gọi
Gemini THẬT theo lô cho các câu tới tầng LLM – 1 lời gọi/tập).
Dùng:  .venv/Scripts/python.exe eval/eval_router.py [--llm]   → results/agent/router_eval.json + .md
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

from msa import paths  # noqa: E402
from msa.agent.intent_clf import LLM_SYSTEM, IntentRouter, LRIntentClassifier, parse_llm_route, seed_session  # noqa: E402
from msa.agent.router import ROUTES  # noqa: E402

SETS = {"tuning": paths.CHIEN / "eval" / "eval_router.jsonl",
        "heldout": paths.TRUNG / "eval" / "eval_router_gemini_gen.jsonl",
        "train": paths.ROUTER_PROTOS}
TAUS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8]


def load(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.open(encoding="utf-8") if l.strip()]


def evaluate(router: IntentRouter, data: list[dict]) -> dict:
    rows, lat = [], []
    for ex in data:
        t = time.perf_counter()
        r = router.route(ex.get("text"), b"img" if ex.get("has_image") else None, seed_session(ex))
        lat.append((time.perf_counter() - t) * 1000)
        rows.append({"id": ex["id"], "text": ex.get("text"), "gold": ex["route"], "pred": r["route"],
                     "stage": r["stage"], "conf": r["confidence"], "llm_called": r["llm_called"]})
    labels = [l for l in ROUTES if any(x["gold"] == l or x["pred"] == l for x in rows)]
    cm = {g: {p: sum(1 for x in rows if x["gold"] == g and x["pred"] == p) for p in labels} for g in labels}
    per = {}
    for l in labels:
        tp = cm[l][l]
        sup = sum(cm[l].values())
        pp = sum(cm[g][l] for g in labels)
        pr, rc = (tp / pp if pp else 0.0), (tp / sup if sup else 0.0)
        per[l] = {"support": sup, "precision": round(pr, 3), "recall": round(rc, 3),
                  "f1": round(2 * pr * rc / (pr + rc), 3) if pr + rc else 0.0}
    gem = {"gemini_chitchat", "gemini_ood"}
    return {"n": len(rows), "accuracy": round(sum(x["gold"] == x["pred"] for x in rows) / len(rows), 4),
            "macro_f1": round(statistics.mean(v["f1"] for v in per.values() if v["support"]), 4),
            "accuracy_gemini_merged": round(sum(x["gold"] == x["pred"] or (x["gold"] in gem and x["pred"] in gem)
                                                for x in rows) / len(rows), 4),
            "llm_call_rate": round(sum(x["llm_called"] for x in rows) / len(rows), 4),
            "stages": dict(Counter(x["stage"] for x in rows)), "per_route": per, "confusion": cm,
            "latency_ms_p50": round(statistics.median(lat), 3),
            "errors": [x for x in rows if x["gold"] != x["pred"]], "rows": rows}


class BatchLLM:
    """Cho đánh giá: gọi Gemini 1 lần cho cả lô câu tới tầng LLM, rồi trả lời từ bảng tra (tiết kiệm quota)."""

    def __init__(self, gw, items: list[tuple[str, dict]]):
        self.table, self.meta = {}, {}
        if not items:
            return
        lines = [f"{i + 1}. [{'đang xem 1 SP' if s.get('current_product_id') else 'chưa chọn SP'}; "
                 f"{len(s.get('last_results') or [])} kết quả vừa tìm] {t}" for i, (t, s) in enumerate(items)]
        prompt = ("Phân loại TỪNG tin nhắn sau (độc lập). Trả về JSON list: "
                  '[{"i": <số thứ tự>, "route": "<nhãn>", "confidence": <0..1>}]\n\n' + "\n".join(lines))
        res = gw.generate(prompt, system=LLM_SYSTEM, json_mode=True, temperature=0.0, max_output_tokens=2000)
        self.meta = {k: res.get(k) for k in ("error", "tokens_in", "tokens_out", "latency_ms", "cached", "model")}
        try:
            for d in json.loads(res["answer"]):
                t = items[int(d["i"]) - 1][0]
                self.table[t] = json.dumps({"route": d["route"], "confidence": d.get("confidence", 0.5)})
        except Exception as e:
            self.meta["parse_error"] = str(e)[:200]

    def generate(self, prompt: str, system=None, **kw) -> dict:
        t = prompt.split("Tin nhắn: ", 1)[-1]
        return {"answer": self.table.get(t, ""), "error": None if t in self.table else "not_in_batch"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="gọi Gemini thật cho tầng LLM (1 lời gọi/tập)")
    a = ap.parse_args()
    data = {k: load(p) for k, p in SETS.items()}
    clf = LRIntentClassifier()
    res = {"label": "[Thật–tổng hợp] [Chưa người duyệt]", "train": {"file": "01_Trung/eval/eval_router_seed.jsonl",
                                                                       "n_text_rows": clf.n_train},
           "sets": {k: str(p.relative_to(paths.PROJECT_ROOT)).replace("\\", "/") for k, p in SETS.items()},
           "configs": {}}
    res["configs"]["rules"] = {k: evaluate(IntentRouter(use_clf=False), d) for k, d in data.items()}
    res["configs"]["lr"] = {k: evaluate(IntentRouter(clf=clf, use_rules=False, tau_intent=0.0), d)
                            for k, d in data.items()}
    sweep = {}
    for tau in TAUS:
        sweep[tau] = {k: evaluate(IntentRouter(clf=clf, tau_intent=tau), data[k]) for k in ("tuning", "heldout")}
    best_tau = max(TAUS, key=lambda t: (sweep[t]["tuning"]["accuracy"], t))  # chọn trên tuning; hoà → τ cao hơn
    res["tau_sweep"] = {str(t): {k: {"accuracy": v["accuracy"], "stages": v["stages"]} for k, v in s.items()}
                        for t, s in sweep.items()}
    res["tau_intent_chosen"] = best_tau
    res["tau_rule"] = "chọn τ_intent có accuracy cao nhất trên tập tuning (78); hoà → τ cao hơn (ít tin LR hơn)"
    res["configs"]["rules+lr"] = {k: evaluate(IntentRouter(clf=clf, tau_intent=best_tau), d) for k, d in data.items()}
    # tầng LLM: các câu mà luật + LR vẫn chưa chắc
    probe = IntentRouter(clf=clf, tau_intent=best_tau)
    to_llm = {k: [(ex["text"], seed_session(ex)) for ex, r in
                  ((ex, probe.route(ex.get("text"), b"img" if ex.get("has_image") else None, seed_session(ex)))
                   for ex in data[k]) if r["stage"] in ("rule_fallback", "lr_fallback", "empty")]
              for k in ("tuning", "heldout")}
    res["would_call_llm"] = {k: {"n": len(v), "rate": round(len(v) / len(data[k]), 4)} for k, v in to_llm.items()}
    if a.llm:
        from msa.llm_gateway import LLMGateway

        gw = LLMGateway(model=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite",
                        api_key=paths.env_value("GEMINI_API_KEY") or "", max_retries=1,
                        cache_path=str(paths.runtime_dir() / "cache" / "llm_cache_eval.sqlite"),
                        log_path=str(paths.runtime_dir() / "logs" / "llm_calls.jsonl"))
        res["configs"]["rules+lr+llm"], res["llm_meta"] = {}, {}
        for k in ("tuning", "heldout"):
            b = BatchLLM(gw, [(t, s) for t, s in to_llm[k] if t])
            res["llm_meta"][k] = b.meta
            res["configs"]["rules+lr+llm"][k] = evaluate(IntentRouter(clf=clf, llm=b, tau_intent=best_tau), data[k])
    res["command"] = "python eval/eval_router.py" + (" --llm" if a.llm else "")
    out = paths.results_dir() / "agent"
    out.mkdir(parents=True, exist_ok=True)
    (out / "router_eval.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "router_eval.md").write_text(to_md(res), encoding="utf-8")
    print(to_md(res))


def to_md(res: dict) -> str:
    f = lambda x: f"{x:.3f}".replace(".", ",")  # noqa: E731
    L = [f"# Router / phân loại ý định {res['label']}", "",
         f"τ_intent chọn trên tập tuning: **{res['tau_intent_chosen']}** ({res['tau_rule']}).", "",
         "| Cấu hình | Tuning 78 – acc | Tuning – macro-F1 | **Held-out 49 – acc** | Held-out – macro-F1 | Tỉ lệ gọi LLM (held-out) |",
         "|---|---|---|---|---|---|"]
    for name, c in res["configs"].items():
        L.append(f"| {name} | {f(c['tuning']['accuracy'])} | {f(c['tuning']['macro_f1'])} | **{f(c['heldout']['accuracy'])}** | "
                 f"{f(c['heldout']['macro_f1'])} | {f(c['heldout']['llm_call_rate'])} |")
    L += ["", "Quét τ_intent (rules+lr): " + "; ".join(
        f"τ={t}: tuning {f(v['tuning']['accuracy'])} / held-out {f(v['heldout']['accuracy'])}" for t, v in res["tau_sweep"].items())]
    L += ["", f"Câu sẽ tới tầng LLM (rules+lr, τ chọn): tuning {res['would_call_llm']['tuning']}, "
              f"held-out {res['would_call_llm']['heldout']}."]
    best = "rules+lr+llm" if "rules+lr+llm" in res["configs"] else "rules+lr"
    for k in ("tuning", "heldout"):
        cm = res["configs"][best][k]["confusion"]
        labs = list(cm)
        L += ["", f"Confusion matrix – {best} – {k} (hàng = nhãn đúng, cột = dự đoán):", "",
              "| gold \\ pred | " + " | ".join(labs) + " |", "|" + "---|" * (len(labs) + 1)]
        L += [f"| {g} | " + " | ".join(str(cm[g][p]) for p in labs) + " |" for g in labs]
    L += ["", f"Tái lập: `{res['command']}`"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
