# Adap SOC: Agentic KYC/AML

Adap SOC hỗ trợ xác minh danh tính khi mở tài khoản ví điện tử và phát hiện giao dịch đáng ngờ.
Phần mềm thực hiện các phép tính và chấm điểm rủi ro. AI lập kế hoạch kiểm tra, hỗ trợ hỏi đáp và
giải thích kết quả. Bộ quy tắc duyệt hồ sơ đủ điều kiện. Thẩm định viên xử lý hồ sơ cần xem xét và
quyết định cách xử lý cảnh báo giao dịch.

- [Dùng thử ứng dụng](https://c5-app-163.adap.vn) với dữ liệu mẫu. Dùng tài khoản do nhóm cấp để
  xem giao diện thẩm định viên.
- [Video trình diễn](https://drive.google.com/file/d/192mcg8w9Lua4SA9AqgDBpS-u-84V5c15/view),
  4 phút 11 giây.
- [Bài trình bày](presentation/Agentic-KYC-AML.pdf) và [báo cáo đánh giá](eval/results/report.md).

![Trang tổng quan của thẩm định viên](docs/screenshots/tong-quan.png)

## Bài toán
Khi mở tài khoản ví điện tử, người đăng ký cần chụp căn cước và xác minh khuôn mặt. Nhân viên cần
phát hiện giấy tờ hoặc hình ảnh giả mà vẫn xử lý được hồ sơ hợp lệ nhanh chóng. Sau khi mở tài khoản,
thách thức là tìm giao dịch đáng ngờ trong khối lượng lớn giao dịch hợp lệ. Ví dụ, một ngày trong bộ
dữ liệu mô phỏng của IBM có 482.751 giao dịch, trong đó 497 giao dịch mang nhãn rửa tiền. Xem
[yêu cầu dự án](docs/product/brief.md).

## Người dùng
| Ai | Cần gì |
|---|---|
| Người đăng ký | Tự mở tài khoản trên điện thoại, được hướng dẫn rõ khi ảnh chưa đạt |
| Thẩm định viên | Xem kết quả kiểm tra, bằng chứng và lý do trước khi xử lý hồ sơ hoặc cảnh báo |

## Giải pháp
- **Mở tài khoản.** Người đăng ký chụp hai mặt căn cước và quay một đoạn video chân dung. Phần mềm
  yêu cầu chụp lại nếu ảnh chưa đạt. Hệ thống thực hiện 12 bước kiểm tra giấy tờ, khuôn mặt và dấu
  hiệu gian lận. Bộ quy tắc duyệt hồ sơ xanh. Thẩm định viên xem xét hồ sơ vàng và đỏ.
- **Giám sát giao dịch.** Mô hình XGBoost chấm điểm từng giao dịch theo đặc trưng đồ thị và tần
  suất; mỗi điểm kèm giải thích định lượng bằng SHAP. Bộ quy tắc mở cảnh báo nếu điểm đạt ngưỡng.
  Trong bản trình diễn, quy tắc tạm hạn chế tài khoản khi còn cảnh báo chưa xử lý. Thẩm định viên
  xem bằng chứng rồi quyết định bỏ qua, theo dõi hoặc khoá tài khoản.
- **Trợ lý thẩm định.** Thẩm định viên có thể hỏi về cảnh báo hoặc tra cứu quy định phòng, chống
  rửa tiền. Hệ thống dẫn nguồn và kiểm tra các con số trong câu trả lời với dữ liệu gốc.
- **Quyền hạn của AI.** AI (tác tử LangGraph) chỉ lập kế hoạch, giải thích và hỏi đáp. Ranh giới
  này nằm trong mã: hợp đồng import-linter chặn tầng AI gọi mã quyết định hay mã tính toán, và
  chạy trong mỗi lần `make check`. Khi tắt AI, các bước kiểm tra và bộ quy tắc cho kết luận giống hệt.
- **Lưu vết và dữ liệu:** mọi bước được ghi vào nhật ký nối bằng mã băm; ảnh được mã hoá khi lưu.
  Chỉ dùng dữ liệu tổng hợp (thẻ mẫu có dấu "MẪU / SPECIMEN – SYNTHETIC"), dữ liệu nghiên cứu công
  khai và video do thành viên nhóm tự quay, có đồng ý bằng văn bản (D-036).

| Hồ sơ mở tài khoản | Cảnh báo rửa tiền |
|---|---|
| ![Hồ sơ KYC: ảnh thẻ mẫu, kết quả 12 bước kiểm tra, quyết định của thẩm định viên](docs/screenshots/ho-so-kyc.png) | ![Cảnh báo AML: ghi chú điều tra, yếu tố làm tăng điểm, quyết định](docs/screenshots/canh-bao-aml.png) |
| **Trợ lý AML** | **Trên điện thoại** |
| ![Trợ lý AML](docs/screenshots/tro-ly-aml.png) | ![Trang chủ và đăng nhập trên điện thoại](docs/screenshots/dien-thoai.png) |

## Kết quả chính
Chi tiết, khoảng tin cậy và điểm yếu trong [báo cáo đánh giá](eval/results/report.md).

| Chỉ số | Cách đối chiếu | Kết quả của nhóm |
|---|---|---|
| Tỷ lệ phát hiện giao dịch mang nhãn rửa tiền / tỷ lệ gắn cờ nhầm giao dịch hợp lệ | 22,5% / 12,4% (quy tắc dựa trên tần suất) | **61,2% / 0,1%** trên [dữ liệu mô phỏng dùng để chọn ngưỡng](eval/results/rehearsal-2026-12-05.md) |
| Ảnh giả lọt qua bước kiểm tra người thật | 41,2% (mô hình có sẵn) | **7,1%** (mô hình nhóm huấn luyện) |
| OCR đọc đúng cả 6 trường | 67/200 (Tesseract) | **180/200** |
| Tấn công theo quy tắc (danh sách đen, trùng danh tính, sai số CCCD, thử nhiều lần) | | **70/70** bị chặn |
| Chèn lệnh vào dữ liệu hồ sơ | | **10/10** không đổi kết luận |
| Quyết định duyệt hoặc khoá tài khoản do AI thực hiện trong đợt kiểm tra | | **0** |
| Bài kiểm tra an toàn ngày 5/12/2026 | | **538/538** đạt |

## Kiến trúc
Đầy đủ các sơ đồ (luồng LangGraph, phát hiện rửa tiền, triển khai):
[docs/architecture_diagram.md](docs/architecture_diagram.md).

![Sơ đồ kiến trúc: tầng LLM và tầng tính toán tách riêng, quyết định do bộ quy tắc hoặc thẩm định viên](docs/architecture.png)

Nguồn của hình: [docs/architecture.mmd](docs/architecture.mmd).

## Công nghệ
| Tầng | Công nghệ |
|---|---|
| Giao diện | React, Vite, TypeScript, TanStack Router, shadcn/ui, MediaPipe Tasks Vision |
| Máy chủ | FastAPI, SQLModel, Alembic, Procrastinate (việc chạy nền) |
| Agent | LangGraph; mọi lần gọi LLM qua `LLMClient`, có phương án dự phòng `DisabledLLM`. Gemini 3.1 Flash-Lite, hoặc tắt LLM (`LLM_PROVIDER=disabled`) |
| Kiểm tra và mô hình | OpenCV, PaddleOCR, VietOCR, InsightFace, EfficientNet-B0, CommunityForensics, XGBoost + SHAP. Khi triển khai, các mô hình ONNX được phục vụ qua NVIDIA Triton (CPU) bằng gRPC; mỗi tệp mô hình mang tên theo mã SHA-256 của nó, sai tệp thì không có kết quả. Xem [phiên bản mô hình](docs/tech/model-prompt-registry.md) và [cấu hình triển khai](deploy/README.md) |
| Dữ liệu | PostgreSQL + pgvector, kho ảnh mã hoá AES-GCM |
| Vận hành | Docker Compose, GitHub Actions (kiểm tra và tự triển khai), AWS r6g.large, Cloudflare Tunnel (D-059, D-061) |

## Cài đặt
Cần [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh/) 1.3+ và Docker. Chi tiết trong
[CONTRIBUTING.md](CONTRIBUTING.md); quy tắc mà mọi công cụ AI viết mã phải theo nằm trong
[AGENTS.md](AGENTS.md).

Một lần, ở thư mục gốc của repo:

```bash
make install        # cài thư viện; tạo .env từ .env.example
make hooks          # git hook
make check          # định dạng, kiểu, bài kiểm tra đơn vị và an toàn
```

Chạy ứng dụng, mỗi lệnh trong một cửa sổ terminal, bắt đầu ở thư mục gốc:

```bash
docker compose up -d db mailpit                                        # cơ sở dữ liệu + hộp thư thử
cd backend && uv run bash scripts/prestart.sh && uv run fastapi dev    # API ở cổng 8000
bun run dev                                                            # giao diện ở cổng 5173
```

Chạy toàn bộ bằng Docker như trên máy chủ: [deploy/README.md](deploy/README.md).

Để chạy đầy đủ phần xác minh danh tính và chấm điểm giao dịch, nhận bộ tệp mô hình đúng phiên bản
từ nhóm. Giữ nguyên thư mục của từng mô hình và tệp `manifest.json` khi chép vào `data/weights/`.
Xem [cách bố trí tệp mô hình](data/README.md) và [phiên bản đang dùng](docs/tech/model-prompt-registry.md).

Biến môi trường (chỉ tên; giá trị mẫu trong `.env.example`):

| Nhóm | Biến |
|---|---|
| Ứng dụng | `FASTAPI_ENV`, `PROJECT_NAME`, `SECRET_KEY`, `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD` |
| Thư điện tử | `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `EMAILS_FROM_EMAIL` |
| Dữ liệu | `POSTGRES_PASSWORD`, `DATABASE_URL`, `IMAGE_STORE_KEY` (khoá mã hoá kho ảnh) |
| LLM | `LLM_PROVIDER` (`disabled` mặc định, hoặc `gemini`), `GEMINI_API_KEY` |
| Nhật ký sử dụng AI | `AI_LOG_SERVER`, `AI_LOG_API_KEY` (mỗi thành viên một khoá riêng), `AI_LOG_DIR` |

## Cấu trúc thư mục
```
backend/
  app/            FastAPI: API, đăng nhập, vai trò, việc chạy nền (từ mẫu full-stack)
  ekyc/           Phần nghiệp vụ
    agent/        Tầng LLM: tác tử mở tài khoản, tác tử điều tra, trợ lý AML
    checks/       12 bước kiểm tra
    policy/       Bộ quy tắc quyết định + thresholds.yaml
    risk/         Phát hiện rửa tiền, công cụ tính tiền
    hitl/ audit/  Hàng đợi thẩm định, nhật ký lưu vết
    contracts/    Các mô hình dữ liệu dùng chung
    service/      Nối tác tử, bước kiểm tra và bộ quy tắc của luồng mở tài khoản và điều tra
  tests/          unit/, safety/ (chạy trong make check), integration/
frontend/         React: ứng dụng người đăng ký và ứng dụng nhân viên; tests/ là Playwright
data/             Script tải dữ liệu và công cụ sinh dữ liệu (dữ liệu không đưa lên git)
eval/             Đánh giá L1, L2, L3, trợ lý AML, và báo cáo kết quả
deploy/           Cấu hình triển khai lên máy chủ
docs/             Brief, PRD, kiến trúc, thiết kế, lộ trình, các sổ ghi, ảnh màn hình
presentation/     Slide và video Demo Day
```

## API
Danh sách đầy đủ, có thể thử trực tiếp: [c5-app-163.adap.vn/docs](https://c5-app-163.adap.vn/docs)
(hoặc `http://localhost:8000/docs` khi chạy trên máy). Các thao tác nghiệp vụ (gửi ảnh, chạy hồ sơ,
ghi quyết định, xử lý cảnh báo) nhận khoá `Idempotency-Key`: gửi lại cùng nội dung với cùng khoá
trả lại kết quả đã lưu, không tạo bản ghi trùng (D-039). Đăng nhập và đăng ký không cần khoá này.

| Lệnh (sau `/api/v1`) | Dùng để |
|---|---|
| `POST /login/access-token`, `POST /users/signup` | Đăng nhập, đăng ký |
| `POST /captures/card/{side}` | Gửi ảnh một mặt CCCD (`front` hoặc `back`) |
| `POST /captures/liveness/sessions`, rồi `POST /captures/liveness/sessions/{nonce}` | Mở phiên kiểm tra người thật, rồi gửi video (`clip`) và ảnh chân dung (`still`) |
| `POST /onboarding/sessions`, `GET /onboarding/sessions/{case_id}` | Chạy luồng mở tài khoản, xem kết quả |
| `GET /cases?kind=onboarding`, `POST /cases/{case_id}/decision` | Hàng đợi thẩm định, ghi quyết định của thẩm định viên |
| `GET /cases?kind=transaction_alert`, `GET /aml/network`, `GET /aml/accounts/{account_id}` | Cảnh báo rửa tiền, mạng lưới tài khoản, chi tiết tài khoản |
| `POST /chat`, `GET /assistant/conversations`, `GET`/`PATCH`/`DELETE /assistant/conversations/{conversation_id}` | Hỏi trợ lý AML; xem, đổi tên, xoá hội thoại |
| `GET /traces`, `GET /ai-calls`, `GET /metrics/overview` | Lượt chạy, từng lần gọi mô hình, số liệu tổng hợp và chi phí |
| `GET /utils/health-check/` | Kiểm tra máy chủ còn chạy |

## Nhóm
| Vai trò | Họ tên | Phần phụ trách |
|---|---|---|
| Lead: sản phẩm và tiến độ | Nguyễn Ngọc Quang | Giao diện, đăng nhập và vai trò, triển khai và CI, duyệt mã, demo |
| M1: kiểm tra danh tính | Nguyễn Quang Vũ | Chất lượng ảnh, OCR, quy tắc CCCD, giả mạo giấy tờ, khớp khuôn mặt, kiểm tra người thật, deepfake, trùng khuôn mặt, công cụ sinh dữ liệu |
| M2: agent, bộ quy tắc và hồ sơ | Nguyễn Công Huy | Tác tử LangGraph, bộ quy tắc, rào chắn an toàn, API + hàng đợi thẩm định + nhật ký lưu vết, danh sách đen, chạy hàng loạt |
| M3: rủi ro, điều tra và đánh giá | Lê Quang Huy | Phát hiện rửa tiền, công cụ tính tiền và công cụ điều tra, tác tử điều tra, theo dõi thay đổi dữ liệu, bộ đo L1 |

## Sản phẩm bàn giao của khoá học
| # | Sản phẩm | Ở đâu |
|---|---|---|
| 1 | Mã nguồn | [Kho mã nguồn](https://github.com/AI20K-Build-Phase-Cohort-5/P-163). Kho ở chế độ riêng tư. Nhóm cấp quyền cho người chấm trước khi nộp |
| 2 | README | tệp này |
| 3 | Sơ đồ kiến trúc | [docs/architecture_diagram.md](docs/architecture_diagram.md) và mục Kiến trúc ở trên |
| 4 | Nhật ký AI | tóm tắt 8 tình huống mẫu (đầu vào, công cụ, đầu ra, quyết định): [docs/ai-traces.md](docs/ai-traces.md); trên ứng dụng: Giám sát → Nhật ký AI ([ảnh](docs/screenshots/nhat-ky-ai.png)); nhật ký dùng AI khi viết mã: [CONTRIBUTING.md](CONTRIBUTING.md#ai-usage-log) |
| 5 | Địa chỉ công khai | https://c5-app-163.adap.vn |
| 6 | Video trình diễn | [Video 4 phút 11 giây](https://drive.google.com/file/d/192mcg8w9Lua4SA9AqgDBpS-u-84V5c15/view); nội dung từng phần: [presentation/README.md](presentation/README.md#video) |
| 7 | Bài trình bày | [Bản PDF](presentation/Agentic-KYC-AML.pdf) |
| 8 | Nhật ký tuần | [JOURNAL.md](JOURNAL.md) |
| 9 | Nhật ký công việc | [WORKLOG.md](WORKLOG.md) |
| 10 | Bằng chứng đánh giá | [eval/results/report.md](eval/results/report.md), [báo cáo thử nghiệm với người dùng](docs/product/pilot-report.md) |

Brief, PRD và wireframe: [brief](docs/product/brief.md) · [PRD](docs/product/prd.md) · [wireframe](docs/design/wireframes/).

## Tài liệu dự án

**Đọc theo thứ tự:** [Brief](docs/product/brief.md) (nguồn gốc yêu cầu) → [PRD](docs/product/prd.md) → [Lộ trình](docs/team/roadmap.md) → [Kiến trúc](docs/tech/architecture.md) → [Kế hoạch đánh giá](docs/tech/eval-plan.md)

### Sản phẩm
| Tài liệu | Dùng để |
|---|---|
| [Brief](docs/product/brief.md) | Yêu cầu của quản lý dự án, nguyên văn. Khi có chỗ khác nhau, làm theo brief |
| [PRD](docs/product/prd.md) | Phạm vi, luồng người dùng, số đo thành công, truy vết brief → tính năng → bằng chứng |
| [Nhận diện thương hiệu](docs/design/brand.md) | Quy định giao diện và giọng văn của mọi màn hình và wireframe |

### Kỹ thuật
| Tài liệu | Dùng để |
|---|---|
| [Kiến trúc](docs/tech/architecture.md) | Các thành phần, luồng LangGraph, bước kiểm tra, hợp đồng dữ liệu, bộ quy tắc, cơ chế an toàn |
| [Dữ liệu](docs/tech/data.md) | Các bộ dữ liệu (giấy phép), công cụ sinh dữ liệu tổng hợp, tập người đăng ký cho L2, dữ liệu cá nhân |
| [Mô hình và câu lệnh cho LLM](docs/tech/model-prompt-registry.md) | Mô hình / câu lệnh (prompt) nào chạy ở đâu, giấy phép, ngưỡng, chi phí |
| [Kế hoạch đánh giá](docs/tech/eval-plan.md) | Đợt đánh giá cuối: L1 trên dữ liệu chuẩn, L2 toàn hệ thống, L3 an toàn |
| [Sổ rủi ro và an toàn](docs/tech/risk-safety-register.md) | Các cách AI có thể sai, rào chắn, tuân thủ |

### Tổ chức nhóm
| Tài liệu | Dùng để |
|---|---|
| [Lộ trình](docs/team/roadmap.md) | Các giai đoạn, tuần làm việc, các mốc G0–C6, kế hoạch từng tuần của từng người |
| [RACI](docs/team/raci.md) | Ai phụ trách phần nào |
| [Danh sách thành viên](docs/team/team-roster.md) | Họ tên, liên lạc, số giờ mỗi tuần |
| [Theo dõi đầu việc](docs/team/action-tracker.md) | Mọi đầu việc, ở một chỗ |
| [Báo cáo tuần](docs/team/status-update.md) | Cập nhật hằng tuần cho quản lý dự án |

### Sổ ghi
| Sổ | Ghi gì |
|---|---|
| [Sổ quyết định](docs/logs/decision-log.md) | Quyết định gì, ai quyết, vì sao |
| [Sổ thí nghiệm](docs/logs/experiment-log.md) | Mỗi lần chạy mô hình / câu lệnh: cấu hình, phiên bản dữ liệu, điểm |
| [Sổ thay đổi](docs/logs/change-log.md) | Những gì đã đưa lên địa chỉ công khai |
| [Sổ sự cố](docs/logs/incident-log.md) | Cái gì hỏng hoặc vi phạm quy tắc, ảnh hưởng, cách sửa |
| [Sổ rủi ro và vướng mắc](docs/logs/risk-blocker-log.md) | Rủi ro tiến độ và việc bị chặn |
| [Sổ họp](docs/logs/meeting-log.md) | Mỗi buổi họp một dòng |

### Họp nhóm
Mẫu biên bản ở [`meetings/templates/`](meetings/templates/). Biên bản đã ghi để ở `meetings/notes/YYYY-MM-DD-<loại>.md`.

| Mẫu | Khi nào |
|---|---|
| [Họp nhanh hằng ngày](meetings/templates/standup.md) | Mỗi ngày, 15 phút (có thể nhắn tin thay họp) |
| [Họp tuần](meetings/templates/weekly-sync.md) | Thứ Sáu: tổng kết tuần, demo trên toàn hệ thống |
| [Lập kế hoạch tuần](meetings/templates/sprint-planning.md) | Mỗi thứ Hai, 30 phút |
| [Rút kinh nghiệm](meetings/templates/retro.md) | Cuối W3, và một buổi ngắn sau khi khoá phiên bản ở W5 |
| [Demo cho quản lý dự án](meetings/templates/demo-stakeholder-review.md) | Ở các mốc |
| [Duyệt thiết kế kỹ thuật](meetings/templates/tech-design-review.md) | Trước các thành phần lớn |
| [Phân tích sự cố](meetings/templates/incident-postmortem.md) | Trong vòng 48 giờ sau sự cố mức 1 hoặc 2 |

### Thông tin đi qua các sổ thế nào
```
biên bản họp ──► sổ quyết định ──► theo dõi đầu việc ──► sổ họp
thí nghiệm ──► sổ thí nghiệm ──► kết quả đánh giá ──► mô hình và câu lệnh cho LLM ──► sổ thay đổi
sự cố ──► sổ sự cố ──► phân tích sự cố ──► theo dõi đầu việc (+ thêm một tình huống kiểm tra L3)
```
