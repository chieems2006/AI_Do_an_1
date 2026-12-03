# CLAUDE.md – Đồ án 1: AI Agent trợ lý mua sắm thời trang (MSA)

Nhóm 5 người, kế hoạch 05/11 – 25/11/2026. Tài liệu viết **tiếng Việt có dấu**; thuật ngữ chuyên môn giữ tiếng Anh (Recall@K, FAISS…).
Đọc trước khi sửa gì: `README.md` → `BAO_CAO_TONG_HOP.md` → `00_Chung/00_THIET_KE_CHUNG.md` (hợp đồng chung) → `00_Chung/QUYET_DINH_CAN_CHOT.md` (quyết định A–F, G1–G7 **chưa ký**).

## Kiến trúc
Code chạy hệ thống nằm trong **một package duy nhất `src/msa/`** (ghép 12/11/2026 theo dòng `# repo:` đầu mỗi file).
Agent có 5 luồng; một router (`src/msa/agent/router.py`) chọn `route` trong 7 giá trị: `visual|qa|search|compare|gemini_chitchat|gemini_ood|clarify`.
1. **visual**: `msa.search.visual.VisualSearcher` (Khoa) + FAISS. API nạp index DINOv2-S (`04_Khoa/indexes/dinov2_s`, đề xuất mục E – chưa ký), τ_v từ `04_Khoa/results/tau_v_analysis.json` (quy tắc mục C).
2. **qa**: `msa.rag.pipeline.RAGPipeline` (Chiến) trên review ViMRHP, hybrid BM25 + e5-small (RRF), τ_r = 0. Phải có trích nguồn và phải từ chối khi thiếu dữ kiện.
3. **search**: tìm bằng văn bản, có lọc metadata.
4. **compare**: so sánh 2–3 SP. Bảng thuộc tính lấy từ dữ liệu, LLM chỉ diễn giải.
5. **gemini_chitchat / gemini_ood**: `Agent` (Trung) gọi Gemini qua `msa.llm_gateway.LLMGateway` (Hoàng) – cache SQLite, xử lý 429, chế độ `MSA_LLM_MOCK=1`.

Ghép nối ở `src/msa/api/main.py` (`State`): /search/image → VisualSearcher, /qa → RAGPipeline, /chat → Router + Agent (công cụ = 4 luồng nội bộ, bộ nhớ phiên theo `session_id`). Đường dẫn tới tài nguyên của thành viên tập trung ở `src/msa/paths.py`.

Mọi response theo cùng một schema (`00_THIET_KE_CHUNG.md` §5.2):
`{route, confidence, source, answer, items[], citations[], latency_ms, request_id}`, trong đó `source ∈ internal|gemini|cache|fallback`.
Schema sản phẩm (§5.1) và tên hàm gọi chéo (§5.3) là **hợp đồng** giữa 5 người: không đổi tên trường hay chữ ký hàm nếu chưa cập nhật tài liệu đó.

| Folder | Chủ | Nội dung chính |
|---|---|---|
| `src/msa/` | chung | package chạy hệ thống: `agent/` (Trung), `rag/` (Chiến), `search/`, `embed/` (Khoa), `api/`, `llm_gateway.py`, `data/`, `eval/` |
| `tests/integration/` | chung | test tích hợp 5 luồng, Gemini mock; `test_realdata.py` cần index + shared_data thật |
| `00_Chung/` | chung | thiết kế chung, thuật ngữ, quyết định cần chốt, `kiem_dinh/check_numbers.py`, `prep_shared_data.py` |
| `01_Trung/` | nhóm trưởng | schema, taxonomy (`msa.data.taxonomy`), router + nhánh Gemini, Bảng F chấm điểm |
| `02_TuanDat/` | Tuấn Đạt | làm sạch (`src/scripts/03_clean.py`), benchmark LLM, UI Gradio (`app/app.py`) |
| `03_Chien/` | Chiến | dữ liệu tiếng Việt, `eval/eval_qa.jsonl`, `eval/eval_router.jsonl`, RAG, `prompts/gemini_fallback.md` |
| `04_Khoa/` | Khoa | EDA, `eval/eval_visual.csv`, benchmark 5 model ảnh, `build_index.py`, cải tiến visual |
| `05_Hoang/` | Hoàng | `repo_skeleton/` (requirements, check_env), `metrics.py`, API FastAPI, `llm_gateway.py` |

