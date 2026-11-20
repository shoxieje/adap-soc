# Agentic KYC/AML

Mở tài khoản bằng định danh điện tử (eKYC) và điều tra rửa tiền, với một agent (tác tử AI) chỉ lập kế hoạch, hỏi thêm và giải thích, không bao giờ tự ra quyết định.

**Dành cho ví điện tử và công ty fintech.** eKYC làm thủ công thì chậm và dễ bị giả mạo; giám sát giao dịch thì cần con số chính xác và phần giải thích rõ căn cứ. Giải pháp: một agent điều phối các bước xác minh và giải thích bằng chứng, mã xác định tính mọi con số, còn bộ quy tắc hoặc thẩm định viên quyết định mọi hồ sơ.

Thời gian 6 tuần (thứ Hai W1 = 16/11/2026), mục tiêu xong trong 5,5 tuần · nhóm 4 người · làm mọi yêu cầu brief nêu, cộng sáu bằng chứng (PRD §4.4).

## Bài toán
Mở ví điện tử hay tài khoản fintech phải định danh điện tử: chụp CCCD, chụp chân dung và đối chiếu. Làm thủ công thì chậm, dễ sai và dễ bị lừa bằng giấy tờ giả hoặc deepfake. Sau khi mở tài khoản, số giao dịch rất lớn, còn giao dịch gian lận hay rửa tiền chỉ chiếm phần rất nhỏ (khoảng 0,1% trong bộ dữ liệu chuẩn IBM AML), và cách gian lận thay đổi liên tục; vì vậy việc giám sát cần con số chính xác tuyệt đối và phần giải thích rõ căn cứ. Yêu cầu gốc là [brief](docs/product/brief.md).

## Người dùng
| Ai | Cần gì |
|---|---|
| Người đăng ký | Tự mở tài khoản trên điện thoại, được hướng dẫn rõ khi ảnh chưa đạt |
| Thẩm định viên (nhân viên ví điện tử / fintech) | Quyết định nhanh các hồ sơ đáng ngờ và các cảnh báo rửa tiền, với đầy đủ bằng chứng và lý do |
| Quản trị viên | Quản lý người dùng, ngưỡng, danh sách đen; xem kết quả đánh giá và thay đổi dữ liệu |

## Giải pháp
- **Mở tài khoản:** người đăng ký chụp hai mặt CCCD và quay một đoạn video chân dung bằng camera trực tiếp. Sau mỗi lần chụp, máy chủ kiểm tra ngay chất lượng ảnh rồi chạy song song các bước kiểm tra dùng được ảnh đó. Một agent LangGraph lập kế hoạch các bước xác minh và yêu cầu chụp lại hoặc bổ sung giấy tờ khi cần. Mười bước kiểm tra xác định chấm điểm bằng chứng: chất lượng ảnh, đọc chữ trên thẻ (OCR), quy tắc số CCCD, giả mạo giấy tờ, khớp khuôn mặt, kiểm tra người thật, deepfake, danh sách đen, trùng khuôn mặt, số lần thử. Bộ quy tắc quyết định cho kết luận GREEN, AMBER hoặc RED kèm các quy tắc đã áp dụng; hồ sơ AMBER và RED phải qua thẩm định viên trước khi kích hoạt tài khoản.
- **Giao dịch:** bộ phát hiện rửa tiền (đặc trưng đồ thị và quy tắc tần suất, XGBoost kèm SHAP, trên IBM AML) chấm điểm từng giao dịch; bộ quy tắc mở cảnh báo khi điểm vượt ngưỡng. Agent điều tra giải thích từng cảnh báo bằng các công cụ chỉ đọc; chỉ thẩm định viên được khoá tài khoản.
- **Quy tắc tách biệt:** LLM chỉ lập kế hoạch, hỏi thêm và giải thích. Mọi con số do mã xác định tạo ra; mọi quyết định do bộ quy tắc hoặc thẩm định viên đưa ra. `make check` chặn mọi import vi phạm quy tắc này bằng các hợp đồng import-linter. Hệ thống được thiết kế để cho cùng kết quả khi tắt LLM; điều này sẽ được đo ở thí nghiệm bật/tắt LLM (W5).
- Mọi bước được ghi vào nhật ký lưu vết nối bằng mã băm. Chỉ dùng dữ liệu tổng hợp, dữ liệu nghiên cứu công khai, và video do chính thành viên nhóm tự quay, có đồng ý bằng văn bản (D-036).

