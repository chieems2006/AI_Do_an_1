# repo: eval/eval_search_diversity.py
"""Đo tác động của đa dạng hoá top-k (TextSearcher.search(..., diversify=True)) lên tìm kiếm bằng văn bản.

1. Đa dạng – 20 câu chung chung tiếng Việt ("tìm giày", "áo", "mũ"…), top-10: số sub_category / brand / họ màu / giới tính
   khác nhau, số tiêu đề trùng, tỉ lệ SP thuộc nhóm lớn nhất; giữ điểm liên quan = điểm TF-IDF trung bình top-10 so với
   top-10 không đa dạng hoá.
2. Không làm hỏng câu cụ thể – 300 tiêu đề SP ngẫu nhiên (seed 42) làm truy vấn: SP đó có ở top-1 / top-10 không.
Chạy trên 2 catalog: API /chat (shared_data catalog_fpi.parquet) và app Streamlit (SQLite, catalog_frame).
Không gọi LLM. Dùng:  .venv/Scripts/python.exe eval/eval_search_diversity.py → results/search/diversity.{json,md}
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()
import numpy as np  # noqa: E402

from msa.api.text_search import TextSearcher, color_family, parse_filters_vi  # noqa: E402
from msa.paths import results_dir  # noqa: E402

GENERIC = ["tìm giày", "giày", "giày nam", "giày nữ", "giày đen", "giày thể thao", "dép", "áo", "áo nữ", "áo trắng",
           "áo khoác", "quần", "quần jean", "váy", "mũ", "mũ nữ", "túi", "balo", "kính", "thắt lưng"]
K = 10


def catalogs():
    from msa.api.main import State

    yield "api_chat", State().catalog
    from msa.agent.shop_agent import catalog_frame
    from msa.paths import db_path
    from msa.store import db

    if db_path().exists():
        yield "streamlit", catalog_frame(db.connect(db_path()))


def hits(ts: TextSearcher, q: str, div: bool) -> list[dict]:
    f = parse_filters_vi(q)
    f.price_min = f.price_max = None
    return ts.search(q, k=K, filters=f, diversify=div)


def div_stats(h: list[dict], brand_of) -> dict:
    fams = [frozenset(color_family(c) for c in x["colors"]) - {None} for x in h]
    subs = Counter(x["sub_category"] for x in h)
    return {"n": len(h), "sub": len(subs), "brand": len({brand_of[x["product_id"]] for x in h}),
            "color": len({f for f in fams}), "gender": len({x["gender"] for x in h}),
            "dup_titles": len(h) - len({x["title"].lower() for x in h}),
            "max_sub_share": round(max(subs.values()) / len(h), 3) if h else None,
            "mean_score": float(np.mean([x["score"] for x in h])) if h else 0.0}


def run(name, cat) -> dict:
    ts = TextSearcher(cat)
    brand_of = {pid: (b if isinstance(b, str) and b else (t or "").split(" ")[0]).lower()
                for pid, b, t in zip(ts.df.product_id, ts.df.get("brand", [None] * len(ts.df)), ts.df.title)}
    per_q, agg = [], {"base": Counter(), "div": Counter()}
    for q in GENERIC:
        row = {"query": q}
        for tag, d in (("base", False), ("div", True)):
            s = div_stats(hits(ts, q, d), brand_of)
            row[tag] = s
            for k in ("sub", "brand", "color", "gender", "dup_titles"):
                agg[tag][k] += s[k]
            agg[tag]["max_sub_share"] += s["max_sub_share"] or 0
        row["score_retention"] = round(row["div"]["mean_score"] / row["base"]["mean_score"], 4) \
            if row["base"]["mean_score"] > 0 else None
        per_q.append(row)
    n = len(GENERIC)
    summary = {tag: {k: round(v / n, 2) for k, v in agg[tag].items()} for tag in agg}
    summary["score_retention_mean"] = round(float(np.mean([r["score_retention"] for r in per_q if r["score_retention"]])), 4)
    summary["score_retention_min"] = round(float(min(r["score_retention"] for r in per_q if r["score_retention"])), 4)

    rng = np.random.default_rng(42)
    idx = rng.choice(len(ts.df), size=min(300, len(ts.df)), replace=False)
    spec = {"base": [0, 0], "div": [0, 0]}
    for i in idx:
        pid, title = ts.df.product_id.iloc[i], ts.df.title.iloc[i]
        for tag, d in (("base", False), ("div", True)):
            ids = [x["product_id"] for x in ts.search(title, k=K, diversify=d)]
            spec[tag][0] += bool(ids) and ids[0] == pid
            spec[tag][1] += pid in ids
    specific = {tag: {"hit@1": round(v[0] / len(idx), 4), "hit@10": round(v[1] / len(idx), 4)} for tag, v in spec.items()}
    specific["n"] = int(len(idx))
    return {"catalog": name, "n_products": int(len(ts.df)), "generic_top10_mean": summary, "title_queries": specific,
            "per_query": per_q}


def main() -> None:
    res = {"k": K, "generic_queries": GENERIC, "diversify_params": {"rel_floor": 0.8, "mu": 0.08, "pool_max": 300},
           "label": "[Thật–tổng hợp] truy vấn tự viết (generic) + tiêu đề SP làm truy vấn; chưa có người đánh giá độ hài lòng",
           "command": "python eval/eval_search_diversity.py", "runs": [run(n, c) for n, c in catalogs()]}
    out = results_dir() / "search"
    out.mkdir(parents=True, exist_ok=True)
    (out / "diversity.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Đa dạng hoá kết quả tìm bằng văn bản – trước / sau", "",
          f"{res['label']}. Lệnh: `{res['command']}`. Top-{K}, trung bình trên {len(GENERIC)} câu chung chung.", ""]
    for r in res["runs"]:
        g, t = r["generic_top10_mean"], r["title_queries"]
        md += [f"## Catalog `{r['catalog']}` ({r['n_products']} SP)", "",
               "| Chỉ số (top-10, TB 20 câu) | Trước | Sau |", "|---|---|---|"]
        for k, lab in [("sub", "Số loại con khác nhau"), ("brand", "Số hãng khác nhau"), ("color", "Số họ màu khác nhau"),
                       ("gender", "Số giới tính khác nhau"), ("dup_titles", "Số tiêu đề trùng"),
                       ("max_sub_share", "Tỉ lệ thuộc loại con đông nhất")]:
            md.append(f"| {lab} | {str(g['base'][k]).replace('.', ',')} | {str(g['div'][k]).replace('.', ',')} |")
        md += ["", f"Điểm liên quan TF-IDF giữ lại: TB {str(g['score_retention_mean']).replace('.', ',')}, "
                   f"thấp nhất {str(g['score_retention_min']).replace('.', ',')}.",
               (f"Tiêu đề SP làm truy vấn (n={t['n']}): Hit@1 {t['base']['hit@1']} → {t['div']['hit@1']}; "
                f"Hit@10 {t['base']['hit@10']} → {t['div']['hit@10']}").replace(".", ",") + ".", ""]
    (out / "diversity.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