Mỗi folder thành viên gồm `README.md` (bảng truy vết US → file → trạng thái), `docs/`, `scripts/` hoặc `src/scripts/`, `tests/`, `results/` (chứa số đo thật). Test và script của thành viên import `msa` từ `../src` (`pytest.ini` có `pythonpath = ... ../src`); luôn chạy pytest từ bên trong folder đó. `src/` của thành viên chỉ còn client Gemini cũ (`msa_trung`, `msa_td`, `msa_chien`) dành cho các script đo đã sinh số liệu báo cáo – **code hệ thống mới không được dùng chúng**.

## Môi trường (máy Windows này)
- Venv: `.venv/` (Python 3.11.9) ở thư mục này, chạy bằng `.venv/Scripts/python.exe`.
- Torch `2.15.0+cu132` chạy được trên RTX 4060 Laptop (`torch.cuda.is_available()` = True). Các script được viết cho CPU (`torch.set_num_threads(2)`); muốn dùng GPU thì phải chỉ định rõ.
- Khác với `requirements.txt` (bản ghim gốc trên Python 3.13):
  - `numpy==2.4.6` thay cho `2.5.3`, vì 2.5.x cần Python ≥ 3.12.
  - Cài thêm `jsonschema`, `requests`, `psutil`: code có import nhưng requirements chưa liệt kê.
- **Encoding trên Windows:** mọi chỗ đọc/ghi file text trong code đã có `encoding="utf-8"` (sửa ngày 12/11/2026), nên pytest và `check_env.py` chạy được mà không cần `PYTHONUTF8`. Một số script vẫn `print` tiếng Việt, và sẽ lỗi `UnicodeEncodeError` nếu chuyển hướng stdout ra file (`> logs/x.log`); khi đó cần đặt `PYTHONUTF8=1`.
- **Quy ước khi viết code mới:** luôn truyền `encoding="utf-8"` cho `open()`, `read_text()` và `write_text()` ở chế độ text.
- Dữ liệu nặng (ảnh, `.parquet`, `.npy`, FAISS, SQLite) **không có trong repo** (đã `.gitignore`). Trên máy này đã tái tạo (12/11/2026): `MSA_RAW_DIR=D:/DoAn1/data/raw`, `MSA_SHARED_DATA=D:/DoAn1/data/shared_data` (khai trong `.env`), index ở `04_Khoa/indexes/{dinov2_s,clip_b32}`; số đo build ở `04_Khoa/results/rebuild_2026-11-12_win/` (không ghi đè số gốc của Khoa).
- `.env` có cú pháp không hợp lệ với bash (giá trị trong `<...>`): **không `source .env`** (sẽ in key ra lỗi); chỉ đọc đúng biến cần bằng `sed`, ví dụ `export MSA_SHARED_DATA=$(tr -d '' < .env | sed -nE 's/^\s*MSA_SHARED_DATA\s*=\s*(.*\S)\s*$//p')`.
- `build_index.py` của Khoa ghi đè `04_Khoa/results/build_index_<model>.json`: khi build lại, chuyển file mới sang thư mục riêng và `git checkout` lại file gốc.

## Lệnh thường dùng
```bash
PY=$(pwd)/.venv/Scripts/python.exe

$PY 05_Hoang/repo_skeleton/scripts/check_env.py                    # kiểm môi trường
for d in 01_Trung 02_TuanDat 03_Chien 04_Khoa 05_Hoang; do (cd $d && $PY -m pytest -q); done
$PY -m pytest -q                                                    # test tích hợp 5 luồng (tests/integration)
$PY 00_Chung/kiem_dinh/check_numbers.py --strict                    # đối chiếu số trong tài liệu với file kết quả (12/11: 224/224 KHỚP); ghi đè doi_chieu_so_lieu.md
(cd 03_Chien && $PY -m pytest -q -m live)                           # test gọi Gemini thật – tốn quota, chỉ chạy khi được yêu cầu
(cd 02_TuanDat && MSA_UI_MOCK=1 $PY app/app.py)                     # UI giả lập → http://localhost:7860
$PY -m uvicorn msa.api.main:app --app-dir src --port 8000           # API thật (cần MSA_SHARED_DATA + index); GET /health xem backend
```
Kết quả pytest trên máy này (12/11/2026, sau khi hợp nhất `src/msa`, có `MSA_SHARED_DATA`; không đặt thì Trung/Chiến/tích hợp skip thêm test cần dữ liệu):

| Folder | Kết quả |
|---|---|
| Tích hợp (`tests/`) | 29 passed (chạy khi API không mở song song – 2 tiến trình cùng nạp torch có lúc làm `import torch` lỗi) |
| Trung | 53 passed, 1 skipped |
| Tuấn Đạt | 24 passed, 3 skipped |
| Chiến | 52 passed |
| Khoa | 32 passed |
| Hoàng | 78 passed |

