# Sơ đồ kiến trúc

> Các sơ đồ của hệ thống. Chi tiết từng thành phần, hợp đồng dữ liệu, bộ quy tắc quyết định và các
> cơ chế an toàn nằm trong [tech/architecture.md](tech/architecture.md); lý do của từng lựa chọn nằm
> trong [sổ quyết định](logs/decision-log.md).

LLM chỉ nằm trên **đường điều phối và giải thích**. Mọi con số do một thành phần xác định tạo ra
(cùng đầu vào luôn cho cùng kết quả), và mọi quyết định do bộ quy tắc quyết định hoặc thẩm định
viên đưa ra.

Các sơ đồ vẽ thiết kế hoàn chỉnh. Dưới mỗi sơ đồ có một dòng tình trạng cho biết phần nào đã có
trong mã ngày 19/11/2026; phần còn lại làm theo [lộ trình](team/roadmap.md).

Cách đọc: ô viền nét đứt là phần dùng LLM; ô nền xám là mã xác định; ô nền xám đậm là nơi ra quyết
định (bộ quy tắc, thẩm định viên); mũi tên nét đứt là việc chạy nền hoặc chỉ truyền văn bản. Mọi
bước kiểm tra, kết luận, cảnh báo, ghi chú điều tra và quyết định của thẩm định viên đều được ghi
vào nhật ký lưu vết.

## Sơ đồ hệ thống

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
  USERS["Người đăng ký · Thẩm định viên · Quản trị viên"] --> WEB["Ứng dụng React<br/>các bước mở tài khoản · màn hình thẩm định<br/>trang quản trị"]
  WEB -- "HTTPS" --> API["FastAPI<br/>đăng nhập, vai trò, các API"]
  API --> SVC["service.py<br/>nơi duy nhất nối agent, bước kiểm tra và bộ quy tắc"]
  SVC --> LLML
  SVC --> DETL

  subgraph LLML["Tầng LLM: chỉ lập kế hoạch, hỏi thêm, giải thích"]
    direction LR
    G["Agent mở tài khoản"]
    INV["Agent điều tra"]
  end
  subgraph DETL["Tầng xác định: tạo ra mọi con số"]
    direction LR
    CK["10 bước kiểm tra<br/>giấy tờ và khuôn mặt"]
    AML["#12 Bộ phát hiện rửa tiền<br/>XGBoost + SHAP"]
    FIN["Công cụ tính tiền<br/>và đồ thị (chỉ đọc)"]
  end
  subgraph DECL["Quyết định"]
    direction LR
    POL["Bộ quy tắc quyết định<br/>GREEN / AMBER / RED, cảnh báo T1"]
    HQ["Hàng đợi thẩm định<br/>thẩm định viên duyệt, từ chối, khoá"]
  end
  subgraph DATA["Lưu trữ"]
    direction LR
    DB[("PostgreSQL + pgvector")]
    FS[("Kho ảnh mã hoá")]
    AUD[("Nhật ký lưu vết<br/>nối bằng mã băm")]
  end

  LLML -- "chỉ gọi qua hàm do service.py cấp" --> DETL
  DETL -- "điểm, đặc trưng, số tiền" --> DECL
  LLML -. "chỉ văn bản: kế hoạch, giải thích, ghi chú" .-> DECL
  LLML <-. "chỉ văn bản, đã che dữ liệu cá nhân" .-> EXT["API của LLM<br/>Claude Opus / Gemini, hoặc tắt"]
  DECL --> DATA

  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  classDef dec fill:#e4e4e7,stroke:#3f3f46,stroke-width:1.5px,color:#09090b
  class USERS,WEB,API,SVC,DB,FS,AUD plain
  class G,INV,EXT llm
  class CK,AML,FIN det
  class POL,HQ dec
  style LLML fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DETL fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DECL fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DATA fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

Tình trạng: đã có ứng dụng React (đăng nhập theo vai trò, các bước chụp ảnh), FastAPI với các API
chụp ảnh, kho ảnh mã hoá, `service.py`, bộ quy tắc bản đầu, bước kiểm tra #3, khung agent
(lập kế hoạch, chạy các bước kiểm tra song song theo đợt) và `DisabledLLM`. Chưa có: API gọi `service.py`, kết nối
Claude / Gemini, hàng đợi thẩm định, nhật ký lưu vết, các bước kiểm tra còn lại, phần giao dịch.

