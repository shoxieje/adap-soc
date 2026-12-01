# Kiểm chứng kho luật với nguồn chính thức

Chạy lúc 2026-11-30T18:10:21+00:00 (UTC) bằng `eval/legal/verify_legal_sources.py`: tải lại từng văn bản của `data/manifests/legal-corpus-v1.json`, so sha256, tách lại bằng chính bộ tách của `backend/scripts/legal/ingest_legal_texts.py` và so nguyên văn từng điều (tiêu đề, nội dung, ngày hiệu lực).

Phép kiểm này cho thấy tệp nguồn đúng là tệp đã nạp và kho luật đúng là kết quả của bộ tách hôm nay. Nó không chứng minh bộ tách chia điều, khoản đúng; việc đó cần đối chiếu bằng mắt với văn bản chính thức.

## Văn bản

| doc_id | số hiệu | sha256 trong kho luật | sha256 tải lại | kết quả |
| --- | --- | --- | --- | --- |
| LPCRT_2022 | 14/2022/QH15 | `b35eb256ff84…` | `b35eb256ff84…` | khớp |
| QD11_2023 | 11/2023/QĐ-TTg | `a0fcf74b1684…` | `a0fcf74b1684…` | khớp |
| TT27_2025 | 27/2025/TT-NHNN | `3130812f25b6…` | `3130812f25b6…` | khớp |

## Từng điều

| ref | tiêu đề | ký tự | dòng đã so (điều, khoản, điểm) | kết quả |
| --- | --- | ---: | ---: | --- |
| `LPCRT_2022/D25` | Báo cáo giao dịch có giá trị lớn phải báo cáo | 370 | 4 | khớp |
| `LPCRT_2022/D26` | Báo cáo giao dịch đáng ngờ | 1003 | 5 | khớp |
| `LPCRT_2022/D27` | Các dấu hiệu đáng ngờ cơ bản | 1151 | 9 | khớp |
| `LPCRT_2022/D28` | Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng | 2428 | 15 | khớp |
| `LPCRT_2022/D29` | Dấu hiệu đáng ngờ trong lĩnh vực trung gian thanh toán | 2016 | 10 | khớp |
| `LPCRT_2022/D30` | Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh bảo hiểm nhân thọ | 1491 | 9 | khớp |
| `LPCRT_2022/D31` | Dấu hiệu đáng ngờ trong lĩnh vực chứng khoán | 1068 | 9 | khớp |
| `LPCRT_2022/D32` | Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh trò chơi có thưởng | 1167 | 9 | khớp |
| `LPCRT_2022/D33` | Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh bất động sản | 348 | 5 | khớp |
| `LPCRT_2022/D33a` | Dấu hiệu đáng ngờ trong lĩnh vực tài sản mã hóa | 5518 | 16 | khớp |
| `QD11_2023/D1` | Phạm vi điều chỉnh | 155 | 1 | khớp |
| `QD11_2023/D2` | Đối tượng áp dụng | 156 | 1 | khớp |
| `QD11_2023/D3` | Mức giao dịch có giá trị lớn phải báo cáo | 90 | 1 | khớp |
| `QD11_2023/D4` | Hiệu lực thi hành | 458 | 4 | khớp |
| `TT27_2025/D7` | Chế độ báo cáo giao dịch đáng ngờ | 2684 | 5 | khớp |
| `TT27_2025/D9` | Chế độ báo cáo giao dịch chuyển tiền điện tử | 3551 | 17 | khớp |

**Kết quả: mọi văn bản và mọi dòng khớp kết quả tách lại** (3 văn bản, 120 dòng trong kho luật).
