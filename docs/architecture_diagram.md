# Sơ đồ kiến trúc

> Các sơ đồ của hệ thống. Chi tiết từng thành phần, hợp đồng dữ liệu, bộ quy tắc quyết định và các
> cơ chế an toàn nằm trong [tech/architecture.md](tech/architecture.md); lý do của từng lựa chọn nằm
> trong [sổ quyết định](logs/decision-log.md).

LLM chỉ nằm trên **đường điều phối và giải thích**. Mọi con số do phần mềm tính theo công thức cố định
(cùng đầu vào luôn cho cùng kết quả), và mọi quyết định do bộ quy tắc quyết định hoặc thẩm định
viên đưa ra.

Cách đọc: ô viền nét đứt là phần dùng LLM; ô nền xám là mã tính toán; ô nền xám đậm là nơi ra quyết
định (bộ quy tắc, thẩm định viên); mũi tên nét đứt là việc chạy nền hoặc chỉ truyền văn bản. Mọi
bước kiểm tra, kết luận, cảnh báo, ghi chú điều tra và quyết định của thẩm định viên đều được ghi
vào nhật ký lưu vết.

## Sơ đồ hệ thống

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
  USERS["Người đăng ký · Thẩm định viên"] --> WEB["Ứng dụng React<br/>các bước mở tài khoản · màn hình thẩm định<br/>trang quản trị"]
  WEB -- "HTTPS" --> API["FastAPI<br/>đăng nhập, vai trò, các API"]
  API --> SVC["ekyc/service nối luồng mở tài khoản và điều tra<br/>app/chatbot cấp công cụ cho trợ lý"]
  SVC --> LLML
  SVC --> DETL

  subgraph LLML["Tầng LLM: chỉ lập kế hoạch, hỏi thêm, giải thích"]
    direction LR
    G["Agent mở tài khoản"]
    INV["Agent điều tra"]
    AST["Trợ lý AML<br/>trả lời thẩm định viên"]
  end
  subgraph DETL["Tầng tính toán: tạo ra mọi con số"]
    direction LR
    CK["12 bước kiểm tra<br/>giấy tờ, khuôn mặt và rủi ro"]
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

  LLML -- "chỉ gọi qua hàm do ekyc/service cấp" --> DETL
  DETL -- "điểm, đặc trưng, số tiền" --> DECL
  LLML -. "chỉ văn bản: giải thích, ghi chú cho thẩm định viên" .-> HQ
  LLML <-. "văn bản và dữ liệu có cấu trúc, qua bộ lọc đầu vào" .-> EXT["API của LLM<br/>Gemini, hoặc tắt"]
  DECL --> DATA

  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  classDef dec fill:#e4e4e7,stroke:#3f3f46,stroke-width:1.5px,color:#09090b
  class USERS,WEB,API,SVC,DB,FS,AUD plain
  class G,INV,AST,EXT llm
  class CK,AML,FIN det
  class POL,HQ dec
  style LLML fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DETL fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DECL fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
  style DATA fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

## Luồng mở tài khoản (LangGraph)

