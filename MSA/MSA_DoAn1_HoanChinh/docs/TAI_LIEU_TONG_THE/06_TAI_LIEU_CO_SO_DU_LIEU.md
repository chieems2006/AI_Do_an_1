# 06 – Tài liệu cơ sở dữ liệu

[← 05 Đọc mã nguồn](05_HUONG_DAN_DOC_MA_NGUON.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [07 – Chức năng](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md)

## 1. Tổng quan các kho dữ liệu

Hệ thống lưu dữ liệu ở **5 nơi**, đều là file trên máy (không có server cơ sở dữ liệu):

| Kho | File/thư mục | Công nghệ | Nội dung | Ai ghi |
|---|---|---|---|---|
| **CSDL chính** | `data/msa.sqlite` (+ `-wal`, `-shm`) | SQLite, chế độ WAL | Sản phẩm, review, meta, bộ sưu tập | `scripts/build_catalog.py`, `ReviewService`, `import_extra_images.py`, `expand_scope.py`, `tag_collection.py` |
| **Vector review** | `data/chroma/` (collection `reviews__e5_small`) | ChromaDB persistent, khoảng cách cosine (HNSW) | 1 vector/review chưa xoá, `id = review_id` | `ReviewService`, `scripts/build_review_vectors.py` |
| **Index ảnh** | `data/indexes/unified_dinov2_s/` | FAISS `IndexFlatIP` + numpy + parquet | 5.078 vector ảnh 384 chiều + metadata | `scripts/build_unified_index.py` (chỉ đọc khi chạy app) |
| **Cache** | `runtime/cache/answer_cache.sqlite`, `llm_cache.sqlite`, `llm_cache_eval.sqlite` | SQLite | Câu trả lời đã tính, phản hồi Gemini đã gọi | `AnswerCache`, `LLMGateway` |
| **Nhật ký** | `logs/requests.jsonl`, `runtime/logs/review_ops.jsonl`, `runtime/logs/llm_calls.jsonl` | JSON Lines | Lượt chat, thao tác review, lời gọi Gemini | `ShopAgent._log`, `ReviewService._log`, `LLMGateway._log` |

Bằng chứng: `src/msa/store/db.py`, `src/msa/store/review_vectors.py`, `scripts/build_unified_index.py`, `src/msa/store/answer_cache.py`, `src/msa/llm_gateway.py`; liệt kê thư mục `data/`, `runtime/` ngày 03/12/2026.

## 2. Sơ đồ quan hệ (ERD) – SQLite `data/msa.sqlite`

```mermaid
erDiagram
    products ||--o{ reviews : "có"
    products ||--o{ collections : "thuộc"
    products {
        TEXT product_id PK
        TEXT source "fpi | vimrhp"
        TEXT title
        TEXT product_type
        TEXT sub_category
        TEXT color
        TEXT gender
        TEXT image_path "fpi:… | vimrhp:… | extra:…"
        INTEGER has_reviews "0/1"
        INTEGER in_scope "0/1"
        TEXT brand
        TEXT source_url
        TEXT image_url
        TEXT vimrhp_subcategory
    }
    reviews {
        TEXT review_id PK
        TEXT product_id FK
        TEXT author_name "bắt buộc, không rỗng"
        INTEGER rating "1–5"
        TEXT text "bắt buộc, không rỗng"
        TEXT created_at
        TEXT updated_at
        TEXT source "vimrhp | user"
        INTEGER is_deleted "0/1"
        TEXT detail_rating
        INTEGER helpfulness
    }
    collections {
        TEXT name PK
        TEXT product_id PK,FK
        TEXT folder
        TEXT file
    }
    meta {
        TEXT key PK
        TEXT value
    }
```

## 3. Chi tiết từng bảng

### 3.1 `products` – sản phẩm (5.078 dòng)

| Trường | Kiểu | Ràng buộc | Ý nghĩa / ví dụ thật |
|---|---|---|---|
| `product_id` | TEXT | **Khoá chính** | `fpi_36065`, `shopee_25069997593` |
| `source` | TEXT | NOT NULL, `CHECK (source IN ('fpi','vimrhp'))` | Nguồn dữ liệu. SP nhập bổ sung vẫn mang `fpi` |
| `title` | TEXT | NOT NULL | "OTLS Unisex Beige Backpack" |
| `product_type` | TEXT | NOT NULL | `footwear`, `clothing`, `headwear`, `accessory`, `out_of_scope` |
| `sub_category` | TEXT | – | `bag`, `belt`, `sneaker`, `heel_flat`… |
| `color` | TEXT | – | `beige`, `black`, `unknown`, `multi` |
| `gender` | TEXT | – | `Men`, `Women`, `Unisex`… |
| `image_path` | TEXT | – | Đường dẫn tương đối có tiền tố: `fpi:fpi_images/36065.jpg`, `vimrhp:shopee_….jpg`, `extra:<id>.jpg`. Giải bằng `msa.paths.resolve_image` |
| `has_reviews` | INTEGER | NOT NULL, mặc định 0 | 1 nếu còn ≥ 1 review chưa xoá; cập nhật trong cùng giao dịch với thao tác review |
| `in_scope` | INTEGER | NOT NULL, mặc định 1 | 0 = ngoài phạm vi kinh doanh (hiện 14 SP Shopee) |
| `brand`, `source_url`, `image_url`, `vimrhp_subcategory` | TEXT | – | Thương hiệu (FPI), link Shopee, link ảnh gốc, nhóm con gốc ViMRHP (`PhuKienNu`…) |

Phân bố thực tế: `fpi` 4.650 (in_scope=1, has_reviews=0), `vimrhp` 428 (414 in_scope=1, 14 in_scope=0; cả 428 has_reviews=1). Theo nhóm: clothing 2.350, footwear 1.659, accessory 765, headwear 290, out_of_scope 14. Theo tiền tố ảnh: `fpi:` 4.385, `extra:` 265, `vimrhp:` 428.

### 3.2 `reviews` – đánh giá (9.317 dòng)

| Trường | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| `review_id` | TEXT | **Khoá chính** | ViMRHP: mã số gốc (vd `13596039315`); người dùng: `u_<12 ký tự hex>` |
| `product_id` | TEXT | NOT NULL, **khoá ngoại** → `products.product_id` | SP được review |
| `author_name` | TEXT | NOT NULL, `CHECK (length(trim(author_name)) > 0)` | Review ViMRHP: "Khách hàng Shopee (ẩn danh)" |
| `rating` | INTEGER | NOT NULL, `CHECK (rating BETWEEN 1 AND 5)` | Số sao |
| `text` | TEXT | NOT NULL, `CHECK (length(trim(text)) > 0)` | Nội dung |
| `created_at`, `updated_at` | TEXT | NOT NULL | Thời điểm ISO 8601 |
| `source` | TEXT | NOT NULL, `CHECK (source IN ('vimrhp','user'))` | Nguồn |
| `is_deleted` | INTEGER | NOT NULL, mặc định 0, `CHECK (is_deleted IN (0,1))` | Xoá mềm |
| `detail_rating` | TEXT | – | Điểm chi tiết gốc, vd "product_quality: 5 / seller_service: 5 / delivery_service: 5" |
| `helpfulness` | INTEGER | – | Điểm hữu ích gốc của ViMRHP |

Thực tế 03/12/2026: 9.317 review nguồn `vimrhp`, `is_deleted=0`. **Chưa có** review nguồn `user` trong DB đang dùng.

### 3.3 `collections` – bộ sưu tập cho trang Cửa hàng (400 dòng)

Khoá chính ghép `(name, product_id)`; `product_id` là khoá ngoại tới `products`. Hiện có 1 bộ `dataset_quan_ao_mu_giay` gồm 400 SP. Ghi bởi `scripts/tag_collection.py` qua `db.set_collection` (xoá cũ rồi chèn lại).

### 3.4 `meta` – thông tin phiên bản dữ liệu (4 dòng)

| key | Giá trị thực tế (rút gọn) |
|---|---|
| `data_version` | `shared_data v1 (prep_shared_data.py seed 42) + catalog_clean (03_clean.py) + ViMRHP images` |
| `built_at` | `2026-11-29T17:40:53+00:00` |
| `extra_import` | `{"src_name": "dataset_quan_ao_mu_giay", "n_added": 265, "at": "2026-11-30T15:46:39+00:00"}` |
| `scope_expansion` | `{"n": 53, "at": "2026-12-01T05:21:30+00:00"}` |

## 4. Index và ràng buộc

| Đối tượng | Định nghĩa | Phục vụ |
|---|---|---|
| `ix_products_filter` | `products (source, product_type, sub_category, color)` | Lọc danh sách SP |
| `ix_reviews_product` | `reviews (product_id, is_deleted)` | Lấy review active của 1 SP |
| Khoá ngoại | `reviews.product_id`, `collections.product_id` → `products` | Bật bằng `PRAGMA foreign_keys = ON` trong `db.connect` |
| CHECK | 6 ràng buộc ở trên (source × 2, author_name, rating, text, is_deleted) | Chặn dữ liệu sai ngay ở CSDL, kể cả khi bỏ qua tầng Python |

## 5. Kho vector và cache

### 5.1 ChromaDB – `reviews__e5_small`
- Mỗi bản ghi gồm `id` = `review_id`; `document` = nội dung review đã chuẩn hoá (`review_doc`); `metadata` = `{product_id, rating, source, author_name}` (`review_meta`); `embedding` 384 chiều từ `multilingual-e5-small`.
- Số vector đếm trực tiếp: **9.317**, bằng số review active trong SQLite. Kiểm bằng `scripts/check_consistency.py` hoặc trang *Quản trị dữ liệu*.
- Đổi model embedding sẽ tạo collection mới `reviews__<model>`, không trộn vector cũ (`review_vectors.py` docstring).

### 5.2 FAISS – `data/indexes/unified_dinov2_s/`
| File | Nội dung |
|---|---|
| `index.faiss` | `IndexFlatIP`, 5.078 vector, 384 chiều |
| `embeddings.npy` | Ma trận vector (dùng khi nạp) |
| `meta.parquet` | product_id, product_type, sub_category, title, ảnh |
| `config.json` | `model=dinov2_s`, `tau_v=0.5923` (quy tắc `b_max_ood_val+0.01`), `by_source: fpi 4650, vimrhp 428` |

`config.json` tự ghi chú: "τ_v hiệu chỉnh trên OOD là ảnh studio FPI; ảnh Shopee chưa có trong tập hiệu chỉnh".

### 5.3 Cache SQLite
| File | Bảng | Khoá | Xoá khi |
|---|---|---|---|
| `runtime/cache/answer_cache.sqlite` | `answers(product_id, qnorm, variant, payload, llm_key, created_at, hits)` | `(product_id, qnorm, variant)` | Review của SP thay đổi (`invalidate_product`), hoặc "Đồng bộ lại toàn bộ" |
| `runtime/cache/llm_cache.sqlite` | `llm_cache(key, model, value, created_at, hits)` | `key` = băm (model, system, prompt, tham số) | Bản ghi gắn với SP bị xoá theo `llm_key` khi review SP đổi |
| `runtime/cache/llm_cache_eval.sqlite` | như trên | – | Dùng riêng cho script đánh giá |

## 6. Migrations (thay đổi cấu trúc CSDL)

**Dự án không có hệ thống migration** (không có Alembic, không có thư mục `migrations/`, không có câu `ALTER TABLE` trong code).

| Cơ chế thực tế | Mô tả | Rủi ro |
|---|---|---|
| `CREATE TABLE IF NOT EXISTS` trong `db.SCHEMA` | Chạy mỗi lần `db.connect`; chỉ tạo bảng nếu chưa có | Thêm cột mới vào `SCHEMA` **sẽ không** tự thêm vào DB cũ |
| Dựng lại toàn bộ | `scripts/build_catalog.py --force` | **Mất mọi review người dùng** |
| "Migration dữ liệu" bằng script | `scripts/expand_scope.py` (đổi phạm vi), `scripts/import_extra_images.py` (thêm SP), `scripts/tag_collection.py` | Ghi trực tiếp; có bản sao lưu thủ công trong `data/backup/` |

Bản sao lưu đang có trong `data/backup/`: `msa_before_extra_import.sqlite` (30/11), `msa_before_scope_expansion.sqlite` (01/12), `unified_dinov2_s_before_extra/`. **Không tìm thấy** code tự động tạo các file này, nên khả năng cao chúng được sao chép tay (**CHUA XAC MINH** cách tạo).

Cách thêm cột an toàn: xem [14](14_CAM_NANG_CHO_CHU_DU_AN.md) mục 5.

## 7. Chất lượng dữ liệu cần biết

| Quan sát | Ví dụ | Nguồn |
|---|---|---|
| Giới tính SP Shopee suy từ nhóm con gốc, có thể sai | `shopee_25069997593` "Thắt lưng nam…" mang `gender = Women` (nhóm gốc `PhuKienNu`) | Truy vấn bản sao DB |
| SP FPI không có giá/size/mô tả | `price`, `sizes` luôn rỗng trong `catalog_frame` | `src/msa/agent/shop_agent.py` |
| Metadata FPI có nhiễu | "Rocia Women Black Flats" gắn nhãn Heels | `results/TONG_HOP_KET_QUA_APP.md` mục 4c |
| Ảnh FPI 60×80 px | Lệch miền với ảnh độ phân giải cao | như trên, mục 1b |

---
[← 05 Đọc mã nguồn](05_HUONG_DAN_DOC_MA_NGUON.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [07 – Chức năng](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md)
