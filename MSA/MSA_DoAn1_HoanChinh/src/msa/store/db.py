# repo: src/msa/store/db.py
"""Catalog hợp nhất FPI + ViMRHP trong SQLite: bảng `products`, `reviews`, `meta`.

- `products.source` ∈ {fpi, vimrhp}; `image_path` lưu tương đối có tiền tố gốc ('fpi:…', 'vimrhp:…'),
  giải bằng `msa.paths.resolve_image` → DB không chứa đường dẫn tuyệt đối của máy nào.
- `reviews.source` ∈ {vimrhp, user}; xoá là xoá mềm (`is_deleted=1`); `author_name` bắt buộc khác rỗng.
- `products.has_reviews` = còn ≥ 1 review chưa xoá; cập nhật trong cùng transaction với thao tác review.
- `collections(name, product_id, folder, file)`: bộ sưu tập SP (thư mục ảnh nhập bổ sung) cho trang Cửa hàng.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from msa.paths import db_path

ANON_SHOPEE = "Khách hàng Shopee (ẩn danh)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    product_id   TEXT PRIMARY KEY,
    source       TEXT NOT NULL CHECK (source IN ('fpi', 'vimrhp')),
    title        TEXT NOT NULL,
    product_type TEXT NOT NULL,
    sub_category TEXT,
    color        TEXT,
    gender       TEXT,
    image_path   TEXT,
    has_reviews  INTEGER NOT NULL DEFAULT 0,
    in_scope     INTEGER NOT NULL DEFAULT 1,
    brand        TEXT,
    source_url   TEXT,
    image_url    TEXT,
    vimrhp_subcategory TEXT
);
CREATE INDEX IF NOT EXISTS ix_products_filter ON products (source, product_type, sub_category, color);

CREATE TABLE IF NOT EXISTS reviews (
    review_id   TEXT PRIMARY KEY,
    product_id  TEXT NOT NULL REFERENCES products (product_id),
    author_name TEXT NOT NULL CHECK (length(trim(author_name)) > 0),
    rating      INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text        TEXT NOT NULL CHECK (length(trim(text)) > 0),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('vimrhp', 'user')),
    is_deleted  INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
    detail_rating TEXT,
    helpfulness INTEGER
);
CREATE INDEX IF NOT EXISTS ix_reviews_product ON reviews (product_id, is_deleted);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- bộ sưu tập SP (vd "dataset_quan_ao_mu_giay": 399 SP từ thư mục ảnh nhập bổ sung) – trang Cửa hàng hiển thị theo bộ
CREATE TABLE IF NOT EXISTS collections (
    name       TEXT NOT NULL,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    folder     TEXT,
    file       TEXT,
    PRIMARY KEY (name, product_id)
);
"""

PRODUCT_COLS = ["product_id", "source", "title", "product_type", "sub_category", "color", "gender", "image_path",
                "has_reviews", "in_scope", "brand", "source_url", "image_url", "vimrhp_subcategory"]
REVIEW_COLS = ["review_id", "product_id", "author_name", "rating", "text", "created_at", "updated_at", "source",
               "is_deleted", "detail_rating", "helpfulness"]


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Mở SQLite (tạo schema nếu chưa có). isolation_level=None → tự quản transaction bằng `transaction()`."""
    p = Path(path or db_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, isolation_level=None, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript(SCHEMA)
    return con


@contextmanager
def transaction(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE … COMMIT; lỗi bất kỳ (kể cả lỗi đồng bộ vector gọi bên trong) → ROLLBACK."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def insert_products(con: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    q = f"INSERT INTO products ({','.join(PRODUCT_COLS)}) VALUES ({','.join('?' * len(PRODUCT_COLS))})"
    data = [tuple(r.get(c) for c in PRODUCT_COLS) for r in rows]
    con.executemany(q, data)
    return len(data)


def insert_reviews(con: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    q = f"INSERT INTO reviews ({','.join(REVIEW_COLS)}) VALUES ({','.join('?' * len(REVIEW_COLS))})"
    data = [tuple(r.get(c, 0 if c == "is_deleted" else None) for c in REVIEW_COLS) for r in rows]
    con.executemany(q, data)
    return len(data)


def refresh_has_reviews(con: sqlite3.Connection, product_id: str | None = None) -> None:
    """Đặt lại cờ has_reviews theo số review chưa xoá (1 SP hoặc toàn bộ)."""
    sub = "EXISTS (SELECT 1 FROM reviews r WHERE r.product_id = products.product_id AND r.is_deleted = 0)"
    if product_id is None:
        con.execute(f"UPDATE products SET has_reviews = {sub}")
    else:
        con.execute(f"UPDATE products SET has_reviews = {sub} WHERE product_id = ?", (product_id,))


def set_meta(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))


def get_meta(con: sqlite3.Connection, key: str) -> str | None:
    r = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return r[0] if r else None


# ------------------------------------------------------------------ đọc
def get_product(con: sqlite3.Connection, product_id: str) -> dict | None:
    r = con.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
    return dict(r) if r else None


def active_reviews(con: sqlite3.Connection, product_id: str | None = None) -> list[dict]:
    """Review chưa xoá (của 1 SP, hoặc toàn bộ), thứ tự ổn định theo review_id."""
    if product_id is None:
        cur = con.execute("SELECT * FROM reviews WHERE is_deleted = 0 ORDER BY product_id, review_id")
    else:
        cur = con.execute("SELECT * FROM reviews WHERE is_deleted = 0 AND product_id = ? ORDER BY review_id",
                          (product_id,))
    return [dict(r) for r in cur]


def count_active_reviews(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM reviews WHERE is_deleted = 0").fetchone()[0]


def collection_names(con: sqlite3.Connection) -> list[tuple[str, int]]:
    return [(r[0], r[1]) for r in con.execute("SELECT name, COUNT(*) FROM collections GROUP BY name ORDER BY name")]


def set_collection(con: sqlite3.Connection, name: str, rows: Iterable[dict[str, Any]]) -> int:
    """Ghi lại toàn bộ thành viên của 1 bộ sưu tập (xoá cũ, chèn mới) – gọi trong transaction()."""
    con.execute("DELETE FROM collections WHERE name = ?", (name,))
    data = [(name, r["product_id"], r.get("folder"), r.get("file")) for r in rows]
    con.executemany("INSERT OR IGNORE INTO collections VALUES (?,?,?,?)", data)
    return len(data)
