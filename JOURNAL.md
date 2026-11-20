# Nhật ký tuần: Agentic KYC/AML

> Mỗi tuần một mục: mục tiêu, việc đã xong, khó khăn và cách xử lý, bài học, kế hoạch tuần sau.
> Chi tiết theo ngày nằm trong [WORKLOG.md](WORKLOG.md); kế hoạch nằm trong
> [lộ trình](docs/team/roadmap.md); biên bản họp nằm trong [meetings/notes/](meetings/notes/).

---

## W1 (S1, dựng khung): 16–20/11/2026 · mốc C0 (thứ Tư 18/11)

> Đang diễn ra; cập nhật đến thứ Năm 19/11, chốt ở buổi họp thứ Sáu.

### Mục tiêu (theo dòng W1 của lộ trình)
- [x] Lead: ứng dụng khung chạy bằng Docker Compose; buổi giới thiệu khung hợp đồng dữ liệu; vai trò thẩm định viên và chặn trang theo vai trò; các bước chụp ảnh bản đầu
- [ ] Lead: CI chạy đạt trên mọi pull request (trên repo cũ đã chạy; trên repo của khoá học, GitHub chưa cho chạy, xem bảng khó khăn)
- [ ] M1: `gen_cccd.py` bản đầu (có dấu "MẪU"); chia tập khuôn mặt theo danh tính; chạy InsightFace trên máy; `gen_applicants.py` bản đầu (một phần: `gen_cccd.py` đã vào `main`, các mục còn lại chưa)
- [ ] M2: graph LangGraph với các bước kiểm tra tạm (giả lập), lưu trạng thái trên Postgres; bảng dữ liệu và migration cho `Case`, `AuditEvent`, `ApplicantProfile`; chạy hàng loạt bản đầu
- [x] M3: chia dữ liệu IBM AML theo thời gian; `finance_tools` (số thập phân chính xác); bộ đo dùng chung cho L1

### Đã xong
- Bước kiểm tra #3 (quy tắc số CCCD) và công cụ sinh thẻ CCCD tổng hợp có dấu "MẪU", lấy từ bài làm của M1, đã vào `main`.
- M3 làm trước một phần W2: đặc trưng theo khung thời gian 24 giờ, bảng tỷ giá cố định, quy tắc tần suất và
  đặc trưng số tiền cho #12, và thử dựng đồ thị tài khoản (đồ thị 6 ngày của tập huấn luyện chiếm 0,039 GiB).
- Sửa các lỗi phát hiện khi duyệt: hạn thẻ tính theo ngày chụp, thẻ hết hạn ra AMBER, trường không
  đọc được thì yêu cầu chụp lại, khoảng tin cậy bootstrap theo nhóm, ngưỡng phải là số hữu hạn.
- Sản phẩm bàn giao của khoá học: brief, PRD, nhận diện thương hiệu và wireframe đầu tiên; ghi log
  sử dụng AI; chuyển repo vào tổ chức của khoá học (P-163) với toàn bộ lịch sử.

### Khó khăn và cách xử lý
| Khó khăn | Cách xử lý | Kết quả |
|---|---|---|
| Bản thử agent của M2 bị đẩy thẳng lên `main`, nằm ngoài `backend/ekyc/`, và agent tự đặt trạng thái `APPROVED` | Gỡ ra hai lần; M2 làm lại trong `backend/ekyc/` trên nhánh `nguyenconghuy`, qua pull request | Đang làm, chưa gộp: lưu trạng thái graph trên Postgres, bảng dữ liệu và migration cho `Case`, `AuditEvent`, `ApplicantProfile`, chạy hàng loạt bản đầu; CI của nhánh chưa đạt |
| Pull request đầu tiên của M1 gộp công cụ sinh dữ liệu, các bước kiểm tra và script thử trong một thay đổi | Duyệt và yêu cầu sửa 7 điểm; Lead gộp riêng phần quy tắc CCCD và công cụ sinh thẻ thành một thay đổi gọn | #3 đã vào `main`; các bước kiểm tra khác sẽ vào bằng các thay đổi riêng |
| Pull request đầu tiên của M1 có ảnh chụp CCCD dùng làm mẫu; mặt sau một ảnh để lộ họ tên, số CCCD và ngày sinh của người thật. Hai nhánh của M1 còn chứa ảnh này và bị chép sang repo của khoá học khi chuyển repo | Yêu cầu xoá khi duyệt, nên ảnh không vào `main`; ngày 19/11 xoá hai nhánh đó khỏi repo của khoá học; ghi vào sổ sự cố (INC-001) | Repo của khoá học không còn ảnh. Repo cũ vẫn giữ ảnh trong hai nhánh và hai pull request #20, #28; cần GitHub hỗ trợ xoá |
| GitHub không chạy CI trên repo của khoá học vì tài khoản thanh toán của tổ chức | Chạy `make check` trên máy trước mỗi lần gộp; báo ban tổ chức | Chưa xong |

