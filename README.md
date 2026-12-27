# STLab04 – API & REST API Testing: EduCanteen

Sinh viên: Lâm Quang Huy – MSSV: 22110074 – Lớp: 23TTH

## Chạy lại
Trên Google Colab: tải `22110074_LamQuangHuy_STLab04.ipynb` lên rồi chọn **Runtime → Run all**.
Notebook tự cài thư viện, tạo source (API bản v1), chạy test, sửa lỗi, chạy lại và chạy mutant.

## Cấu hình
Test đọc `API_BASE`, `STAFF_EMAIL/PASSWORD`, `SV1_…`, `SV2_…`, `SV3_…` từ biến môi trường.
Các tài khoản trong notebook và trong mã API là tài khoản mẫu của đề bài, chỉ dùng cho API chạy trong bộ nhớ, không phải mật khẩu thật.

## Kết quả
| Phiên bản | Test | PASS | FAIL | BLOCKED |
|---|---|---|---|---|
| v1 (`canteen_api_v1.py`) | 142 | 124 | 18 | 0 |
| v2 (`canteen_api.py`) | 142 | 142 | 0 | 0 |

8 defect (DEF-01 … DEF-08), 6/6 mutant bị phát hiện, traceability 12/12.

## Cấu trúc
- `conftest.py`, `schemas.py`, `test_dishes.py`, `test_staff.py`, `test_orders.py`: bộ test
- `api_server.py`, `test_report.py`: bật API và xuất report (giữ nguyên bản khung)
- `reports/v1`, `reports/v2`: Test Report; `reports/mutants.csv`, `reports/compare_v1_v2.csv`
