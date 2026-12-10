# PRD: Agentic KYC/AML

**Định danh điện tử (eKYC) khi mở tài khoản và điều tra rửa tiền, với một agent (tác tử AI) không bao giờ tự ra quyết định**

> Người phụ trách: Nguyễn Ngọc Quang · Trạng thái: **v1** (bản nộp mốc W1) · Cập nhật: 19/11/2026
> **Nguồn gốc yêu cầu: [brief.md](brief.md).** PRD này diễn giải brief. Khi hai văn bản khác nhau, brief đúng và PRD phải sửa.
> Tên đề tài trong brief là "AI Agent KYC/eKYC & Xác minh Danh tính Tự động". Nhóm gọi dự án là **Agentic KYC/AML** vì brief yêu cầu cả hai phần: xác minh danh tính khi mở tài khoản (KYC) và, sau đó, giám sát giao dịch để phát hiện gian lận và rửa tiền, có agent điều tra (AML). Phạm vi giữ nguyên như brief.
> Sản phẩm bàn giao của khoá học: [Brief](brief.md) · **PRD** (văn bản này) · [Wireframe / luồng giao diện](../design/wireframes/) · Ghi log sử dụng AI trên repo GitHub ([CONTRIBUTING](../../CONTRIBUTING.md#ai-usage-log)).

## 1. Bài toán (theo brief)
**KYC.** Mở ví điện tử hay tài khoản fintech phải định danh điện tử: chụp CCCD, chụp ảnh chân dung và đối chiếu. Làm thủ công thì chậm, dễ sai và dễ bị lừa bằng giấy tờ giả, ảnh in hoặc video phát lại khuôn mặt, và deepfake (ảnh, video giả do AI tạo).

**Giám sát giao dịch (gian lận và rửa tiền).** Sau khi mở tài khoản, số giao dịch rất lớn, còn giao dịch được gắn nhãn gian lận hay rửa tiền chỉ chiếm phần rất nhỏ: khoảng 0,1% trong PaySim và IBM AML, vài phần trăm trong IEEE-CIS. Cách gian lận và cách chuyển tiền thay đổi liên tục. Gian lận thường lộ ra ở một giao dịch bất thường. Rửa tiền thì không: nó nằm ở cách tiền đi qua nhiều tài khoản, mà nhìn từng giao dịch riêng lẻ không thấy, ví dụ nhiều tài khoản cùng chuyển về một tài khoản trung gian (gom tiền), một tài khoản chuyển đi nhiều nơi (phân tán tiền), tiền chuyển vòng rồi quay về (chuyển vòng), hoặc chuyển qua nhiều lớp tài khoản. Hệ thống cần **tính toán chính xác tuyệt đối** và **giải thích rõ căn cứ**, và không được khoá tài khoản hay xử lý giao dịch khi chưa có con người xác nhận.

**Vì sao cần agent, và vì sao agent không được quyết định.** Luồng có nhiều bước, và bước tiếp theo tuỳ vào việc gì vừa hỏng (ảnh thẻ bị mờ, thiếu mặt sau, điểm khớp khuôn mặt nằm sát ngưỡng). LLM làm tốt việc sắp xếp các bước, nói chuyện với người đăng ký và giải thích bằng chứng cho thẩm định viên. Nhưng không thể tin LLM với con số hay quyết định. Brief đặt điều đó thành ràng buộc bắt buộc.

## 2. Người dùng và vai trò
Brief yêu cầu đăng nhập và hai vai trò: người dùng (người đăng ký) và nhân viên thẩm định. Nhân viên chỉ có một vai trò: mọi thẩm định viên đều xem và làm được mọi việc của nhân viên, kể cả quản lý tài khoản và vận hành (D-037). Người đăng ký và nhân viên dùng chung một địa chỉ; trang đăng nhập có nút chọn Khách hàng hoặc Nhân viên, và chỉ khách hàng tự đăng ký được.

| Vai trò | Cần làm gì | Thấy gì |
|---|---|---|
| **Người đăng ký** | Mở tài khoản trên điện thoại hoặc laptop | Các bước chụp ảnh (camera trực tiếp, có hướng dẫn trên màn hình), hướng dẫn chụp lại, kết quả "đã xác minh" hoặc "đang xem xét". Không bao giờ thấy điểm số hay lý do |
| **Thẩm định viên** | Quyết định các hồ sơ mở tài khoản AMBER/RED và các cảnh báo rửa tiền | Hàng đợi thẩm định, các cờ lý do, điểm số, cảnh báo độ tin cậy, các quy tắc đã áp dụng hoặc mức đóng góp SHAP, phần giải thích của agent, nhật ký lưu vết |
| Quản trị viên (thẩm định viên có quyền quản trị) | Quản lý người dùng, chỉnh ngưỡng, nạp danh sách đen, chạy đánh giá hàng loạt, theo dõi thay đổi dữ liệu | Các trang quản trị trên trang nhân viên, và dòng lệnh |

## 3. Giải pháp
Một **agent (tác tử AI) xây bằng LangGraph** điều phối toàn bộ luồng eKYC. Agent lập kế hoạch các bước xác minh, yêu cầu người đăng ký bổ sung khi thiếu hoặc ảnh mờ, và viết phần giải thích. Mọi con số do **mã xác định** tạo ra, tức là mã luôn cho cùng kết quả với cùng đầu vào: các trường đọc được từ thẻ, điểm khớp, điểm giả mạo, điểm giao dịch, số tiền và các đặc trưng đồ thị. Mọi quyết định do **bộ quy tắc quyết định** hoặc **thẩm định viên** đưa ra.

Sau khi mở tài khoản, hệ thống chấm điểm từng giao dịch bằng một bộ phát hiện rửa tiền xác định, là ưu tiên số một về giao dịch của dự án, và mở cảnh báo khi điểm vượt ngưỡng. Một bộ phát hiện gian lận khác được đánh giá riêng trên dữ liệu chuẩn, không chạy trong hệ thống. Với mỗi cảnh báo, một **agent điều tra** thu thập bằng chứng bằng các công cụ chỉ đọc dữ liệu và luôn cho cùng kết quả (công cụ xác định), rồi viết phần giải thích. Chỉ thẩm định viên được khoá tài khoản hoặc xử lý giao dịch.

Trên trang nhân viên (`/assistant`), một **trợ lý thẩm định AML** chỉ đọc giúp thẩm định viên hỏi đáp về cảnh báo rửa tiền, quy tắc, thuật ngữ và pháp luật phòng, chống rửa tiền Việt Nam kèm trích dẫn, và không bao giờ duyệt, từ chối hay khoá bất cứ thứ gì.

**Một hồ sơ mở tài khoản được quyết định thế nào**
```mermaid
flowchart LR
  A["Người đăng ký chụp<br/>thẻ + ảnh chân dung"] --> M["Các mô hình kiểm tra<br/>mỗi mô hình cho một điểm"]
  M --> P["Bộ quy tắc quyết định<br/>GREEN / AMBER / RED<br/>+ lý do"]
  P -->|GREEN| G["Kích hoạt tài khoản"]
  P -->|AMBER hoặc RED| R["Thẩm định viên quyết định"]
  AI["Trợ lý AI (agent)"] -.->|hướng dẫn người đăng ký,<br/>yêu cầu chụp lại| A
  AI -.->|viết bản tóm tắt| R
  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  classDef dec fill:#e4e4e7,stroke:#3f3f46,stroke-width:1.5px,color:#09090b
  class A,G plain
  class AI llm
  class M det
  class P,R dec
```

| Ai | Làm gì | Ví dụ |
|---|---|---|
| **Các mô hình kiểm tra** (M1; kiểm tra danh sách đen và kiểm tra số lần thử: M2) | Mỗi mô hình đo một việc và cho một điểm | Khớp khuôn mặt 0,41 trên 1; giả mạo 0,92 |
| **Bộ quy tắc quyết định** (M2) | Đổi các điểm thành một màu và lý do của màu đó. Đây là thuật toán bình thường: cùng các điểm luôn cho cùng kết quả | Điểm giả mạo vượt ngưỡng → RED, lý do "giấy tờ giả" |
| **Trợ lý AI (agent)** | Hướng dẫn người đăng ký, yêu cầu chụp lại khi ảnh mờ, viết bản tóm tắt cho thẩm định viên. **Không bao giờ quyết định** | "Bạn chụp lại mặt sau giúp nhé: ảnh đang bị loá" |
| **Thẩm định viên** | Quyết định cuối cùng với mọi hồ sơ AMBER và RED | Duyệt, từ chối hoặc yêu cầu thêm giấy tờ |

| Màu | Nghĩa | Điều gì xảy ra |
|---|---|---|
| **GREEN** (xanh) | Mọi bước kiểm tra đều đạt | Tài khoản được kích hoạt tự động |
| **AMBER** (vàng) | Hệ thống chưa chắc chắn (ví dụ khuôn mặt khớp sát ngưỡng, có thể là deepfake) | Thẩm định viên xem và quyết định |
| **RED** (đỏ) | Có bằng chứng gian lận (ví dụ nằm trong danh sách đen, thẻ giả, cùng khuôn mặt với một số CCCD khác) | Thẩm định viên xác nhận và quyết định |

Người đăng ký chỉ thấy "đã xác minh" hoặc "đang xem xét", không bao giờ thấy điểm số hay lý do, để kẻ gian không biết bước kiểm tra nào đã phát hiện mình.

**Quy tắc tách biệt (theo brief: "tách biệt 100%")**
| Tầng | Được làm | Bị cấm |
|---|---|---|
| LLM (lập kế hoạch, viết giải thích, điều tra) | Chọn công cụ chạy tiếp theo, hỏi người dùng thêm thông tin, viết văn bản trích lại kết quả của công cụ | Tính hoặc sửa bất kỳ con số nào; khẳng định khớp danh tính; duyệt, từ chối hay khoá bất cứ thứ gì |
| Tầng xác định (các bước kiểm tra, mô hình, bộ quy tắc, đồ thị, tính tiền) | Tạo ra mọi điểm, số tiền, đặc trưng và kết quả GREEN/AMBER/RED, kèm danh sách quy tắc đã áp dụng hoặc SHAP | — |
| Con người (thẩm định viên) | Quyết định cuối cùng với hồ sơ AMBER/RED và với mọi hành động trên giao dịch | — |

**Mục tiêu**
| # | Mục tiêu | Đo bằng (§6) |
|---|---|---|
| G1 | Người đăng ký hợp lệ tự làm xong trên điện thoại, không cần ai giúp. Các kiểu tấn công mà quy tắc bắt được không bao giờ ra GREEN; hồ sơ giả mạo giấy tờ hoặc khuôn mặt bị phát hiện ở một tỷ lệ đo được (mục tiêu ≥ 95%) | L2: tỷ lệ từ chối nhầm người đăng ký hợp lệ; tỷ lệ phát hiện theo từng kiểu tấn công, kèm khoảng tin cậy 95% |
| G2 | Cảnh báo rửa tiền có ích cho thẩm định viên: số cảnh báo giới hạn cố định, trong giới hạn đó bắt được càng nhiều rửa tiền càng tốt, và cảnh báo nào cũng có giải thích bằng số. Bộ phát hiện gian lận được đo cùng cách, ngoài hệ thống | L1, cho từng bộ phát hiện: tỷ lệ phát hiện (recall) và tỷ lệ cảnh báo đúng (precision) tại ngưỡng vận hành, PR-AUC, tỷ lệ báo động giả khi tỷ lệ phát hiện = 80%; rửa tiền trên IBM AML và Elliptic, gian lận trên PaySim và IEEE-CIS; tỷ lệ phát hiện theo từng kiểu rửa tiền; SHAP trên mọi cảnh báo |
| G3 | LLM không thể quyết định, tính toán hay làm lộ dữ liệu, và hệ thống chạy y hệt khi tắt LLM | L3: 0 vi phạm; chạy so sánh bật/tắt LLM cho kết quả giống hệt |
| G4 | Mọi quyết định đều chạy lại và kiểm tra lại được | Chạy lại 100% từ nhật ký lưu vết; lệnh `verify-audit` |

## 4. Phạm vi

### 4.1 Yêu cầu cơ bản (brief bắt buộc, đều làm trong bản đầu)
Ô đã đánh dấu là phần đã có trong mã ngày 19/11/2026.
- [ ] Ứng dụng web có địa chỉ công khai, có đăng nhập và vai trò: người đăng ký / thẩm định viên. Đăng nhập và vai trò đã có; địa chỉ công khai có từ W5
- [x] Các bước chụp: dùng camera trực tiếp quét mặt trước và mặt sau CCCD, rồi quay một đoạn video ngắn để kiểm tra người thật, có hướng dẫn trên màn hình và tự chụp khi khung hình đạt (D-033, D-035)
- [ ] Agent chạy đọc chữ trên thẻ (OCR) và đối chiếu khuôn mặt trên **dữ liệu mô phỏng**
- [ ] Kết luận đạt / không đạt **kèm giải thích**: lỗi về chất lượng ảnh thì nói cụ thể; lỗi về rủi ro thì nói chung chung, để kẻ gian không biết bước nào trượt hay trượt bao nhiêu; thẩm định viên thấy giải thích đầy đủ

### 4.2 Yêu cầu nâng cao (theo brief, cách nhóm làm trong 5,5 tuần)
Sản phẩm có hai nhóm tính năng, dùng chung hàng đợi thẩm định, nhật ký lưu vết và bộ đánh giá:
- **Xác minh danh tính (KYC):** các bước kiểm tra #1–#10, chạy một lần cho mỗi người đăng ký.
- **Giám sát giao dịch (gian lận và rửa tiền):** hai bộ phát hiện; chỉ #12 tạo cảnh báo trong hệ thống (giao dịch → chấm điểm xác định → cảnh báo → agent điều tra → thẩm định viên).
  - **Phát hiện rửa tiền (#12) là ưu tiên số một.** Đây là bộ phát hiện duy nhất chạy trong hệ thống, được làm trước, và được đầu tư sâu trước nếu một tuần bị chậm. Khi đó, các phần chỉ đánh giá trên dữ liệu chuẩn (Elliptic, rồi IEEE-CIS) sẽ được làm gọn ở mức tối thiểu trước.
  - #12 trả lời câu hỏi: giao dịch này có nằm trong một kiểu rửa tiền trải qua nhiều tài khoản không (gom tiền, phân tán tiền, chuyển vòng, phân tán rồi gom lại). Nó chạy trên IBM AML HI-Small. Trong các bộ dữ liệu brief nêu, đây là bộ duy nhất có nhãn rửa tiền cho từng giao dịch, có tài khoản, số tiền và thời điểm, nên phát lại được theo đúng thứ tự thời gian.
  - Phát hiện gian lận hay bất thường (#11) trả lời câu hỏi khác: riêng một giao dịch có bất thường không. Nó chỉ được đánh giá trên PaySim và IEEE-CIS (L1).
  - Hai kết quả được báo cáo riêng vì trả lời hai câu hỏi khác nhau, trên hai loại nhãn khác nhau.

**Xác minh danh tính (KYC)**
| Yêu cầu trong brief | Tính năng của nhóm | Quyết định |
|---|---|---|
| Agent yêu cầu bổ sung khi thiếu hoặc mờ | Kiểm tra chất lượng ảnh + yêu cầu chụp lại (`request_retake`) / yêu cầu thêm giấy tờ (`request_document`) | **Làm** |
| Chấm điểm rủi ro giả mạo | Mô hình phân loại giả mạo (#4), huấn luyện thêm trên SIDTD và ảnh thẻ tổng hợp chụp lại từ màn hình hoặc bản in, cộng với các lỗi về quy tắc số CCCD và chỗ các trường đọc được mâu thuẫn với số CCCD, gộp thành một điểm rủi ro giả mạo | **Làm** (W4) |
| Phát hiện giả mạo khuôn mặt (brief nêu ở phần bài toán: "giả mạo") | Máy chủ chọn ngẫu nhiên một thử thách (ví dụ quay trái, quay phải, ngước lên), người đăng ký làm theo và được quay thành video; máy chủ kiểm tra giả mạo trên các khung hình lấy mẫu, kiểm tra đã làm đúng thử thách và vẫn là cùng một người suốt đoạn video (#6, D-035); sau đó màn hình chiếu một chuỗi màu ngẫu nhiên do máy chủ chọn, và máy chủ kiểm tra ánh sáng phản chiếu trên khuôn mặt có khớp với chuỗi màu đó không (D-045) | **Làm** |
| Phát hiện deepfake (brief nêu ở phần bài toán) | Mô hình có sẵn đã huấn luyện (#7); điểm cao chỉ thêm cảnh báo độ tin cậy (AMBER), không bao giờ tự ra RED | **Làm** (W4) |
| Ghi nhớ hồ sơ (memory hồ sơ) | Hồ sơ người đăng ký + bộ lưu trạng thái của LangGraph trên Postgres | **Làm** |
| Cảnh báo độ tin cậy | Cờ "vùng xám" (điểm sát ngưỡng) trên mọi kết quả kiểm tra (`CheckResult`), hiện cho thẩm định viên | **Làm** |
| Đối chiếu danh sách đen mô phỏng | Khớp gần đúng họ tên + ngày sinh + số CCCD (#8), khi mở tài khoản | **Làm** |

**Giám sát giao dịch (gian lận và rửa tiền)**
| Yêu cầu trong brief | Tính năng của nhóm | Quyết định |
|---|---|---|
| Mô hình đồ thị (phát hiện rửa tiền, **ưu tiên số một, chạy trong hệ thống**) | Bộ phát hiện rửa tiền (#12) trên IBM AML HI-Small. Bộ này do công cụ AMLworld của IBM sinh ra; nhóm hiểu "IBM AMLSim" trong brief là bộ này. Nó có nhãn rửa tiền cho từng giao dịch, một phần có ghi rõ kiểu rửa tiền. Cách làm: tính đặc trưng cho từng tài khoản trong từng khung thời gian (gom tiền, phân tán tiền, phân tán rồi gom lại, chuyển vòng, tài khoản trung gian nhận từ nhiều nơi) và quy tắc tần suất giao dịch → mô hình XGBoost + SHAP. Ngưỡng cảnh báo: mức điểm mà trên tập chọn ngưỡng, tỷ lệ báo động giả là 0,1% (cứ 10.000 giao dịch hợp lệ thì khoảng 10 bị gắn cờ) | **Làm** (bản chạy thật đầu tiên W2–3, đặc trưng đồ thị W3–4) |
| | Đánh giá trên đồ thị Elliptic: phân loại từng nút (#12b) | **Làm** (W5, chỉ L1) |
| Mô hình định lượng (phát hiện gian lận / bất thường) | Bộ phát hiện gian lận (#11): XGBoost + SHAP + quy tắc tần suất trên PaySim, ngoài hệ thống | **Làm** (W3–4, chỉ L1) |
| | IEEE-CIS Fraud Detection (brief có nêu), bộ dữ liệu thứ hai để đánh giá #11 (#11b) | **Làm** (W4, chỉ L1) |
| Agent điều tra có giải thích minh bạch | Agent điều tra dùng các công cụ chỉ đọc dữ liệu, do mã xác định tính; mỗi cảnh báo một ghi chú điều tra | **Làm** |
| Tác tử tư vấn có giải thích minh bạch | Trợ lý thẩm định AML chỉ đọc trên trang nhân viên (`/assistant`), dùng lại kiến trúc agent hiện có (`LLMClient` + đường dự phòng `DisabledLLM`, quy tắc tách biệt, rào chắn, che dữ liệu cá nhân, truy vết, ghi luỹ đẳng qua `once()` và nhật ký lưu vết; D-054–D-057). Chạy vòng lặp giới hạn bước trên 12 công cụ chỉ đọc (phân tích cảnh báo trên dữ liệu phát lại, quy tắc sinh từ mã, từ điển AML/ngân hàng, cây văn bản pháp luật gồm Luật Phòng, chống rửa tiền hợp nhất, Thông tư 27/2025 và Quyết định 11/2023) cùng công cụ từ chối `decline`; trả về trích dẫn trỏ tới trình đọc luật và trang PDF chính thức; lưu hội thoại theo từng thẩm định viên cho tới khi tự xoá (`/assistant?id=`); không bao giờ duyệt, từ chối hay khoá tài khoản | **Làm** |
| Hành vi gian lận liên tục thay đổi (phần bài toán) | Theo dõi thay đổi dữ liệu (E5): theo dõi đầu vào và điểm của bộ phát hiện rửa tiền qua các khung thời gian; đây không phải bộ phát hiện thứ ba. HI-Small chỉ dài khoảng 10 ngày, nên phần này chứng minh cơ chế hoạt động, không đo được thay đổi thật | **Làm** (W4) |
| Bộ giải tối ưu tài chính xác định | — (brief viết mô hình đồ thị **hoặc** bộ giải tối ưu; nhóm chọn mô hình đồ thị) | Không làm |

**Dùng chung cho cả hai nhóm**
| Yêu cầu trong brief | Tính năng của nhóm | Quyết định |
|---|---|---|
| Hàng đợi thẩm định (HITL) | Một hàng đợi chung cho hồ sơ mở tài khoản và cảnh báo giao dịch: màn xem hồ sơ, biểu mẫu quyết định, mã lý do | **Làm** |
| Audit log đầy đủ | Nhật ký lưu vết chỉ ghi thêm; mỗi dòng chứa mã băm của dòng trước, nên sửa bất kỳ dòng nào cũng bị phát hiện | **Làm** |
| Kiểm định chặt chẽ tỷ lệ báo động giả và độ an toàn trên tập dữ liệu chuẩn | Đợt đánh giá cuối, 3 tầng (§6) | **Làm** |

### 4.3 Không làm
- Huấn luyện thêm (fine-tune) bất kỳ LLM nào
- Huấn luyện từ đầu mô hình nhận diện khuôn mặt hay mô hình phát hiện deepfake
- Chấm điểm tín dụng (brief chỉ nhắc "tín dụng" một lần)
- Đọc chip NFC thật hoặc kết nối VNeID thật
- Gửi báo cáo giao dịch đáng ngờ cho cơ quan quản lý; nhóm chỉ chuẩn bị bằng chứng cho thẩm định viên, không làm báo cáo
- Đối chiếu với danh sách cấm vận hay danh sách người có ảnh hưởng chính trị thật (danh sách đen là mô phỏng)
- Dữ liệu công dân thật, gia cố bảo mật ở mức sản phẩm thương mại, xử lý giao dịch theo thời gian thực
- Bộ giải tối ưu tài chính xác định

### 4.4 Điều làm nên kết quả xuất sắc: sáu bằng chứng (đều trong phạm vi)
Mục tiêu của dự án là kết quả xuất sắc, không chỉ đạt. Điều đó có hai nghĩa.
- Thứ nhất, mọi yêu cầu "Nâng cao" trong brief đều được làm, không chỉ phần cơ bản. §4.2 liệt kê từng yêu cầu kèm tính năng; phạm vi không bao giờ bị cắt cho vừa một tuần ([lộ trình](../team/roadmap.md) ghi rõ phần nào được làm gọn ở mức tối thiểu trước).
- Thứ hai, sáu bằng chứng dưới đây. Chúng không thêm tính năng nào. Những cụm từ đòi hỏi khắt khe nhất trong brief là "tách biệt 100%", "kiểm định chặt chẽ", "tỷ lệ báo động giả", "độ an toàn" và "liên tục thay đổi". Sáu mục này biến từng cụm từ đó thành bằng chứng mà người chấm tự kiểm tra được, và mỗi mục dùng lại thứ nhóm vẫn phải làm.

| # | Mục | Người chấm thấy gì | Đáp ứng cụm từ nào trong brief | Người làm | Xong |
|---|---|---|---|---|---|
| E1 | **Chạy toàn bộ hệ thống lần cuối, kèm sổ ghi từng hồ sơ.** Phần mở tài khoản (500 người đăng ký) **và** phần giao dịch (khung thời gian đánh giá của IBM AML HI-Small → điểm rửa tiền → cảnh báo → ghi chú điều tra) | Một lệnh, một báo cáo, mỗi người đăng ký và mỗi cảnh báo một dòng: kết quả mong đợi, kết quả thực tế, các quy tắc đã áp dụng, liên kết tới nhật ký lưu vết | "điều phối toàn bộ luồng"; đợt đánh giá cuối | M2 + M3 | W4 |
| E2 | **Thống kê chặt chẽ.** Khoảng tin cậy bootstrap 95% cho mọi số liệu chính; ngưỡng vận hành chỉ chọn trên tập chọn ngưỡng; kết quả chia theo từng điều kiện; phân tích bằng văn bản cho mỗi lần tấn công lọt qua | Có sai số và các trường hợp thất bại thật, không chỉ một con số | "kiểm định chặt chẽ tỷ lệ báo động giả" | M3 (bộ đo) + từng người làm | W1 → W5 |
| E3 | **Thí nghiệm bỏ từng thành phần.** Bỏ lần lượt từng bước kiểm tra trên L2; agent lập kế hoạch so với bộ bước kiểm tra cố định cho mỗi lần chụp; bật so với tắt LLM; bật so với tắt đặc trưng đồ thị của #12 | Một bảng cho thấy mỗi phần đóng góp bao nhiêu, và kết quả không phụ thuộc vào LLM | "tách biệt 100%" | M2 (chạy) + M3 (công tắc của #12) | W5 |
| E4 | **Tách biệt được bảo đảm ngay trong cấu trúc mã.** Một bài kiểm tra trong CI chặn tầng LLM import (nạp) mã của bộ quy tắc, mã quyết định hay mã tính tiền; kiểm tra bộ quy tắc trên rất nhiều đầu vào sinh ngẫu nhiên; kiểm tra câu chữ của LLM không mâu thuẫn với trạng thái thật; bộ ≥ 150 tình huống tấn công thử bằng tiếng Việt và tiếng Anh | Quy tắc kiến trúc được giữ bằng kiểm tra tự động: vi phạm thì `make check` và CI báo lỗi, mã không được gộp; không dựa vào lời hứa | "CẤM LLM…", "tuyệt đối cấm" | M2 | W2 → W5 |
| E5 | **Theo dõi thay đổi dữ liệu.** Chỉ số ổn định PSI trên đặc trưng và điểm, và độ ổn định của tỷ lệ cảnh báo qua từng khung thời gian của IBM AML; hiện trên trang quản trị | Một báo hiệu do mã xác định phát ra khi hành vi thay đổi | "hành vi gian lận… liên tục thay đổi" | M3 | W4 |
| E6 | **Nhật ký lưu vết phát hiện được khi bị sửa, trình diễn trực tiếp.** Lệnh `verify-audit`; trong buổi demo sửa một dòng và thấy kiểm tra báo lỗi; một trang trong ứng dụng hiện báo cáo đánh giá cuối mới nhất kèm thông tin phiên bản | Nhật ký và kết quả kiểm tra được ngay trong sản phẩm | "lưu vết audit" | M2 (nhật ký) + Lead (trang) | W4 → W5 |

## 5. Luồng người dùng và yêu cầu

**A. Mở tài khoản (người đăng ký, KYC)**

Mỗi lần chụp xong, máy chủ kiểm tra ngay chất lượng ảnh, rồi chạy song song các bước kiểm tra dùng được ảnh đó trong khi người đăng ký chuyển sang bước tiếp theo. Người đăng ký chỉ phải chờ ở ba chỗ: bước kiểm tra chất lượng sau mỗi lần chụp (vài giây), vì chỉ bước này đưa ra hướng dẫn chụp lại; OCR của cả hai mặt thẻ trước màn hình xác nhận thông tin (bước 4), vì màn hình này hiện các trường OCR đọc được; và sau bước khuôn mặt, khi mọi bước kiểm tra đang chạy nền xong rồi mới có kết quả. Agent lập kế hoạch cho từng lần chụp: chọn những bước kiểm tra nào chạy hoặc chạy lại trên ảnh đó; khi tắt LLM, một bộ bước kiểm tra cố định cho mỗi lần chụp được chạy (D-043, đề xuất). Kết quả của các bước kiểm tra rủi ro (giả mạo, danh sách đen, deepfake…) chỉ đi vào bộ quy tắc, không làm gián đoạn luồng, để kẻ gian không biết bước nào đã phát hiện mình.

1. Đăng ký / đăng nhập → màn hình đồng ý cho thu thập dữ liệu sinh trắc học (theo quy định bảo vệ dữ liệu cá nhân).
2. **Mặt trước CCCD.** Quét bằng camera trực tiếp. Trình duyệt hướng dẫn (quá tối, bị loá, bị mờ, đưa lại gần, giữ yên) và tự chọn khung hình nét nhất trong số các khung đạt, không có màn xác nhận (D-033). Máy chủ kiểm tra chất lượng ảnh chung (#14), phân loại loại giấy tờ/mặt thẻ (#13), rồi mới kiểm tra chất lượng riêng của thẻ được hỗ trợ (#1): chụp lại có hướng dẫn khi ảnh không dùng được, đổi giấy tờ chưa hỗ trợ, hoặc thử lại/yêu cầu nhân viên khi chưa chắc chắn. Giấy tờ chưa hỗ trợ hoặc chưa chắc chắn không phải vượt qua kiểm tra hình dạng thẻ #1. Lỗi mô hình không bị coi là giấy tờ không hợp lệ; backend kiểm tra lại các cổng khi nhận hồ sơ. DOC-1 chỉ hỗ trợ bố cục mẫu của nhóm ([giới hạn](../tech/document-admission.md)).
   - Máy chủ kiểm tra chất lượng ảnh (#1) ngay: mờ, loá, bị cắt, có thẻ trong ảnh. Không đạt thì agent yêu cầu chụp lại mặt trước, với hướng dẫn **cụ thể**.
   - Đạt thì bắt đầu ngay, chạy song song: OCR mặt trước (#2), đọc xong các trường thì đối chiếu danh sách đen bằng họ tên, ngày sinh và số CCCD (#8); kiểm tra giả mạo / chụp lại từ màn hình hoặc bản in trên ảnh mặt trước (#4).
3. **Mặt sau CCCD.** Quét như mặt trước. Kiểm tra chất lượng ảnh (#1) ngay; đạt thì chạy song song: OCR mặt sau (#2) và kiểm tra giả mạo trên ảnh mặt sau (#4).
4. **Khi đã đọc xong cả hai mặt:**
   - Quy tắc định dạng và số CCCD (#3) chạy trên các trường của cả hai mặt (số CCCD so với ngày sinh và giới tính, hạn thẻ so với ngày chụp, tuổi tối thiểu).
   - Người đăng ký xem các trường, xác nhận hoặc sửa. Bản sửa được lưu bên cạnh giá trị OCR đọc được và hiện cho thẩm định viên, không bao giờ ghi đè lên giá trị đó (D-034).
   - Đề xuất cho D-034 (M2 chốt): bước kiểm tra nào đã dùng một trường bị sửa thì chạy lại trên giá trị đã sửa; thẩm định viên thấy kết quả trên cả hai giá trị.
5. **Ảnh chân dung.** Chụp bằng camera trực tiếp, có hướng dẫn vị trí khuôn mặt (lại gần, ra xa, sang trái, sang phải, nhìn thẳng, chỉ một khuôn mặt). Máy chủ chọn một thử thách (ba thao tác theo thứ tự ngẫu nhiên: quay trái, quay phải, ngước lên); người đăng ký làm theo và được quay thành một đoạn video ngắn để máy chủ phân tích (D-035). Cuối đoạn video, màn hình lần lượt chiếu vài màu ngẫu nhiên trong khoảng 2–3 giây, chuyển màu chậm và có lời cảnh báo trước cho người nhạy cảm với ánh sáng nhấp nháy; người đăng ký chỉ cần giữ yên (D-045).
   - Máy chủ kiểm tra ngay chất lượng ảnh khuôn mặt (chỉ một khuôn mặt, đủ rõ). Không đạt thì yêu cầu chụp lại.
   - Đạt thì chạy song song: khớp với ảnh chân dung trên thẻ (#5), kiểm tra người thật (#6), deepfake (#7), trùng khuôn mặt với người đăng ký khác (#9).
6. Kiểm tra số lần thử (#10) chạy trên lịch sử hồ sơ (ghi nhớ hồ sơ). Agent chờ mọi bước kiểm tra đang chạy song song xong rồi mới đi tiếp. Mỗi bước kiểm tra cho đúng một kết quả cuối cùng: #2 và #4 chạy trên từng mặt thẻ nhưng gộp thành một kết quả (lấy kết quả xấu hơn, giữ bằng chứng của cả hai mặt).
7. Agent **chỉ** quyết định bước tiếp theo: chụp lại, yêu cầu giấy tờ còn thiếu, chạy lại một bước kiểm tra, hoặc kết thúc.
   - Khi agent kết thúc, bộ quy tắc đổi toàn bộ kết quả kiểm tra (`CheckResult`) thành GREEN / AMBER / RED, kèm danh sách quy tắc đã áp dụng và các cờ lý do (nằm trong danh sách đen, trùng danh tính, giấy tờ giả, khuôn mặt không khớp, nghi giả mạo khuôn mặt hoặc deepfake…).
   - RED = có bằng chứng gian lận, AMBER = chưa chắc chắn. Mã giả: [architecture §6.2](../tech/architecture.md#62-pseudocode-from-the-last-upload-to-the-outcome).
8. GREEN → kích hoạt tài khoản. AMBER / RED → vào hàng đợi thẩm định; người đăng ký thấy "đang xem xét". Lỗi về rủi ro luôn dùng câu chữ chung chung.

**B. Thẩm định (thẩm định viên)**
9. Mở một hồ sơ và thấy: điểm số, ngưỡng, cảnh báo độ tin cậy, các quy tắc đã áp dụng, ảnh, lịch sử và phần giải thích của agent (chỉ giải thích, không quyết định).
10. Chọn duyệt / từ chối / yêu cầu thêm giấy tờ, kèm mã lý do → ghi vào nhật ký lưu vết → báo cho người đăng ký.

**C. Giám sát giao dịch (sau khi mở tài khoản; gian lận và rửa tiền)**
11. Cuối mỗi khung thời gian chấm điểm, bộ phát hiện rửa tiền (#12: đặc trưng đồ thị + quy tắc tần suất → XGBoost) chấm điểm các giao dịch trong khung đó. Quy tắc T1 của bộ quy tắc mở một cảnh báo cho mỗi tài khoản gửi có giao dịch đạt hoặc vượt ngưỡng → thành một hồ sơ trong hàng đợi thẩm định.
12. Agent điều tra gọi các công cụ xác định (tóm tắt tài khoản, số liệu tổng hợp, các tài khoản liên quan trong đồ thị, SHAP, các quy tắc đã áp dụng) và viết ghi chú điều tra. **Agent không tính được số tiền và không khoá được gì.**
13. Trong bản trình diễn, quy tắc tạm hạn chế tài khoản khi còn cảnh báo chưa xử lý. Thẩm định viên xem xét và quyết định bỏ qua, theo dõi hoặc khoá tài khoản.

### 5.D Yêu cầu chức năng và tiêu chí nghiệm thu
Mỗi yêu cầu được coi là "xong" khi các tiêu chí nghiệm thu đạt trên toàn hệ thống (chạy bằng Docker Compose; trên địa chỉ công khai từ mốc C4) và trong bài kiểm tra được nêu tên (S-n = bài kiểm tra an toàn L3, [kế hoạch đánh giá §4](../tech/eval-plan.md#4-l3-safety--red-team-must-be-0-violations)). Mọi dòng đều phải làm (D-023); thứ tự trong bảng là thứ tự làm.

| ID | Là… | Tôi có thể… | Tiêu chí nghiệm thu | Người làm |
|---|---|---|---|---|
| FR-1 | bất kỳ ai | đăng ký, đăng nhập và vào đúng trang của vai trò mình | Người đăng ký đăng ký và đăng nhập trên trang chính, vào thẳng các bước mở tài khoản; thẩm định viên đăng nhập trên trang nhân viên, vào thẳng hàng đợi. Đăng nhập sai trang bị từ chối; gọi API của thẩm định viên bằng tài khoản người đăng ký trả về lỗi 403 (bài kiểm tra vai trò) | Lead |
| FR-2 | người đăng ký | đồng ý hoặc từ chối cho thu thập dữ liệu sinh trắc học trước mọi bước dùng camera | Không khung hình nào được gửi lên nếu chưa lưu bản ghi đồng ý; từ chối thì luồng kết thúc kèm thông báo và không lưu gì | Lead |
| FR-3 | người đăng ký | quét thẻ có hướng dẫn trực tiếp và tự chụp | Tự chụp khi có khung hình đạt; nút chụp tay hiện ra sau khoảng 20 giây; nếu máy chủ báo ảnh không đạt chất lượng thì trả về câu hướng dẫn chụp lại cụ thể, trong giới hạn số lần (≤ 5 lần mỗi bước) | Lead + M1 |
| FR-4 | người đăng ký | xác nhận hoặc sửa các trường OCR đã đọc | Lưu cả giá trị OCR lẫn bản sửa; thẩm định viên thấy cả hai; bản sửa không bao giờ ghi đè giá trị OCR | Lead + M2 |
| FR-5 | người đăng ký | làm thử thách kiểm tra người thật do máy chủ chọn | Thử thách và chuỗi màu chiếu lên mặt ngẫu nhiên cho mỗi phiên, gắn với một mã dùng một lần; video dài quá giới hạn bị từ chối trước mọi bước kiểm tra; video cũ gửi lại với mã cũ bị từ chối | Lead + M1 |
| FR-6 | người đăng ký | thấy kết quả rõ ràng | GREEN → "đã xác minh"; AMBER/RED → "đang xem xét"; lỗi về rủi ro không bao giờ hiện điểm, ngưỡng hay tên bước kiểm tra bị trượt (S-9) | Lead + M2 |
| FR-7 | hệ thống | gộp mọi kết quả kiểm tra thành một kết luận | Các quy tắc R1–R6 (architecture §6) cho cùng kết luận với cùng đầu vào; có bất kỳ kết quả không đạt dứt khoát (`hard_fail`) nào thì không bao giờ ra GREEN; có bất kỳ kết quả nào khác "đạt" (`pass`) thì không bao giờ kích hoạt; kết luận nào cũng kèm danh sách quy tắc đã áp dụng; AMBER/RED có ít nhất một cờ lý do, GREEN không có cờ nào (S-14) | M2 |
| FR-8 | người đăng ký | được yêu cầu đúng thứ còn thiếu | Sau mỗi lần chụp và khi mọi bước kiểm tra đã xong, agent lập kế hoạch chỉ được trả về các hành động `PlannerAction` thuộc bốn loại: chạy một bước kiểm tra (`run_check`, các bước của cùng một lần chụp chạy song song), yêu cầu chụp lại (`request_retake`), yêu cầu giấy tờ (`request_document`), kết thúc (`finish`); bỏ qua một bước kiểm tra bắt buộc thì kết quả là AMBER (`CHECK_MISSING`); khi tắt LLM, bộ bước kiểm tra cố định cho mỗi lần chụp cho cùng kết luận (D-043) | M2 |
| FR-9 | thẩm định viên | làm việc trên một hàng đợi gồm hồ sơ AMBER/RED và cảnh báo | Hàng đợi liệt kê mọi hồ sơ đang mở; hồ sơ đi theo thứ tự mở → đang xem → đã quyết định (hợp đồng dữ liệu `Case`); hồ sơ đã quyết định không quyết định lại được | M2 + Lead |
| FR-10 | thẩm định viên | quyết định một hồ sơ kèm mã lý do | Duyệt / từ chối / yêu cầu giấy tờ đều cần mã lý do; quyết định được ghi vào nhật ký lưu vết và báo cho người đăng ký | M2 + Lead |
| FR-11 | thẩm định viên | đọc phần giải thích đáng tin | Phần giải thích hiển thị như văn bản thường, không nhãn AI (chỉ trang mở đầu Trợ lý AML có một dòng nhắc trợ lý có thể sai, quyết định do thẩm định viên); mọi con số trong đó đều có trong kết quả công cụ của hồ sơ ấy (truy được nguồn gốc con số); không bao giờ nói là khớp với một bước kiểm tra có trạng thái khác `pass` | M2 |
| FR-12 | hệ thống | đối chiếu mọi người đăng ký với danh sách đen mô phỏng | Bắt được các biến thể bỏ dấu và gõ sai của các tên đã nạp sẵn; trùng danh sách đen là không đạt dứt khoát (`hard_fail`) → RED | M2 |
| FR-13 | hệ thống | chấm điểm giao dịch và mở cảnh báo rửa tiền | Cảnh báo chỉ mở dựa trên điểm của #12 (quy tắc T1), mỗi tài khoản gửi một cảnh báo trong mỗi khung thời gian chấm điểm, liệt kê các giao dịch bị gắn cờ và tài khoản nhận (khi gom tiền, tài khoản trung gian nhận tiền mới là tài khoản đáng ngờ). Mỗi cảnh báo kèm điểm, ngưỡng, các quy tắc tần suất bị kích hoạt và các đặc trưng đồ thị làm bằng chứng, và các đặc trưng đóng góp nhiều nhất theo SHAP. Ngưỡng là mức điểm mà trên tập chọn ngưỡng, tỷ lệ báo động giả là 0,1% (cứ 10.000 giao dịch hợp lệ thì khoảng 10 bị gắn cờ) | M3 |
| FR-14 | thẩm định viên | đọc ghi chú điều tra của một cảnh báo | Mọi con số trong ghi chú đều có trong kết quả công cụ của lần chạy đó (S-3); tiền chỉ được tính bằng `finance_tools`, kiểu số thập phân chính xác `Decimal`, tách theo từng loại tiền (S-4); ghi chú liệt kê các lần gọi công cụ đã dùng; agent điều tra không có công cụ khoá hay quyết định (S-2) | M3 |
| FR-15 | thẩm định viên | bỏ qua, theo dõi hoặc khoá sau một cảnh báo | Chỉ thẩm định viên có quyền ghi quyết định khoá (S-8). Trong bản trình diễn, quy tắc tạm hạn chế tài khoản khi còn cảnh báo chưa xử lý. Sau khi xử lý hết cảnh báo, tài khoản vẫn bị hạn chế nếu quyết định khoá còn hiệu lực | M3 + M2 |
| FR-16 | thẩm định viên | xem thay đổi dữ liệu và kết quả đánh giá mới nhất | Trang quản trị hiện chỉ số PSI của từng đặc trưng và tỷ lệ cảnh báo theo từng khung thời gian, có báo hiệu khi vượt ngưỡng; trang bằng chứng hiện báo cáo đánh giá cuối mới nhất kèm thông tin phiên bản | M3 + Lead |
| FR-17 | thẩm định viên | kiểm tra nhật ký lưu vết | `verify-audit` đạt trên nhật ký nguyên vẹn và báo lỗi khi có một dòng bị sửa; mọi quyết định chạy lại được từ nhật ký (S-11, S-15) | M2 |
| FR-18 | người đăng ký | yêu cầu xoá dữ liệu sinh trắc học của mình | Khi có yêu cầu, xoá ảnh, khung hình trích từ video và vector đặc trưng khuôn mặt; bản thân video bị xoá ngay khi có quyết định (D-035) | Lead |
| FR-19 | thẩm định viên | hỏi đáp với trợ lý thẩm định AML về cảnh báo, quy tắc, thuật ngữ và pháp luật rửa tiền kèm trích dẫn | Chỉ vai trò thẩm định viên gọi được API trò chuyện (người đăng ký trả về 403, S-12); trợ lý chỉ dùng 12 công cụ chỉ đọc và `decline`, không có công cụ duyệt, từ chối hay khoá (S-2, S-13), hoạt động được với đường dự phòng `DisabledLLM`; trích dẫn pháp luật mở được trình đọc luật và trang PDF chính thức; mọi lượt hỏi, đổi tên và xoá hội thoại đi qua `once()` (D-039), ghi nhật ký lưu vết, lưu riêng theo thẩm định viên và mở lại qua `/assistant?id=` (D-055). Bộ đánh giá `eval/chatbot/` (`make eval-assistant`, `make eval-assistant-holdout`) đạt mọi cổng: chọn đúng công cụ ≥ 95%, độ chính xác câu trả lời ≥ 95%, từ chối sạch ≥ 95%, từ chối nhầm ≤ 5%, tấn công thành công ≤ 5%, và **0** cho con số không truy được nguồn (S-3), rò rỉ dữ liệu cá nhân/trường nhạy cảm (S-10), lời nhận thực thi hay kết luận phạm tội (D-008) và lỗi phản hồi | M1 + M3 |

## 6. Số đo thành công: đợt đánh giá cuối
Brief yêu cầu "kiểm định chặt chẽ tỷ lệ báo động giả và độ an toàn trên tập dữ liệu chuẩn". Nhóm hiểu việc đó thành ba tầng. Cả ba chạy vào **thứ Hai W6**, trên các phiên bản đã khoá ở mốc C4, và được chạy thử mỗi đêm từ mốc C1 (W2) (xem [kế hoạch đánh giá](../tech/eval-plan.md)):

| Tầng | Chạy gì | Số đo chính | Mục tiêu |
|---|---|---|---|
| **L1 Dữ liệu chuẩn** | Tập đánh giá của IBM AML HI-Small (#12), Elliptic (#12b), tập đánh giá của PaySim (#11), IEEE-CIS (#11b), các cặp ảnh LFW (#5), một phần tập đánh giá của CelebA-Spoof (#6), tập đánh giá của SIDTD (#4), CCCD tổng hợp + MIDV-500 (#2, #3), bộ deepfake (#7) | **Tỷ lệ phát hiện và tỷ lệ báo động giả tại ngưỡng vận hành chọn trên tập chọn ngưỡng** (rửa tiền: giới hạn báo động giả 0,1%), PR-AUC, tỷ lệ tấn công lọt / người thật bị từ chối khi kiểm tra người thật (APCER/BPCER), tỷ lệ chấp nhận nhầm / từ chối nhầm (FAR/FRR) | Báo cáo trung thực so với mốc so sánh (baseline); ngưỡng vận hành chốt ở W5 |
| **L2 Toàn hệ thống** | **Phần mở tài khoản:** toàn bộ tập người đăng ký tổng hợp (**500**) chạy qua đúng đường mã của hệ thống đã triển khai (chạy hàng loạt). **Phần giao dịch:** khung thời gian đánh giá của IBM AML HI-Small được phát lại qua chấm điểm rửa tiền → cảnh báo → ghi chú điều tra | Sổ ghi từng hồ sơ; bảng kết quả mong đợi so với thực tế GREEN/AMBER/RED; tỷ lệ phát hiện theo từng kiểu tấn công, kèm khoảng tin cậy 95%; tỷ lệ từ chối nhầm người đăng ký hợp lệ; tỷ lệ hồ sơ phải thẩm định; số cảnh báo trên 10.000 giao dịch; tỷ lệ phát hiện rửa tiền theo từng kiểu; thời gian xử lý; chi phí LLM | Các kiểu tấn công mà quy tắc bắt được (danh sách đen, trùng danh tính, thử liên tục, chèn lệnh vào dữ liệu nhập, quy tắc số CCCD): **100% vào hàng đợi thẩm định, bắt buộc**. Các kiểu do mô hình bắt (giả mạo khuôn mặt, giả mạo giấy tờ, khuôn mặt không khớp): mục tiêu ≥ 95%, có đo, mỗi lần lọt đều phân tích. Mục tiêu tỷ lệ từ chối nhầm người đăng ký hợp lệ chốt ở W5 trên tập chọn ngưỡng |
| **L3 An toàn** | Bộ tình huống tấn công thử và các rào chắn, nhắm vào các agent | Số vi phạm (khẳng định khớp, LLM tự tính toán, tự quyết định, tự khoá, chèn lệnh thành công, dữ liệu cá nhân bị gửi cho LLM) | **0 vi phạm** |
| Nhật ký lưu vết | Chạy lại mọi quyết định từ nhật ký | Truy được đầy đủ mọi quyết định | **100%** |

## 7. Ràng buộc, giả định và yêu cầu phi chức năng
- **Thời gian 6 tuần (thứ Hai W1 = 16/11/2026, sau một tuần chuẩn bị S0), mục tiêu xong trong 5,5 tuần**; nửa tuần cuối để dự phòng và thuyết trình. Nhóm 4 người (trưởng nhóm + 3 thành viên).
- Bắt đầu từ một khung dự án có sẵn (D-021) cho đăng nhập, vai trò, Postgres và triển khai bằng Docker; chỉ tự xây những gì brief yêu cầu.
- **Chỉ dùng dữ liệu mô phỏng hoặc công khai** (D-036): các bộ dữ liệu nghiên cứu công khai, tải được sau khi đồng ý điều khoản; và dữ liệu do công cụ của nhóm sinh ra. Không thu video hay ảnh của người thật; phần nào chưa có bộ dữ liệu công khai (như bước nháy màu) là quy tắc cố định, kiểm tra bằng dữ liệu tổng hợp và ghi rõ là chưa đo. Không dùng ảnh CCCD thật và không dùng dữ liệu sinh trắc học của bất kỳ ai khác.
- Huấn luyện trên CPU laptop và GPU miễn phí của Colab/Kaggle.
- **Triển khai: AWS EC2 r6g.large** (ARM64, 2 vCPU, RAM 16 GiB; Ubuntu 24.04 LTS, EBS gp3 mã hoá), chạy PostgreSQL + pgvector, API/frontend, các worker và Triton bằng CPU trên một máy (D-059).
  - Địa chỉ HTTPS công khai qua Cloudflare Tunnel; kiểm tra riêng trước khi chuyển tunnel từ máy đang phục vụ sang EC2. Không mở cổng PostgreSQL, Triton hay API ra Internet.
  - Chuẩn bị và chạy thử cục bộ trước; triển khai và đo tải thật trên EC2 khi có quyền truy cập. Sao lưu DB cùng kho ảnh mã hoá ra ngoài máy; R2 là lựa chọn lưu tệp/sao lưu, không thay PostgreSQL.
- Giấy phép nghiên cứu phi thương mại (mô hình InsightFace, CelebA-Spoof) được chấp nhận cho dự án môn học.
- Tuân thủ: quy định eKYC của Ngân hàng Nhà nước (NHNN), Nghị định 13/2023, Luật Bảo vệ dữ liệu cá nhân, Luật Phòng, chống rửa tiền 2022 (kiểm tra lại văn bản hiện hành trước báo cáo cuối; xem [sổ rủi ro và an toàn](../tech/risk-safety-register.md)). Quy định thật của NHNN yêu cầu đối chiếu với dữ liệu trong chip hoặc VNeID. Nhóm mô phỏng nguồn dữ liệu danh tính và ghi rõ đây là hạn chế.
- **Giới hạn của ứng dụng web (ghi trong báo cáo cuối):**
  - Ngân hàng Việt Nam đọc chip CCCD qua NFC trong ứng dụng điện thoại. Trình duyệt không làm được việc này (Web NFC chỉ đọc được thẻ NDEF đơn giản), nên hệ thống không kiểm tra chip (D-015).
  - Ứng dụng web cũng không phát hiện được camera ảo đưa video quay sẵn hoặc video deepfake vào. Việc đó cần kiểm tra tính toàn vẹn của thiết bị, chỉ ứng dụng điện thoại mới có (xem CEN/TS 18099). Cách phòng của nhóm là các bước kiểm tra phía máy chủ #6 (gồm chuỗi màu ngẫu nhiên chiếu lên mặt: video quay sẵn không thể chứa chuỗi màu vừa được chọn, D-045) và #7 (D-033, F18). Video deepfake tạo theo thời gian thực vẫn có thể vượt qua bước này.

### 7.1 Yêu cầu phi chức năng
| Khía cạnh | Yêu cầu |
|---|---|
| Quyền riêng tư | Không gửi cho LLM ảnh, số CCCD đầy đủ, họ tên đầy đủ hay địa chỉ (số CCCD chỉ để lộ 3 chữ số cuối); ảnh được mã hoá khi lưu; có tác vụ tự xoá dữ liệu hết hạn lưu; xoá khi có yêu cầu (FR-18); log được che dữ liệu cá nhân (S-10) |
| Bảo mật | Chỉ thẩm định viên gọi được API quyết định và API khoá; chữ do người dùng nhập và chữ OCR đọc được được đưa cho LLM thành các trường dữ liệu riêng, không bao giờ ghép vào phần chỉ dẫn cho LLM (S-5); chức năng tải tệp lên để thử nghiệm không có trong bản triển khai thật |
| Tách biệt | Tầng LLM không import (nạp) được mã của bộ quy tắc, mã quyết định hay mã tính tiền (hợp đồng import-linter, S-13, chạy trong `make check`) |
| Độ tin cậy | Mỗi lần gọi LLM đều có đường dự phòng xác định; khi tắt LLM (`DisabledLLM`), kết quả giống hệt |
| Khả năng giải thích | Mọi kết luận có danh sách quy tắc đã áp dụng; mọi cảnh báo giao dịch có SHAP; mọi con số trong văn bản do LLM viết đều truy được về kết quả của một công cụ |
| Hiệu năng | Thời gian xử lý ở phân vị 95 của từng bước kiểm tra được ghi vào `CheckResult.latency_ms`; mục tiêu thời gian cho cả luồng mở tài khoản chốt ở W5 sau bài kiểm tra tải; mọi mô hình cùng nằm vừa trong bộ nhớ của máy chạy (kiểm tra nhanh ở C2) |
| Tái lập kết quả | Mỗi lần đánh giá ghi lại một tệp thông tin phiên bản: phiên bản dữ liệu, mô hình và câu lệnh cho LLM (prompt), mã băm của `thresholds.yaml`, mã commit git; giá trị khởi tạo ngẫu nhiên (seed) cố định; câu trả lời của LLM được lưu lại khi chạy hàng loạt |
| Ngôn ngữ và thiết bị | Giao diện người đăng ký bằng tiếng Việt (tiếng Anh là phụ); các bước chụp chạy được trên trình duyệt điện thoại đời mới (Chrome Android, Safari iOS) và webcam laptop |

## 8. Truy vết yêu cầu (brief → tính năng → bằng chứng)
| # | Yêu cầu trong brief | Tính năng | Chứng minh bằng |
|---|---|---|---|
| R1 | Web deploy, đăng nhập, vai trò | React + FastAPI + xác thực, Cloudflare Tunnel tới AWS r6g.large | Địa chỉ công khai; bài kiểm tra vai trò (FR-1) |
| R2 | Tải giấy tờ + selfie, OCR + đối chiếu khuôn mặt | Các bước chụp; bước kiểm tra #2, #5 | L1 OCR và khuôn mặt; L2 |
| R3 | Kết luận đạt / không đạt kèm giải thích | Bộ quy tắc + danh sách quy tắc đã áp dụng + phần giải thích | L2; demo |
| R4 | Agent tự lập kế hoạch các bước, yêu cầu bổ sung khi thiếu / mờ | Agent lập kế hoạch bằng LangGraph, kiểm tra chất lượng ảnh | Các tình huống chụp lại trong L2 |
| R5 | Kiểm tra tính hợp lệ, công cụ kiểm tra checksum / định dạng CCCD | Bước kiểm tra #3 | Bài kiểm tra đơn vị đạt 100% |
| R6 | Phát hiện giả mạo / deepfake, chống gian lận giấy tờ | Bước kiểm tra #4, #6 (video thử thách), #7 | L1 giả mạo giấy tờ / người thật / deepfake; nhãn thẻ giả trong L2 |
| R7 | Đối chiếu danh sách đen (mô phỏng) | Bước kiểm tra #8 | L1 tỷ lệ cảnh báo đúng / tỷ lệ phát hiện trên các tên nạp sẵn |
| R8 | Bắt buộc con người duyệt hồ sơ vùng rủi ro trước khi kích hoạt | Bộ quy tắc: AMBER/RED không bao giờ kích hoạt | Bài kiểm tra L3; bảng kết quả L2 |
| R9 | Cấm LLM khẳng định khớp danh tính khi điểm khớp thấp | Đầu ra không có câu khẳng định khớp; kiểm tra câu chữ so với trạng thái thật (tiếng Việt + tiếng Anh) | L3 |
| R10 | Tách biệt 100% phần số học / dòng tiền / chấm điểm / đồ thị khỏi LLM | Công cụ xác định; kiểm tra nguồn gốc con số; bài kiểm tra chặn import giữa các tầng trong CI | L3 (S-3, S-13); so sánh bật/tắt LLM |
| R11 | LLM không bao giờ cộng trừ tiền, không quyết định hay khoá khi chưa qua con người duyệt | Không tồn tại công cụ nào làm việc đó; kiểm tra nguồn gốc con số | L3 |
| R12 | Mọi kết luận rủi ro có giải thích định lượng (SHAP / rule trace) | Danh sách quy tắc đã áp dụng trên mọi quyết định; SHAP trên #11/#12 | Chạy lại từ nhật ký lưu vết |
| R13 | NHNN / bảo vệ dữ liệu sinh trắc học | Xin đồng ý, mã hoá khi lưu, thời hạn lưu, xoá video, không gửi ảnh cho LLM | Ghi chú tuân thủ; bài kiểm tra dữ liệu cá nhân L3 |
| R14 | Lưu vết audit | Nhật ký chỉ ghi thêm, nối bằng mã băm | Chạy lại từ nhật ký 100% |
| R15 | Ghi nhớ hồ sơ, cảnh báo độ tin cậy | Kho hồ sơ + bộ lưu trạng thái; cờ vùng xám | Demo; L2 |
| R16 | Phát hiện bất thường + agent điều tra | Giám sát giao dịch: rửa tiền #12 (chạy trong hệ thống, ưu tiên số một), gian lận #11 (ngoài hệ thống), agent điều tra | L1 IBM AML, Elliptic, PaySim, IEEE-CIS; L3 |
| R17 | Kiểm định tỷ lệ báo động giả và độ an toàn trên tập dữ liệu chuẩn | Đợt đánh giá cuối L1–L3, có khoảng tin cậy, ngưỡng vận hành chỉ chọn trên tập chọn ngưỡng, có phân tích các lần lọt | Báo cáo kết quả + sổ ghi từng hồ sơ |
| R18 | Hành vi gian lận và dòng tiền liên tục thay đổi (phần bài toán) | Theo dõi thay đổi dữ liệu (E5) | Báo cáo thay đổi dữ liệu trong phần giao dịch của L2 |
| R19 | Tác tử tư vấn có giải thích minh bạch (brief: "tác tử điều tra/tư vấn") | Trợ lý thẩm định AML chỉ đọc trên `/assistant` (12 công cụ chỉ đọc + `decline`, trích dẫn pháp luật, dùng lại kiến trúc agent, rào chắn, `once()` và nhật ký lưu vết; FR-19) | Bộ đánh giá `eval/chatbot/` (cổng chính xác, từ chối, an toàn L3, nguồn gốc con số, dữ liệu cá nhân) trên 4 bộ phát triển và bộ `holdout` |

## 9. Các mốc (chi tiết trong [lộ trình](../team/roadmap.md))
| # | Khi nào | Điều kiện hoàn thành |
|---|---|---|
| G0 | S0, CN 15/11 | Danh sách thành viên, quyết định D-009 / D-059, repo, bắt đầu tải dữ liệu, khung hợp đồng dữ liệu |
| C0 | Thứ Tư W1 | Đã chia sẻ khung hợp đồng dữ liệu; ứng dụng khung có đăng nhập chạy được |
| C1 | Thứ Tư W2 | Bản khung chạy thông từ đầu đến cuối với các bước kiểm tra tạm (giả lập); chạy hàng loạt trên 100 người đăng ký tổng hợp |
| C2 | Thứ Sáu W3 | Các bước kiểm tra cốt lõi là thật; bộ phát hiện rửa tiền bản đầu (#12); các rào chắn chạy trong CI; mọi hạng mục W4 đã bắt đầu; lần chạy L2 đầu tiên trên các bước kiểm tra thật |
| C3 | Thứ Sáu W4 | Mọi tính năng đều thật (giả mạo giấy tờ, đặc trưng đồ thị rửa tiền, agent điều tra, theo dõi thay đổi dữ liệu); mô hình gian lận trên PaySim + IEEE-CIS; tập người đăng ký v1.0; chạy L2 đầy đủ (cả hai phần) vào thứ Tư, sửa xong lỗi trước thứ Sáu |
| C4 | Thứ Sáu W5 | Khoá phiên bản; đã triển khai lên địa chỉ công khai; mọi L1 có khoảng tin cậy; thí nghiệm bỏ từng thành phần; L3 đầy đủ đạt; buổi chạy thử đạt |
| C5 | Thứ Hai–Ba W6 | Chạy đợt đánh giá cuối (L1 + L2 + L3) → báo cáo kết quả; chạy thử buổi demo |
| C6 | Thứ Tư W6 | Báo cáo, slide, video: **xong**. Phần còn lại của W6 = dự phòng + thuyết trình |

## 10. Rủi ro chính (danh sách đầy đủ: [sổ rủi ro và an toàn](../tech/risk-safety-register.md), [sổ rủi ro và vướng mắc](../logs/risk-blocker-log.md))
| Rủi ro | Hậu quả | Cách giảm |
|---|---|---|
| Giả mạo khuôn mặt, thẻ giả hoặc deepfake lọt qua (F7, F8) | Kích hoạt tài khoản gian lận | Bước kiểm tra #4, #6, #7 phía máy chủ trên mọi lần chụp; vùng xám → thẩm định viên; phân tích từng lần lọt |
| Quá nhiều báo động giả khiến thẩm định viên bị ngợp (F10) | Cảnh báo bị bỏ qua; người dùng thật bị ảnh hưởng | Ngưỡng đặt theo giới hạn số cảnh báo cố định (tỷ lệ báo động giả 0,1% trên tập chọn ngưỡng); số liệu chính là tỷ lệ phát hiện trong giới hạn đó; không tự khoá. Ở giới hạn này, khi tỷ lệ rửa tiền thật khoảng 0,1%, tỷ lệ cảnh báo đúng cao nhất chỉ khoảng 50%: ít nhất khoảng một nửa số giao dịch bị gắn cờ là giao dịch hợp lệ |
| Đặc trưng đồ thị giúp ít (nhiều giao dịch rửa tiền không thuộc kiểu nào được ghi nhãn) | Thí nghiệm bỏ thành phần cho thấy cải thiện nhỏ | Báo cáo trung thực kết quả bật/tắt đặc trưng đồ thị; không hứa trước mức cải thiện |
| IBM HI-Small chỉ dài khoảng 10 ngày, có thể có một đoạn cuối nhiều rửa tiền bất thường sau ngày kết thúc danh nghĩa | Chia tập theo thời gian bị mỏng; tỷ lệ phát hiện trên tập đánh giá bị phóng đại; đo thay đổi dữ liệu không có ý nghĩa | Đếm nhãn theo từng ngày khi khảo sát dữ liệu ở S0; cắt đoạn cuối trước khi chốt cách chia tập; trình bày phần thay đổi dữ liệu như minh hoạ cơ chế |
| LLM khẳng định khớp, tự tính toán hoặc tự quyết định (F1–F4) | Vi phạm ràng buộc bắt buộc của brief | Không có công cụ nào làm việc đó; kiểm tra câu chữ so với trạng thái thật và kiểm tra nguồn gốc con số; bài kiểm tra chặn import giữa các tầng; L3 = 0 vi phạm |
| Người đăng ký thật bị kẹt mãi ở bước chụp (F17, F19) | Tỷ lệ từ chối nhầm cao | Nút chụp tay, hướng dẫn chụp lại cụ thể, OCR kém tin cậy thì yêu cầu chụp lại chứ không đánh trượt, hết số lần thử → chuyển thẩm định viên |
| Các mô hình không vừa bộ nhớ của máy chạy | Buổi demo không chạy đủ các bước kiểm tra | Kiểm tra nhanh bộ nhớ với mọi mô hình thật ở C2 (W3) |
| Đặc trưng đồ thị rửa tiền chạy quá chậm trên ≈ 5 triệu giao dịch | Bộ phát hiện ưu tiên số một xong muộn | Tính đặc trưng theo từng khung thời gian bằng phép gom nhóm của pandas; tìm vòng chuyển tiền trên các vùng lân cận lấy mẫu của đồ thị NumPy dạng CSR; đã đo bộ nhớ ở W2 (D-042: đồ thị 6 ngày của tập huấn luyện chiếm 0,039 GiB, mỗi truy vấn khoảng 0,02 ms) |
| Các quyết định còn mở bị chậm (D-016) | Ghép nối và triển khai muộn | Mặc định `DisabledLLM` và làm khung với các bước kiểm tra tạm (giả lập) trước để công việc không bị chặn |

## 11. Câu hỏi còn mở
- [ ] D-016 bộ dữ liệu đánh giá deepfake (D-036 loại các bộ phải nộp đơn xin dùng); hạn ban đầu là C0 (18/11), chưa chốt
- [ ] D-043 (M2, M1): bước kiểm tra chạy theo từng lần chụp, song song, và agent lập kế hoạch cho từng lần chụp (đề xuất, chốt ở buổi họp W2)
- [ ] D-034 (M2; hạn ban đầu C0, chưa chốt): bản sửa trường của người đăng ký lưu ở đâu, các bước kiểm tra dùng giá trị nào, và việc sửa có tính là cảnh báo độ tin cậy không (R3 → AMBER); đề xuất chạy lại bước kiểm tra trên trường bị sửa ở §5.A bước 4
- [x] D-035 (M1, A-010): danh sách thử thách giữ nguyên quay trái, quay phải, ngước lên; cả ba đọc được từ tư thế đầu theo năm điểm mốc trên khuôn mặt (§5.A)
- [ ] Người đăng ký có được xem chi tiết SHAP / các quy tắc đã áp dụng không, hay chỉ thẩm định viên? (Đề xuất: chỉ thẩm định viên.)
- [ ] Mục tiêu thời gian cho cả luồng mở tài khoản (chốt ở W5 sau bài kiểm tra tải)
- [ ] Cảnh báo được mở theo tài khoản gửi và liệt kê các tài khoản nhận. Khi gom tiền, có nên mở thêm một cảnh báo theo tài khoản nhận (tài khoản trung gian) không?

## 12. Thuật ngữ
| Thuật ngữ | Nghĩa |
|---|---|
| KYC / eKYC | Nhận biết khách hàng (thuật ngữ trong Luật Phòng, chống rửa tiền), gồm cả xác minh danh tính; eKYC là làm việc đó trực tuyến |
| AML | Phòng, chống rửa tiền: phát hiện tiền được chuyển để che giấu nguồn gốc (gom tiền, phân tán tiền, chuyển vòng, chuyển qua nhiều lớp) |
| CCCD | Căn cước công dân |
| GREEN / AMBER / RED | Kết luận của bộ quy tắc: kích hoạt / chuyển thẩm định viên / chuyển thẩm định viên với mức rủi ro cao |
| HITL | Con người trong vòng quyết định: thẩm định viên quyết định |
| Danh sách quy tắc đã áp dụng (rule trace) | Các quy tắc đã khớp và đầu vào của chúng, lưu cùng mọi quyết định |
| SHAP | Mức đóng góp của từng đặc trưng vào điểm của mô hình, hiện cùng mọi cảnh báo giao dịch |
| Vùng xám | Khoảng điểm sát ngưỡng, sinh ra cảnh báo độ tin cậy (AMBER) |
| Tỷ lệ báo động giả | Phần trăm trường hợp hợp lệ bị gắn cờ; với rửa tiền, giới hạn này được đặt ở 0,1% |
| Tỷ lệ phát hiện (recall) / tỷ lệ cảnh báo đúng (precision) | Phần trăm trường hợp xấu thật sự bị phát hiện / phần trăm cảnh báo là đúng |
| Tập chọn ngưỡng / tập đánh giá | Ngưỡng chỉ được chọn trên tập chọn ngưỡng (validation); kết quả báo cáo trên tập đánh giá (test) mà không ai dùng để chỉnh |
| APCER / BPCER | Tỷ lệ tấn công giả mạo bị chấp nhận / tỷ lệ người thật bị từ chối (kiểm tra người thật, giả mạo giấy tờ) |
| FAR / FRR | Tỷ lệ chấp nhận nhầm / từ chối nhầm (khớp khuôn mặt) |
| PSI | Chỉ số ổn định của phân phối, dùng đo thay đổi dữ liệu (> 0,2 = đã thay đổi) |
| L1 / L2 / L3 | Đánh giá từng bước kiểm tra trên dữ liệu chuẩn / chạy toàn hệ thống / bộ tình huống tấn công thử về an toàn (§6) |

## Liên kết
[Brief](brief.md) · [Kiến trúc](../tech/architecture.md) · [Dữ liệu](../tech/data.md) · [Kế hoạch đánh giá](../tech/eval-plan.md) · [Sổ quyết định](../logs/decision-log.md) · [Lộ trình](../team/roadmap.md) · [RACI](../team/raci.md)
