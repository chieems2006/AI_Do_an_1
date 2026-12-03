# repo: eval/eval_search_precision.py
"""Độ chính xác tìm sản phẩm bằng văn bản: bản cũ (TextSearcher + parse_filters_vi) vs bản mới (PreciseSearcher).

Bộ truy vấn [Thật–tổng hợp]: sinh từ mẫu câu tiếng Việt × (loại cụ thể, màu, giới tính) có trong catalog API
(shared_data catalog_fpi.parquet, 4.593 SP FPI) – seed 42; + các câu người dùng báo lỗi.
Nhãn đúng = METADATA FPI (articleType → loại, baseColour → họ màu, gender), KHÔNG dùng tiêu đề. Metadata FPI có nhiễu
(vd "Rocia Women Black Flats" gắn Heels) nên số đo là cận dưới cho hệ thống ưu tiên tiêu đề.
Lưu ý thiên lệch: mẫu câu dùng cụm từ mà bộ phân tích câu hỏi mới biết → đo khả năng LỌC/XẾP đúng, không đo độ phủ ngôn ngữ.

Hệ thống: old (=/chat trước đây), old_div (old + đa dạng hoá), new_title (PreciseSearcher, loại chỉ theo tiêu đề – như
SP FPI trong SQLite), new (PreciseSearcher + articleType – như API).
Chỉ số (top-10): P@10 (tỉ lệ SP trả về đúng loại+màu+giới tính), P@10 của phần gắn "exact", R@10 = đúng/min(10, số đúng),
tỉ lệ đúng LOẠI (bỏ qua màu/giới tính), tỉ lệ truy vấn trả 0 SP.
Dùng:  .venv/Scripts/python.exe eval/eval_search_precision.py → results/search/precision.{json,md}
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()
import numpy as np  # noqa: E402

from msa.api.product_query import ART2KIND, PreciseSearcher, product_kinds  # noqa: E402
from msa.api.text_search import TextSearcher, color_family, parse_filters_vi  # noqa: E402
from msa.paths import results_dir  # noqa: E402

K = 10
KIND_VI = {"tshirt": ["áo thun", "áo phông"], "shirt": ["áo sơ mi", "sơ mi"], "top": ["áo kiểu"], "kurta": ["áo kurta"],
           "sweater": ["áo len", "áo nỉ"], "jacket": ["áo khoác"], "blazer": ["áo vest", "blazer"],
           "jeans": ["quần jean", "quần bò"], "shorts": ["quần short", "quần đùi"], "trousers": ["quần tây", "quần kaki"],
           "track_pants": ["quần thể thao", "quần jogger"], "leggings": ["quần legging"], "skirt": ["chân váy"],
           "dress": ["váy", "đầm"], "heels": ["giày cao gót"], "flats": ["giày búp bê", "giày bệt"],
           "formal_shoe": ["giày tây", "giày da"], "sneaker": ["giày thể thao", "sneaker"], "sandal": ["sandal", "xăng đan"],
           "flipflop": ["dép tông", "dép lê"], "cap": ["mũ lưỡi trai", "nón kết"], "hat": ["mũ rộng vành"],
           "backpack": ["balo"], "other_bag": ["túi laptop", "túi du lịch"], "handbag": ["túi xách"],
           "belt": ["thắt lưng"], "sunglasses": ["kính râm", "kính mát"]}
COLOR_VI = {"black": ["đen"], "white": ["trắng"], "grey": ["xám"], "red": ["đỏ"], "pink": ["hồng"], "purple": ["tím"],
            "yellow": ["vàng"], "orange": ["cam"], "brown": ["nâu"], "beige": ["be"], "blue": ["xanh dương", "xanh navy"],
            "green": ["xanh lá", "xanh lá cây"]}
GENDER_VI = {"Men": "nam", "Women": "nữ"}
TEMPLATES = ["{k} {c}", "tìm {k} màu {c} cho {g}", "có {k} {g} màu {c} không", "{k} {g}", "mình muốn mua {k} màu {c}",
             "{k}"]
USER_QUERIES = [("áo khoác màu xanh lá cây", "jacket", "green", None), ("quần jean nam", "jeans", None, "Men"),
                ("váy đỏ", "dress", "red", None), ("tìm giày", None, None, None)]


def build_queries(cat, kind_gt, fam_gt, rng) -> list[dict]:
    qs = []
    for kind, phrases in KIND_VI.items():
        idx = [i for i, k in enumerate(kind_gt) if k == kind]
        if not idx:
            continue
        cands = []
        for t in TEMPLATES:
            for _ in range(3):
                i = rng.choice(idx)  # lấy màu/giới tính từ 1 SP có thật → truy vấn luôn có ≥ 1 SP đúng
                c = next(iter(fam_gt[i]), None) if "{c}" in t else None
                g = cat.gender.iloc[i] if "{g}" in t and cat.gender.iloc[i] in GENDER_VI else None
                if ("{c}" in t and c not in COLOR_VI) or ("{g}" in t and not g):
                    continue
                text = t.format(k=rng.choice(phrases), c=rng.choice(COLOR_VI[c]) if c else "", g=GENDER_VI.get(g, ""))
                cands.append({"query": " ".join(text.split()), "kind": kind, "color": c, "gender": g})
                break
        qs += cands
    for q, k, c, g in USER_QUERIES:
        qs.append({"query": q, "kind": k, "color": c, "gender": g, "user_reported": True})
    return qs


def relevant(i, q, kind_gt, fam_gt, gender) -> tuple[bool, bool]:
    if q["kind"] is None:  # "tìm giày": đúng nếu là giày (không phải dép)
        ok_kind = kind_gt[i] in {"sneaker", "formal_shoe", "heels", "flats", "boot"}
    else:
        ok_kind = kind_gt[i] == q["kind"]
    ok_c = q["color"] is None or q["color"] in fam_gt[i]
    ok_g = q["gender"] is None or gender[i] in (q["gender"], "Unisex")
    return ok_kind and ok_c and ok_g, ok_kind


def main() -> None:
    from msa.api.main import State

    cat = State().catalog.reset_index(drop=True)
    kind_gt = [ART2KIND.get(s.get("articleType")) if isinstance(s, dict) else None for s in cat.specs]
    fam_gt = [frozenset(color_family(c) for c in (cs or [])) - {None} for cs in cat.colors]
    gender = cat.gender.fillna("").tolist()
    pos = {pid: i for i, pid in enumerate(cat.product_id)}
    rng = random.Random(42)
    queries = build_queries(cat, kind_gt, fam_gt, rng)

    ts = TextSearcher(cat)
    new = PreciseSearcher(cat, text=ts)
    new_title = PreciseSearcher(cat, use_article_type=False, text=ts)
    title_kinds = new_title.kinds
    agree = [kind_gt[i] in title_kinds[i] for i in range(len(cat)) if kind_gt[i]]
    exact_one = [len(title_kinds[i]) == 1 and kind_gt[i] in title_kinds[i] for i in range(len(cat)) if kind_gt[i]]

    def old(q, div):
        f = parse_filters_vi(q)
        return [(h["product_id"], "exact") for h in ts.search(q, k=K, filters=f, diversify=div)]

    systems = {"old": lambda q: old(q, False), "old_div": lambda q: old(q, True),
               "new_title": lambda q: [(h["product_id"], h["match"]) for h in new_title.search(q, K)],
               "new": lambda q: [(h["product_id"], h["match"]) for h in new.search(q, K)]}
    res = {name: {"p10": [], "p10_exact": [], "r10": [], "kind_ok": [], "zero": 0} for name in systems}
    per_q = []
    for q in queries:
        n_rel = sum(relevant(i, q, kind_gt, fam_gt, gender)[0] for i in range(len(cat)))
        row = {**q, "n_relevant": n_rel}
        for name, fn in systems.items():
            hits = fn(q["query"])
            r = res[name]
            if not hits:
                r["zero"] += 1
                row[name] = {"n": 0}
                continue
            rel = [relevant(pos[p], q, kind_gt, fam_gt, gender) for p, _ in hits]
            ex = [ok for (ok, _), (_, m) in zip(rel, hits) if m == "exact"]
            r["p10"].append(np.mean([a for a, _ in rel]))
            r["kind_ok"].append(np.mean([b for _, b in rel]))
            if ex:
                r["p10_exact"].append(np.mean(ex))
            r["r10"].append(sum(a for a, _ in rel) / max(1, min(K, n_rel)))
            row[name] = {"n": len(hits), "p": round(float(np.mean([a for a, _ in rel])), 3),
                         "top3": [cat.title.iloc[pos[p]] for p, _ in hits[:3]]}
        per_q.append(row)
    summ = {name: {"P@10": round(float(np.mean(r["p10"])), 4), "P@10_exact": round(float(np.mean(r["p10_exact"])), 4),
                   "R@10": round(float(np.mean(r["r10"])), 4), "kind_accuracy@10": round(float(np.mean(r["kind_ok"])), 4),
                   "zero_result_rate": round(r["zero"] / len(queries), 4)} for name, r in res.items()}
    out = {"n_queries": len(queries), "n_user_reported": len(USER_QUERIES), "catalog": "shared_data catalog_fpi.parquet",
           "n_products": len(cat), "k": K, "summary": summ,
           "title_kind_vs_articleType": {"n": len(agree), "contains": round(float(np.mean(agree)), 4),
                                         "exact_single": round(float(np.mean(exact_one)), 4)},
           "label": "[Thật–tổng hợp] truy vấn sinh từ mẫu câu, nhãn = metadata FPI (có nhiễu); chưa người duyệt",
           "command": "python eval/eval_search_precision.py", "seed": 42, "per_query": per_q}
    d = results_dir() / "search"
    d.mkdir(parents=True, exist_ok=True)
    (d / "precision.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    f = lambda x: str(x).replace(".", ",")  # noqa: E731
    md = ["# Độ chính xác tìm sản phẩm bằng văn bản – trước / sau", "",
          f"{out['label']}. {len(queries)} truy vấn ({len(USER_QUERIES)} câu người dùng báo lỗi), top-{K}, "
          f"catalog {len(cat)} SP. Lệnh: `{out['command']}`.", "",
          "| Hệ thống | P@10 | P@10 phần 'exact' | R@10 | Đúng LOẠI @10 | Trả 0 SP |", "|---|---|---|---|---|---|"]
    names = {"old": "Cũ (/chat trước đây)", "old_div": "Cũ + đa dạng hoá", "new_title": "Mới – loại theo tiêu đề",
             "new": "Mới – tiêu đề + articleType (API)"}
    for n, s in summ.items():
        md.append(f"| {names[n]} | {f(s['P@10'])} | {f(s['P@10_exact'])} | {f(s['R@10'])} | {f(s['kind_accuracy@10'])} | "
                  f"{f(s['zero_result_rate'])} |")
    a = out["title_kind_vs_articleType"]
    md += ["", f"Loại suy từ tiêu đề so với articleType (n={a['n']}): chứa đúng loại {f(a['contains'])}, "
               f"đúng 1 loại duy nhất {f(a['exact_single'])}.", "", "## Câu người dùng báo lỗi (top-3)", ""]
    for row in per_q:
        if row.get("user_reported"):
            md.append(f"- **{row['query']}** – cũ: {', '.join(row['old'].get('top3', []))} → mới: "
                      f"{', '.join(row['new'].get('top3', []))} (P@10 {f(row['old'].get('p', 0))} → {f(row['new'].get('p', 0))})")
    (d / "precision.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
