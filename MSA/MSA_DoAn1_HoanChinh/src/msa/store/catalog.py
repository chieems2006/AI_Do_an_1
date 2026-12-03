# repo: src/msa/store/catalog.py
"""Truy vấn catalog cho UI: lọc theo nguồn/nhóm/loại/màu/có review + tìm theo tên, phân trang, kèm số review."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from msa.data.taxonomy import VI_NAMES

SOURCE_VI = {"fpi": "Fashion Product Images", "vimrhp": "Shopee (ViMRHP)"}
COLOR_VI = {"black": "đen", "white": "trắng", "grey": "xám", "blue": "xanh dương", "red": "đỏ", "pink": "hồng",
            "purple": "tím", "green": "xanh lá", "yellow": "vàng", "orange": "cam", "brown": "nâu", "beige": "be",
            "multi": "nhiều màu", "unknown": "không rõ", "other": "khác"}
EXTRA_VI = {"out_of_scope": "Ngoài phạm vi KD", "unknown": "chưa phân loại", "heel_flat": "giày cao gót/búp bê",
            "jewelry": "trang sức", "hair_accessory": "phụ kiện tóc", "socks": "tất / vớ", "mask": "khẩu trang"}


def vi(code: str | None) -> str:
    """Nhãn tiếng Việt cho mã nhóm/loại/màu/nguồn."""
    if code is None:
        return "–"
    return VI_NAMES.get(code) or EXTRA_VI.get(code) or COLOR_VI.get(code) or SOURCE_VI.get(code) or code


@dataclass
class ProductFilter:
    sources: list[str] = field(default_factory=list)
    product_types: list[str] = field(default_factory=list)
    sub_categories: list[str] = field(default_factory=list)
    colors: list[str] = field(default_factory=list)
    has_reviews: bool | None = None
    title_query: str = ""

    def where(self) -> tuple[str, list]:
        conds, args = [], []
        for col, vals in (("source", self.sources), ("product_type", self.product_types),
                          ("sub_category", self.sub_categories), ("color", self.colors)):
            if vals:
                conds.append(f"p.{col} IN ({','.join('?' * len(vals))})")
                args += list(vals)
        if self.has_reviews is not None:
            conds.append("p.has_reviews = ?")
            args.append(int(self.has_reviews))
        if self.title_query.strip():
            conds.append("p.title LIKE ?")
            args.append(f"%{self.title_query.strip()}%")
        return ("WHERE " + " AND ".join(conds)) if conds else "", args


N_REVIEWS = ("(SELECT COUNT(*) FROM reviews r WHERE r.product_id = p.product_id AND r.is_deleted = 0) AS n_reviews, "
             "(SELECT ROUND(AVG(rating), 2) FROM reviews r WHERE r.product_id = p.product_id AND r.is_deleted = 0) "
             "AS avg_rating")


def list_products(con: sqlite3.Connection, f: ProductFilter, page: int = 1, page_size: int = 24) -> tuple[list[dict], int]:
    """(SP của trang `page` (bắt đầu từ 1), tổng số SP khớp bộ lọc). SP có review xếp trước, rồi theo tên."""
    w, args = f.where()
    total = con.execute(f"SELECT COUNT(*) FROM products p {w}", args).fetchone()[0]
    rows = con.execute(f"SELECT p.*, {N_REVIEWS} FROM products p {w} "
                       f"ORDER BY p.has_reviews DESC, p.source DESC, p.title LIMIT ? OFFSET ?",
                       args + [page_size, (max(page, 1) - 1) * page_size]).fetchall()
    return [dict(r) for r in rows], total


def get_products(con: sqlite3.Connection, product_ids: list[str]) -> list[dict]:
    """Nhiều SP kèm số review, giữ đúng thứ tự `product_ids`."""
    if not product_ids:
        return []
    rows = con.execute(f"SELECT p.*, {N_REVIEWS} FROM products p WHERE p.product_id IN "
                       f"({','.join('?' * len(product_ids))})", product_ids).fetchall()
    by = {r["product_id"]: dict(r) for r in rows}
    return [by[p] for p in product_ids if p in by]


def filter_options(con: sqlite3.Connection, sources: list[str] | None = None,
                   product_types: list[str] | None = None) -> dict[str, list[str]]:
    """Giá trị có thật trong DB cho từng bộ lọc (loại con thu hẹp theo nhóm đã chọn)."""
    def distinct(col: str, where: str = "", args: list | None = None) -> list[str]:
        return [r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM products {where} ORDER BY 1", args or [])
                if r[0] is not None]

    conds, args = [], []
    if sources:
        conds.append(f"source IN ({','.join('?' * len(sources))})"); args += sources
    if product_types:
        conds.append(f"product_type IN ({','.join('?' * len(product_types))})"); args += product_types
    w = ("WHERE " + " AND ".join(conds)) if conds else ""
    return {"source": distinct("source"), "product_type": distinct("product_type"),
            "sub_category": distinct("sub_category", w, args), "color": distinct("color")}


def product_reviews(con: sqlite3.Connection, product_id: str, page: int = 1, page_size: int = 10,
                    sort: str = "newest") -> tuple[list[dict], int]:
    order = {"newest": "created_at DESC", "oldest": "created_at ASC", "rating_desc": "rating DESC, created_at DESC",
             "rating_asc": "rating ASC, created_at DESC"}.get(sort, "created_at DESC")
    total = con.execute("SELECT COUNT(*) FROM reviews WHERE product_id = ? AND is_deleted = 0",
                        (product_id,)).fetchone()[0]
    rows = con.execute(f"SELECT * FROM reviews WHERE product_id = ? AND is_deleted = 0 ORDER BY {order} "
                       f"LIMIT ? OFFSET ?", (product_id, page_size, (max(page, 1) - 1) * page_size)).fetchall()
    return [dict(r) for r in rows], total


COLLECTION_FOLDER_VI = {"ao": "Áo", "quan": "Quần", "giay": "Giày", "mu": "Mũ"}


def collection_products(con: sqlite3.Connection, name: str, folder: str | None = None, ids: list[str] | None = None,
                        has_reviews: bool | None = None, sort: str = "folder") -> list[dict]:
    """SP của 1 bộ sưu tập + số review / điểm TB đọc SỐNG (review vừa thêm hiện ngay). `ids` giữ nguyên thứ tự."""
    conds, args = ["c.name = ?"], [name]
    if folder:
        conds.append("c.folder = ?")
        args.append(folder)
    if ids is not None:
        if not ids:
            return []
        conds.append(f"p.product_id IN ({','.join('?' * len(ids))})")
        args += ids
    if has_reviews is not None:
        conds.append("p.has_reviews = ?")
        args.append(int(has_reviews))
    order = {"folder": "c.folder, c.file", "reviews": "n_reviews DESC, avg_rating DESC", "rating": "avg_rating DESC NULLS LAST, n_reviews DESC",
             "title": "p.title"}.get(sort, "c.folder, c.file")
    rows = [dict(r) for r in con.execute(
        "SELECT p.*, c.folder, c.file, "
        "(SELECT COUNT(*) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS n_reviews, "
        "(SELECT ROUND(AVG(rating), 2) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS avg_rating "
        f"FROM collections c JOIN products p ON p.product_id = c.product_id WHERE {' AND '.join(conds)} ORDER BY {order}",
        args)]
    if ids is not None:
        pos = {pid: i for i, pid in enumerate(ids)}
        rows.sort(key=lambda r: pos.get(r["product_id"], 1e9))
    return rows
