# 03 – Kiến trúc hệ thống

[← 02 Nghiệp vụ](02_PHAN_TICH_NGHIEP_VU.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [04 – Công nghệ](04_CONG_NGHE_SU_DUNG.md)

## 1. Kiến trúc tổng thể trong một câu

MSA là một **ứng dụng chạy trên một máy** (monolith). Giao diện Streamlit gọi thẳng các module Python trong package `src/msa/`, không qua mạng. Dữ liệu nằm trong file cục bộ: SQLite, ChromaDB, FAISS và các cache SQLite. Thành phần bên ngoài duy nhất được gọi lúc chạy là **Gemini API**.

Bên cạnh đó có một hệ thống demo cũ hơn: API FastAPI + giao diện Gradio, chạy độc lập, dùng catalog khác (xem mục 4).

## 2. Sơ đồ thành phần – App Streamlit (hệ thống chính)

```mermaid
flowchart TB
    subgraph UI["Giao diện – Streamlit (app/)"]
        P1[Cửa hàng<br/>views/shop.py]
        P2[Trợ lý chat<br/>views/chat.py]
        P3[Sản phẩm<br/>views/products.py]
        P4[Chi tiết & review<br/>views/product_detail.py]
        P5[Quản trị dữ liệu<br/>views/admin.py]
        R[resources.py<br/>nạp 1 lần / tiến trình]
    end
    subgraph CORE["Lõi nghiệp vụ – package src/msa/"]
        AG[agent/shop_agent.py<br/>ShopAgent]
        IR[agent/intent_clf.py<br/>IntentRouter: luật → LR → LLM]
        VS[search/visual.py<br/>VisualSearcher DINOv2-S]
        QA[rag/grounded.py<br/>GroundedQA + guard + CircuitBreaker]
        RR[rag/review_retriever.py<br/>BM25 + vector, RRF]
        PS[api/product_query.py<br/>PreciseSearcher]
        CP[api/compare.py<br/>compare_products]
        RS[store/review_service.py<br/>ReviewService CRUD]
        GW[llm_gateway.py<br/>LLMGateway cache/retry/limiter]
    end
    subgraph DATA["Lưu trữ cục bộ (data/, runtime/)"]
        DB[(SQLite<br/>data/msa.sqlite)]
        CH[(ChromaDB<br/>data/chroma)]
        FX[(FAISS index ảnh<br/>data/indexes/unified_dinov2_s)]
        IMG[/Ảnh SP<br/>data/images + shared_data/]
        CA[(Cache SQLite<br/>runtime/cache)]
        LG[/Log JSONL<br/>logs/, runtime/logs/]
    end
    GEM[[Gemini API<br/>generativelanguage.googleapis.com]]

    P1 & P3 --> DB
    P2 --> AG
    P4 --> RS & QA
    P5 --> RS
    R -.khởi tạo.-> AG & QA & RS & VS & GW
    AG --> IR & VS & QA & PS & CP
    IR -.khi không chắc.-> GW
    QA --> RR --> CH & DB
    QA --> GW --> GEM
    GW --> CA
    RS --> DB & CH
    RS -.xoá cache SP.-> CA
    VS --> FX & IMG
    AG --> LG
    RS --> LG
```

Bằng chứng: `app/main.py` (5 trang), `app/resources.py` (các hàm `get_*`), `src/msa/agent/shop_agent.py` (`build_agent`), `src/msa/rag/review_retriever.py`, `src/msa/store/review_service.py`.

## 3. Phân tầng

| Tầng | Vai trò | Thành phần | Ghi chú |
|---|---|---|---|
| **Frontend** | Hiển thị, nhận thao tác | Streamlit `app/views/*.py`, `app/ui_common.py` | Render phía server (Python). Không có HTML/JS tự viết |
| **Điều phối (Agent)** | Hiểu ý định, gọi đúng công cụ, gắn nhãn nguồn | `ShopAgent`, `IntentRouter`, `session_memory` | Bộ nhớ phiên nằm trong `st.session_state` |
| **Công cụ (Tools)** | Thực thi nghiệp vụ | Visual search, RAG, tìm chữ, so sánh, Gemini | Đều là hàm Python gọi trực tiếp |
| **Dịch vụ dữ liệu** | Ghi/đọc nhất quán | `ReviewService`, `store/catalog.py`, `store/db.py` | Một khoá `threading.Lock` cho mọi thao tác ghi review |
| **Lưu trữ** | Bền vững | SQLite (WAL), Chroma persistent, FAISS (chỉ đọc), cache SQLite | File cục bộ, không có server CSDL |
| **Tích hợp ngoài** | Sinh văn bản | `LLMGateway` → Gemini REST | Có cache, retry, giới hạn tốc độ, che key trong log |

## 4. Hai hệ thống song song

```mermaid
flowchart LR
    subgraph NEW["Hệ thống chính – CHAY_WEB.bat"]
        S[Streamlit :8501] --> PK[src/msa trong cùng tiến trình]
        PK --> SQ[(SQLite + Chroma + FAISS hợp nhất<br/>5.078 SP, 9.317 review)]
    end
    subgraph OLD["Demo cũ – CHAY_DU_AN.bat"]
        GR[Gradio :7860<br/>02_TuanDat/app/app.py] -- HTTP JSON --> API[FastAPI :8000<br/>src/msa/api/main.py]
        API --> PQ[(Catalog parquet 4.593 SP FPI<br/>+ kho RAG của Chiến<br/>+ index 04_Khoa/indexes/dinov2_s)]
    end
    PK -. dùng chung code .- API
```

| Tiêu chí | Streamlit (chính) | FastAPI + Gradio (cũ) |
|---|---|---|
| Nguồn catalog | SQLite (`build_catalog.py`) | parquet `MSA_CATALOG` / `shared_data` (`src/msa/api/main.py` `State.catalog`) |
| Review CRUD | Có | Không |
| RAG | `GroundedQA` (review trong SQLite/Chroma) | `RAGPipeline` (kho chunk tĩnh `03_Chien/data/kb/chunks.jsonl`) |
| Router | `IntentRouter` (luật → LR → Gemini) | `Router` + `Agent` của Trung (luật) |
| Trang sức/phụ kiện mở rộng | Có | Không (catalog chỉ có FPI) |

Hệ quả: cùng một câu hỏi có thể cho **kết quả khác nhau** giữa hai giao diện. `results/TONG_HOP_KET_QUA_APP.md` mục 4e đã ghi nhận điều này. Khi demo, nên dùng app Streamlit.

## 5. Luồng xử lý chính – một lượt chat

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    participant UI as chat.py (Streamlit)
    participant A as ShopAgent.handle
    participant R as IntentRouter
    participant V as VisualSearcher
    participant Q as GroundedQA
    participant G as LLMGateway → Gemini
    K->>UI: nhập chữ / đính kèm ảnh
    UI->>A: handle(text, image, session)
    alt Có ảnh
        A->>V: search(ảnh, k=5)
        alt top1 < τ_v
            A-->>UI: "chưa thấy SP giống" (system)
        else Có câu hỏi và top1−top2 ≥ δ
            A->>Q: answer(câu hỏi, product_id top-1)
            Q->>G: prompt + 5 review (nếu mạch chưa mở)
            Q-->>A: câu trả lời đã guard + trích dẫn
        else Có câu hỏi nhưng chưa chắc
            A-->>UI: top-3 + chờ khách chọn
        else Chỉ ảnh
            A-->>UI: top-5 kèm độ giống (store)
        end
    else Chỉ có chữ
        A->>R: route(text, session)
        R-->>A: qa | search | compare | gemini_* | clarify
        A->>A: gọi công cụ tương ứng
    end
    A->>A: ghi logs/requests.jsonl
    A-->>UI: {route, label, answer, items, citations, latency_ms}
```

Bằng chứng: `src/msa/agent/shop_agent.py` các hàm `handle`, `_image`, `_text`, `choose`.

## 6. Các khía cạnh kiến trúc theo yêu cầu

| Khía cạnh | Thực tế trong dự án | Bằng chứng |
|---|---|---|
| **Frontend** | Streamlit 1.67.0, 5 trang, `st.navigation`; Gradio cho demo cũ | `app/main.py`, `02_TuanDat/app/app.py`, `requirements.txt` |
| **Backend** | Streamlit: không có backend tách rời, logic chạy trong tiến trình Streamlit. Demo cũ: FastAPI 0.162.0 + uvicorn | `app/resources.py`, `src/msa/api/main.py` |
| **Database** | SQLite (WAL, khoá ngoại bật) + ChromaDB (cosine HNSW) + FAISS `IndexFlatIP` | `src/msa/store/db.py`, `src/msa/store/review_vectors.py`, `src/msa/search/visual.py` |
| **API** | FastAPI 7 endpoint (xem [08](08_TAI_LIEU_API.md)); app Streamlit **không** gọi API | `src/msa/api/main.py` |
| **Worker / hàng đợi** | **Chưa triển khai.** Không có Celery/RQ/cron. Việc nặng (dựng index, mã hoá review) chạy bằng script tay | Thư mục `scripts/` |
| **Authentication** | **Chưa triển khai** | Không có mã auth |
| **Storage** | File cục bộ trong `data/`, `runtime/`, `logs/`; ảnh tham chiếu bằng tiền tố `fpi:`, `vimrhp:`, `extra:` | `src/msa/paths.py` `resolve_image` |
| **Dịch vụ thứ ba** | Gemini API (lúc chạy); HuggingFace Hub (tải model khi dựng, `.bat` đặt `HF_HUB_OFFLINE=1` khi chạy); CDN ảnh Shopee (chỉ khi chạy `download_vimrhp_images.py`); Ollama (tuỳ chọn, đang tắt) | `src/msa/llm_gateway.py`, `CHAY_WEB.bat`, `scripts/download_vimrhp_images.py`, `src/msa/rag/ollama_llm.py` |
| **Deployment** | Chạy tay trên máy Windows bằng file `.bat`; tuỳ chọn mở cho mạng LAN (`CHAY_WEB.bat lan`). Không có Docker, CI/CD, server production | `CHAY_WEB.bat`, `CHAY_DU_AN.bat` |

## 7. Quyết định kiến trúc đáng chú ý

| Quyết định | Lý do (theo tài liệu dự án) | Đánh đổi |
|---|---|---|
| Ghi SQLite rồi Chroma **trong cùng một transaction**; lỗi thì rollback, nếu commit lỗi thì bù trừ vector | Giữ hai kho không lệch nhau | Không phải giao dịch phân tán thật. Nếu tiến trình chết đúng lúc giữa hai bước vẫn có thể lệch; có công cụ "Sửa lệch nhanh" để khắc phục |
| BM25 dựng **theo từng SP**, dựng lại khi review đổi | Rẻ (khoảng 22 review/SP), cập nhật tức thì | IDF chỉ tính trong 1 SP |
| Router nhiều tầng: luật → LogisticRegression → Gemini | Giảm từ 100 xuống 16,3 lời gọi Gemini/100 tin | Luật phải bảo trì bằng regex |
| Guard sau sinh bằng code | Không tin LLM tự trích dẫn đúng | Có thể cắt mất ý đúng nếu LLM quên trích |
| DINOv2-S thay FashionCLIP trong app | RAM −560 MB, nạp nhanh hơn 21 s | Đo trên ảnh tổng hợp |
| Torch thay ONNX int8 | ONNX int8 chậm hơn và kém hơn trên máy đo | – |

Nguồn số: `results/opt/optimizations.md`, `results/TONG_HOP_KET_QUA_APP.md` mục 7.

---
[← 02 Nghiệp vụ](02_PHAN_TICH_NGHIEP_VU.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [04 – Công nghệ](04_CONG_NGHE_SU_DUNG.md)
