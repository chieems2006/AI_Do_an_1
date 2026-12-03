# repo: app/resources.py
"""Tài nguyên dùng chung của app Streamlit – nạp ĐÚNG 1 lần mỗi tiến trình (st.cache_resource).

- `db_con()`: kết nối SQLite chỉ đọc theo luồng (WAL → mỗi lượt đọc thấy snapshot đã commit), không nạp model.
- `get_gateway()`: LLMGateway (Gemini) – cache SQLite, retry 429 tối đa 1 lần (UI không chờ lâu), log không chứa key.
- `get_review_service()`: embedder văn bản + Chroma + cache trả lời (nối với cache LLM) + ReviewService.
- `get_qa()`: GroundedQA (retrieval hybrid + Gemini + guard + ngắt mạch + trích xuất; Ollama nếu MSA_LOCAL_LLM).
"""
from __future__ import annotations

import os
import threading

import streamlit as st

from msa import paths
from msa.store import db

_local = threading.local()


def db_con():
    c = getattr(_local, "con", None)
    if c is None:
        if not paths.db_path().exists():
            st.error(f"Chưa có cơ sở dữ liệu `{paths.db_path().name}`. Chạy các script dựng dữ liệu trong CLAUDE.md "
                     "(scripts/build_catalog.py …) rồi tải lại trang.")
            st.stop()
        c = _local.con = db.connect(paths.db_path())
    return c


@st.cache_resource(show_spinner=False)
def get_gateway():
    from msa.llm_gateway import LLMGateway

    rt = paths.runtime_dir()
    mock = os.environ.get("MSA_LLM_MOCK") == "1"
    return LLMGateway(model=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite",
                      api_key="" if mock else (paths.env_value("GEMINI_API_KEY") or ""), mock=mock,
                      max_retries=int(os.environ.get("GEMINI_MAX_RETRIES", 1)), temperature=0.0,
                      cache_path=str(rt / "cache" / "llm_cache.sqlite"), log_path=str(rt / "logs" / "llm_calls.jsonl"))


@st.cache_resource(show_spinner="Đang nạp model embedding review và Chroma (chỉ lần đầu)…")
def get_review_service():
    from msa.store.answer_cache import AnswerCache
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    store = ReviewVectorStore(get_text_embedder())
    gw = get_gateway()
    cache = AnswerCache(paths.runtime_dir() / "cache" / "answer_cache.sqlite", llm_cache=gw.cache)
    return ReviewService(paths.db_path(), store, answer_cache=cache,
                         log_path=paths.runtime_dir() / "logs" / "review_ops.jsonl")


@st.cache_resource(show_spinner=False)
def get_qa():
    from msa.rag.grounded import GroundedQA
    from msa.rag.ollama_llm import get_local_llm
    from msa.rag.review_retriever import ReviewHybridRetriever

    svc = get_review_service()
    return GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=get_gateway(),
                      answer_cache=svc.answer_cache, local_llm=get_local_llm())


@st.cache_resource(show_spinner="Đang nạp model ảnh (DINOv2-S) và index FAISS (chỉ lần đầu)…")
def get_visual():
    from msa.embed.image_embedders import set_threads
    from msa.search.visual import VisualSearcher

    from msa.embed.cache import CachedImageEmbedder
    from msa.embed.image_embedders import get_embedder

    set_threads(2)
    d = paths.unified_index_dir()
    if not (d / "config.json").exists():
        return None
    # Mặc định torch fp32 (đo ở results/opt/visual_opt.json: ONNX int8 chậm hơn và giảm R@1 trên máy này);
    # MSA_VISUAL_ENCODER=onnx_int8 để thử trên máy khác. Luôn bọc cache embedding theo hash ảnh.
    enc = os.environ.get("MSA_VISUAL_ENCODER", "torch")
    if enc.startswith("onnx_"):
        from msa.embed.onnx_embedder import OnnxImageEmbedder
        inner = OnnxImageEmbedder("dinov2_s", enc.split("_", 1)[1])
    else:
        inner = get_embedder("dinov2_s")
    return VisualSearcher.load(d, embedder=CachedImageEmbedder(inner))


@st.cache_resource(show_spinner="Đang khởi tạo trợ lý…")
def get_agent():
    """Agent dùng chung bộ ngắt mạch với QA (cùng 1 quota Gemini)."""
    from msa.agent.shop_agent import build_agent

    qa = get_qa()
    log = os.environ.get("MSA_REQUEST_LOG") or str(paths.PROJECT_ROOT / "logs" / "requests.jsonl")
    return build_agent(get_review_service(), qa, llm=get_gateway(), breaker=qa.breaker, visual=get_visual(),
                       log_path=log)


@st.cache_resource(show_spinner="Đang dựng bộ tìm kiếm sản phẩm…")
def get_precise():
    """Tìm chính xác theo loại + màu + giới tính (dùng cho trang Cửa hàng; không nạp model nào)."""
    from msa.agent.shop_agent import catalog_frame
    from msa.api.product_query import PreciseSearcher

    return PreciseSearcher(catalog_frame(db.connect(paths.db_path())))
