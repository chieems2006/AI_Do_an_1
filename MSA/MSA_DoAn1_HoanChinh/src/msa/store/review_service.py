# repo: src/msa/store/review_service.py
"""Module 1 – CRUD review runtime, đồng bộ SQLite ⇄ Chroma ⇄ BM25 ⇄ cache trả lời.

Mỗi thao tác (thêm / sửa / xoá mềm):
  1. Kiểm tra dữ liệu (tên người review bắt buộc, sao 1–5, nội dung không rỗng) – lỗi → ReviewValidationError.
  2. Mã hoá review mới NGOÀI transaction (khoá ghi SQLite chỉ giữ trong vài ms).
  3. BEGIN IMMEDIATE → ghi SQLite (+ has_reviews) → upsert/delete vector trong Chroma theo review_id
     → COMMIT. Chroma lỗi ⇒ ROLLBACK SQLite và raise ReviewSyncError (hai kho không lệch nhau).
     Hiếm: Chroma đã ghi nhưng COMMIT lỗi ⇒ bù trừ Chroma về trạng thái cũ (vector cũ được lấy trước khi ghi).
  4. Sau commit: dựng lại BM25 của SP, xoá cache trả lời + cache LLM của SP, gọi các hook `on_change`.
Review gốc ViMRHP chỉ được xoá mềm, không được sửa nội dung (không viết lại lời khách hàng thật).
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np

from msa.store import db
from msa.store.answer_cache import AnswerCache
from msa.store.bm25_cache import ProductBM25Cache
from msa.store.review_vectors import ReviewVectorStore, review_doc

MAX_AUTHOR = 80
MAX_TEXT = 2000


class ReviewValidationError(ValueError):
    """Dữ liệu review không hợp lệ (thông điệp tiếng Việt hiển thị thẳng cho người dùng)."""


class ReviewSyncError(RuntimeError):
    """Đồng bộ vector lỗi – SQLite đã được rollback, không có thay đổi nào được lưu."""


def check_consistency(con: Any, store: ReviewVectorStore) -> dict:
    """Tập review_id active trong SQLite phải TRÙNG tập id vector trong Chroma."""
    sql_ids = {r[0] for r in con.execute("SELECT review_id FROM reviews WHERE is_deleted = 0")}
    vec_ids = store.all_ids()
    missing, extra = sorted(sql_ids - vec_ids), sorted(vec_ids - sql_ids)
    return {"collection": store.name, "n_active_sqlite": len(sql_ids), "n_vectors_chroma": len(vec_ids),
            "n_missing_vectors": len(missing), "n_orphan_vectors": len(extra), "missing_sample": missing[:10],
            "orphan_sample": extra[:10], "ok": not missing and not extra}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ms(t: float) -> float:
    return round((time.perf_counter() - t) * 1000, 2)


class ReviewService:
    def __init__(self, db_path: str | Path, store: ReviewVectorStore, answer_cache: AnswerCache | None = None,
                 log_path: str | Path | None = None):
        self.db_path = Path(db_path)
        self.store = store
        self.answer_cache = answer_cache
        self.log_path = Path(log_path) if log_path else None
        self._wcon = db.connect(self.db_path)
        self._local = threading.local()
        self.lock = threading.Lock()
        self.bm25 = ProductBM25Cache(lambda pid: db.active_reviews(self.con(), pid))
        self.on_change: list[Callable[[str], None]] = []
        self._pre_commit_hook: Callable[[], None] | None = None  # chỉ dùng trong test (giả lập COMMIT lỗi)

    # ------------------------------------------------------------ đọc (mỗi luồng 1 kết nối, WAL → snapshot)
    def con(self):
        c = getattr(self._local, "con", None)
        if c is None:
            c = self._local.con = db.connect(self.db_path)
        return c

    def get_review(self, review_id: str) -> dict | None:
        r = self.con().execute("SELECT * FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
        return dict(r) if r else None

    # ------------------------------------------------------------ kiểm tra dữ liệu
    @staticmethod
    def _validate(author_name: Any, rating: Any, text: Any) -> tuple[str, int, str]:
        a = (author_name or "").strip()
        t = (text or "").strip()
        if not a:
            raise ReviewValidationError("Vui lòng nhập tên người review.")
        if len(a) > MAX_AUTHOR:
            raise ReviewValidationError(f"Tên người review tối đa {MAX_AUTHOR} ký tự.")
        try:
            f = float(str(rating).strip())
        except (TypeError, ValueError):
            f = float("nan")
        if isinstance(rating, bool) or not f.is_integer() or not 1 <= f <= 5:
            raise ReviewValidationError("Số sao phải là số nguyên từ 1 đến 5.")
        r = int(f)
        if not t:
            raise ReviewValidationError("Nội dung review không được để trống.")
        if len(t) > MAX_TEXT:
            raise ReviewValidationError(f"Nội dung review tối đa {MAX_TEXT} ký tự.")
        return a, r, t

    # ------------------------------------------------------------ lõi đồng bộ
    def _snapshot_vector(self, review_id: str) -> dict | None:
        g = self.store.col.get(ids=[review_id], include=["embeddings", "documents", "metadatas"])
        if not g["ids"]:
            return None
        return {"id": review_id, "embedding": np.asarray(g["embeddings"][0], dtype=np.float32),
                "document": g["documents"][0], "metadata": g["metadatas"][0]}

    def _restore_vector(self, review_id: str, snap: dict | None) -> None:
        if snap is None:
            self.store.delete([review_id])
        else:
            self.store.col.upsert(ids=[review_id], embeddings=[snap["embedding"].tolist()],
                                  documents=[snap["document"]], metadatas=[snap["metadata"]])

    def _apply(self, op: str, product_id: str, review_id: str, sql: Callable[[Any], dict],
               vec: Callable[[], None]) -> dict:
        """Chạy 1 thao tác theo đúng thứ tự: SQL → vector → COMMIT; rồi BM25 + cache. Trả bản ghi + thời gian."""
        timing: dict[str, float] = {}
        t_all = time.perf_counter()
        with self.lock:
            snap = self._snapshot_vector(review_id)
            vec_applied = False
            try:
                with db.transaction(self._wcon):
                    t = time.perf_counter()
                    row = sql(self._wcon)
                    db.refresh_has_reviews(self._wcon, product_id)
                    timing["sqlite_ms"] = _ms(t)
                    t = time.perf_counter()
                    try:
                        vec()
                    except Exception as e:
                        raise ReviewSyncError(
                            f"Đồng bộ vector thất bại ({type(e).__name__}: {e}). Đã huỷ thao tác, dữ liệu không đổi."
                        ) from e
                    vec_applied = True
                    timing["chroma_ms"] = _ms(t)
                    if self._pre_commit_hook:
                        self._pre_commit_hook()
            except ReviewSyncError as e:
                self._log(op, review_id, product_id, ok=False, error=str(e), timing=timing)
                raise
            except Exception as e:
                if vec_applied:  # SQLite đã rollback nhưng Chroma đã ghi → bù trừ
                    self._restore_vector(review_id, snap)
                self._log(op, review_id, product_id, ok=False, error=f"{type(e).__name__}: {e}", timing=timing)
                raise ReviewSyncError(f"Lưu thất bại ({type(e).__name__}); đã hoàn tác cả SQLite và vector.") from e
        t = time.perf_counter()
        self.bm25.rebuild(product_id)
        timing["bm25_ms"] = _ms(t)
        t = time.perf_counter()
        inv = self.answer_cache.invalidate_product(product_id) if self.answer_cache else {}
        for cb in self.on_change:
            cb(product_id)
        timing["cache_ms"] = _ms(t)
        timing["total_ms"] = _ms(t_all)
        self._log(op, review_id, product_id, ok=True, timing=timing, invalidated=inv)
        return {"review": row, "timing_ms": timing, "invalidated": inv}

    # ------------------------------------------------------------ CRUD
    def add_review(self, product_id: str, author_name: str, rating: int, text: str) -> dict:
        a, r, t = self._validate(author_name, rating, text)
        if db.get_product(self.con(), product_id) is None:
            raise ReviewValidationError(f"Không tìm thấy sản phẩm {product_id}.")
        now = _now()
        row = {"review_id": f"u_{uuid.uuid4().hex[:12]}", "product_id": product_id, "author_name": a, "rating": r,
               "text": t, "created_at": now, "updated_at": now, "source": "user", "is_deleted": 0}
        t0 = time.perf_counter()
        E = self.store.embedder.encode_passages([review_doc(row)])
        embed_ms = _ms(t0)

        def sql(c):
            db.insert_reviews(c, [row])
            return row

        res = self._apply("add", product_id, row["review_id"], sql, lambda: self.store.upsert([row], embeddings=E))
        res["timing_ms"]["embed_ms"] = embed_ms
        return res

    def update_review(self, review_id: str, author_name: str, rating: int, text: str) -> dict:
        old = self.get_review(review_id)
        if old is None or old["is_deleted"]:
            raise ReviewValidationError("Review không tồn tại hoặc đã bị xoá.")
        if old["source"] != "user":
            raise ReviewValidationError("Review gốc từ Shopee (ViMRHP) không được sửa nội dung, chỉ có thể xoá.")
        a, r, t = self._validate(author_name, rating, text)
        row = {**old, "author_name": a, "rating": r, "text": t, "updated_at": _now()}
        t0 = time.perf_counter()
        E = self.store.embedder.encode_passages([review_doc(row)]) if t != old["text"] else None
        embed_ms = _ms(t0)

        def sql(c):
            c.execute("UPDATE reviews SET author_name=?, rating=?, text=?, updated_at=? WHERE review_id=?",
                      (a, r, t, row["updated_at"], review_id))
            return row

        def vec():
            if E is not None:
                self.store.upsert([row], embeddings=E)
            else:  # chỉ đổi tên/sao → cập nhật metadata, giữ vector
                from msa.store.review_vectors import review_meta

                self.store.col.update(ids=[review_id], metadatas=[review_meta(row)])

        res = self._apply("update", old["product_id"], review_id, sql, vec)
        res["timing_ms"]["embed_ms"] = embed_ms
        return res

    def delete_review(self, review_id: str) -> dict:
        old = self.get_review(review_id)
        if old is None or old["is_deleted"]:
            raise ReviewValidationError("Review không tồn tại hoặc đã bị xoá.")

        def sql(c):
            now = _now()
            c.execute("UPDATE reviews SET is_deleted=1, updated_at=? WHERE review_id=?", (now, review_id))
            return {**old, "is_deleted": 1, "updated_at": now}

        return self._apply("delete", old["product_id"], review_id, sql, lambda: self.store.delete([review_id]))

    # ------------------------------------------------------------ đồng bộ toàn bộ / kiểm tra
    def check(self) -> dict:
        return check_consistency(self.con(), self.store)

    def resync_all(self, progress: Callable[[float, str], None] | None = None, batch: int = 128) -> dict:
        """Mã hoá lại MỌI review active, dựng lại collection, xoá BM25 + cache. Mã hoá trước, rồi mới thay kho."""
        t0 = time.perf_counter()
        with self.lock:
            revs = db.active_reviews(self.con())
            docs = [review_doc(r) for r in revs]
            parts = []
            for i in range(0, len(docs), batch):
                parts.append(self.store.embedder.encode_passages(docs[i:i + batch]))
                if progress:
                    progress(min(1.0, (i + batch) / max(len(docs), 1)) * 0.9, f"Mã hoá {min(i + batch, len(docs))}/{len(docs)} review")
            E = np.vstack(parts) if parts else np.zeros((0, 1), dtype=np.float32)
            if progress:
                progress(0.92, "Ghi lại vector vào Chroma")
            self.store.reset()
            self.store.upsert(revs, embeddings=E)
        self.bm25.invalidate()
        if self.answer_cache:
            self.answer_cache.clear()
        res = {**self.check(), "elapsed_s": round(time.perf_counter() - t0, 1)}
        if progress:
            progress(1.0, "Xong")
        self._log("resync_all", None, None, ok=res["ok"], timing={"total_ms": res["elapsed_s"] * 1000})
        return res

    def repair(self) -> dict:
        """Sửa lệch nhanh: thêm vector còn thiếu, xoá vector mồ côi (không mã hoá lại toàn bộ)."""
        with self.lock:
            sql_rows = {r["review_id"]: r for r in db.active_reviews(self.con())}
            vec_ids = self.store.all_ids()
            missing = [sql_rows[i] for i in sql_rows.keys() - vec_ids]
            orphan = sorted(vec_ids - sql_rows.keys())
            if missing:
                self.store.upsert(missing)
            self.store.delete(orphan)
        for pid in {r["product_id"] for r in missing}:
            self.bm25.invalidate(pid)
            if self.answer_cache:
                self.answer_cache.invalidate_product(pid)
        return {"added": len(missing), "removed": len(orphan), **self.check()}

    # ------------------------------------------------------------ log
    def _log(self, op: str, review_id: str | None, product_id: str | None, ok: bool, **kw: Any) -> None:
        if not self.log_path:
            return
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": _now(), "op": op, "review_id": review_id, "product_id": product_id,
                                    "ok": ok, **kw}, ensure_ascii=False) + "\n")
        except OSError:
            pass
