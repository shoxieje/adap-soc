# Báo cáo dùng thử với người dùng

## 1. Mục tiêu

Tìm những điểm người dùng gặp khó khăn khi tự mở tài khoản, xem hồ sơ và xử lý cảnh báo giao dịch.
Nhóm dùng các góp ý để sửa sản phẩm trước khi chốt bản trình diễn.

## 2. Người tham gia

Năm người, ẩn danh theo mã P1–P5. Không thu thập họ tên, số CCCD hay ảnh thẻ thật của người
tham gia; hồ sơ trong hệ thống là dữ liệu tổng hợp có dấu "MẪU / SPECIMEN – SYNTHETIC".

| Mã | Nền tảng | Kinh nghiệm tài chính |
| --- | --- | --- |
| P1 | CNTT | Có |
| P2 | CNTT | Có |
| P3 | CNTT | Có |
| P4 | CNTT | Không |
| P5 | CNTT | Không |

Cả năm người có nền tảng công nghệ thông tin. Ba người có kinh nghiệm tài chính. Không người nào
đang làm công việc thẩm định hoặc tuân thủ. Nhóm ghi nhận ý kiến về cách xử lý hồ sơ, khả năng tìm
chức năng và phản hồi của ứng dụng.

## 3. Cách thực hiện

Thời gian: 3–4/12/2026.

1. Mỗi người tham gia nhận đường dẫn tới bản triển khai (https://ekyc-test.adap.vn và
   https://admin-ekyc-test.adap.vn, hai địa chỉ dùng trong đợt thử; nay gộp thành
   https://c5-app-163.adap.vn) cùng tài khoản thử do nhóm cấp, rồi tự dùng hệ thống
   không có người hướng dẫn, trên thiết bị của mình.
2. Sau đó nhóm phỏng vấn từng người về trải nghiệm và điều cần sửa.

Cách này cho thấy hệ thống có tự dùng được không khi không ai giải thích, giống tình huống một
nhân viên mới nhận tài khoản.

## 4. Góp ý

Tổng hợp từ năm buổi phỏng vấn, theo nhóm vấn đề:

| # | Góp ý |
| --- | --- |
| F1 | Khó tìm chức năng trên thanh điều hướng bên trái |
| F2 | Mô hình: cần cải thiện độ chính xác của các bước kiểm tra giấy tờ |
| F3 | Bảng màu giao diện cần sửa cho nhất quán và dễ đọc |
| F4 | Trang hiển thị trống khi đang tải, khiến người dùng không biết ứng dụng có đang xử lý hay không |
| F5 | Trải nghiệm: luồng thẩm định hồ sơ và trang tổng quan cần gọn và theo việc cần làm |

## 5. Cải tiến đã làm dựa trên góp ý

| Góp ý | Cải tiến | Bằng chứng |
| --- | --- | --- |
| F1 | Bỏ thanh bên; thanh trên cùng với các khu (Tổng quan, Mở tài khoản, Rửa tiền, Trợ lý AML, MLOps, Giám sát, Quản trị), số việc đang mở và bảng chuyển trang ⌘K; các trang trong một khu là tab dưới thanh | PR #128 |
| F2 | Kiểm tra giấy tờ trước khi đọc thẻ: mô hình nhận dạng loại và mặt thẻ DOC-1/r03, kiểm tra chất lượng ảnh, yêu cầu chụp lại khi ảnh không hợp lệ | PR #130 |
| F2 | Trang MLOps cho thấy độ tin cậy của mô hình: thẻ mô hình, sổ đăng ký phiên bản, kết quả đánh giá L1/L2/L3 có lọc "Chưa đạt" | PR #129 |
| F2 | Giám sát AI: số lần gọi, token, chi phí và độ trễ p50/p95 theo từng tác tử, bước kiểm tra và công cụ; nhật ký từng lần gọi LLM | PR #128 |
| F3 | Bảng màu mới: nền sáng, màu nhấn đỏ (#C23B3B); phông Be Vietnam Pro và JetBrains Mono | PR #128 |
| F4 | Khung chờ tải khớp bố cục cuối, ẩn trong 200 ms đầu, giữ dữ liệu cũ khi tải lại; thông báo lỗi hiện ngay tại phần bị lỗi, kèm nút "Thử lại"; bắt đầu tải khi đưa con trỏ lên liên kết | PR #128 |
| F4 | Kiểm tra quyền chỉ một lần cho mỗi phiên đăng nhập thay vì mỗi lần chuyển trang: trang không còn trống trong lúc chờ | PR #128 |
| F4 | Ứng dụng khách hàng trong khung điện thoại với các tab Trang chủ, Lịch sử, Hỗ trợ; ẩn/hiện số dư, sao chép số tài khoản, luồng chuyển tiền | PR #129 |
| F4 | Số liệu theo cách viết Việt Nam (dấu phẩy thập phân), bỏ thuật ngữ nội bộ khỏi giao diện | PR #129 |
| F5 | Trang Tổng quan theo việc cần xử lý ngay; ảnh KYC phóng to và so khuôn mặt với mặt trước thẻ; điều hướng bằng bàn phím trong bảng; lý do chọn sẵn khi ra quyết định | PR #129 |
| F5 | Trang mạng lưới rửa tiền mở theo hàng đợi: bảng cụm ưu tiên cạnh khung chi tiết, mở sẵn cụm rủi ro cao nhất | PR #129 |
| F5 | Trợ lý AML lưu hội thoại theo từng thẩm định viên, mở lại bằng đường dẫn, đặt tên, đổi tên và xoá được | PR #126 |
| F5 | Một vai trò nhân viên duy nhất: mọi thẩm định viên dùng được quản trị người dùng, vận hành và MLOps, không còn tầng quản trị riêng | PR #129 |
| F5 | Cột quyết định ở trang hồ sơ KYC không còn trôi đè lên nội dung khi cuộn | Sửa sau pilot |

## 6. Hạn chế

- Năm người, không chọn ngẫu nhiên; kết quả là định tính, không phải số đo thống kê. Các thay đổi giao diện chưa được thử lại với người tham gia.
- Hồ sơ là dữ liệu tổng hợp, chưa phản ánh ảnh chụp thẻ thật trên điện thoại thật.
- Góp ý được ghi lại qua phỏng vấn, không qua phiếu có cấu trúc.
