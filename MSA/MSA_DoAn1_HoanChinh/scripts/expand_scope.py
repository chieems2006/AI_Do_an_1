# repo: scripts/expand_scope.py
"""Áp quyết định mở rộng phạm vi (01/12/2026, mục B phương án 1) lên SQLite ĐANG CÓ – không mất review người dùng.

SP ViMRHP đang `in_scope=0` mà `msa.store.scope.expanded_sub(title)` nhận ra (trang sức, phụ kiện tóc, tất/vớ, khẩu
trang) → product_type='accessory', sub_category mới, in_scope=1. Chạy lại an toàn (chỉ đổi SP còn in_scope=0).
Sau đó làm mới meta index ảnh (không mã hoá lại):
  $PY scripts/build_unified_index.py --model dinov2_s --reuse-from data/indexes/unified_dinov2_s
Dùng:  .venv/Scripts/python.exe scripts/expand_scope.py [--dry-run]   → results/data/scope_expansion.{json,csv}
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()
import pandas as pd  # noqa: E402

from msa.paths import db_path, results_dir  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.scope import expanded_sub  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    con = db.connect(db_path())
    rows = [dict(r) for r in con.execute(
        "SELECT p.product_id, p.title, p.product_type, p.sub_category, "
        "(SELECT COUNT(*) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS n_reviews "
        "FROM products p WHERE p.in_scope = 0 ORDER BY p.product_id")]
    for r in rows:
        r["new_sub"] = expanded_sub(r["title"])
    change = [r for r in rows if r["new_sub"]]
    if not a.dry_run and change:
        with db.transaction(con):
            con.executemany("UPDATE products SET product_type='accessory', sub_category=?, in_scope=1 WHERE product_id=?",
                            [(r["new_sub"], r["product_id"]) for r in change])
            db.set_meta(con, "scope_expansion", json.dumps({"n": len(change), "at": datetime.now(timezone.utc)
                                                            .isoformat(timespec="seconds")}))
    res = {"dry_run": a.dry_run, "n_out_of_scope_before": len(rows), "n_moved_in_scope": len(change),
           "by_new_sub": dict(Counter(r["new_sub"] for r in change)),
           "reviews_now_searchable": int(sum(r["n_reviews"] for r in change)),
           "still_out_of_scope": [r["title"][:80] for r in rows if not r["new_sub"]],
           "in_scope_after": con.execute("SELECT COUNT(*) FROM products WHERE in_scope=1").fetchone()[0],
           "label": "[Thật–thật] đếm từ dữ liệu", "command": "python scripts/expand_scope.py"}
    out = results_dir() / "data"
    out.mkdir(parents=True, exist_ok=True)
    if not a.dry_run:
        pd.DataFrame(rows).to_csv(out / "scope_expansion.csv", index=False, encoding="utf-8")
        (out / "scope_expansion.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
