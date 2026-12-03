# repo: scripts/tag_collection.py
"""Gắn bộ sưu tập cho các SP của 1 thư mục ảnh đã nhập (đọc results/data/extra_import.csv của import_extra_images.py).

Mỗi ảnh trong thư mục ↔ 1 product_id: SP vừa thêm, SP đã có sẵn trong catalog, hoặc (ảnh trùng) SP đã có mà ảnh trùng với.
Trang **Cửa hàng** của app hiển thị đúng các SP này. Chạy lại an toàn (ghi đè thành viên của bộ).
Dùng:  .venv/Scripts/python.exe scripts/tag_collection.py [--name dataset_quan_ao_mu_giay]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()
import pandas as pd  # noqa: E402

from msa.paths import db_path, results_dir  # noqa: E402
from msa.store import db  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(results_dir() / "data" / "extra_import.csv"))
    ap.add_argument("--name", default=None, help="tên bộ (mặc định = tên thư mục nguồn trong extra_import.json)")
    a = ap.parse_args()
    log = pd.read_csv(a.csv, dtype=str)
    name = a.name or json.loads((Path(a.csv).with_suffix(".json")).read_text(encoding="utf-8"))["src_name"]
    con = db.connect(db_path())
    have = {r[0] for r in con.execute("SELECT product_id FROM products")}
    rows, missing = [], []
    for r in log.itertuples():
        pid = r.product_id if isinstance(r.product_id, str) else None
        m = re.match(r"trùng ảnh với (\S+)", str(r.reason or ""))
        if m:
            pid = m.group(1)
        if pid in have:
            rows.append({"product_id": pid, "folder": r.folder, "file": r.file})
        else:
            missing.append(r.file)
    with db.transaction(con):
        n = db.set_collection(con, name, rows)
    n_db = con.execute("SELECT COUNT(*) FROM collections WHERE name=?", (name,)).fetchone()[0]
    out = {"collection": name, "images": len(log), "rows": n, "distinct_products": n_db, "missing": missing,
           "by_folder": {f: int(c) for f, c in pd.Series([r["folder"] for r in rows]).value_counts().items()},
           "command": "python scripts/tag_collection.py"}
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