### Bài học
- Chỉ đưa mã lên `main` qua nhánh riêng và pull request; các hợp đồng import-linter phát hiện được mã agent đặt sai chỗ.
- Pull request nhỏ, mỗi cái một phần việc và một chủ đề, được gộp ngay trong ngày; pull request lớn trộn nhiều thứ thì bị treo.
- Ảnh thẻ thật không được đưa vào repo, kể cả để làm mẫu: công cụ sinh thẻ không cần đến nó. Trước khi chép nhánh sang repo khác, kiểm tra nội dung từng nhánh.

### Kế hoạch tuần sau (W2, 23–27/11, mốc C1 thứ Tư 25/11)
- Cả nhóm: bản khung chạy thông từ đầu đến cuối: đăng nhập → chụp CCCD và chân dung → LangGraph → các bước kiểm tra tạm (giả lập) → bộ quy tắc → hàng đợi thẩm định → nhật ký lưu vết.
- Lead: đưa trọng số mô hình vào Docker; hàng đợi thẩm định và màn xem hồ sơ bản đầu; lịch chạy hằng đêm trên máy chạy.
- M1: kiểm tra chất lượng ảnh #1; OCR bản 1 (PaddleOCR + VietOCR) và Tesseract làm mốc so sánh; khớp khuôn mặt #5; 100 người đăng ký tổng hợp.
- M2: API nhận ảnh → graph → bộ quy tắc → API hàng đợi → nhật ký lưu vết nối bằng mã băm; mẫu câu tiếng Việt cho agent; khung bộ tình huống tấn công thử L3.
- M3: bộ phát hiện rửa tiền #12 bản đầu (XGBoost + SHAP); bảng cảnh báo; phát lại giao dịch theo thời gian.

---

## S0 (chuẩn bị): 10–15/11/2026 · mốc G0 (Chủ nhật 15/11)

### Mục tiêu
- [x] Buổi khởi động, đăng ký vai trò, bảng RACI
- [x] Các quyết định: LLM (D-009), máy triển khai (D-013), quy ước huấn luyện (D-038)
- [x] Repo có khung hợp đồng dữ liệu, các bài kiểm tra an toàn và CI
- [x] Dữ liệu: đã tải IBM AML HI-Small và khoá cách chia theo thời gian

### Đã xong
- Buổi khởi động (10/11) và buổi họp đầu tiên của các thành viên (13/11): mỗi người bắt đầu từ đâu.
- PRD bản 1, lộ trình, kiến trúc, kế hoạch đánh giá.
- Khung giao diện với trang chính theo vai trò; camera toàn màn hình và chuỗi thao tác kiểm tra
  người thật khi chụp chân dung; tách ứng dụng người đăng ký và ứng dụng nhân viên theo địa chỉ,
  kiểm tra vai trò ở máy chủ (D-037).
- Các bước chụp ảnh và phần bàn giao dữ liệu chụp (D-033, D-035); mọi thao tác ghi dữ liệu đều an
  toàn khi gửi lặp lại (D-039).
- Công cụ tính tiền và bộ đo dùng chung cho L1 (M3).

### Khó khăn và cách xử lý
| Khó khăn | Cách xử lý | Kết quả |
|---|---|---|
| M2 vắng buổi khởi động | Trao đổi lại ở buổi họp 13/11 | Xong |

### Bài học
- Viết quy tắc tách biệt thành hợp đồng import-linter ngay từ trước khi có mã agent đã giúp mọi người thấy rõ ranh giới từ ngày đầu.
