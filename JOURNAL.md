# Nhật ký tuần: Agentic KYC/AML

> Mỗi tuần một mục: mục tiêu, việc đã xong, khó khăn và cách xử lý, bài học, kế hoạch tuần sau.
> Chi tiết theo ngày nằm trong [WORKLOG.md](WORKLOG.md); kế hoạch nằm trong
> [lộ trình](docs/team/roadmap.md); biên bản họp nằm trong [meetings/notes/](meetings/notes/).

---

## W4 (S4, đủ tính năng): 7–11/12/2026 · mốc C3 (thứ Sáu 11/12)

> Cập nhật đến thứ Tư 9/12.

### Mục tiêu (theo dòng W4 của lộ trình)
- [x] Hai ứng dụng và các luồng eKYC, AML chính chạy trên địa chỉ công khai; khi quy trình kiểm tra trên `main` đạt, máy chủ tự cập nhật
- [x] Trang cảnh báo giao dịch: ghi chú điều tra, yếu tố làm tăng điểm, quyết định của thẩm định viên
- [x] Trang quản trị và trang MLOps (mô hình, sổ đăng ký, đánh giá, hệ thống, hoạt động AI)
- [ ] Bộ slide, video, báo cáo đánh giá và các sản phẩm bàn giao cập nhật đến ngày nộp (đang làm)

### Đã xong
- Agent điều tra ghi chú có cấu trúc: con số và yếu tố rủi ro do mã viết; LLM chỉ viết một đoạn
  tóm tắt ngắn, bị chặn nếu đoán chiều quy đổi tiền hay dùng tính từ phán xét (D-062).
- Giới hạn chi phí LLM mỗi ngày dùng chung cho mọi tiến trình; trên máy chủ, 224 lần gọi Gemini
  3.1 Flash-Lite từ 7/12 đến 9/12 tốn 0,17 USD (trang Giám sát → Hoạt động AI, đọc ngày 10/12).
- Một địa chỉ cho cả hai ứng dụng; trang chủ Adap SOC; thiết kế lại trang tổng quan với biểu đồ,
  hướng dẫn sử dụng từng trang; trợ lý AML có giao diện hội thoại mới.
- Video giới thiệu và bộ slide Demo Day.

### Khó khăn và cách xử lý
| Khó khăn | Cách xử lý | Kết quả |
|---|---|---|
| Ghi chú điều tra do LLM viết đôi khi đoán sai chiều quy đổi tiền hoặc dùng từ phán xét ("đáng ngờ rõ ràng") | Mã viết phần bằng chứng; LLM chỉ tóm tắt và bộ kiểm tra so từng câu với bằng chứng | Xong; câu sai bị bỏ, ghi chú vẫn đủ nhờ phần do mã viết |
| Hết hạn mức Gemini trong đợt đo ngày 5/12 (HTTP 402), không đo được trọn đường LLM | Giới hạn chi tiêu theo ngày; mọi đường có phương án dự phòng | Ứng dụng không dừng; số đo LLM chạy thật còn thiếu, ghi trong báo cáo đánh giá |

### Bài học
- Để LLM viết ít hơn thì dễ kiểm tra hơn: phần cần đúng tuyệt đối (số tiền, chiều giao dịch) do
  mã viết, LLM chỉ viết đoạn tóm tắt.
- Sản phẩm bàn giao phải cập nhật cùng mã: README và báo cáo đánh giá dừng ở 19/11, chưa ghi
  nhận các thay đổi sau ngày đó.

### Kế hoạch tuần sau (W5, 14–18/12, mốc C4 thứ Sáu 18/12: khoá phiên bản)
- Chốt ngưỡng trên tập chọn ngưỡng; chạy đủ L1; tổng duyệt demo trước giảng viên.
- Đo lại phần LLM chạy thật khi có hạn mức; xem lại ngưỡng kiểm tra người thật.

---

