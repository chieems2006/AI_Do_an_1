# 00 – Mục lục và hướng dẫn đọc

> Bộ tài liệu tổng thể của dự án **MSA – AI Agent trợ lý mua sắm thời trang** (Đồ án 1).
> Ngày lập: **03/12/2026**. Phạm vi: thư mục `D:\Do_an_1\MSA\MSA_DoAn1_HoanChinh` (gọi tắt là **gốc dự án**) và kho git `D:\Do_an_1`.
> Mọi kết luận đều ghi kèm đường dẫn file làm bằng chứng. Chỗ nào chưa đủ căn cứ được ghi **CHUA XAC MINH**.

## 1. Danh sách tài liệu

| # | File | Nội dung | Dành cho |
|---|---|---|---|
| 00 | [00_MUC_LUC_VA_HUONG_DAN.md](00_MUC_LUC_VA_HUONG_DAN.md) | Mục lục, cách đọc, quy ước | Mọi người |
| 01 | [01_TONG_QUAN_DU_AN.md](01_TONG_QUAN_DU_AN.md) | Ý tưởng, mục tiêu, sản phẩm, trạng thái | Chủ dự án, giảng viên |
| 02 | [02_PHAN_TICH_NGHIEP_VU.md](02_PHAN_TICH_NGHIEP_VU.md) | Người dùng, nghiệp vụ, quy tắc | Chủ dự án, BA |
| 03 | [03_KIEN_TRUC_HE_THONG.md](03_KIEN_TRUC_HE_THONG.md) | Kiến trúc, sơ đồ thành phần, luồng dữ liệu | Kỹ thuật |
| 04 | [04_CONG_NGHE_SU_DUNG.md](04_CONG_NGHE_SU_DUNG.md) | Ngôn ngữ, thư viện, phiên bản, vị trí dùng | Kỹ thuật |
| 05 | [05_HUONG_DAN_DOC_MA_NGUON.md](05_HUONG_DAN_DOC_MA_NGUON.md) | Cây thư mục, module, class, hàm | Lập trình viên |
| 06 | [06_TAI_LIEU_CO_SO_DU_LIEU.md](06_TAI_LIEU_CO_SO_DU_LIEU.md) | Bảng, trường, ràng buộc, ERD, kho vector | Kỹ thuật, chủ dự án |
| 07 | [07_CHUC_NANG_VA_LUONG_HOAT_DONG.md](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md) | Từng chức năng, luồng xử lý, lỗi | Mọi người |
| 08 | [08_TAI_LIEU_API.md](08_TAI_LIEU_API.md) | Endpoint FastAPI, request/response | Lập trình viên |
| 09 | [09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md) | Cài đặt, ENV, chạy, backup, log | Người vận hành |
| 10 | [10_BAO_MAT_VA_HIEU_NANG.md](10_BAO_MAT_VA_HIEU_NANG.md) | Bảo mật, rủi ro, số đo hiệu năng | Chủ dự án, kỹ thuật |
| 11 | [11_KIEM_THU_VA_CHAT_LUONG.md](11_KIEM_THU_VA_CHAT_LUONG.md) | Test, kết quả chạy lại, phạm vi chưa test | Kỹ thuật, QA |
| 12 | [12_KIEM_TOAN_KY_THUAT.md](12_KIEM_TOAN_KY_THUAT.md) | Điểm mạnh/yếu, nợ kỹ thuật, rủi ro | Chủ dự án |
| 13 | [13_LO_TRINH_PHAT_TRIEN.md](13_LO_TRINH_PHAT_TRIEN.md) | Việc còn lại, đề xuất theo ưu tiên | Chủ dự án |
| 14 | [14_CAM_NANG_CHO_CHU_DU_AN.md](14_CAM_NANG_CHO_CHU_DU_AN.md) | Quản lý, giám sát, sửa lỗi, thêm tính năng | Chủ dự án |
| 15 | [15_BANG_THUAT_NGU_ANH_VIET.md](15_BANG_THUAT_NGU_ANH_VIET.md) | Thuật ngữ Anh – Việt | Mọi người |

## 2. Thứ tự đọc đề xuất

Bạn không chuyên lập trình nên nên đọc theo thứ tự sau:

