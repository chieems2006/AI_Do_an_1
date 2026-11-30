# repo: src/msa/embed/cache.py
"""Cache embedding ảnh theo hash nội dung (sha256 của bytes) – LRU trong RAM.

Trường hợp có lợi trong app: khách gửi lại cùng ảnh (hỏi tiếp câu khác, bấm chọn top-3 rồi hỏi lại), hoặc nhiều
người gửi cùng ảnh mẫu. Bọc bất kỳ embedder nào có `embed(images)`; ảnh dạng đường dẫn được đọc bytes để băm.
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Sequence

import numpy as np


def image_key(img: Any) -> str | None:
    if isinstance(img, (bytes, bytearray)):
        data = bytes(img)
    elif isinstance(img, (str, Path)):
        data = Path(img).read_bytes()
    else:  # PIL.Image: băm pixel
        try:
            data = img.tobytes() + str(img.size).encode()
        except Exception:
            return None
    return hashlib.sha256(data).hexdigest()


class CachedImageEmbedder:
    def __init__(self, inner: Any, max_items: int = 512):
        self.inner, self.max_items = inner, max_items
        self._lru: OrderedDict[str, np.ndarray] = OrderedDict()
        self.lock = threading.Lock()
        self.hits = self.misses = 0
        for attr in ("name", "dim", "has_text", "size"):
            if hasattr(inner, attr):
                setattr(self, attr, getattr(inner, attr))

    def embed(self, images: Sequence[Any], batch_size: int = 16) -> np.ndarray:
        images = list(images)
        keys = [image_key(im) for im in images]
        out: list[np.ndarray | None] = [None] * len(images)
        todo = []
        with self.lock:
            for i, k in enumerate(keys):
                if k is not None and k in self._lru:
                    self._lru.move_to_end(k)
                    out[i] = self._lru[k]
                    self.hits += 1
                else:
                    todo.append(i)
                    self.misses += 1
        if todo:
            E = self.inner.embed([images[i] for i in todo], batch_size=batch_size)
            with self.lock:
                for j, i in enumerate(todo):
                    out[i] = E[j]
                    if keys[i] is not None:
                        self._lru[keys[i]] = E[j]
                        if len(self._lru) > self.max_items:
                            self._lru.popitem(last=False)
        return np.stack(out).astype(np.float32)

    def embed_text(self, texts):
        return self.inner.embed_text(texts)

    def stats(self) -> dict:
        n = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "hit_rate": round(self.hits / n, 4) if n else None,
                "size": len(self._lru)}
