# repo: scripts/import_extra_images.py
"""Nhập SP bổ sung từ một thư mục ảnh ngoài (cấu trúc <thư mục>/{ao,quan,giay,mu}/*.jpg, KHÔNG kèm metadata).

Ảnh trong thư mục là ảnh gốc độ phân giải cao của bộ Fashion Product Images (FPI). Metadata được tra từ bản FPI gốc
(`MSA_FPI_RAW`, parquet HuggingFace có id + ảnh 60×80):
- tên file là số (vd `10003.jpg`) → id FPI lấy trực tiếp từ tên file;
- tên file khác (vd `giay_012.jpg`) → so perceptual hash (pHash + dHash 64 bit, ảnh thu về 60×80 xám) với 44.072 ảnh
  FPI gốc, nhận id gần nhất khi tổng khoảng cách Hamming ≤ --max-dist (mặc định 8/128).
Làm sạch theo đúng quy tắc của Đạt (`02_TuanDat/src/scripts/03_clean.py`): normalize_text, infer_brand, normalize_color,
category_map.csv (articleType → product_type/sub_category), refine_sub_category.
Bỏ qua (ghi lý do trong CSV): id đã có trong SQLite; ảnh trùng theo đúng quy tắc drop_b của 03_clean (pHash 60×80 = 0
+ cùng loại/brand/màu + Jaccard tiêu đề ≥ 0,6); articleType không map được; loại SP mâu thuẫn với tên thư mục (vd ảnh trong `quan/` nhưng là áo).
Ảnh được thu nhỏ (cạnh dài ≤ --max-side) và chép vào `MSA_EXTRA_IMAGES` (mặc định data/images/extra/<product_id>.jpg),
image_path = `extra:<product_id>.jpg`. Chỉ THÊM sản phẩm (không xoá/sửa gì, không đụng review) → chạy lại an toàn.

Sau đó cập nhật index ảnh (chỉ mã hoá ảnh mới):
  $PY scripts/build_unified_index.py --model dinov2_s --reuse-from data/indexes/unified_dinov2_s

Dùng:  .venv/Scripts/python.exe scripts/import_extra_images.py --src <thư mục ảnh> [--dry-run]
       (hoặc đặt MSA_EXTRA_SRC trong .env)
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()  # MSA_* trong .env (không đọc key)
import imagehash  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from PIL import Image  # noqa: E402

from msa.paths import TUANDAT, db_path, extra_images_dir, fpi_raw_dir, results_dir  # noqa: E402
from msa.store import db  # noqa: E402

CATEGORY_MAP = TUANDAT / "data" / "category_map.csv"
FPI_SOURCE = "fashion_product_images_small"
# tên thư mục con → (product_type, các sub_category cho phép; None = mọi lá của loại đó)
FOLDER_EXPECT = {"ao": ("clothing", {"top", "outerwear", "dress"}), "quan": ("clothing", {"bottom"}),
                 "giay": ("footwear", None), "mu": ("headwear", None)}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def load_clean_module():
    spec = importlib.util.spec_from_file_location("clean03", TUANDAT / "src" / "scripts" / "03_clean.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def small_hash(im: Image.Image) -> np.ndarray:
    """pHash + dHash (128 bit) trên ảnh xám 60×80 – cùng kích thước với ảnh FPI gốc để so được ảnh độ phân giải cao."""
    g = im.convert("L").resize((60, 80))
    return np.concatenate([imagehash.phash(g, 8).hash.ravel(), imagehash.dhash(g, 8).hash.ravel()])


def load_raw_fpi(raw_dir: Path) -> tuple[pd.DataFrame, list[str], np.ndarray]:
    files = sorted(raw_dir.glob("*.parquet"))
    if not files:
        sys.exit(f"Không thấy parquet FPI gốc trong {raw_dir} (đặt MSA_FPI_RAW)")
    metas, ids, hashes = [], [], []
    for f in files:
        pf = pq.ParquetFile(f)
        cols = [c for c in pf.schema_arrow.names if c != "image"]
        metas.append(pf.read(columns=cols).to_pandas())
        for g in range(pf.num_row_groups):
            for r in pf.read_row_group(g, columns=["id", "image"]).to_pylist():
                ids.append(str(r["id"]))
                hashes.append(small_hash(Image.open(io.BytesIO(r["image"]["bytes"]))))
    meta = pd.concat(metas, ignore_index=True)
    meta["id"] = meta["id"].astype(str)
    return meta.set_index("id"), ids, np.stack(hashes)


def find_duplicate(clean, cand: dict, ph: np.ndarray, seen: list[tuple[dict, np.ndarray]],
                   max_dist: int = 0, min_jaccard: float = 0.6) -> str | None:
    """Đúng quy tắc drop_b của 03_clean.py: pHash 60×80 = 0 + cùng product_type/brand/màu + Jaccard tiêu đề ≥ 0,6.

    (pHash ảnh nhỏ va chạm nhiều giữa SP khác nhau – Đạt đã kiểm ảnh thật – nên KHÔNG xoá chỉ vì pHash gần.)
    """
    for r, sh in seen:
        if (sh != ph).sum() <= max_dist and r["product_type"] == cand["product_type"] and r["brand"] == cand["brand"]                 and r["color"] == cand["color"] and clean.title_jaccard(r["title"], cand["title"]) >= min_jaccard:
            return r["product_id"]
    return None


def list_images(src: Path) -> list[tuple[str, Path]]:
    out = []
    for d in sorted(p for p in src.iterdir() if p.is_dir()):
        out += [(d.name, f) for f in sorted(d.iterdir()) if f.suffix.lower() in IMG_EXT]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.environ.get("MSA_EXTRA_SRC"), help="thư mục ảnh (hoặc MSA_EXTRA_SRC)")
    ap.add_argument("--max-dist", type=int, default=8, help="Hamming tối đa (pHash+dHash, 128 bit) để nhận id FPI")
    ap.add_argument("--max-side", type=int, default=512)
    ap.add_argument("--dry-run", action="store_true", help="chỉ báo cáo, không ghi DB/ảnh")
    a = ap.parse_args()
    if not a.src:
        sys.exit("Thiếu --src (hoặc MSA_EXTRA_SRC)")
    src = Path(a.src)
    t0 = time.perf_counter()
    clean = load_clean_module()
    cmap = clean.load_category_map(CATEGORY_MAP)
    raw, raw_ids, H = load_raw_fpi(fpi_raw_dir())
    pos = {pid: i for i, pid in enumerate(raw_ids)}
    t_raw = time.perf_counter() - t0

    con = db.connect(db_path())
    existing = {r["product_id"]: dict(r) for r in con.execute(
        "SELECT product_id, product_type, brand, color, title FROM products")}
    # pHash ảnh FPI 60×80 của SP FPI đã có → bắt ảnh trùng mang id khác (quy tắc drop_b của 03_clean)
    seen: list[tuple[dict, np.ndarray]] = [
        (r, H[pos[pid[4:]]][:64]) for pid, r in existing.items() if pid.startswith("fpi_") and pid[4:] in pos]

    rows, log = [], []
    stats = Counter()
    for folder, f in list_images(src):
        rec = {"file": f"{folder}/{f.name}", "folder": folder}
        try:
            with Image.open(f) as im:
                im.load()
                h = small_hash(im)
        except Exception:  # noqa: BLE001
            log.append({**rec, "status": "skip", "reason": "ảnh lỗi"})
            stats["skip_unreadable"] += 1
            continue
        dist = (H != h).sum(1)
        order = np.argsort(dist)[:2]
        if re.fullmatch(r"\d+", f.stem) and f.stem in raw.index:
            fid, how = f.stem, "ten_file"
            rec["hash_dist_own_id"] = int(dist[pos[fid]])
        elif dist[order[0]] <= a.max_dist:
            fid, how = raw_ids[order[0]], "phash"
        else:
            log.append({**rec, "status": "skip", "reason": f"không khớp ảnh FPI (dist {int(dist[order[0]])})"})
            stats["skip_no_match"] += 1
            continue
        rec.update(fpi_id=fid, match=how, best_dist=int(dist[order[0]]), second_id=raw_ids[order[1]],
                   second_dist=int(dist[order[1]]))
        m = raw.loc[fid]
        pid = f"fpi_{fid}"
        art = str(m.articleType)
        ptype, sub = cmap.get((FPI_SOURCE, art), ("unknown", "unknown"))
        title = clean.normalize_text(m.productDisplayName)
        sub = clean.refine_sub_category(title, ptype, sub)
        rec.update(product_id=pid, title=title, articleType=art, product_type=ptype, sub_category=sub)
        exp_type, exp_subs = FOLDER_EXPECT.get(folder, (None, None))
        reason = None
        if pid in existing:
            reason = "đã có trong catalog"
        elif ptype == "unknown" or sub == "unknown":
            reason = f"articleType '{art}' không có trong category_map"
        elif exp_type and (ptype != exp_type or (exp_subs and sub not in exp_subs)):
            reason = f"mâu thuẫn thư mục '{folder}' ({ptype}/{sub})"
        else:
            cand = {"product_type": ptype, "brand": clean.infer_brand(title), "title": title,
                    "color": clean.normalize_color(m.baseColour if isinstance(m.baseColour, str) else None)}
            dup = find_duplicate(clean, cand, H[pos[fid]][:64], seen)
            if dup:
                reason = f"trùng ảnh với {dup}"
        if reason:
            log.append({**rec, "status": "skip", "reason": reason})
            stats["skip_" + reason.split(" ")[0]] += 1
            continue
        row = {"product_id": pid, "source": "fpi", "title": title, "product_type": ptype, "sub_category": sub,
               "color": cand["color"] if cand["color"] != "other" else "unknown", "gender": m.gender,
               "image_path": f"extra:{pid}.jpg", "has_reviews": 0, "in_scope": 1, "brand": cand["brand"],
               "source_url": None, "image_url": None, "vimrhp_subcategory": None, "_src": f}
        rows.append(row)
        seen.append((row, H[pos[fid]][:64]))
        existing[pid] = row
        log.append({**rec, "status": "add", "reason": ""})
        stats["add"] += 1

    out_img = extra_images_dir()
    if not a.dry_run and rows:
        out_img.mkdir(parents=True, exist_ok=True)
        for r in rows:
            with Image.open(r["_src"]) as im:
                im = im.convert("RGB")
                im.thumbnail((a.max_side, a.max_side))
                im.save(out_img / f"{r['product_id']}.jpg", "JPEG", quality=90)
        with db.transaction(con):
            db.insert_products(con, [{k: v for k, v in r.items() if k != "_src"} for r in rows])
            db.set_meta(con, "extra_import", json.dumps(
                {"src_name": src.name, "n_added": len(rows), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}))

    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    res = {
        "src_name": src.name, "n_images": len(log), "dry_run": a.dry_run,
        "by_folder": dict(Counter(x["folder"] for x in log)),
        "match": dict(Counter(x.get("match", "none") for x in log)),
        "filename_id_hash_agrees": int(sum(1 for x in log if x.get("match") == "ten_file" and x["best_dist"] == x["hash_dist_own_id"])),
        "n_filename_ids": int(sum(1 for x in log if x.get("match") == "ten_file")),
        "phash_best_dist_max": max((x["best_dist"] for x in log if x.get("match") == "phash"), default=None),
        "phash_ambiguous_ties": int(sum(1 for x in log if x.get("match") == "phash" and x["second_dist"] == x["best_dist"])),
        "status": dict(stats),
        "added_by_type": dict(Counter(f"{r['product_type']}/{r['sub_category']}" for r in rows)),
        "catalog_after": {f"{s}/{t}": n for s, t, n in q(
            "SELECT source, product_type, COUNT(*) FROM products GROUP BY 1, 2 ORDER BY 1, 2")},
        "n_products_after": q("SELECT COUNT(*) FROM products")[0][0],
        "params": {"max_dist": a.max_dist, "dup_rule": "03_clean drop_b: phash=0 & cùng type/brand/màu & Jaccard≥0.6", "max_side": a.max_side},
        "raw_fpi_items": len(raw_ids), "raw_hash_s": round(t_raw, 1), "total_s": round(time.perf_counter() - t0, 1),
        "label": "[Thật–thật] đếm từ dữ liệu",
        "command": "python scripts/import_extra_images.py --src <thư mục> " + ("--dry-run" if a.dry_run else ""),
        "next": "python scripts/build_unified_index.py --model dinov2_s --reuse-from data/indexes/unified_dinov2_s",
    }
    rd = results_dir() / "data"
    rd.mkdir(parents=True, exist_ok=True)
    tag = "_dry" if a.dry_run else ""
    pd.DataFrame(log).to_csv(rd / f"extra_import{tag}.csv", index=False, encoding="utf-8")
    (rd / f"extra_import{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