## Luồng mở tài khoản (LangGraph)

Cột bên trái là các bước người đăng ký đi qua, đánh số như PRD §5.A và các wireframe. Ở mỗi bước
chụp, máy chủ kiểm tra chất lượng ảnh ngay và người đăng ký chờ kết quả này (vài giây); ảnh không đạt
thì agent yêu cầu chụp lại bước đó, với hướng dẫn cụ thể. Ảnh đạt thì agent chọn các bước kiểm tra
dùng được ảnh đó; chúng chạy nền, song song (ô xám, mũi tên nét đứt), trong khi người đăng ký chuyển
sang bước tiếp theo. Người đăng ký chờ ở ba chỗ (mũi tên liền): kiểm tra chất lượng sau mỗi lần chụp,
OCR của cả hai mặt trước màn hình xác nhận thông tin, và mọi bước kiểm tra nền trước khi có kết quả
(D-043, đề xuất).

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
  C0["1. Đồng ý thu thập dữ liệu sinh trắc học"] --> C1["2. Chụp mặt trước CCCD<br/>#1 Chất lượng ảnh"]
  C1 --> C2["3. Chụp mặt sau CCCD<br/>#1 Chất lượng ảnh"]
  C2 ~~~ C3["4. Xác nhận hoặc sửa các trường<br/>(D-034)"]
  C3 --> C4["5. Quay video khuôn mặt<br/>theo thử thách máy chủ chọn (D-035)<br/>Chất lượng ảnh khuôn mặt"]
  C4 --> J["Chờ mọi kiểm tra nền xong<br/>#10 Kiểm tra số lần thử"]

  C1 -.-> O1["#2 OCR mặt trước"]
  C1 -.-> F1["#4 Giả mạo giấy tờ<br/>mặt trước"]
  O1 -.-> B["#8 Danh sách đen"]
  C2 -.-> O2["#2 OCR mặt sau"]
  C2 -.-> F2["#4 Giả mạo giấy tờ<br/>mặt sau"]
  O1 & O2 --> C3
  O1 & O2 -.-> K3["#3 Quy tắc số CCCD<br/>trên các trường của hai mặt"]
  C4 -.-> K4["#5 Khớp khuôn mặt<br/>#6 Kiểm tra người thật<br/>#7 Deepfake<br/>#9 Trùng khuôn mặt"]
  B & F1 & F2 & K3 & K4 --> J

  J --> P{"Agent: còn thiếu<br/>bằng chứng?"}
  P -- "có" --> M["Yêu cầu chụp lại hoặc thêm giấy tờ<br/>→ quay lại bước chụp tương ứng"]
  P -- "không" --> POL["Bộ quy tắc quyết định<br/>(service.py)"]
  POL --> O{"Kết luận"}
  O -- "GREEN" --> A["Kích hoạt tài khoản"]
  O -- "AMBER / RED" --> H["Hàng đợi thẩm định"]
  O -.-> E["Agent viết phần giải thích<br/>(chỉ văn bản)"]

  classDef step fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef check fill:#f4f4f5,stroke:#a1a1aa,color:#3f3f46
  classDef dec fill:#e4e4e7,stroke:#3f3f46,stroke-width:1.5px,color:#09090b
  class C0,C1,C2,C3,C4,J,M,A,H step
  class P,E llm
  class O1,O2,F1,F2,B,K3,K4 check
  class POL,O dec
