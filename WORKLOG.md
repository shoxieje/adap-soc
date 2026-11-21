# Nhật ký công việc: Agentic KYC/AML

> Ai làm gì, theo từng ngày, lấy từ lịch sử commit của repo này. Mục tiêu và bài học theo tuần nằm
> trong [JOURNAL.md](JOURNAL.md). Mỗi dòng dẫn tới commit tương ứng trên `main`; việc chưa gộp thì
> ghi tên nhánh, và pull request ghi số là pull request trên repo đầu tiên của nhóm
> (shoxieje/agentic-ekyc-AML, chưa chuyển sang repo này).

Thành viên: **Lead** Nguyễn Ngọc Quang · **M1** Nguyễn Quang Vũ · **M2** Nguyễn Công Huy · **M3** Lê Quang Huy

---

## 2026-11-20

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Sản phẩm bàn giao của khoá học: brief và PRD bằng tiếng Việt, README, sơ đồ kiến trúc, wireframe và luồng giao diện, nhật ký tuần, nhật ký công việc, báo cáo đánh giá, dàn ý Demo Day; đề xuất D-043 (bước kiểm tra chạy theo từng lần chụp, song song) | Xong | [8daf04c](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/8daf04c) |

## 2026-11-19

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Đặc trưng số tiền cho #12; quy tắc "chuyển tiếp" tính bằng đô la Mỹ: trong cùng một giờ đồng hồ (ví dụ 9:00–10:00), tài khoản vừa nhận tiền từ tài khoản khác vừa chuyển đi 90–110% số tiền đó, không kể thứ tự | Xong | [52a7fd6](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/52a7fd6) |
| M3 | Cờ hình thức thanh toán và số hình thức thanh toán của mỗi tài khoản cho #12 | Đang chờ duyệt (pull request #35) | nhánh `m3/aml-payment-format` |
| M2 | Lưu trạng thái graph trên Postgres; bảng dữ liệu và migration cho `Case`, `AuditEvent`, `ApplicantProfile`; chạy hàng loạt bản đầu | Đang chờ duyệt (pull request #34); CI chưa đạt | nhánh `nguyenconghuy` |
| Lead | Thiết lập ghi log sử dụng AI theo mẫu của khoá học (sản phẩm bàn giao #4); chuyển repo vào tổ chức của khoá học, giữ nguyên toàn bộ lịch sử | Xong | [1a2874e](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/1a2874e), [3f11e75](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/3f11e75) |

**Tổng kết ngày:** M3 tiếp tục phần đặc trưng của #12 trước kế hoạch W2; repo chính thức của nhóm từ nay là P-163.

## 2026-11-18

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Đặc trưng theo khung thời gian 24 giờ cho #12: số giao dịch vào / ra của mỗi tài khoản, gom tiền, phân tán tiền, cơ cấu loại tiền | Xong | [086bdcd](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/086bdcd) |
| M3 | Bảng tỷ giá cố định `fx_v1` cho đặc trưng số tiền của #12, lấy từ phần dữ liệu huấn luyện | Xong | [9a8cd46](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/9a8cd46) |
| M3 | Bốn quy tắc tần suất theo giờ cho #12, ngưỡng tối thiểu chốt trên dữ liệu huấn luyện | Xong | [d0dd5ab](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/d0dd5ab) |
| M3 | Thử dựng đồ thị tài khoản bằng NumPy (dạng CSR) cho #12, đo bộ nhớ trên dữ liệu huấn luyện | Xong | [4d8abb0](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/4d8abb0) |
| M1 | Sửa bản đầu các bước kiểm tra theo góp ý duyệt | Pull request #28 đóng; phần dùng được gộp ở dòng dưới | [2760340](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2760340) |
| M1 + Lead | Bước kiểm tra #3 (quy tắc số CCCD) và công cụ sinh thẻ CCCD tổng hợp có dấu "MẪU", lấy từ bài làm của M1 | Xong | [2760340](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2760340) |
| Lead | Sửa các lỗi phát hiện khi duyệt: hạn thẻ tính theo ngày chụp, thẻ hết hạn ra AMBER, trường không đọc được thì yêu cầu chụp lại, khoảng tin cậy lấy mẫu theo nhóm, ngưỡng phải là số hữu hạn | Xong | [822cc42](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/822cc42) |
| Lead | Biên bản họp tuần W1, nhận diện thương hiệu, wireframe đầu tiên, tiêu chí kết quả xuất sắc trong PRD | Xong | [d5eda8a](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/d5eda8a) |
| Lead | Gỡ lại thư mục `backend/Proj_test/` khỏi `main` | Xong | [2dc5ca6](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2dc5ca6) |
| M2 | Làm lại agent trong `backend/ekyc/` | Đang làm | nhánh `nguyenconghuy` |

**Tổng kết ngày:** bước kiểm tra thật đầu tiên (#3) đã vào `main`; phần đặc trưng của #12 xong bốn hạng mục.

## 2026-11-17

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M2 | Dựng agent với dữ liệu thử | Đã gộp, sau đó gỡ ra (nằm ngoài `backend/ekyc/`) | [25e5686](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/25e5686) |
| Lead | Bước kiểm tra tạm (giả lập) trả về `error` thay vì `pass`: hồ sơ chạy trên bước kiểm tra tạm luôn vào hàng đợi thẩm định, không bao giờ ra GREEN | Xong | [ef36b38](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/ef36b38) |
| Lead | Gỡ thư mục `backend/Proj_test/` bị đẩy thẳng lên `main` | Xong | [8f5b276](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/8f5b276) |
| Cả nhóm | Họp tuần W1 | Xong | [biên bản](meetings/notes/2026-11-17-weekly-sync.md) |

## 2026-11-16

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M1 | Bản đầu của bảy phần: kiểm tra chất lượng ảnh và khuôn mặt, OCR, người thật, giả mạo giấy tờ, deepfake, trùng khuôn mặt, quy tắc và công cụ sinh CCCD | Đã duyệt (pull request #20, đóng); phần quy tắc CCCD và công cụ sinh thẻ được gộp ngày 18/11 | [2760340](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2760340) |
| M2 | Bản thử agent, đẩy thẳng lên `main` | Đã gỡ ngày 17/11 | [db07263](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/db07263) |

## 2026-11-15

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Công cụ tính tiền (số thập phân chính xác) và bộ đo dùng chung cho L1 | Xong | [54393d2](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/54393d2) |
| M3 | IBM AML HI-Small: cách chia dữ liệu theo thời gian (bản 1, đã khoá), hàm đọc dữ liệu, script tải | Xong | [489dfcb](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/489dfcb) |
| Lead | Bộ đo L1 từ chối hướng so sánh không hợp lệ và ngưỡng không phải số (NaN) | Xong | [aae54ae](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/aae54ae) |

## 2026-11-14

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Các bước chụp ảnh và phần bàn giao dữ liệu chụp cho M1, M2 (D-033, D-035, D-039) | Xong | [bd96580](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/bd96580) |
| Lead | Chỉ triển khai cho buổi demo: chạy trên máy cá nhân đến W5 | Xong | [f36bb79](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/f36bb79) |
| Lead | Thành viên tự quyết cách làm: repo là bộ khung, tài liệu mới là thứ ràng buộc | Xong | [a1cec79](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/a1cec79) |
| Lead | Đóng các việc A-005, A-007, A-008 | Xong | [12381de](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/12381de), [b9f877a](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/b9f877a) |

## 2026-11-13

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | PRD bản 1 | Xong | [9e3ace8](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/9e3ace8) |
| Lead | Chọn máy triển khai (D-013) và chọn LLM (D-009) | Xong | [52321e9](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/52321e9), [4b5cadc](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/4b5cadc) |
| Lead | Giao diện đơn sắc; tách ứng dụng người đăng ký và ứng dụng nhân viên theo địa chỉ; kiểm tra vai trò ở máy chủ (D-037) | Xong | [2fa283e](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2fa283e) |
| Lead | Quy ước huấn luyện mô hình và nơi lưu trọng số (D-038) | Xong | [7f2db37](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/7f2db37), [5cf6d98](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/5cf6d98) |
| Lead | Đối chiếu người phụ trách từng phần với bảng RACI | Xong | [c096946](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/c096946) |
| Cả nhóm | Họp đầu tiên của các thành viên: mỗi người bắt đầu từ đâu | Xong | [biên bản](meetings/notes/2026-11-13-initial.md) |

## 2026-11-12

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Kiểm tra người thật bằng video do máy chủ phân tích: hợp đồng dữ liệu `LivenessCapture` và `make_capture.py` | Xong | [0c362df](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/0c362df) |

## 2026-11-11

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Kế hoạch chụp bằng camera trực tiếp; phân công M1–M3; ghi lại buổi khởi động | Xong | [f8ac764](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/f8ac764) |
| Lead | Khung giao diện: trang chính theo vai trò, bảng thẩm định mẫu, các bước mở tài khoản bản đầu | Xong | [edb49a3](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/edb49a3) |
| Lead | Camera toàn màn hình và chuỗi thao tác kiểm tra người thật khi chụp chân dung | Xong | [43479b6](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/43479b6) |

## 2026-11-10

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Tài liệu dự án: brief, PRD, kiến trúc, kế hoạch đánh giá, lộ trình, các sổ ghi | Xong | [f5d881e](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/f5d881e) |
| Lead | Bộ khung mã: FastAPI + React, gói `ekyc`, hợp đồng dữ liệu, bộ quy tắc, các bài kiểm tra an toàn | Xong | [e3549b7](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/e3549b7) |
| Lead | Chia lại công việc cho nhóm bốn người: lộ trình, RACI, danh sách thành viên | Xong | [dc8c532](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/dc8c532) |
| Cả nhóm (M2 vắng) | Buổi khởi động: brief, quy tắc tách biệt, phạm vi, kế hoạch, vai trò | Xong | [biên bản](meetings/notes/2026-11-10-kickoff.md) |