```mermaid
flowchart LR
    A[01 Tổng quan] --> B[02 Nghiệp vụ] --> C[07 Chức năng] --> D[14 Cẩm nang]
    D --> E[12 Kiểm toán] --> F[13 Lộ trình]
    F -.khi cần chi tiết.-> G[03 Kiến trúc / 06 CSDL / 09 Vận hành / 10 Bảo mật / 11 Kiểm thử]
    G -.khi làm việc với code.-> H[04 Công nghệ / 05 Đọc mã / 08 API]
    A -.gặp từ lạ.-> T[15 Thuật ngữ]
```

1. **Đọc trong 30 phút**: 01 → 02 → 07 (mục 1) → 12 (mục 1–2). Bạn sẽ biết hệ thống làm gì, làm tới đâu và rủi ro lớn nhất.
2. **Khi cần vận hành demo**: 09 → 14.
3. **Khi giao việc cho lập trình viên hoặc Claude Code**: 03 → 05 → 06 → 08 → 11.

## 3. Quy ước trong bộ tài liệu

| Ký hiệu | Nghĩa |
|---|---|
| **Đã hoàn thành** | Có code chạy được và có bằng chứng: test pass hoặc file kết quả đo |
| **Đang hoàn thiện** | Có code, nhưng còn thiếu một phần, chưa đo đủ hoặc chưa được người duyệt |
| **Chỉ có thiết kế** | Có trong tài liệu thiết kế, chưa có code tương ứng |
| **Chưa triển khai** | Không có code, không có thiết kế chi tiết |
| **CHUA XAC MINH** | Chưa đủ căn cứ trong code/dữ liệu để khẳng định |
| `đường/dẫn.py` | Đường dẫn tính từ gốc dự án `MSA/MSA_DoAn1_HoanChinh/` |
| [Thật–thật], [Thật–tổng hợp], [LLM chấm] | Nhãn loại số liệu của dự án, định nghĩa ở `00_Chung/THUAT_NGU.md` |

Số trong văn bản dùng dấu phẩy thập phân (0,914); trong file JSON/CSV của dự án dùng dấu chấm (0.914).

## 4. Phương pháp lập tài liệu (bằng chứng)

| Bước | Đã làm | Bằng chứng |
|---|---|---|
| Kiểm kê | Liệt kê toàn bộ cây thư mục, đọc `README.md`, `CLAUDE.md`, `requirements.txt`, `pytest.ini`, `.streamlit/config.toml`, 3 file `.bat`, `.gitignore` | Mục 1 tài liệu [05](05_HUONG_DAN_DOC_MA_NGUON.md) |
| Phân tích mã | Phân tích cú pháp (AST) **87 file Python** của `src/msa` (54), `app` (8), `scripts` (11), `eval` (14) – tổng 11.444 dòng; cộng 17 file test (2.074 dòng), đọc chi tiết các module lõi | [05](05_HUONG_DAN_DOC_MA_NGUON.md) |
| Cơ sở dữ liệu | Đọc `src/msa/store/db.py`, mở **bản sao** `data/msa.sqlite` (chỉ đọc) để đếm bảng/dòng | [06](06_TAI_LIEU_CO_SO_DU_LIEU.md) |
| Đối chiếu chức năng | Đọc 5 trang Streamlit `app/views/*.py`, FastAPI `src/msa/api/main.py`, Agent, RAG, CRUD | [07](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md), [08](08_TAI_LIEU_API.md) |
| Kiểm thử | **Chạy lại** bộ test gốc dự án trên một bản sao mã nguồn (không đụng dữ liệu thật): **150 passed, 10 skipped, 1 deselected** | [11](11_KIEM_THU_VA_CHAT_LUONG.md) |
| Git | `git log`, `git status` (chỉ đọc) | [12](12_KIEM_TOAN_KY_THUAT.md) |

**Không** sửa, xoá hay di chuyển file nào ngoài thư mục `docs/TAI_LIEU_TONG_THE/`. Không in giá trị API key (file `.env` chỉ đọc tên biến).

---
Tiếp theo: [01 – Tổng quan dự án](01_TONG_QUAN_DU_AN.md)
