# repo: src/msa/store/answer_cache.py
"""Cache câu trả lời QA theo (product_id, câu hỏi chuẩn hoá, cấu hình) + xoá theo SP khi review thay đổi.

- Khoá: product_id + `normalize_question(q)` (bỏ dấu, teencode, gộp khoảng trắng) + `variant` (model/chế độ).
- Mỗi bản ghi nhớ thêm `llm_key` (khoá cache SQLite của LLMGateway) → `invalidate_product` xoá luôn
  câu trả lời LLM đã cache của SP đó (gateway cache theo hash prompt, không biết product_id).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from msa.textnorm import normalize


def normalize_question(q: str) -> str:
    return normalize(q or "")


class AnswerCache:
    def __init__(self, path: str | Path, llm_cache: Any = None):
        """`llm_cache`: đối tượng `SQLiteCache` của LLMGateway (có .conn, .lock) hoặc None."""
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute("CREATE TABLE IF NOT EXISTS answers (product_id TEXT, qnorm TEXT, variant TEXT, "
                          "payload TEXT, llm_key TEXT, created_at REAL, hits INTEGER DEFAULT 0, "
                          "PRIMARY KEY (product_id, qnorm, variant))")
        self.conn.commit()
        self.lock = threading.Lock()
        self.llm_cache = llm_cache

    def get(self, product_id: str, question: str, variant: str = "") -> dict | None:
        k = (product_id, normalize_question(question), variant)
        with self.lock:
            r = self.conn.execute("SELECT payload FROM answers WHERE product_id=? AND qnorm=? AND variant=?", k).fetchone()
            if r:
                self.conn.execute("UPDATE answers SET hits=hits+1 WHERE product_id=? AND qnorm=? AND variant=?", k)
                self.conn.commit()
        return json.loads(r[0]) if r else None

    def put(self, product_id: str, question: str, payload: dict, variant: str = "", llm_key: str | None = None) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?,0)",
                              (product_id, normalize_question(question), variant,
                               json.dumps(payload, ensure_ascii=False), llm_key, time.time()))
            self.conn.commit()

    def invalidate_product(self, product_id: str) -> dict:
        """Xoá mọi câu trả lời đã cache của SP + bản ghi LLM cache tương ứng. Trả số dòng đã xoá."""
        with self.lock:
            keys = [r[0] for r in self.conn.execute(
                "SELECT llm_key FROM answers WHERE product_id=? AND llm_key IS NOT NULL", (product_id,))]
            n = self.conn.execute("DELETE FROM answers WHERE product_id=?", (product_id,)).rowcount
            self.conn.commit()
        n_llm = 0
        if keys and self.llm_cache is not None:
            with self.llm_cache.lock:
                n_llm = self.llm_cache.conn.executemany("DELETE FROM llm_cache WHERE key=?",
                                                        [(k,) for k in keys]).rowcount
                self.llm_cache.conn.commit()
        return {"answers": n, "llm": n_llm}

    def clear(self) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM answers")
            self.conn.commit()

    def size(self, product_id: str | None = None) -> int:
        if product_id is None:
            return self.conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
        return self.conn.execute("SELECT COUNT(*) FROM answers WHERE product_id=?", (product_id,)).fetchone()[0]