Mọi test bị skip đều do thiếu file dữ liệu nặng hoặc là test `live`.

## App Streamlit (từ 30/11/2026) – catalog hợp nhất, review runtime
Làm theo 5 giai đoạn: (1) dữ liệu + SQLite + Chroma ✅, (2) CRUD + đồng bộ ✅, (3) RAG + guard ✅, (4) Router/Agent + UI ✅, (5) đánh giá + tối ưu ✅. **Mọi số của app: `results/TONG_HOP_KET_QUA_APP.md`.**
Chạy app: `.venv/Scripts/python.exe -m streamlit run app/main.py` → http://localhost:8501 (`.streamlit/config.toml`: chỉ localhost, tắt telemetry). Trang ở `app/views/`; tài nguyên nặng nạp 1 lần trong `app/resources.py` (`st.cache_resource`).

**CRUD review** – mọi ghi đi qua `msa.store.review_service.ReviewService` (không UPDATE bảng `reviews` trực tiếp, vì Chroma sẽ lệch):
mã hoá NGOÀI transaction → `BEGIN IMMEDIATE` → SQLite (+ `has_reviews`) → Chroma theo review_id → COMMIT. Chroma lỗi ⇒ ROLLBACK + `ReviewSyncError`; COMMIT lỗi sau khi Chroma đã ghi ⇒ bù trừ vector về bản chụp trước đó. Sau commit: dựng lại BM25 của SP (`bm25_cache.py`), xoá cache trả lời + cache LLM của SP (`answer_cache.py`, lưu `llm_key` của LLMGateway), gọi hook `on_change`. Review gốc ViMRHP chỉ xoá mềm, không sửa nội dung. Nhật ký: `runtime/logs/review_ops.jsonl`. Đo độ trễ: `scripts/bench_crud.py` (chạy trên bản sao `data/`).

**RAG grounded** – `msa.rag.grounded.GroundedQA` (prompt `03_Chien/prompts/rag_grounded_v2.md`, v1 giữ nguyên vì số cũ):
retrieve `msa.rag.review_retriever.ReviewHybridRetriever` (BM25 theo SP + Chroma lọc product_id, RRF k=60, top-5; embedder e5-small – chọn bằng `eval/eval_retrieval.py`) → Gemini qua LLMGateway (temperature 0, cache) → guard bằng code (bỏ câu không trích `[review_id]` thuộc các review đã đưa vào; 0 câu ⇒ "Hiện chưa có review nào nói về …"). Lỗi/429 ⇒ `CircuitBreaker` mở (PerDay 1 h, phút 60 s, lỗi khác 30 s) ⇒ chế độ trích xuất (2–3 câu review nguyên văn, không LLM). SP không review ⇒ thông báo hệ thống + gợi ý thêm review. Ollama (`msa.rag.ollama_llm`, `MSA_LOCAL_LLM`) **tắt** – đo ở `results/rag/bench_ollama.json` (CPU p50 ~10,9 s, 6,7% còn trích dẫn hợp lệ). Ollama tự dùng GPU nếu có → luôn truyền `num_gpu=0` khi đo cho máy đích.
Key Gemini trong `.env` có dạng `<...>`: đọc bằng `msa.paths.env_value("GEMINI_API_KEY")` (không ghi vào os.environ) rồi truyền `LLMGateway(api_key=...)`. Eval RAG: `eval/eval_retrieval.py` (so model), `eval/eval_retrieval_runtime.py` (đúng retriever của app), `eval/smoke_gemini_qa.py` (3 lời gọi thật).