Máy chủ kiểm tra chất lượng ảnh chung (#14), loại/mặt giấy tờ (#13), rồi chất lượng riêng của
thẻ được hỗ trợ (#1) ngay sau mỗi lần chụp. Giấy tờ chưa hỗ trợ hoặc chưa chắc chắn bỏ qua #1.
Trình duyệt chỉ hướng dẫn; backend kiểm tra lại các cổng khi nhận hồ sơ. Chỉ ảnh đạt cả ba cổng mới được
đưa vào OCR, phát hiện giả mạo và các kiểm tra danh tính. DOC-1 nhận bố cục mẫu của nhóm;
không phải bằng chứng xác thực CCCD thật. Chi tiết: [document admission](tech/document-admission.md).

```mermaid
flowchart TD
  C["Chụp một mặt giấy tờ"] --> Q{"#14 Chất lượng ảnh chung"}
  Q -- "Chưa đạt" --> R["Hướng dẫn cụ thể; chụp lại có giới hạn"]
  Q -- "Đạt" --> D{"#13 Loại và mặt giấy tờ"}
  D -- "Sai mặt" --> R
  D -- "Chưa hỗ trợ" --> U["Yêu cầu giấy tờ được hỗ trợ"]
  D -- "Chưa chắc" --> V["Thử lại hoặc yêu cầu nhân viên"]
  D -- "Đúng loại/mặt" --> S{"#1 Chất lượng thẻ được hỗ trợ"}
  S -- "Chưa đạt" --> R
  S -- "Đạt" --> N["Thu thập mặt còn lại và video khuôn mặt"]
  R --> C
  U --> C
  V --> H["Hàng đợi thẩm định"]
  N --> G["Backend kiểm tra lại #14, #13, #1"]
  G --> K["Agent lập kế hoạch; kiểm tra theo điều kiện tiên quyết"]
  K --> P["Bộ quy tắc cố định; kết quả và nhật ký"]
  P -- "GREEN" --> A["Kích hoạt"]
  P -- "AMBER / RED" --> H
  Q -- "Lỗi hệ thống" --> E["Thử lại kỹ thuật hoặc yêu cầu nhân viên"]
  E --> H
```

## Luồng giám sát giao dịch (AML)

Phần mềm chấm điểm giao dịch, tính tổng số tiền và ghi lại các yếu tố làm tăng điểm rủi ro. AI có
thể dùng các kết quả này để viết tóm tắt. Trong bản trình diễn, quy tắc tạm hạn chế tài khoản khi
còn cảnh báo chưa xử lý. Thẩm định viên quyết định bỏ qua, theo dõi hoặc khoá tài khoản. Tài khoản
vẫn bị hạn chế nếu còn quyết định khoá có hiệu lực.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
  TX["Giao dịch IBM AML HI-Small<br/>phát lại theo thứ tự thời gian"] --> WIN["Khung chấm điểm: một ngày, 00:00–24:00 (D-040)<br/>quy đổi số tiền ra đô la Mỹ (bảng tỷ giá cố định fx_v1)"]

  subgraph SCORE["Chấm điểm: backend/ekyc/risk/ (công thức cố định)"]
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
  INV <-- "gọi công cụ chỉ đọc" --> TOOLS["Công cụ tính toán<br/>tóm tắt tài khoản, số liệu tổng hợp (Decimal)<br/>tài khoản liên quan trong đồ thị"]
  AL --> HOLD["Tạm giữ theo quy tắc khi cảnh báo chưa xử lý<br/>hoặc quyết định mới nhất là RED"]
  AL --> Q["Hàng đợi thẩm định"]
  INV -. "ghi chú giải thích,<br/>không quyết định" .-> Q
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
  class WIN,F1,F2,F3,M,TOOLS,DRIFT,HOLD det
  class T1,RV dec
  style SCORE fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

Ngoài hệ thống, chỉ để đánh giá trên dữ liệu chuẩn (L1): bộ phát hiện gian lận #11 trên PaySim và
IEEE-CIS, và #12b trên đồ thị Elliptic. Chúng không mở cảnh báo.

## Triển khai

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
  USER["Trình duyệt<br/>người đăng ký, thẩm định viên"] -- "HTTPS" --> CF["Mạng Cloudflare<br/>tên miền của nhóm"]
  CF -- "Cloudflare Tunnel<br/>không mở cổng nào" --> CFD
  subgraph HOST["AWS r6g.large: Docker Compose, ARM64, 2 vCPU, 16 GiB"]
    CFD["cloudflared"] --> BE["backend<br/>FastAPI + giao diện React đã build"]
    BE --> DB[("PostgreSQL 18 + pgvector")]
    BE --> FS[("Kho ảnh mã hoá")]
    WC["worker-checks"] --> DB
    WC --> FS
    WC -- "gRPC" --> TRITON["Triton CPU"]
    BE -- "gRPC: kiểm tra ảnh đầu vào" --> TRITON
    WM["worker-monitor"] --> DB
    WM --> W[("Trọng số mô hình, chỉ đọc")]
    WC --> W
    TRITON --> W
  end
  BE -. "chỉ văn bản, đã che dữ liệu cá nhân" .-> LLM["API của LLM"]

  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  classDef llm fill:#ffffff,stroke:#171717,stroke-dasharray:5 3,color:#171717
  classDef det fill:#f4f4f5,stroke:#71717a,color:#18181b
  class USER,CF plain
  class LLM llm
  class CFD,BE,DB,FS,W,WC,WM,TRITON det
  style HOST fill:#fafafa,stroke:#a1a1aa,color:#3f3f46
```

Triển khai: AWS r6g.large (ARM64, 2 vCPU, RAM 16 GiB), PostgreSQL + pgvector,
Triton CPU phục vụ qua gRPC các mô hình ONNX đã ghim, tên mô hình chứa SHA-256 của tệp; mỗi mô hình có một instance CPU và một luồng suy luận. Mặc định trên máy dùng onnxruntime trong worker. Các dịch vụ chạy trên cùng Docker Compose, công khai qua Cloudflare Tunnel
(D-059). Địa chỉ công khai: https://c5-app-163.adap.vn. Mỗi lần `make check` đạt trên `main`,
máy chủ tự cập nhật (D-061).

## Các thành phần

| Tầng | Làm gì | Công nghệ | Thư mục |
|---|---|---|---|
| Giao diện | Các bước chụp ảnh của người đăng ký (camera trực tiếp), màn hình thẩm định, trang quản trị | React + Vite + TypeScript | `frontend/` |
| Máy chủ | Các API, phiên đăng nhập, vai trò, hàng đợi thẩm định, nhật ký lưu vết | FastAPI, SQLModel, Alembic | `backend/app/` |
| Agent (tầng LLM) | Agent mở tài khoản (lập kế hoạch, hỏi thêm, giải thích); agent điều tra (giải thích cảnh báo) | LangGraph, `LLMClient` (Gemini trên máy chủ; mọi lần gọi có phương án dự phòng không dùng LLM, `DisabledLLM`) | `backend/ekyc/agent/` |
| Tầng tính toán | 12 bước kiểm tra, bộ quy tắc quyết định, bộ phát hiện rửa tiền #12 + SHAP, công cụ tính tiền (số thập phân chính xác) | OpenCV, PaddleOCR + VietOCR, InsightFace, EfficientNet, XGBoost, SHAP, pandas, NumPy; mô hình phục vụ qua Triton | `backend/ekyc/` |
| Dữ liệu | Hồ sơ (`Case`), sự kiện lưu vết (`AuditEvent`), thông tin người đăng ký (`ApplicantProfile`), vector khuôn mặt; kho ảnh mã hoá | PostgreSQL + pgvector, AES-GCM | `backend/ekyc/storage/` |
| Đánh giá | L1 trên dữ liệu chuẩn, L2 chạy toàn hệ thống, L3 kiểm tra an toàn | pytest, pandas | `eval/`, `backend/tests/safety/` |

Agent chỉ chạm được tới tầng tính toán qua các hàm do `backend/ekyc/service/` truyền vào. Các hợp
đồng import-linter bảo đảm điều này trong `make check`: nếu mã agent import (nạp) mã của bộ quy tắc
hay mã quyết định thì `make check` báo lỗi.