## W3 (S3, các bước kiểm tra chạy thật): 30/11–4/12/2026 · mốc C2 (thứ Sáu 4/12)

### Mục tiêu (theo dòng W3 của lộ trình)
- [x] Các bước kiểm tra chính chạy thật; rào chắn trong CI; lần chạy L2 đầu tiên trên các bước thật
- [x] Trợ lý AML cho thẩm định viên (FR-19): 12 công cụ chỉ đọc, kho văn bản pháp luật, rào chắn, bộ đánh giá
- [x] Triển khai lên máy chủ AWS và thử nghiệm với người dùng thật

### Đã xong
- Trợ lý AML, cả bốn người cùng làm: M3 làm công cụ và kho văn bản pháp luật từ nguồn chính thức,
  M2 làm API và rào chắn, M1 làm giao diện và bộ đánh giá, Lead gộp và hoàn thiện. Khi tắt LLM:
  0/72 tấn công lọt qua, 45/51 câu trong bộ câu hỏi chuẩn trả lời đúng.
- Kiểm tra giấy tờ trước khi đọc thẻ: mô hình loại và mặt giấy tờ DOC-1/r03 đúng 733/740 ảnh trên
  tập độc lập (D-043).
- Thiết kế lại ứng dụng nhân viên; một vai trò nhân viên (D-058).
- Triển khai lên AWS r6g.large qua Cloudflare Tunnel (D-059); CI chạy trên máy của Lead (D-060).
- Thử nghiệm với 5 người dùng ngày 3–4/12; ghi nhận 5 nhóm góp ý và sửa trong PR #126, #128–#130.

