# Báo cáo thử nghiệm với người dùng thật (pilot)

## 1. Mục tiêu

Kiểm tra trên người dùng thật thuộc nhóm mục tiêu rằng hệ thống (ứng dụng nhân viên thẩm định
KYC và rửa tiền, luồng mở tài khoản) dùng được, hiểu được, và tìm ra điều cần sửa trước khi
chốt bản phát hành.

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

Ba người có nền tảng CNTT và kinh nghiệm tài chính đại diện cho người dùng nghiệp vụ (thẩm
định viên, nhân viên tuân thủ): họ đánh giá hệ thống có khớp cách làm việc thực tế không. Hai
người nền tảng CNTT đánh giá khả năng dùng, giao diện và độ tin cậy kỹ thuật.

## 3. Cách thực hiện

Thời gian: 3–4/12/2026.

1. Mỗi người tham gia nhận đường dẫn tới bản triển khai (https://ekyc-test.adap.vn và
   https://admin-ekyc-test.adap.vn) cùng tài khoản thử do nhóm cấp, rồi tự dùng hệ thống
   không có người hướng dẫn, trên thiết bị của mình.
2. Sau đó nhóm phỏng vấn từng người về trải nghiệm và điều cần sửa.

Cách này cho thấy hệ thống có tự dùng được không khi không ai giải thích, giống tình huống một
nhân viên mới nhận tài khoản.

## 4. Góp ý

Tổng hợp từ năm buổi phỏng vấn, theo nhóm vấn đề:

| # | Góp ý |
| --- | --- |
| F1 | Điều hướng: thanh bên (sidebar) cần thiết kế lại cho dễ tìm các khu chức năng |
| F2 | Mô hình: cần cải thiện độ chính xác của các bước kiểm tra giấy tờ |
| F3 | Bảng màu giao diện cần sửa cho nhất quán và dễ đọc |
| F4 | Trải nghiệm: trang trống khi đang tải, cần trạng thái đang tải (skeleton) và phản hồi rõ hơn |
| F5 | Trải nghiệm: luồng thẩm định hồ sơ và trang tổng quan cần gọn và theo việc cần làm |

## 5. Cải tiến đã làm dựa trên góp ý

| Góp ý | Cải tiến | Bằng chứng |
| --- | --- | --- |
| F1 | Bỏ sidebar; thanh trên cùng với các khu (Tổng quan, Mở tài khoản, Rửa tiền, Trợ lý AML, MLOps, Giám sát, Quản trị), số việc đang mở và bảng chuyển trang ⌘K; các trang trong một khu là tab dưới thanh | PR #128 |
| F2 | Kiểm tra giấy tờ trước khi đọc thẻ: mô hình nhận dạng loại và mặt thẻ DOC-1/r03, kiểm tra chất lượng ảnh, yêu cầu chụp lại khi ảnh không hợp lệ | PR #130 |
| F2 | Trang MLOps cho thấy độ tin cậy của mô hình: thẻ mô hình, sổ đăng ký phiên bản, kết quả đánh giá L1/L2/L3 có lọc "Chưa đạt" | PR #129 |
| F2 | Giám sát AI: số lần gọi, token, chi phí và độ trễ p50/p95 theo từng tác tử, bước kiểm tra và công cụ; nhật ký từng lần gọi LLM | PR #128 |
| F3 | Bảng màu mới: nền sáng, màu nhấn đỏ Crimson (#C23B3B); phông Be Vietnam Pro và JetBrains Mono | PR #128 |
| F4 | Skeleton khớp bố cục cuối, ẩn trong 200 ms đầu, giữ dữ liệu cũ khi tải lại; lỗi hiện tại chỗ kèm nút "Thử lại"; tải trước khi rê chuột | PR #128 |
| F4 | Kiểm tra quyền chỉ một lần cho mỗi phiên đăng nhập thay vì mỗi lần chuyển trang: trang không còn trống trong lúc chờ | PR #128 |
| F4 | Ứng dụng khách hàng trong khung điện thoại với các tab Trang chủ, Lịch sử, Hỗ trợ; ẩn/hiện số dư, sao chép số tài khoản, luồng chuyển tiền | PR #129 |
| F4 | Số liệu theo cách viết Việt Nam (dấu phẩy thập phân), bỏ thuật ngữ nội bộ khỏi giao diện | PR #129 |
| F5 | Trang Tổng quan theo việc cần xử lý ngay; ảnh KYC phóng to và so khuôn mặt với mặt trước thẻ; điều hướng bằng bàn phím trong bảng; lý do chọn sẵn khi ra quyết định | PR #129 |
| F5 | Trang mạng lưới rửa tiền mở theo hàng đợi: bảng cụm ưu tiên cạnh khung chi tiết, mở sẵn cụm rủi ro cao nhất | PR #129 |
| F5 | Trợ lý AML lưu hội thoại theo từng thẩm định viên, mở lại bằng đường dẫn, đặt tên, đổi tên và xoá được | PR #126 |
| F5 | Một vai trò nhân viên duy nhất: mọi thẩm định viên dùng được quản trị người dùng, vận hành và MLOps, không còn tầng quản trị riêng | PR #129 |
| F5 | Cột quyết định ở trang hồ sơ KYC không còn trôi đè lên nội dung khi cuộn | Sửa sau pilot |

## 6. Hạn chế

- Năm người, không chọn ngẫu nhiên; kết quả là định tính, không phải số đo thống kê.
- Hồ sơ là dữ liệu tổng hợp, chưa phản ánh ảnh chụp thẻ thật trên điện thoại thật.
- Góp ý được ghi lại qua phỏng vấn, không qua phiếu có cấu trúc.