```

- Agent (`backend/ekyc/agent/`) lập kế hoạch cho từng lần chụp: chọn bước kiểm tra nào chạy hoặc
  chạy lại trên ảnh đó, và sau cùng quyết định "còn thiếu bằng chứng?". Agent không có hành động
  duyệt, từ chối hay khoá: kết luận do bộ quy tắc trong `service.py` đưa ra sau khi graph kết thúc.
  Bỏ qua một bước kiểm tra bắt buộc chỉ làm kết luận thành AMBER.
- Mỗi bước kiểm tra cho đúng một kết quả cuối cùng. #2 và #4 chạy trên từng mặt thẻ rồi gộp thành
  một kết quả: lấy kết quả xấu hơn, giữ bằng chứng của cả hai mặt.
- Kết quả của các bước kiểm tra rủi ro (giả mạo, danh sách đen, deepfake…) chỉ đi vào bộ quy tắc,
  không làm gián đoạn luồng, để kẻ gian không biết bước nào đã phát hiện mình.
- Khi người đăng ký sửa một trường ở bước 4, bước kiểm tra nào đã dùng trường đó thì chạy lại trên
  giá trị đã sửa. Bộ quy tắc dùng kết quả chạy lại; thẩm định viên thấy kết quả trên cả hai giá trị
  (đề xuất cho D-034, M2 chốt).
- Nếu LLM lỗi hoặc quá thời gian, mỗi lần chụp chạy một bộ bước kiểm tra cố định; kết luận không đổi.

Tình trạng: sau khi hồ sơ được nộp, agent lập kế hoạch một lần cho mọi bước kiểm tra, các bước chạy
song song theo đợt (#3, #8, #9 chờ #2; #10 chạy sau cùng), rồi agent lập kế hoạch lại khi mọi bước đã
xong (`backend/ekyc/agent/onboarding/graph.py`); bộ quy tắc chạy sau graph trong `service.py`. Lập
kế hoạch theo từng lần chụp, chụp lại và xác nhận trường làm theo lộ trình.

## Luồng giám sát giao dịch (AML)

Bộ phát hiện rửa tiền #12 là bộ phát hiện giao dịch duy nhất chạy trong hệ thống và là ưu tiên số
một. Mọi con số trên cảnh báo (điểm, ngưỡng, đặc trưng, số tiền) đều do mã xác định tính. Agent
điều tra chỉ đọc kết quả của công cụ và viết ghi chú; nó không có công cụ khoá hay quyết định. Chỉ
thẩm định viên được khoá tài khoản.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
  TX["Giao dịch IBM AML HI-Small<br/>phát lại theo thứ tự thời gian"] --> WIN["Khung chấm điểm: một ngày, 00:00–24:00 (D-040)<br/>quy đổi số tiền ra đô la Mỹ (bảng tỷ giá cố định fx_v1)"]

  subgraph SCORE["Chấm điểm: backend/ekyc/risk/ (xác định)"]
    F1["Đặc trưng tài khoản (pandas)<br/>số giao dịch vào / ra, số đối tác<br/>gom tiền, phân tán tiền<br/>số tiền tổng, trung bình, lớn nhất"]
    F2["Đặc trưng đồ thị (NumPy CSR)<br/>tài khoản lân cận<br/>phân tán rồi gom lại, chuyển vòng<br/>tài khoản trung gian"]
    F3["4 quy tắc tần suất<br/>tính theo từng giờ đồng hồ trong ngày (D-041)<br/>RAPID_FAN_OUT · RAPID_FAN_IN<br/>BURST_OUT · PASS_THROUGH"]
    M["XGBoost: điểm rửa tiền<br/>cho từng giao dịch<br/>SHAP: đặc trưng nào đẩy điểm lên"]
    F1 & F2 & F3 --> M
  end
  WIN --> F1 & F2 & F3

  M --> T1["Quy tắc T1 (backend/ekyc/policy/)<br/>điểm ≥ ngưỡng?<br/>ngưỡng: báo động giả 0,1% trên tập chọn ngưỡng"]
  T1 -- "không" --> NONE["Không mở cảnh báo"]
  T1 -- "có, hoặc #12 lỗi" --> AL["Cảnh báo<br/>mỗi tài khoản gửi, mỗi khung thời gian<br/>điểm, ngưỡng, quy tắc bị kích hoạt, SHAP<br/>các tài khoản nhận"]

  AL --> INV["Agent điều tra<br/>chọn công cụ, viết ghi chú<br/>chỉ trích con số từ kết quả công cụ"]
  INV <-- "gọi công cụ chỉ đọc" --> TOOLS["Công cụ xác định<br/>tóm tắt tài khoản, số liệu tổng hợp (Decimal)<br/>tài khoản liên quan trong đồ thị"]
  AL --> Q["Hàng đợi thẩm định"]
  INV -. "ghi chú: do AI viết,<br/>không có giá trị quyết định" .-> Q
  Q --> RV["Thẩm định viên quyết định"]
  RV --> R1["Bỏ qua"]
  RV --> R2["Theo dõi"]
  RV --> R3["Khoá tài khoản"]

  M -.-> DRIFT["Theo dõi thay đổi dữ liệu<br/>PSI của đặc trưng và điểm<br/>tỷ lệ cảnh báo theo khung → trang quản trị"]

  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  classDef dec fill:#e4e4e7,stroke:#3f3f46,stroke-width:1.5px,color:#09090b
  class TX,NONE,AL,Q,R1,R2,R3 plain
  class INV llm
  class WIN,F1,F2,F3,M,TOOLS,DRIFT det
  class T1,RV dec
  style SCORE fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

Ngoài hệ thống, chỉ để đánh giá trên dữ liệu chuẩn (L1): bộ phát hiện gian lận #11 trên PaySim và
IEEE-CIS, và #12b trên đồ thị Elliptic. Chúng không mở cảnh báo.

Tình trạng: đã có cách chia dữ liệu theo thời gian, bảng tỷ giá, đặc trưng theo khung 24 giờ, đặc
trưng số tiền, 4 quy tắc tần suất, đồ thị tài khoản dạng CSR (đã đo bộ nhớ), quy tắc T1 trong bộ
quy tắc và công cụ tính tiền. Chưa có: mô hình XGBoost, SHAP, đặc trưng phân tán rồi gom lại và
chuyển vòng, bảng cảnh báo, phát lại giao dịch, agent điều tra, theo dõi thay đổi dữ liệu.

## Triển khai

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
  USER["Trình duyệt<br/>người đăng ký, thẩm định viên"] -- "HTTPS" --> CF["Mạng Cloudflare<br/>tên miền của nhóm"]
  CF -- "Cloudflare Tunnel<br/>không mở cổng nào" --> CFD
  subgraph HOST["Laptop của Lead: Docker Compose"]
    CFD["cloudflared"] --> PROXY["Traefik"] --> BE["backend<br/>FastAPI + giao diện React đã build"]
    BE --> DB[("PostgreSQL 18 + pgvector")]
    BE --> FS[("Kho ảnh mã hoá")]
    BE --> W[("Trọng số mô hình, chỉ đọc")]
  end
  BE -. "chỉ văn bản, đã che dữ liệu cá nhân" .-> LLM["API của LLM"]

  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  class USER,CF plain
  class LLM llm
  class CFD,PROXY,BE,DB,FS,W det
  style HOST fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

Tình trạng: hệ thống chạy trên máy cá nhân bằng Docker Compose; từ W5 sẽ chạy trên laptop của Lead
và công khai qua Cloudflare Tunnel (D-013), cho buổi chạy thử và buổi thuyết trình. Địa chỉ chỉ truy
cập được khi laptop đang bật.

## Các thành phần

| Tầng | Làm gì | Công nghệ | Thư mục |
|---|---|---|---|
| Giao diện | Các bước chụp ảnh của người đăng ký (camera trực tiếp), màn hình thẩm định, trang quản trị | React + Vite + TypeScript | `frontend/` |
| Máy chủ | Các API, phiên đăng nhập, vai trò, hàng đợi thẩm định, nhật ký lưu vết | FastAPI, SQLModel, Alembic | `backend/app/` |
| Agent (tầng LLM) | Agent mở tài khoản (lập kế hoạch, hỏi thêm, giải thích); agent điều tra (giải thích cảnh báo) | LangGraph, `LLMClient` (dự kiến Claude Opus / Gemini; mặc định tắt bằng `DisabledLLM`) | `backend/ekyc/agent/` |
| Tầng xác định | 10 bước kiểm tra, bộ quy tắc quyết định, bộ phát hiện rửa tiền #12 + SHAP, công cụ tính tiền (số thập phân chính xác) | OpenCV, PaddleOCR + VietOCR, InsightFace, XGBoost, SHAP (dự kiến); pandas, NumPy (đang dùng) | `backend/ekyc/` |
| Dữ liệu | Hồ sơ (`Case`), sự kiện lưu vết (`AuditEvent`), thông tin người đăng ký (`ApplicantProfile`), vector khuôn mặt; kho ảnh mã hoá | PostgreSQL + pgvector, AES-GCM | `backend/ekyc/storage/` |
| Đánh giá | L1 trên dữ liệu chuẩn, L2 chạy toàn hệ thống, L3 kiểm tra an toàn | pytest, pandas | `eval/`, `backend/tests/safety/` |

Agent chỉ chạm được tới tầng xác định qua các hàm do `backend/ekyc/service.py` truyền vào. Các hợp
đồng import-linter bảo đảm điều này trong `make check`: nếu mã agent import (nạp) mã của bộ quy tắc
hay mã quyết định thì `make check` báo lỗi.
