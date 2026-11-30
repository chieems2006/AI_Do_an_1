# repo: scripts/check_consistency.py
"""Kiểm tra SQLite ⇄ Chroma: tập review_id chưa xoá trong SQLite phải TRÙNG tập id vector trong Chroma.

In số lượng, id thiếu (có trong SQLite, không có vector) và id thừa (vector của review đã xoá/không tồn tại).
Mã thoát 0 nếu khớp, 1 nếu lệch (dùng được trong CI / trước khi demo).
Dùng:  .venv/Scripts/python.exe scripts/check_consistency.py [--model e5_small]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()  # MSA_* trong .env (không đọc key)

from msa.paths import db_path  # noqa: E402
from msa.store import db  # noqa: E402
from msa.store.review_service import check_consistency as check  # noqa: E402,F401
from msa.store.review_vectors import ReviewVectorStore  # noqa: E402


class _KeyOnly:
    """Không cần nạp model để đếm/so id."""

    def __init__(self, key: str):
        self.key = key


def main() -> None:
    from msa.store.review_vectors import default_model_key

    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    res = check(db.connect(db_path()), ReviewVectorStore(_KeyOnly(a.model or default_model_key())))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