**Tình trạng (19/11/2026):** đã có đăng nhập và vai trò, các bước chụp ảnh bằng camera trực tiếp, kho ảnh mã hoá, bước kiểm tra #3 (quy tắc số CCCD), công cụ sinh thẻ CCCD tổng hợp, bộ quy tắc quyết định bản đầu, các đặc trưng và quy tắc tần suất của bộ phát hiện rửa tiền, và 276 bài kiểm tra tự động (243 phía máy chủ, gồm các bài kiểm tra an toàn, và 33 phía giao diện). Các phần còn lại đang làm theo [lộ trình](docs/team/roadmap.md).

Sơ đồ: [architecture_diagram.md](docs/architecture_diagram.md). Đánh giá: [eval/results/report.md](eval/results/report.md).

## Công nghệ
| Tầng | Công nghệ |
|---|---|
| Giao diện | React, Vite, TypeScript, shadcn/ui, MediaPipe Tasks Vision |
| Máy chủ | FastAPI, SQLModel, Alembic (từ `fastapi/full-stack-fastapi-template`) |
| Agent | LangGraph; mọi lần gọi LLM qua một giao diện `LLMClient`, mặc định tắt (`DisabledLLM`). Dự kiến: Claude Opus cho buổi demo và đợt đánh giá cuối, Gemini cho các lần chạy hằng đêm (D-009) |
| Kiểm tra và mô hình | Đang dùng: pandas, NumPy. Dự kiến: OpenCV, PaddleOCR + VietOCR, InsightFace, XGBoost, SHAP |
| Dữ liệu | PostgreSQL + pgvector, kho ảnh mã hoá AES-GCM |
| Vận hành | Docker Compose, GitHub Actions, Cloudflare Tunnel (laptop của Lead, D-013) |

CI (GitHub Actions) chạy `make check` trên mọi pull request. Trên repo của khoá học, GitHub tạm thời chưa cho chạy vì tài khoản thanh toán của tổ chức; trong lúc chờ ban tổ chức xử lý, nhóm chạy `make check` trên máy trước mỗi lần gộp mã.

## Cài đặt
Cần [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh/) 1.3+ và Docker. Chi tiết trong [CONTRIBUTING.md](CONTRIBUTING.md); quy tắc mà mọi công cụ AI viết mã phải theo nằm trong [AGENTS.md](AGENTS.md).

Một lần, ở thư mục gốc của repo:

```bash
make install        # cài thư viện; tạo .env từ .env.example
make hooks          # git hook, gồm cả gửi log sử dụng AI khi push
make check          # kiểm tra định dạng, kiểu, bài kiểm tra đơn vị và an toàn
```

Chạy ứng dụng, mỗi lệnh trong một cửa sổ terminal, bắt đầu ở thư mục gốc:

```bash
docker compose up -d db mailpit                                        # cơ sở dữ liệu + hộp thư thử
cd backend && uv run bash scripts/prestart.sh && uv run fastapi dev    # API ở cổng 8000
bun run dev                                                            # giao diện ở cổng 5173
```

Biến môi trường (chỉ tên; giá trị mẫu trong `.env.example`):

