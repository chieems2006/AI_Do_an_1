# repo: scripts/build_catalog.py
"""Dựng SQLite catalog hợp nhất: 4.385 SP FPI (sau làm sạch, không review) + 428 SP ViMRHP (9.317 review).

Nguồn (không sửa file gốc):
- FPI: `data/build/catalog_clean.parquet` (02_TuanDat/src/scripts/03_clean.py --out data/build).
- ViMRHP: `msa.rag.data.load_vimrhp()` (bỏ đồng hồ, khử review trùng) + nhãn taxonomy v1 của Trung
  (`01_Trung/data/vimrhp_taxonomy_v1.csv`: action=exclude → in_scope=0, product_type='out_of_scope'), trừ phần phạm vi
  mở rộng 01/12/2026 (`msa.store.scope`: trang sức, phụ kiện tóc, tất/vớ, khẩu trang → accessory, in_scope=1).
- ViMRHP không có tên người review (chỉ UserId + cờ Anonymous) → author_name = "Khách hàng Shopee (ẩn danh)".
- Màu/giới tính ViMRHP suy từ tiêu đề + nhóm con (FPI có sẵn trường) – ghi rõ trong results/data/catalog_build.json.

Dùng:  .venv/Scripts/python.exe scripts/build_catalog.py [--force]
`--force` xoá DB cũ – MẤT review người dùng đã thêm qua UI, nên mặc định từ chối nếu DB đã có.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()  # MSA_* trong .env (không đọc key)
import pandas as pd  # noqa: E402

from msa.paths import TRUNG, clean_catalog_path, db_path, results_dir, vimrhp_images_dir  # noqa: E402
from msa.rag.data import DATA_VERSION, load_vimrhp  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.scope import expanded_sub  # noqa: E402
from msa.textnorm import strip_accents  # noqa: E402

VIMRHP_TAXONOMY = TRUNG / "data" / "vimrhp_taxonomy_v1.csv"
# Màu trong tiêu đề tiếng Việt → họ màu dùng chung với FPI (colors_norm của 03_clean.py).
# Không dùng "be"/"cam" (dễ trùng "cam kết", tên riêng) – thà 'unknown' còn hơn đoán sai.
VI_COLORS = [(r"xanh (navy|than|dương|biển|da trời)", "blue"), (r"xanh (lá|rêu|bơ|lục)", "green"),
             (r"\bđen\b", "black"), (r"\btrắng\b", "white"), (r"\b(xám|ghi)\b", "grey"), (r"\bđỏ\b", "red"),
             (r"\bhồng\b", "pink"), (r"\btím\b", "purple"), (r"\bvàng\b", "yellow"), (r"\bnâu\b", "brown"),
             (r"\bkem\b", "white")]
GENDER_BY_SUB = {"ThoiTrangNu": "Women", "GiayDepNu": "Women", "PhuKienNu": "Women", "ThoiTrangNam": "Men",
                 "GiayDepNam": "Men"}


def vi_color(title: str) -> str:
    t = unicodedata.normalize("NFC", title.lower())
    found = {fam for pat, fam in VI_COLORS if re.search(pat, t)}
    return "unknown" if not found else (found.pop() if len(found) == 1 else "multi")


def vi_gender(title: str, sub: str) -> str:
    n = strip_accents(title.lower())
    if re.search(r"\bunisex\b|nam nu|nu nam", n):
        return "Unisex"
    return GENDER_BY_SUB.get(sub, "Unisex")


def fpi_rows(cat: pd.DataFrame) -> list[dict]:
    rows = []
    for r in cat.itertuples(index=False):
        cn = [c for c in (list(r.colors_norm) if r.colors_norm is not None else []) if c not in ("unknown",)]
        color = "unknown" if not cn else (cn[0] if len(cn) == 1 else "multi")
        img = list(r.image_paths)[0] if r.image_paths is not None and len(r.image_paths) else None
        rows.append({"product_id": r.product_id, "source": "fpi", "title": r.title, "product_type": r.product_type,
                     "sub_category": r.sub_category, "color": color, "gender": r.gender,
                     "image_path": f"fpi:{img}" if img else None, "has_reviews": 0, "in_scope": 1,
                     "brand": r.brand, "source_url": r.source_url, "image_url": None, "vimrhp_subcategory": None})
    return rows


def vimrhp_rows(products: list[dict]) -> tuple[list[dict], list[dict], dict]:
    tax = pd.read_csv(VIMRHP_TAXONOMY).set_index("product_id")
    raw = {}
    from msa.rag.data import VIMRHP_PATH

    with Path(VIMRHP_PATH).open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            raw[r["product_id"]] = r.get("image_urls") or []
    img_dir = vimrhp_images_dir()
    prows, rrows, seen = [], [], {}
    stats = Counter()
    for p in products:
        pid = p["product_id"]
        t = tax.loc[pid] if pid in tax.index else None
        action = t["action"] if t is not None else "unknown"
        in_scope = 0 if action == "exclude" else 1
        ptype = (t["product_type"] if t is not None else p["product_type"])
        sub = (t["sub_category"] if t is not None and isinstance(t["sub_category"], str) else "unknown")
        if in_scope == 0 and (new_sub := expanded_sub(p["title"])):  # phạm vi mở rộng 01/12/2026 (msa.store.scope)
            in_scope, ptype, sub = 1, "accessory", new_sub
            stats["scope_expanded"] += 1
        has_img = (img_dir / f"{pid}.jpg").exists()
        stats["with_image"] += has_img
        stats["out_of_scope"] += 1 - in_scope
        prows.append({"product_id": pid, "source": "vimrhp", "title": p["title"], "product_type": ptype,
                      "sub_category": sub, "color": vi_color(p["title"]),
                      "gender": vi_gender(p["title"], p["vimrhp_subcategory"]),
                      "image_path": f"vimrhp:{pid}.jpg" if has_img else None, "has_reviews": 0, "in_scope": in_scope,
                      "brand": None, "source_url": p.get("source_url"),
                      "image_url": (raw.get(pid) or [None])[0], "vimrhp_subcategory": p["vimrhp_subcategory"]})
        for rv in p["reviews"]:
            rid = rv["review_id"]
            if rid in seen:  # cùng comment_id ở 2 SP khác nhau → không thể làm khoá chính
                raise ValueError(f"review_id {rid} trùng giữa {seen[rid]} và {pid}")
            seen[rid] = pid
            if not (rv.get("text") or "").strip():
                stats["empty_text_skipped"] += 1
                continue
            ts = rv.get("date") or ""
            rrows.append({"review_id": rid, "product_id": pid, "author_name": db.ANON_SHOPEE,
                          "rating": int(rv["rating"]), "text": rv["text"], "created_at": ts, "updated_at": ts,
                          "source": "vimrhp", "is_deleted": 0, "detail_rating": rv.get("detail_rating"),
                          "helpfulness": rv.get("helpfulness")})
    return prows, rrows, dict(stats)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="xoá DB cũ (mất review người dùng)")
    a = ap.parse_args()
    dbp = db_path()
    if dbp.exists():
        if not a.force:
            sys.exit(f"{dbp} đã tồn tại – thêm --force để dựng lại (sẽ mất review người dùng thêm qua UI).")
        for suf in ("", "-wal", "-shm"):
            Path(str(dbp) + suf).unlink(missing_ok=True)
    t0 = time.perf_counter()
    cat = pd.read_parquet(clean_catalog_path())
    products = load_vimrhp()
    fp = fpi_rows(cat)
    vp, vr, vstats = vimrhp_rows(products)
    con = db.connect(dbp)
    with db.transaction(con):
        db.insert_products(con, fp + vp)
        db.insert_reviews(con, vr)
        db.refresh_has_reviews(con)
        db.set_meta(con, "data_version", DATA_VERSION + " + catalog_clean (03_clean.py) + ViMRHP images")
        db.set_meta(con, "built_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    summary = {
        "db": dbp.name,
        "n_products": q("SELECT COUNT(*) FROM products")[0][0],
        "by_source": dict(q("SELECT source, COUNT(*) FROM products GROUP BY source")),
        "by_source_type": {f"{s}/{t}": n for s, t, n in q(
            "SELECT source, product_type, COUNT(*) FROM products GROUP BY 1, 2 ORDER BY 1, 2")},
        "n_reviews": q("SELECT COUNT(*) FROM reviews")[0][0],
        "n_reviews_active": db.count_active_reviews(con),
        "products_with_reviews": dict(q("SELECT source, SUM(has_reviews) FROM products GROUP BY source")),
        "vimrhp": vimrhp_stats(vstats, vp),
        "fpi_color_dist": dict(Counter(r["color"] for r in fp).most_common()),
        "author_name_vimrhp": db.ANON_SHOPEE,
        "author_name_reason": "ViMRHP Fashion không có trường tên người review (chỉ UserId, Anonymous)",
        "inputs": {"fpi": "data/build/catalog_clean.parquet (03_clean.py)", "vimrhp": "vimrhp_fashion_products.jsonl",
                   "taxonomy": "01_Trung/data/vimrhp_taxonomy_v1.csv"},
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "command": "python scripts/build_catalog.py --force",
    }
    out = results_dir() / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "catalog_build.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def vimrhp_stats(stats: dict, rows: list[dict]) -> dict:
    return {**stats, "color_inferred_from_title": dict(Counter(r["color"] for r in rows).most_common()),
            "gender_inferred": dict(Counter(r["gender"] for r in rows).most_common())}


if __name__ == "__main__":
    main()
