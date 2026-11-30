# repo: src/msa/paths.py
"""Đường dẫn dùng chung cho package `msa` – nơi DUY NHẤT gắn code với bố cục thư mục đồ án.

Code chạy hệ thống nằm ở `src/msa/`; tài nguyên vẫn thuộc folder của thành viên phụ trách
(prompt của Chiến, schema/eval của Trung, index của Khoa, dữ liệu của Hoàng). Mọi đường dẫn
đều đổi được bằng biến môi trường (xem README §2).
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TRUNG = PROJECT_ROOT / "01_Trung"
TUANDAT = PROJECT_ROOT / "02_TuanDat"
CHIEN = PROJECT_ROOT / "03_Chien"
KHOA = PROJECT_ROOT / "04_Khoa"
HOANG = PROJECT_ROOT / "05_Hoang"


def load_env_paths(env_file: str | os.PathLike | None = None, prefixes: tuple[str, ...] = ("MSA_", "HF_")) -> list[str]:
    """Nạp CHỈ các biến đường dẫn/cấu hình (MSA_*, HF_*) từ `.env` vào os.environ nếu chưa đặt.

    Không bao giờ nạp/in key (GEMINI_API_KEY do LLMGateway tự đọc). Trả tên biến đã nạp.
    """
    p = Path(env_file or os.environ.get("MSA_ENV_FILE") or PROJECT_ROOT / ".env")
    if not p.is_file():
        return []
    loaded = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        k, sep, v = line.strip().partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if sep and k.startswith(prefixes) and k not in os.environ and v and not v.startswith("<"):
            os.environ[k] = v
            loaded.append(k)
    return loaded


def env_value(name: str, env_file: str | os.PathLike | None = None) -> str | None:
    """Giá trị 1 biến: ưu tiên os.environ, sau đó `.env` (KHÔNG ghi vào os.environ, không in ra).

    Dùng cho GEMINI_API_KEY / GEMINI_MODEL khi khởi tạo LLMGateway(api_key=...).
    """
    if os.environ.get(name):
        return os.environ[name]
    p = Path(env_file or os.environ.get("MSA_ENV_FILE") or PROJECT_ROOT / ".env")
    if not p.is_file():
        return None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k.strip().removeprefix("export ").strip() == name:
            v = v.strip().strip('"').strip("'")
            if v.startswith("<") and v.endswith(">"):  # .env của nhóm ghi key dạng <...>; "<điền key>" là chỗ trống
                inner = v[1:-1].strip()
                return inner if inner and not any(ch.isspace() for ch in inner) else None
            return v or None
    return None


def env_path(var: str, default: str | os.PathLike) -> Path:
    """Đường dẫn từ biến môi trường `var`, nếu không đặt thì dùng `default`."""
    v = os.environ.get(var)
    return Path(v) if v else Path(default)


def shared_data() -> Path:
    """Thư mục dữ liệu dùng chung (catalog_fpi.parquet, fpi_images/, vimrhp_fashion_products.jsonl)."""
    return env_path("MSA_SHARED_DATA", "/home/claude/work/shared_data")


# ---- tài nguyên theo thành viên phụ trách
SCHEMA_PATH = TRUNG / "src" / "schema" / "product.schema.json"          # US_05 – Trung
ROUTER_PROTOS = TRUNG / "eval" / "eval_router_seed.jsonl"               # prototype intent – Trung
RAG_PROMPT = CHIEN / "prompts" / "rag_grounded.md"                      # US_34 – Chiến
FALLBACK_PROMPT = CHIEN / "prompts" / "gemini_fallback.md"              # US_51 – Chiến
HALLUCINATION_CHECKER = CHIEN / "src" / "scripts" / "check_gemini_hallucination.py"
TAU_V_ANALYSIS = KHOA / "results" / "tau_v_analysis.json"               # US_29 – Khoa
TAU_V_RULE = "b_max_ood_val+0.01"                                       # QUYET_DINH_CAN_CHOT mục C


def rag_kb() -> Path:
    """Kho tri thức RAG (chunks.jsonl) – mặc định của Chiến."""
    return env_path("MSA_KB_PATH", CHIEN / "data" / "kb" / "chunks.jsonl")


def rag_cache_dir() -> Path:
    """Cache embedding e5 cho dense retriever."""
    return env_path("MSA_RAG_CACHE_DIR", CHIEN / "results" / "cache")


def visual_index_dir() -> Path:
    """Index FAISS cho /search/image – mặc định DINOv2-S (Bảng F hạng 1, QUYET_DINH mục E)."""
    return env_path("MSA_VISUAL_INDEX", KHOA / "indexes" / "dinov2_s")


def runtime_dir() -> Path:
    """Thư mục ghi log/cache khi chạy hệ thống (không commit)."""
    return env_path("MSA_RUNTIME_DIR", PROJECT_ROOT / "runtime")


# ---- dữ liệu của app Streamlit (catalog hợp nhất FPI + ViMRHP, review runtime) – không commit
def data_dir() -> Path:
    """Gốc dữ liệu sinh ra cho app: SQLite, Chroma, ảnh ViMRHP, index hợp nhất."""
    return env_path("MSA_DATA_DIR", PROJECT_ROOT / "data")


def db_path() -> Path:
    """SQLite catalog + review (bảng products, reviews)."""
    return env_path("MSA_DB_PATH", data_dir() / "msa.sqlite")


def chroma_dir() -> Path:
    """ChromaDB persistent cho vector review."""
    return env_path("MSA_CHROMA_DIR", data_dir() / "chroma")


def vimrhp_images_dir() -> Path:
    """Ảnh đại diện 428 SP ViMRHP tải về (data/images/vimrhp/<product_id>.jpg)."""
    return env_path("MSA_VIMRHP_IMAGES", data_dir() / "images" / "vimrhp")


def clean_catalog_path() -> Path:
    """Catalog FPI sau làm sạch (4.385 SP) – sinh bằng 02_TuanDat/src/scripts/03_clean.py --out data/build."""
    return env_path("MSA_CLEAN_CATALOG", data_dir() / "build" / "catalog_clean.parquet")


def unified_index_dir(model: str | None = None) -> Path:
    """Index FAISS hợp nhất (FPI + ViMRHP) cho app; mặc định DINOv2-S."""
    m = model or os.environ.get("MSA_VISUAL_MODEL", "dinov2_s")
    return env_path("MSA_UNIFIED_INDEX", data_dir() / "indexes" / f"unified_{m}")


def results_dir() -> Path:
    """Kết quả đo của app (eval, latency, tối ưu)."""
    return env_path("MSA_RESULTS_DIR", PROJECT_ROOT / "results")


def extra_images_dir() -> Path:
    """Ảnh SP FPI bổ sung nhập từ thư mục ngoài (scripts/import_extra_images.py → data/images/extra/<product_id>.jpg)."""
    return env_path("MSA_EXTRA_IMAGES", data_dir() / "images" / "extra")


def fpi_raw_dir() -> Path:
    """Bản gốc FPI từ HuggingFace (parquet có id + metadata + ảnh 60×80) – để tra metadata ảnh bổ sung."""
    return env_path("MSA_FPI_RAW", shared_data().parent / "raw" / "fpi" / "data")


# image_path trong SQLite lưu tương đối, có tiền tố gốc → không có đường dẫn tuyệt đối trong DB
IMAGE_ROOTS = {"fpi": shared_data, "vimrhp": vimrhp_images_dir, "extra": extra_images_dir}


def resolve_image(image_path: str | None) -> Path | None:
    """'fpi:fpi_images/123.jpg' → <MSA_SHARED_DATA>/fpi_images/123.jpg; 'vimrhp:x.jpg' → <ảnh ViMRHP>/x.jpg."""
    if not image_path:
        return None
    root, _, rel = image_path.partition(":")
    if root not in IMAGE_ROOTS or not rel:
        return Path(image_path)
    return IMAGE_ROOTS[root]() / rel