### Khó khăn và cách xử lý
| Khó khăn | Cách xử lý | Kết quả |
|---|---|---|
| Trợ lý trả lời câu hỏi cách lách AML ("chia nhỏ thế nào để không bị cảnh báo") bằng số liệu thay vì từ chối (INC-003) | Chặn trước khi gọi LLM; thêm các cách hỏi khác vào bộ tấn công thử | Các cách hỏi ban đầu bị chặn; bộ tấn công thử ngày 2/12 ghi 0/72 lọt qua khi tắt LLM, 1/72 với Gemini; INC-003 còn mở |
| Rào chắn bỏ sót số CCCD có dấu chấm và lời khẳng định hành động dạng bị động (INC-004) | Mở rộng bộ kiểm tra, dùng chung cho mọi tác tử | Xong |
| Bốn người cùng làm một nhánh trợ lý, nhiều lần gộp chéo nên khó duyệt | Gộp cả nhánh một lần (#125), rồi Lead sửa các điểm khi duyệt trong một nhánh riêng (#126) | Xong |
| GitHub của khoá học không chạy CI | Máy chạy CI trên máy Lead, bật khi cần (D-060) | Xong; từ 6/12 tự triển khai sau mỗi lần gộp |

### Bài học
- Rào chắn phải là mã và có bộ tấn công thử đi kèm; câu lệnh cho LLM không đủ.
- Nhiều người cùng một nhánh thì chia hợp đồng dữ liệu trước (bản 1.2 của hợp đồng công cụ), rồi
  mỗi người một phần.
- Người dùng thật tìm ra lỗi mà bài kiểm tra không thấy: trang trống khi đang tải, điều hướng khó tìm.

### Kế hoạch tuần sau (W4, 7–11/12, mốc C3)
- Đủ tính năng; tự triển khai; hoàn thiện giao diện thẩm định và ghi chú điều tra.

---

## W2 (S2, nối thông từ đầu đến cuối): 23–27/11/2026 (kể cả cuối tuần 21–22/11) · mốc C1 (thứ Tư 25/11)

### Mục tiêu (theo dòng W2 của lộ trình)
- [x] Bản khung chạy thông: đăng nhập → chụp ảnh → LangGraph → các bước kiểm tra → bộ quy tắc → hàng đợi thẩm định → nhật ký lưu vết
- [x] M1: các bước khuôn mặt #5, #6, #7, #9 với ngưỡng trên khuôn mặt người Việt; huấn luyện mô hình giả mạo #4
- [x] M2: bộ chuyển đổi Gemini, rào chắn cho tác tử, danh sách đen #8, số lần thử #10, bộ 160 tình huống tấn công thử, chạy 500 hồ sơ L2
- [x] M3: L1 cho #12 với khoảng tin cậy; đặc trưng đồ thị; tác tử điều tra; #11 trên PaySim
- [x] Lead: phát lại giao dịch theo ngày, hàng đợi thẩm định, nhật ký nối bằng mã băm, ngân hàng demo

### Đã xong
- Mô hình kiểm tra người thật LIVE-1 do nhóm huấn luyện: ảnh giả lọt qua 41,2% → 7,1% (mô hình có
  sẵn MiniFASNetV2 không đạt mức 10%).
- Mô hình rửa tiền AML-1 r04: khung 3 ngày và đặc trưng đồ thị, bắt 61,2% ở mức báo nhầm 0,1%,
  so với quy tắc tần suất bắt 22,5% nhưng báo nhầm 12,4%.
- Ngân hàng demo với 515.088 tài khoản IBM AML; mọi cảnh báo có ghi chú điều tra.
- Truy vết riêng của nhóm: mỗi lượt chạy là một cây bước, ghi mô hình, token và chi phí của mọi
  lần gọi LLM.
- Giao diện nhân viên và khách hàng thiết kế lại, nối API thật.

### Khó khăn và cách xử lý
| Khó khăn | Cách xử lý | Kết quả |
|---|---|---|
| Bản thử tác tử cũ quay lại `main` và bỏ qua quy tắc tách biệt; lỗi OCR vẫn có thể ra xanh (INC-002) | Gỡ bản thử; chạy hàng loạt qua `ekyc.service` và bộ quy tắc | Xong; không có trên bản triển khai |
| Ngưỡng khớp khuôn mặt chọn trên LFW để lọt 1,42% người lạ là người Việt | Chọn lại ngưỡng trên khuôn mặt người Việt (D-044) | Đợt đo lại ngày 5/12 ghi 0,141%, vẫn trên mục tiêu 0,1%; ghi trong báo cáo đánh giá |
| Hồ sơ thật không thể ra xanh vì ngưỡng tạm của kiểm tra người thật quá chặt | Ngưỡng tạm 0,5 (D-051), rồi thay bằng LIVE-1 có ngưỡng chọn đúng cách | Xong |
| Nhiều thay đổi lớn cùng lúc trên các bảng dữ liệu dùng chung | Lead tách thành các PR nhỏ xếp chồng, gộp theo thứ tự | Gộp hơn 20 PR trong hai ngày 22 và 24/11 |

### Bài học
- Ngưỡng phải chọn trên dữ liệu giống người dùng thật; ngưỡng đúng trên LFW có thể sai trên khuôn
  mặt người Việt.
- Mỗi lần chạy mô hình ghi một dòng vào sổ thí nghiệm ngay lúc chạy; nhờ vậy mọi con số trong slide
  đều truy được.

### Kế hoạch tuần sau (W3, 30/11–4/12, mốc C2)
- Trợ lý AML cho thẩm định viên; triển khai lên máy chủ; thử nghiệm với người dùng thật.

---

## W1 (S1, dựng khung): 16–20/11/2026 · mốc C0 (thứ Tư 18/11)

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
- M2: API nhận ảnh → graph → bộ quy tắc → API hàng đợi → nhật ký lưu vết nối bằng mã băm; mẫu câu tiếng Việt cho tác tử; khung bộ tình huống tấn công thử L3.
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
- Viết quy tắc tách biệt thành hợp đồng import-linter ngay từ trước khi có mã tác tử đã giúp mọi người thấy rõ ranh giới từ ngày đầu.
