# 13 – Lộ trình phát triển

[← 12 Kiểm toán](12_KIEM_TOAN_KY_THUAT.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [14 – Cẩm nang chủ dự án](14_CAM_NANG_CHO_CHU_DU_AN.md)

Lộ trình dưới đây là **đề xuất của người lập tài liệu**, sắp theo rủi ro ở [12](12_KIEM_TOAN_KY_THUAT.md) và các mục "CHƯA ĐO" ghi trong `results/TONG_HOP_KET_QUA_APP.md` mục 8. Kế hoạch chính thức của nhóm nằm trong `MSA_PLAN_v2.xlsx` (không có trong thư mục dự án, nên đối chiếu: **CHUA XAC MINH**).

## 1. Tổng quan theo giai đoạn

```mermaid
flowchart LR
    subgraph G0["Giai đoạn 0 – ngay hôm nay"]
        A1[Commit toàn bộ thay đổi 01/12]
        A2[Sao lưu data/ ra ổ khác]
        A3[Đổi API key Gemini]
    end
    subgraph G1["Giai đoạn 1 – trước khi bảo vệ"]
        B1[2 người chấm 50 câu RAG]
        B2[Chụp 80–100 ảnh ngoài đời, hiệu chỉnh lại τ_v, δ]
        B3[Duyệt nhãn eval_qa / eval_router ≥ 30%]
        B4[Ký QUYET_DINH_CAN_CHOT]
        B5[Cập nhật README: Python 3.11, kết quả test mới]
    end
    subgraph G2["Giai đoạn 2 – hoàn thiện sản phẩm"]
        C1[Đăng nhập đơn giản cho trang quản trị]
        C2[Nút khôi phục review đã xoá]
        C3[Script backup / restore]
        C4[Thống nhất 1 catalog cho API và app]
        C5[CI chạy pytest tự động]
    end
    subgraph G3["Giai đoạn 3 – mở rộng (tuỳ chọn)"]
        D1[Dữ liệu có giá/size/mô tả]
        D2[Migration CSDL có phiên bản]
        D3[Tách backend, nhiều người dùng]
    end
    G0 --> G1 --> G2 --> G3
```

## 2. Chi tiết hạng mục

| Mã | Việc | Lý do (bằng chứng) | Công sức ước lượng | Ai làm |
|---|---|---|---|---|
| A1 | `git add` + commit 40 mục đang chưa commit | R1 – [12](12_KIEM_TOAN_KY_THUAT.md) | 15 phút | Chủ dự án |
| A2 | Sao lưu `data/` (SQLite + Chroma + indexes cùng lúc) | R3 | 15 phút | Chủ dự án |
| A3 | Tạo key Gemini mới, xoá key cũ | Key từng được chia sẻ qua chat – [10](10_BAO_MAT_VA_HIEU_NANG.md) | 10 phút | Chủ dự án |
| B1 | Điền `results/rag/human_rating_50.csv` rồi chạy `eval/eval_rag.py agreement` | Faithfulness hiện chỉ do LLM chấm | 2–3 giờ (2 người) | Nhóm |
| B2 | Thu ảnh thật, chạy lại `eval/calibrate_visual_gate.py` | τ_v, δ đang hiệu chỉnh trên ảnh tổng hợp (`results/agent/visual_gate.json`) | 1 ngày | Khoa |
| B3 | 2 người duyệt nhãn ≥ 30% bộ eval (bản v1.1, không sửa file gốc) | `CLAUDE.md` (không sửa file eval gốc) | 1 ngày | Chiến, Trung |
| B4 | Họp ký mục A–F, G1–G7 | `00_Chung/QUYET_DINH_CAN_CHOT.md` | 1 buổi | Cả nhóm |
| B5 | Sửa README (phiên bản Python, kết quả test, hai giao diện) | D4 | 30 phút | Bất kỳ |
| B6 | Đo 30 lượt Gemini thật mỗi luồng, chia ra nhiều ngày | CHƯA ĐO do quota | Rải 2–3 ngày | Hoàng |
| C1 | Mật khẩu cho trang Quản trị và các nút sửa/xoá (vd `st.secrets` + form) | R2 | 0,5–1 ngày | Lập trình viên |
| C2 | `ReviewService.restore_review` + nút khôi phục | D7 | 0,5 ngày | Lập trình viên |
| C3 | `scripts/backup_data.py` / `restore_data.py` + kiểm `check_consistency` | R3 | 0,5 ngày | Lập trình viên |
| C4 | API đọc catalog từ SQLite, hoặc ghi rõ API là "legacy" | D1 | 1–2 ngày | Lập trình viên |
| C5 | GitHub Actions chạy `pytest -q` với `MSA_LLM_MOCK=1` | D8 | 0,5 ngày | Lập trình viên |
| C6 | Làm mới catalog Agent khi DB đổi | D6 | 0,5 ngày | Lập trình viên |
| D1–D3 | Mở rộng dữ liệu và kiến trúc | [12](12_KIEM_TOAN_KY_THUAT.md) mục 6 | Nhiều tuần | – |

Công sức là **ước lượng** để tham khảo, không phải số đo.

## 3. Việc không nên làm trước khi bảo vệ

- Không chạy `scripts/build_catalog.py --force` trên DB đang dùng.
- Không sửa file eval gốc (`eval_qa.jsonl`, `eval_router.jsonl`, `eval_visual.csv`). Muốn thay đổi thì tạo bản v1.1 (`CLAUDE.md`).
- Không đổi model ảnh/embedding mà không dựng lại index và đo lại.

---
[← 12 Kiểm toán](12_KIEM_TOAN_KY_THUAT.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [14 – Cẩm nang chủ dự án](14_CAM_NANG_CHO_CHU_DU_AN.md)
