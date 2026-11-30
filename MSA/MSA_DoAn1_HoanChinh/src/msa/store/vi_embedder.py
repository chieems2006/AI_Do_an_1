# repo: src/msa/store/vi_embedder.py
"""Embedder tiếng Việt cần tách từ: `bkai-foundation-models/vietnamese-bi-encoder` (PhoBERT, 768 chiều).

Model card: "INPUT TEXT MUST BE ALREADY WORD-SEGMENTED" → tách từ bằng pyvi (ViTokenizer) trước khi mã hoá
("học sinh" → "học_sinh"). Không có tiền tố query/passage. Giao diện giống STEmbedder (encode_queries/passages).
"""
from __future__ import annotations

import numpy as np


def segment(text: str) -> str:
    from pyvi.ViTokenizer import tokenize

    return tokenize(text)


class PyviSTEmbedder:
    def __init__(self, model_name: str = "bkai-foundation-models/vietnamese-bi-encoder", batch_size: int = 32,
                 max_seq_length: int = 256):
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(2)
        self.name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        self.model.max_seq_length = max_seq_length
        self.batch_size = batch_size

    def _enc(self, texts: list[str]) -> np.ndarray:
        seg = [segment(t) for t in texts]
        return self.model.encode(seg, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False,
                                 convert_to_numpy=True).astype(np.float32)

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        return self._enc(texts)

    def encode_passages(self, texts: list[str]) -> np.ndarray:
        return self._enc(texts)
