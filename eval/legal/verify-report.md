# Kiểm chứng kho luật với nguồn chính thức

Chạy lúc 2026-12-02T04:46:22+00:00 (UTC) với pdftotext version 26.06.0. Tải lại từng PDF chính thức, so SHA-256, tách lại toàn bộ cây và so từng trường theo thứ tự nguồn. Với mỗi nút, kiểm tra tiêu đề hoặc nhãn và từ đầu tiên trên chính trang PDF được trích dẫn.

| Văn bản | Điều | Nút | SHA-256 khớp | Kết quả |
| --- | ---: | ---: | --- | --- |
| [14/2022/QH15](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf) | 68 | 445 | `b35eb256ff8497fa5c59f2c78c53879bdbe7bc329d277faefa5a5a1119fce1b8` | Khớp cây và tất cả mốc trang |
| [27/2025/TT-NHNN](https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/9/46268/59074-1-20251413-141427-2025-tt-nhnn.pdf) | 13 | 138 | `3130812f25b6eb43bb2275f8165775e3ab7a1f80f1464ffb69bb2633d011f56d` | Khớp cây và tất cả mốc trang |
| [11/2023/QĐ-TTg](https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2023/4/39262/44602-1-2023693-69411-2023-qd-ttg.pdf) | 4 | 8 | `a0fcf74b168437418b427e85972a99d2388b78cfa177fd0fa6c4713c8b46942d` | Khớp cây và tất cả mốc trang |

**Kết quả đạt**. 3 văn bản, 4 chương, 4 mục, 85 điều, 334 khoản và 161 điểm (591 nút).

## Đối chiếu thủ công

Mẫu phân tầng theo văn bản và loại nút, chọn bằng `random.Random(20261202)` trong thứ tự
của kho luật. Đã đọc `pdftotext -layout` từ trang bắt đầu đến hết mỗi đoạn, đối chiếu
tiêu đề, nhãn, văn bản và các chỗ sang trang. Số trang tính từ trang đầu của PDF.

| Nút | Trang | Nội dung đối chiếu |
| --- | ---: | --- |
| `LPCRT_2022/CII` | 6 | Tên Chương II, tiếp theo là Mục 1 |
| `LPCRT_2022/CII/M3` | 26 | Tiêu đề Mục 3 nối qua hai dòng và kết thúc trước Điều 41 |
| `LPCRT_2022/D2` | 1–2 | Tên điều, khoản 1 ở trang 1 và khoản 2–4 ở trang 2. Chú thích cuối trang 1 thuộc lời dẫn |
| `LPCRT_2022/D18/K1` | 13 | Phần mở đầu và các điểm a, b, c về quan hệ ngân hàng đại lý |
| `LPCRT_2022/D18/K1/Pb` | 13 | Toàn bộ điểm b về đánh giá việc thực hiện các biện pháp phòng, chống rửa tiền |
| `TT27_2025` | 1 | Hai dòng tiêu đề và căn cứ ban hành đến trước Điều 1 |
| `TT27_2025/D9` | 14–16 | Tiêu đề, năm khoản, ngưỡng trong điểm a và b của khoản 1 và điểm b khoản 5 ở trang 16 |
| `TT27_2025/D5/K1/Pdd` | 8 | Toàn bộ điểm đ về thông tin nhận biết khách hàng tham gia thỏa thuận pháp lý |
| `QD11_2023/D1` | 1 | Tiêu đề và đoạn dẫn chiếu khoản 2 Điều 25 của Luật |
| `QD11_2023/D4/K2` | 1 | Toàn bộ khoản 2 về quyết định được thay thế |

Cả 10 nút khớp văn bản đã trích xuất.
