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
    CK["12 bước kiểm tra<br/>giấy tờ và khuôn mặt"]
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
  K --> P["Bộ quy tắc xác định; kết quả và nhật ký"]
  P -- "GREEN" --> A["Kích hoạt"]
  P -- "AMBER / RED" --> H
  Q -- "Lỗi hệ thống" --> E["Thử lại kỹ thuật hoặc yêu cầu nhân viên"]
  E --> H
```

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
  subgraph HOST["AWS r6g.large: Docker Compose, ARM64, 2 vCPU, 16 GiB"]
    CFD["cloudflared"] --> BE["backend<br/>FastAPI + giao diện React đã build"]
    BE --> DB[("PostgreSQL 18 + pgvector")]
    BE --> FS[("Kho ảnh mã hoá")]
    WC["worker-checks"] --> DB
    WC --> FS
    WC -- "gRPC" --> TRITON["Triton CPU"]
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

Triển khai mục tiêu: AWS r6g.large (ARM64, 2 vCPU, RAM 16 GiB), PostgreSQL + pgvector,
Triton CPU và các dịch vụ ứng dụng trên cùng Docker Compose, công khai qua Cloudflare Tunnel
(D-059). Chuẩn bị/chạy thử cục bộ trước; kiểm tra và chuyển tunnel khi có máy EC2.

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
