# Nhật ký công việc: Agentic KYC/AML

> Ai làm gì, theo từng ngày, lấy từ lịch sử commit của repo này. Mục tiêu và bài học theo tuần nằm
> trong [JOURNAL.md](JOURNAL.md). Mỗi dòng dẫn tới pull request hoặc commit tương ứng trên `main`;
> việc chưa gộp thì ghi tên nhánh. Trước 20/11, pull request ghi số là pull request trên repo đầu
> tiên của nhóm (shoxieje/agentic-ekyc-AML). Pull request do Lead mở thay một thành viên được ghi
> cho thành viên đó.

Thành viên: **Lead** Nguyễn Ngọc Quang · **M1** Nguyễn Quang Vũ · **M2** Nguyễn Công Huy · **M3** Lê Quang Huy

---

## 2026-12-09

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Trang chủ khách hàng tự cập nhật khi thẩm định viên duyệt hồ sơ | Xong | [#150](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/150) |
| Lead | Bộ slide Demo Day (PPTX và PDF) | Xong | [#151](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/151) |
| Lead | Cập nhật sản phẩm bàn giao: báo cáo đánh giá, README, sơ đồ kiến trúc, nhật ký tuần, nhật ký công việc, ảnh màn hình | Đang làm | nhánh `docs/demo-day-deliverables` |

## 2026-12-08

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Trang chủ và nhận diện thương hiệu Adap SOC; một địa chỉ cho cả hai ứng dụng, trang đăng nhập chọn khách hàng hay nhân viên | Xong | [#148](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/148), [#146](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/146) |
| Lead | Thiết kế lại trang tổng quan nhân viên: biểu đồ, bố cục rửa tiền, không gian làm việc của trợ lý AML, hướng dẫn sử dụng | Xong | [#149](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/149), [#141](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/141), [#143](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/143) |
| Lead | Trợ lý AML: giao diện hội thoại mới, nguồn trích dẫn theo vị trí | Xong | [#142](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/142) |
| Lead | Agent điều tra v2: tách yếu tố của mô hình với lời của quy tắc, không đoán chiều quy đổi tiền, không dùng tính từ phán xét | Xong | [#147](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/147) |
| Lead | Ghi chú điều tra có cấu trúc; LLM chỉ viết một đoạn tóm tắt ngắn và bị kiểm tra trên bằng chứng (D-062) | Xong | [#138](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/138), [#137](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/137), [#139](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/139) |
| Lead | Giao diện nhân viên: thanh công cụ bảng dùng chung, dòng hồ sơ KYC đầy đủ hơn, hướng dẫn sử dụng | Xong | [#136](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/136) |
| Lead | CI: lần gộp có cây mã đã đạt ở pull request thì không kiểm tra lại | Xong | [#140](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/140) |

## 2026-12-07

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Giới hạn chi phí LLM mỗi ngày, dùng chung cho mọi tiến trình | Xong | [#135](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/135) |

## 2026-12-06

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Tổng duyệt đánh giá: bộ chạy L1, L2 dùng ảnh thẻ mẫu và ảnh chân dung có sẵn cho từng hồ sơ, đo trên máy chủ, báo cáo thử nghiệm với 5 người dùng | Xong | [#131](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/131) |
| Lead | Tự triển khai: mỗi lần kiểm tra đạt trên `main` thì máy chủ EC2 tự cập nhật, có quay lui | Xong | [#133](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/133), [#134](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/134) |
| Lead | Trang hồ sơ KYC: cột quyết định luôn trong tầm nhìn (sửa sau góp ý thử nghiệm) | Xong | [#132](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/132) |

## 2026-12-05

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Đo toàn hệ thống trên máy chủ thật và tổng duyệt: 54 hồ sơ qua API công khai, phát lại giao dịch, 538/538 bài an toàn | Xong | [báo cáo](eval/results/rehearsal-2026-12-05.md) |

## 2026-12-04

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead, M1, M2 | Kiểm tra giấy tờ trước khi đọc thẻ: mô hình loại và mặt giấy tờ DOC-1/r03, chất lượng ảnh; triển khai ARM64; CI chạy trên máy của Lead | Xong | [#130](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/130) |
| Lead | Hoàn thiện giao diện demo, các trang MLOps, sửa luồng thẩm định, một vai trò nhân viên | Xong | [#129](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/129) |
| Cả nhóm | Thử nghiệm với 5 người dùng (3–4/12), phỏng vấn và sửa theo góp ý | Xong | [báo cáo](docs/product/pilot-report.md) |

## 2026-12-03

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Thiết kế lại ứng dụng nhân viên: thanh trên cùng, trang thẩm định KYC, giám sát AI, trạng thái đang tải | Xong | [#128](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/128) |
| Lead | Trợ lý AML: hội thoại lưu theo thẩm định viên, lượt hỏi chạy ngoài giao dịch cơ sở dữ liệu; PRD thêm trợ lý (FR-19) | Xong | [#126](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/126), [#127](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/127) |

## 2026-12-02

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M1 | Gộp nhánh trợ lý AML: 12 công cụ chỉ đọc, kho văn bản pháp luật, nhật ký lưu vết, bộ đánh giá | Xong | [#125](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/125) |
| Lead | Trợ lý AML: vòng lặp công cụ do mô hình điều khiển, rào chắn dùng chung (dữ liệu cá nhân, con số có nguồn, lời khẳng định hành động), bộ đánh giá golden / redteam / false_refusal / holdout | Xong | [nhánh `chatbot/full-fixes`](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/126) |

## 2026-12-01

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Trợ lý AML: công cụ thật cho từng yêu cầu, cơ sở dữ liệu văn bản pháp luật từ nguồn chính thức, công cụ tra cứu luật, che số tài khoản | Xong | [#118](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/118), [#119](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/119), [#120](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/120), [#123](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/123) |
| M2 | Trợ lý AML: điều hướng câu hỏi, phản hồi của thẩm định viên, tóm tắt có căn cứ; nối tra cứu luật và nhật ký lưu vết | Xong | [#122](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/122), [#124](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/124) |
| M1 | Trợ lý AML: giao diện, câu chào, trích dẫn dẫn tới trang quy chuẩn | Xong | nhánh `chatbot/full` |

## 2026-11-30

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Trợ lý AML: hợp đồng công cụ, các công cụ thống kê cảnh báo, xu hướng, trôi dữ liệu, mạng lưới, từ điển ngân hàng | Xong | nhánh `m3/chatbot-*` |
| M2 | Trợ lý AML: API, rào chắn cho thẩm định viên, báo cáo đánh giá | Xong | nhánh `chatbot/full` |
| M1 | Trợ lý AML: hợp đồng dữ liệu, giao diện, bộ 60 câu đánh giá song ngữ và tấn công thử | Xong | nhánh `chatbot/full` |
| Lead | Truy vết: số token Gemini an toàn khi thiếu, cờ chặn đầu vào, kết quả chụp lại | Xong | [#106](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/106) |

## 2026-11-29

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Agent mở tài khoản lập một kế hoạch cho cả hồ sơ, chạy các bước theo đợt song song: 13,7 s → 6,1 s (D-043) | Xong | [#98](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/98) |
| Lead | Triton: máy chủ 26.10, kết quả giống hệt onnxruntime, bốn tiến trình xử lý an toàn với khoá chỉ mục khuôn mặt | Xong | [#97](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/97), [#100](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/100) |
| Lead | Demo tự chạy hồ sơ mẫu, bản đồ mạng lưới rửa tiền; trang cảnh báo chỉ hiện cuộc điều tra của chính nó | Xong | [#103](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/103), [#102](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/102) |
| Lead | `make test-integration`; log sử dụng AI gửi được từ worktree | Xong | [#99](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/99), [#101](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/101) |

## 2026-11-28

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | Triton làm nơi chạy các mô hình ONNX đã ghim (D-053) | Xong | [#96](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/96) |

## 2026-11-26

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M2 | Nhãn lý do ngắn gọn cho kết luận eKYC | Xong | [#66](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/66) |
| Lead | Trang quản trị như bảng truy vết: các lượt chạy, bước, thời gian, token, chi phí; hàng đợi rửa tiền dạng mạng lưới cụm | Xong | [#87](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/87), [#90](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/90), [#92](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/92) |

## 2026-11-25

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| Lead | LIVE-1 r02: mô hình kiểm tra người thật nhóm tự huấn luyện, ảnh giả lọt qua 41,2% → 7,1%; đưa vào phục vụ | Xong | [#80](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/80), [#81](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/81) |
| Lead | AML-1 r04: huấn luyện lại với khung 3 ngày, +3,0 điểm tỷ lệ bắt được; đưa vào phục vụ | Xong | [#75](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/75), [#76](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/76), [#83](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/83) |
| Lead | Giao diện nhân viên và khách hàng thiết kế lại, nối API thật; ngân hàng demo với 515.088 tài khoản IBM AML | Xong | [#72](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/72), [#79](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/79) |
| Lead | Truy vết riêng của nhóm: mỗi lượt chạy là một cây bước; ghi mô hình, token, chi phí của mọi lần gọi LLM | Xong | [#84](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/84), [#86](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/86), [#88](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/88) |
| Lead | Hồ sơ mẫu đi qua mọi bước; sửa 4 lỗi kiểm tra người thật và 4 lỗi AML tìm được khi duyệt | Xong | [#74](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/74), [#82](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/82), [#85](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/85), [#73](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/73), [#78](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/78) |

## 2026-11-24

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | L1 cho #12 (6 PR): bộ đo, bootstrap theo tài khoản, so với quy tắc B1, báo cáo tiếng Việt; đặc trưng đồ thị; #11 trên PaySim | Xong | [#36](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/36), [#42](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/42), [#38](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/38), [#44](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/44), [#39](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/39), [#45](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/45), [#50](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/50), [#52](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/52), [#51](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/51), [#53](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/53), [#54](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/54) |
| M3 | Agent điều tra: ghi chú tiếng Việt chỉ từ kết quả công cụ chỉ đọc; phần LLM chỉ được viết lại nếu giữ nguyên con số; công cụ tính tiền | Xong | [#49](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/49), [#58](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/58), [#41](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/41) |
| M2 | Bộ 160 tình huống tấn công thử song ngữ; rào chắn cho tác tử mở tài khoản; chạy 500 hồ sơ L2; nối hàng đợi với hồ sơ thật | Xong | [#56](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/56), [#59](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/59), [#47](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/47), [#57](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/57), [#55](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/55) |
| M1 | Tăng tốc phát hiện thẻ, danh sách trường OCR được phép, sửa hook trên Windows | Xong | [#46](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/46) |
| Lead | Ảnh hồ sơ qua đường dẫn ký một phút, mọi lần xem được lưu vết; giữ và xoá dữ liệu cá nhân; theo dõi hồ sơ trực tiếp | Xong | [#60](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/60), [#61](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/61), [#63](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/63) |
| Lead | Kết quả từng bước kiểm tra lưu ngay khi xong; mọi cảnh báo AML có ghi chú điều tra | Xong | [#64](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/64), [#62](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/62), [#70](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/70), [#67](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/67), [#68](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/68), [#71](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/71) |

## 2026-11-23

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M2 | Bộ chuyển đổi Gemini, tác tử lập kế hoạch trên điều kiện thật, rào chắn, danh sách đen #8, số lần thử #10; yêu cầu chụp lại thẻ | Xong | [#32](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/32), [#37](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/37) |
| Lead | Tập người thật mẫu; kiểm tra không ghi công AI trong commit | Xong | [#35](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/35), [#33](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/33) |
| Lead | API hàng đợi thẩm định; luồng mở tài khoản chạy trên tiến trình kiểm tra | Xong | [#30](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/30), [#31](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/31) |

## 2026-11-22

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M3 | Điểm vào phát lại giao dịch cho #12; mã lý do và nhãn tiếng Việt cho các yếu tố SHAP | Xong | [#12](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/12), [#13](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/13) |
| M2 | Bộ nhớ hồ sơ: graph mở tài khoản lưu theo hồ sơ trên Postgres; chạy hàng loạt L2 (Lead gộp từ PR #11) | Xong | [#20](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/20) |
| M1 | Huấn luyện mô hình giả mạo #4 (FRG-1 r01–r04), chia dữ liệu giả mạo, tập người thật mẫu (Lead gộp) | Xong | [#21](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/21) |
| Lead | Bảng cảnh báo, phát lại theo ngày làm việc, API và tiến trình phát lại; hồ sơ thẩm định, nhật ký lưu vết nối bằng mã băm; theo dõi trôi dữ liệu; sổ đăng ký mô hình | Xong | [#14](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/14), [#15](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/15), [#16](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/16), [#17](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/17), [#18](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/18), [#19](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/19), [#22](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/22), [#23](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/23), [#24](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/24), [#25](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/25), [#26](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/26), [#27](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/27), [#28](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/28), [#29](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/29) |

## 2026-11-21

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M1 | Khung chung cho các bước kiểm tra, bảng lưu kết quả; các bước khuôn mặt #5, #6, #7, #9 và ngưỡng trên khuôn mặt người Việt (Lead gộp) | Xong | [#8](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/8), [#9](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/9), [#10](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/10) |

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
| M2 | Làm lại tác tử trong `backend/ekyc/` | Đang làm | nhánh `nguyenconghuy` |

**Tổng kết ngày:** bước kiểm tra thật đầu tiên (#3) đã vào `main`; phần đặc trưng của #12 xong bốn hạng mục.

## 2026-11-17

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M2 | Dựng tác tử với dữ liệu thử | Đã gộp, sau đó gỡ ra (nằm ngoài `backend/ekyc/`) | [25e5686](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/25e5686) |
| Lead | Bước kiểm tra tạm (giả lập) trả về `error` thay vì `pass`: hồ sơ chạy trên bước kiểm tra tạm luôn vào hàng đợi thẩm định, không bao giờ ra GREEN | Xong | [ef36b38](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/ef36b38) |
| Lead | Gỡ thư mục `backend/Proj_test/` bị đẩy thẳng lên `main` | Xong | [8f5b276](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/8f5b276) |
| Cả nhóm | Họp tuần W1 | Xong | [biên bản](meetings/notes/2026-11-17-weekly-sync.md) |

## 2026-11-16

| Thành viên | Công việc | Trạng thái | Kết quả |
|---|---|---|---|
| M1 | Bản đầu của bảy phần: kiểm tra chất lượng ảnh và khuôn mặt, OCR, người thật, giả mạo giấy tờ, deepfake, trùng khuôn mặt, quy tắc và công cụ sinh CCCD | Đã duyệt (pull request #20, đóng); phần quy tắc CCCD và công cụ sinh thẻ được gộp ngày 18/11 | [2760340](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/2760340) |
| M2 | Bản thử tác tử, đẩy thẳng lên `main` | Đã gỡ ngày 17/11 | [db07263](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/commit/db07263) |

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