| Nhóm | Biến |
|---|---|
| Ứng dụng | `FASTAPI_ENV`, `PROJECT_NAME`, `SECRET_KEY`, `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD` |
| Thư điện tử | `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `EMAILS_FROM_EMAIL` |
| Dữ liệu | `POSTGRES_PASSWORD`, `DATABASE_URL`, `IMAGE_STORE_KEY` (khoá mã hoá kho ảnh) |
| Log sử dụng AI | `AI_LOG_SERVER`, `AI_LOG_API_KEY` (mỗi thành viên một khoá riêng), `AI_LOG_DIR` |

## Cấu trúc thư mục
```
backend/
  app/            FastAPI: API, đăng nhập, vai trò, cơ sở dữ liệu (từ mẫu full-stack)
  ekyc/           Phần nghiệp vụ
    agent/        Tầng LLM: agent mở tài khoản, agent điều tra
    checks/       10 bước kiểm tra
    policy/       Bộ quy tắc quyết định + thresholds.yaml
    risk/         Phát hiện rửa tiền và gian lận, công cụ tính tiền
    hitl/ audit/  Hàng đợi thẩm định, nhật ký lưu vết
    contracts/    Các mô hình dữ liệu dùng chung
    service.py    Nơi duy nhất nối agent, bước kiểm tra và bộ quy tắc
  tests/          unit/, safety/ (chạy trong make check), integration/
frontend/         React: ứng dụng người đăng ký và ứng dụng nhân viên
data/             Script tải dữ liệu và công cụ sinh dữ liệu (dữ liệu không đưa lên git)
eval/             Đánh giá L1, L2, L3 và báo cáo kết quả
docs/             Brief, PRD, kiến trúc, thiết kế, lộ trình, các sổ ghi
presentation/     Slide và video Demo Day
```

## API
Danh sách đầy đủ, có thể thử trực tiếp, ở `http://localhost:8000/docs` khi máy chủ đang chạy. Các nhóm chính hiện có:

| Đường dẫn | Dùng để |
|---|---|
| `/api/v1/login/access-token`, `/api/v1/login/test-token` | Đăng nhập, kiểm tra phiên |
| `/api/v1/password-recovery/{email}`, `/api/v1/reset-password/` | Khôi phục mật khẩu |
| `/api/v1/users/...` | Đăng ký, thông tin cá nhân, quản lý người dùng (quản trị viên) |
| `/api/v1/captures/card/{side}` | Gửi ảnh mặt trước / mặt sau CCCD |
| `/api/v1/captures/liveness/sessions` | Mở phiên kiểm tra người thật và gửi video thử thách |
| `/api/v1/utils/health-check/` | Kiểm tra máy chủ còn chạy |

## Nhóm
| Vai trò | Họ tên | Phần phụ trách |
|---|---|---|
| Lead: sản phẩm và tiến độ | Nguyễn Ngọc Quang | Giao diện, đăng nhập và vai trò, triển khai và CI, duyệt mã, demo |
| M1: kiểm tra danh tính | Nguyễn Quang Vũ | Chất lượng ảnh, OCR, quy tắc CCCD, giả mạo giấy tờ, khớp khuôn mặt, kiểm tra người thật, deepfake, trùng khuôn mặt, công cụ sinh dữ liệu |
| M2: agent, bộ quy tắc và hồ sơ | Nguyễn Công Huy | Agent LangGraph, bộ quy tắc, rào chắn an toàn, API + hàng đợi thẩm định + nhật ký lưu vết, danh sách đen, chạy hàng loạt |
| M3: rủi ro, điều tra và đánh giá | Lê Quang Huy | Phát hiện rửa tiền, đánh giá phát hiện gian lận, công cụ tính tiền và công cụ điều tra, agent điều tra, theo dõi thay đổi dữ liệu, bộ đo L1 |

## Sản phẩm bàn giao của khoá học
| # | Sản phẩm | Ở đâu |
|---|---|---|
| 1 | Mã nguồn | `backend/`, `frontend/` |
| 2 | README | tệp này |
| 3 | Sơ đồ kiến trúc | [docs/architecture_diagram.md](docs/architecture_diagram.md) |
| 4 | Log sử dụng AI | [CONTRIBUTING.md, mục AI usage log](CONTRIBUTING.md#ai-usage-log) |
| 5 | Địa chỉ công khai | từ W5, trên laptop của Lead qua Cloudflare Tunnel (D-013) |
| 6–7 | Video demo, slide | [presentation/](presentation/) |
| 8 | Nhật ký tuần | [JOURNAL.md](JOURNAL.md) |
| 9 | Nhật ký công việc | [WORKLOG.md](WORKLOG.md) |
| 10 | Bằng chứng đánh giá | [eval/results/report.md](eval/results/report.md) |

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