**Agent** – `msa.agent.shop_agent.ShopAgent` (ghép bằng `build_agent`, dùng chung cho app/test/đo): chỉ ảnh → visual top-5; ảnh + câu hỏi → gắn SP khi top1 ≥ τ_v **và** top1−top2 ≥ δ (δ = 0,08 từ `results/agent/visual_gate.json`, `eval/calibrate_visual_gate.py`), không chắc → top-3 + `pending_question`, khách chọn rồi mới trả lời; chỉ text → `msa.agent.intent_clf.IntentRouter`: luật của Trung → TF-IDF char + LR (seed) → Gemini chỉ khi < τ_intent=0,6 (dùng chung `CircuitBreaker` với QA). Search/compare dùng lại `TextSearcher`/`compare_products` của Hoàng trên `catalog_frame()` (số review đọc sống từ SQLite); search dùng `msa.api.product_query.PreciseSearcher` (lọc cứng loại cụ thể ~28 loại + màu + giới tính, thiếu thì chỉ bổ sung SP cùng loại khác màu gắn `match="related"`; mỗi hit có `match_labels` để UI hiển thị thay cho `score` – score TF-IDF chỉ để xếp thứ tự, không hiển thị; cũng dùng ở `/chat` của API qua `State.precise`; đo ở `eval/eval_search_precision.py`; `TextSearcher.search(diversify=...)` mặc định tắt).
**Phạm vi (01/12/2026, QUYET_DINH mục B phương án 1):** trang sức / phụ kiện tóc / tất / khẩu trang = phụ kiện (`msa.store.scope`, áp trong `build_catalog.py` và `scripts/expand_scope.py`); router không còn coi chúng là `gemini_ood`.
**Cửa hàng** (`app/views/shop.py`, trang mặc định): SP của bảng `collections` (`scripts/tag_collection.py`, bộ `dataset_quan_ao_mu_giay`); trang chi tiết có thống kê sao bằng code + `GroundedQA.summarize` (tóm tắt khách quan, prompt `summary_*` trong `rag_grounded_v2.md`). Chạy: `CHAY_WEB.bat [lan] [mock]`. Mỗi response có `label` (store/gemini/system → 3 nhãn UI), `route`, `stage`, `latency_ms`; log `logs/requests.jsonl` (`MSA_REQUEST_LOG`; không ghi ảnh, session băm). Đánh giá router: `eval/eval_router.py [--llm]` (tuning 78 ≠ held-out 49). Router của Trung đã sửa 2 regex thiếu `` (`o to` khớp "có tốt", `tat` khớp "tất cả").

**Đánh giá + tối ưu (Giai đoạn 5)** – script trong `eval/`, kết quả trong `results/`:
```bash
$PY eval/eval_rag.py generate      # 280 câu, Gemini THEO LÔ (~6 lời gọi), guard như app → rag_eval_summary.json
$PY eval/eval_rag.py rescore       # chấm lại từ câu trả lời thô đã lưu (sau khi sửa guard) – không gọi LLM
$PY eval/eval_rag.py judge         # 50 câu, giám khảo gemini-3.5-flash [LLM chấm] (2 lời gọi)
$PY eval/eval_rag.py export        # results/rag/human_rating_50.csv cho 2 người chấm; sau đó: eval_rag.py agreement
$PY eval/eval_router.py --llm      # router: tuning 78 vs held-out 49 (+ tầng Gemini, 1 lời gọi lô/tập)
$PY eval/bench_latency.py --encoder torch --img-cache --tag final   # 6 luồng × 30 lượt, ghim 2 lõi, LLM giả
$PY eval/bench_visual_opt.py       # torch vs ONNX fp32/int8 vs FashionCLIP + cache hash ảnh (mỗi biến thể 1 tiến trình)
$PY eval/report_optimizations.py   # bảng Trước/Sau/Δ → results/opt/optimizations.md
$PY eval/measure_app_ram.py        # RAM server streamlit thật (Edge headless mở trang để nạp model)
```
Quota Gemini free tier = 20 lời gọi/ngày/MỖI model: mọi đánh giá dùng lô + cache `runtime/cache/llm_cache_eval.sqlite`; đếm lời gọi trong `runtime/logs/llm_calls.jsonl` trước khi chạy. Đo hiệu năng luôn ghim 2 lõi (`psutil.Process().cpu_affinity([0, 1])`) – máy dev có 16 CPU. ONNX int8 đã đo là chậm hơn + kém hơn trên máy này → mặc định torch (`MSA_VISUAL_ENCODER` để đổi). `log llm_calls.jsonl` chứa cả lượt đo cũ của thành viên → lọc theo `ts` khi thống kê.

| Thành phần | Vị trí |
|---|---|
| SQLite `products` + `reviews` (+ `meta`) | `src/msa/store/db.py` → `data/msa.sqlite` |
| Vector review (Chroma, 1 review = 1 vector, id = review_id, collection `reviews__<model>`) | `src/msa/store/review_vectors.py` → `data/chroma/` |
| Index ảnh hợp nhất FPI + ViMRHP (FAISS Flat, chỉ đọc) | `scripts/build_unified_index.py` → `data/indexes/unified_dinov2_s/` |
| Script dựng dữ liệu, kiểm SQLite ⇄ Chroma | `scripts/` |
| Test của app | `tests/app/` (chạy cùng `python -m pytest -q` ở thư mục này) |
| Số đo của app | `results/` (gốc dự án) |

