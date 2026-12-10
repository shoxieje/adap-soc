# Bài trình bày và video Demo Day

Hạn nộp vào trưa thứ Tư, 23/12/2026. Nhóm tổng duyệt vào thứ Ba, 22/12. Trưởng nhóm phụ trách bài
trình bày và kịch bản. Mỗi thành viên chuẩn bị nội dung cho phần mình phụ trách.

| Tệp | Nội dung | Ở đâu |
|---|---|---|
| [Bản PowerPoint](Agentic-KYC-AML.pptx) | 14 trang kèm ghi chú cho người trình bày | Thư mục này |
| [Bản PDF](Agentic-KYC-AML.pdf) | Bản dùng để nộp và trình chiếu dự phòng | Thư mục này |
| Video | Video trình diễn 4 phút 11 giây | [Video](#video) |

## Các slide

1. Giới thiệu Adap SOC và nhóm thực hiện.
2. Trình bày bài toán xác minh danh tính và rà soát giao dịch.
3. Theo dõi một khách hàng từ mở tài khoản đến giám sát giao dịch.
4. Giải thích phần việc của AI và quyền ra quyết định.
5. Giới thiệu 12 bước kiểm tra khi mở tài khoản.
6. Xem hồ sơ mẫu trên màn hình thẩm định.
7. Trình bày kết quả kiểm tra giấy tờ và khuôn mặt.
8. Minh họa giao dịch chia nhỏ rồi gom lại.
9. Mở cảnh báo mẫu và xem thông tin dùng để xử lý.
10. So sánh tỷ lệ phát hiện và gắn cờ nhầm trên dữ liệu mô phỏng dùng để chọn ngưỡng.
11. Giải thích cách ứng dụng tách phần AI, phần tính toán và quyền ra quyết định.
12. Tóm tắt kết quả kiểm tra an toàn, kiểm tra phần mềm và đợt dùng thử.
13. Giới thiệu phần việc của từng thành viên và các bước đánh giá tiếp theo.
14. Hỏi đáp và mời người xem quét mã QR để dùng thử.

Xem số liệu và phạm vi từng phép đo trong [báo cáo đánh giá](../eval/results/report.md).

## Video

[Video trình diễn](https://drive.google.com/file/d/192mcg8w9Lua4SA9AqgDBpS-u-84V5c15/view) dài
4 phút 11 giây. Mọi số liệu trong video lấy từ [báo cáo đánh giá](../eval/results/report.md) và
nhật ký thử nghiệm; mọi giấy tờ và khuôn mặt là dữ liệu mẫu tổng hợp.

| Thời điểm | Nội dung |
|---|---|
| 0:00–0:30 | Mở tài khoản trên ứng dụng thật: 12 bước kiểm tra, một khuôn mặt trùng hồ sơ khác bị chuyển cho người xem |
| 0:30–0:55 | Các mô hình nhóm tự huấn luyện thêm và kết quả trên dữ liệu chưa từng thấy |
| 0:55–1:31 | Giám sát giao dịch: cảnh báo, quyết định của thẩm định viên, so sánh với quy tắc cũ |
| 1:31–2:47 | Nhóm tự tấn công hệ thống: chín cách lừa khi mở tài khoản, rửa tiền vòng tròn, yêu cầu AI tự khoá tài khoản |
| 2:47–3:35 | Kiến trúc và phần bên trong: NVIDIA Triton qua gRPC, bốn luồng xử lý, chống gửi trùng, các lớp kiểm tra câu trả lời của AI |
| 3:35–4:11 | Cách kiểm chứng AI không tự quyết định, nhóm thực hiện, địa chỉ dùng thử |

## Trước buổi demo

- Thử đường dẫn ứng dụng, video và kho mã nguồn bằng tài khoản có cùng quyền với người chấm.
  Chuyển tài khoản dùng thử cho người chấm qua kênh riêng.
- Chạy thử từ đầu đến cuối trên bản triển khai dành cho buổi trình diễn. Chuẩn bị một hồ sơ mẫu
  chưa từng gửi và một cảnh báo có sẵn. Chỉ xóa dữ liệu trên môi trường diễn tập riêng khi cần.
- Đăng nhập sẵn tài khoản thẩm định viên và tắt thông báo trên máy trình chiếu.
- Lưu video trình diễn, bản PDF và [ảnh màn hình](../docs/screenshots/) trên máy để dùng khi mất mạng.