Dựng dữ liệu (theo thứ tự; `data/` không commit; đường dẫn lấy từ `MSA_*` trong `.env` qua `msa.paths.load_env_paths()`, hàm này không bao giờ đọc key):
```bash
$PY 02_TuanDat/src/scripts/03_clean.py --out data/build   # 4.385 SP FPI (không ghi đè results/ của Đạt)
$PY scripts/download_vimrhp_images.py                      # 428 ảnh → data/images/vimrhp/
$PY scripts/build_catalog.py [--force]                     # SQLite; --force XOÁ review người dùng
$PY scripts/import_extra_images.py --src <thư mục>          # tuỳ chọn: SP FPI bổ sung từ thư mục ảnh {ao,quan,giay,mu} (đã nhập 265 SP từ dataset_quan_ao_mu_giay)
$PY scripts/build_unified_index.py --model dinov2_s        # dùng lại vector FPI của Khoa, chỉ mã hoá 428 ảnh mới (sau nhập bổ sung: --reuse-from data/indexes/unified_dinov2_s)
$PY scripts/build_review_vectors.py --model e5_small       # ~6 phút trên 2 luồng
$PY scripts/check_consistency.py                           # exit 0 nếu số review active = số vector
```
Quy ước: `image_path` trong DB có dạng `fpi:<rel>` / `vimrhp:<rel>` / `extra:<product_id>.jpg` (ảnh bổ sung, `MSA_EXTRA_IMAGES`; metadata tra từ FPI gốc `MSA_FPI_RAW`) (giải bằng `msa.paths.resolve_image`), không lưu đường dẫn tuyệt đối. Review ViMRHP: `author_name = "Khách hàng Shopee (ẩn danh)"` (dataset không có tên người review); review do nhóm thêm thì bắt buộc nhập tên (CHECK trong schema). Biến môi trường mới: `MSA_DATA_DIR`, `MSA_DB_PATH`, `MSA_CHROMA_DIR`, `MSA_VIMRHP_IMAGES`, `MSA_CLEAN_CATALOG`, `MSA_UNIFIED_INDEX`, `MSA_VISUAL_MODEL`, `MSA_REVIEW_EMBEDDER`, `MSA_RESULTS_DIR`, `MSA_EXTRA_IMAGES`, `MSA_FPI_RAW`, `MSA_EXTRA_SRC`. Thư viện ghim ở `requirements.txt` (gốc dự án).

## Quy ước BẮT BUỘC
- **Không commit `.env`** hay bất kỳ key nào. Key Gemini đặt qua `GEMINI_API_KEY` hoặc `MSA_ENV_FILE`/`MSA_GEMINI_KEY_FILE`. Không in key ra màn hình, không ghi key vào log, kết quả, README hay test.
- **Không bịa số liệu.** Số nào chưa đo thì ghi `CHƯA ĐO`, kèm lệnh/script sẽ sinh ra số đó. Thông tin công khai mà không chắc chắn (giá API, license, tên model) thì gắn nhãn `[cần xác minh]`.
- **Mọi số đo phải có file kết quả** (JSON/CSV/MD trong `results/`), kèm lệnh tái lập và cấu hình (model, seed, phiên bản dữ liệu). Mỗi bảng phải ghi nhãn loại số liệu theo `00_Chung/THUAT_NGU.md`: [Thật–thật], [Thật–tổng hợp], [LLM chấm], [Tác nhân kiểm], [Chưa người duyệt], CHƯA ĐO. Không ghi "người duyệt" khi chưa có người thật duyệt.
- Không sửa file eval gốc (`eval_qa.jsonl`, `eval_router.jsonl`, `eval_visual.csv`), vì số đã báo cáo được tính trên các file đó. Muốn thay đổi thì tạo bản mới (v1.1).
- Không hard-code ngưỡng: `τ_v` đi theo model – API đọc từ `04_Khoa/results/tau_v_analysis.json` (quy tắc `b_max_ood_val+0.01`), dự phòng `indexes/<model>/config.json`.
- **Một client Gemini duy nhất**: code trong `src/msa` chỉ gọi Gemini qua `LLMGateway` (`tests/integration/test_package.py` kiểm điều này). Module mới đặt đúng vị trí ghi ở dòng `# repo:` đầu file.
- Gemini: chỉ gửi text, không gửi ảnh; không nêu giá/size/tồn kho nếu DB không có; câu trả lời từ Gemini phải mang `source="gemini"` để UI hiện nhãn. Test gọi Gemini thật phải gắn `@pytest.mark.live`. Free tier chỉ có 5 request/phút và 20 request/ngày/model.
- Văn bản dùng dấu phẩy thập phân (0,846), còn JSON/CSV dùng dấu chấm (0.846).
