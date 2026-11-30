# BÁO CÁO PHÂN TÍCH HỆ THỐNG — GIAI ĐOẠN 1: AML REVIEWER COPILOT

> **Phiên bản:** `1.2.0` (đã cập nhật đầy đủ theo báo cáo đối chiếu mã nguồn của Người 1: đổi `claimed` → `in_review`, `reviewer_id` nullable + `ON DELETE SET NULL`, thống nhất `alert_rate_pct` = alert/txn + `flagged_txn_rate_pct`, chuyển contract & test sang Pydantic tại `backend/ekyc/contracts/chatbot.py` & `backend/tests/unit/test_chatbot_contract.py`, tuân thủ D-049 ước tính USD & join `bank_transaction`)
> **Trạng thái:** Khóa phạm vi & Hợp đồng dữ liệu I/O (Phase 1 — Design & Contracts Only)
> **Thư mục chuẩn của module Chatbot:** `chatbot/` (tập trung toàn bộ tài liệu kiến trúc, phân công, hợp đồng JSON, mock và contract test).
> **Ràng buộc kiến trúc áp dụng:** 100% Tool Calling (không RAG/Vector DB/Embedding), không Free Text-to-SQL, không RBAC phức tạp (duy nhất vai trò `reviewer`), Domain-Locking tuyệt đối.

---

## 1. Tech Stack Hiện Tại Của Dự Án

Qua rà soát trực tiếp mã nguồn tại `backend/pyproject.toml`, `frontend/package.json`, `backend/app/core/config.py` và `AGENTS.md`:

| Thành phần | Công nghệ / Phiên bản thực tế | Ghi chú tích hợp cho Chatbot |
| --- | --- | --- |
| **Backend Runtime** | Python `>=3.14,<4.0`, quản lý gói bằng `uv` | Toàn bộ Chatbot Service & Tools viết bằng **Python (FastAPI + Pydantic v2)** ngay trong `backend/` để tái sử dụng trực tiếp SQLModel, `app.replay`, `app.bank`, `fx_v1`, `labels.py`, `LLMClient` và quy chuẩn `make check`. |
| **Web Framework** | FastAPI `>=0.141.1`, prefix chuẩn `settings.API_V1_STR = "/api/v1"` | Hỗ trợ sẵn Pydantic v2, OpenAPI schema, và `Idempotency-Key` (D-039). |
| **ORM & Database** | PostgreSQL + SQLModel `>=0.0.46` + SQLAlchemy + `psycopg[binary]>=3.3.6` + Alembic | `pgvector` chỉ dùng cho bảng `faceembedding` (eKYC). **Chatbot tuyệt đối KHÔNG dùng `pgvector`/embedding** (bỏ RAG). |
| **Agent & LLM Layer** | `langgraph>=1.0.0`, `ekyc.agent.llm.LLMClient` (`DisabledLLM`, `GeminiLLM`, `ObservedLLM`), `ekyc.agent.guardrails` (`numbers.py`, `claims.py`) | Có sẵn kiến trúc **tách lớp cứng (S-13)** qua `import-linter` trong `backend/pyproject.toml`: `ekyc.agent` không được import `app`, `ekyc.risk`, `ekyc.policy`, `ekyc.contracts.decision` — mọi tool chỉ được truyền vào qua callable (Dependency Injection) từ tầng `app/chatbot/`. |
| **AML Engine** | XGBoost (`aml-1/r04`, 71 features: 1d window + 4 velocity rules + 9 graph + 20 3d multiday) + TreeSHAP + PSI Drift Monitor | Dữ liệu nền: IBM AML HI-Small (`5,078,345` giao dịch, **15 loại tiền tệ gốc — không dùng VND**, 7 kênh thanh toán, tỷ giá đóng băng `fx-v1.json`). |
| **Frontend** | React `19.3.1` + TypeScript `6.0.3` + Vite `8.3.5` + Bun + TanStack Router/Query/Table + Tailwind CSS v4 + shadcn/ui (`radix-ui`) + Axios | Có sẵn chế độ `MOCK` (`VITE_MOCK_API=1`) trong `frontend/src/api/ekyc.ts` giúp Người 3 dựng UI độc lập bằng payload mock trước khi nối API thật. |
| **Quality Gates** | `make check` (`ruff`, `mypy --strict`, `ty`, `pytest tests/unit tests/safety` gồm `test_chatbot_contract.py`, `lint-imports`, `biome`, `tsc`) | Mọi route `POST` mới gắn vào `api_router` bị kiểm tra bởi `tests/safety/test_idempotent_writes.py` (yêu cầu header `Idempotency-Key`). |

---

## 2. Database Schema Giao Dịch AML & Hàm Replay Thực Tế (Phục vụ Module 2A)

Trích xuất 100% từ `backend/app/models.py`, `backend/app/replay.py` và `backend/app/bank.py` (PostgreSQL). **Không có bảng nào lưu nhãn `is_laundering`** và **không có trường `total_amount_vnd`** (dữ liệu IBM đa tiền tệ 15 loại tiền, quy đổi thống nhất sang USD qua `fx_v1`).

### 2.1. Các hàm helper bên `replay` & `bank` cần tái sử dụng trực tiếp trong Tool 2A
Để tránh lệch định nghĩa ngày/tiền/phiên chạy với phần còn lại của hệ thống, Người 1 **bắt buộc dùng lại** các hàm sau thay vì viết SQL rời:
- `app.replay.current_run(session) -> BusinessClock | None`: Lấy phiên replay hiện hành (`business_clock.is_current = true`), lấy `run_id`, `offset_days`, `last_day`.
- `app.bank.seen(session) -> Seen` / `app.bank.seen_for(run) -> Seen`: Trả về mốc chặn `s.until` (exclusive, tuyệt đối không truy vấn giao dịch sau `last_day`) và hàm `s.shown(dt)` đổi `file_date` -> `business_date` (và chiều ngược lại trừ `s.offset_days`).
- `app.bank.to_usd(amount, currency) -> Decimal`: Quy đổi nguyên tệ sang USD (`Decimal`, 2 chữ số thập phân) dùng bảng đóng băng `fx-v1.json` (`ekyc.risk.aml.fx.cached_fx()`).
- `app.aml_network.build_network(alerts, holders={}) -> AmlNetwork`: Tái sử dụng logic gom cụm mạng lưới từ `app/api/routes/network.py::read_network`, truyền `holders={}` để không đẩy tên khách hàng (PII) sang LLM.
- `ekyc.risk.aml.labels.LABELS` & `ekyc.risk.aml.rules.RULES`: Nguồn sự thật duy nhất (single source of truth) cho tên tiếng Việt và ánh xạ `feature -> reason_code`.

### 2.2. Bảng `alert` (`AlertRow` — Nguồn chính cho tổng hợp & xu hướng cảnh báo AML)
Mỗi dòng tương ứng 1 cảnh báo chính sách `T1` của 1 tài khoản gửi trong 1 cửa sổ ngày (24h) thuộc 1 phiên replay (`run_id`).

| Cột thực tế | Kiểu dữ liệu | Ý nghĩa nghiệp vụ & Cách dùng trong 2A |
| --- | --- | --- |
| `id` | `UUID` (PK) | Khóa chính nội bộ |
| `run_id` | `VARCHAR(64)` | Mã phiên replay hiện hành (join `business_clock.is_current = true`) |
| `alert_id` | `VARCHAR(64)` | Mã định danh cảnh báo (unique theo `(run_id, alert_id)`) |
| `account_id` | `VARCHAR(64)` | Tài khoản gửi bị gắn cờ, định dạng `<bank>/<account>` (vd: `70/100428660`) |
| `counterparty_account_ids` | `TEXT[]` (`ARRAY(String)`) | Danh sách tài khoản nhận liên quan (quan trọng với `RAPID_FAN_IN` / tài khoản mule) |
| `window_start`, `window_end`, `opened_at` | `TIMESTAMP` (naive) | Mốc thời gian **theo ngày gốc của file** (`2022-09-07`..`2022-09-10`). Quy đổi sang ngày nghiệp vụ hiển thị qua `business_clock.offset_days`. |
| `transaction_ids` | `TEXT[]` | Danh sách `txn_id` các giao dịch bị chính sách `T1` gắn cờ |
| `score` | `FLOAT` (nullable) | Điểm xác suất rửa tiền cao nhất của mô hình `#12` (`aml-1/r04`). `NULL` khi lỗi mô hình (`CHECK_ERROR`). |
| `threshold` | `FLOAT` (nullable) | Ngưỡng cắt `T1` áp dụng khi chấm điểm (hiện là `0.05291630327701569`) |
| `velocity_rule_hits` | `TEXT[]` | Mảng các luật tốc độ được kích hoạt (tập con của `RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`) |
| `explanation` | `JSONB` (nullable) | `AlertExplanation`: `{model_version, items: [{transaction_id, score, contributions: [{feature, value, shap}]}]}` (tối đa 10 giao dịch điểm cao nhất) |
| `transactions` | `JSONB` | Tối đa 50 giao dịch gốc bị gắn cờ trong cảnh báo: `[{id, at, from_account, to_account, amount_paid, currency_paid, amount_received, currency_received, format}]` |
| `case_id` | `VARCHAR(64)` (nullable) | Liên kết sang hồ sơ thẩm định `review_case.case_id` |
| `flag` | `VARCHAR(16)` (nullable) | `"CHECK_ERROR"` nếu `#12` không chấm được điểm; `NULL` với cảnh báo bình thường |
| `error_reasons` | `TEXT[]` | Lý do lỗi kỹ thuật (`MODEL_MISSING`, `MODEL_HASH_MISMATCH`, `MODEL_UNREADABLE`...) |
| `model_version` | `VARCHAR(64)` | Phiên bản mô hình chấm điểm (vd: `"aml-1/r04"`) |
| `trace_id` | `VARCHAR(32)` | Liên kết sang bảng `trace` |
| `created_at` | `TIMESTAMPTZ` | Thời điểm ghi vào DB |

### 2.3. Bảng `bank_transaction` (`BankTransaction` — Giao dịch ngân hàng chi tiết)
Lưu các dòng giao dịch từ `HI-Small_Trans.csv`. **Lưu ý bắt buộc (`app/bank.py::seen`):** Mọi truy vấn chỉ được đọc giao dịch có `at < seen.until`.

| Cột thực tế | Kiểu dữ liệu | Ý nghĩa nghiệp vụ |
| --- | --- | --- |
| `txn_id` | `BIGINT` (PK) | Chỉ số dòng gốc (0-based row index) |
| `at` | `TIMESTAMP` (naive, indexed) | Thời điểm giao dịch (file time) |
| `from_account`, `to_account` | `VARCHAR(64)` (indexed with `at`) | Tài khoản gửi / nhận (`<bank>/<account>`). Khi `from_account = to_account` là tự chuyển (đổi tiền/tái đầu tư). |
| `amount_paid`, `amount_received` | `NUMERIC(24, 6)` | Số tiền chính xác dạng `Decimal` (không bao giờ dùng `float`, không cộng gộp khác loại tiền tệ trước khi quy đổi `fx_v1`) |
| `payment_currency`, `receiving_currency` | `VARCHAR(32)` | 15 loại tiền tệ trong `data/manifests/fx-v1.json` (`US Dollar`, `Euro`, `UK Pound`, `Yuan`, `Yen`, `Rupee`, `Bitcoin`, `Australian Dollar`, `Brazil Real`, `Canadian Dollar`, `Mexican Peso`, `Ruble`, `Saudi Riyal`, `Shekel`, `Swiss Franc`) |
| `payment_format` | `VARCHAR(32)` | 7 kênh thanh toán cố định: `ACH`, `Bitcoin`, `Cash`, `Cheque`, `Credit Card`, `Reinvestment`, `Wire` |

### 2.4. Các bảng hỗ trợ liên kết trực tiếp trong 2A
- **`business_clock` (`BusinessClock`):** `run_id` (PK), `offset_days` (`int`), `last_day` (`date | null`), `is_current` (`bool`).
- **`review_case` (`ReviewCase`):** `case_id` (PK), `kind` (`"transaction_alert"` | `"onboarding"`), `status` (`"open"` | `"in_review"` | `"decided"` — `ekyc/contracts/case.py:8`), `run_id`, `alert_id`, `assigned_to`, `decision_id`, `opened_at`, `updated_at`.
- **`decision` (`DecisionRow`):** `decision_id` (PK), `case_id`, `outcome` (`"GREEN"` | `"AMBER"` | `"RED"`), `decided_by` (`"policy"` | `"reviewer"`), `reviewer_id`, `reason_code`, `action` (`"approve"` [UI: Bỏ qua/`dismiss`] | `"request_documents"` [UI: Theo dõi/`watch`] | `"reject"` [UI: Khoá tài khoản/`lock`]), `policy_version`, `created_at`.
- **`drift_report` (`DriftReportRow`):** `run_id`, `window_start`, `window_end`, `txn_count`, `alert_count`, `alert_rate`, `score_psi`, `feature_psi` (`JSONB` cho 5 đặc trưng `DRIFT_FEATURES`), `flagged` (`bool`, `PSI > 0.2`).
- **`bank_account` (`BankAccount`):** `account_id` (PK), `owner_id` (FK `user.id`), `opened_at`. *(Không đẩy `full_name`/`email` PII sang LLM.)*

---

## 3. Bộ Quy Chuẩn AML Trích Xuất Từ Mã Nguồn (Phục vụ Module 2B)

Toàn bộ quy chuẩn AML của hệ thống dùng **100% mã thật trong mã nguồn** (tuyệt đối không dùng các mã giả định như `AML_R01`, `AML_R04`), chia làm **5 nhóm** để nạp vào Knowledge Registry có cấu trúc (bỏ RAG):

### 3.1. Nhóm `policy` — Luật kích hoạt cảnh báo & Hậu kiểm HITL
| `rule_id` | Tên tiếng Việt | Nguồn mã nguồn | Logic chính xác |
| --- | --- | --- | --- |
| `T1` | Chính sách kích hoạt cảnh báo rửa tiền | `backend/ekyc/policy/engine.py::transaction_alert`, `backend/ekyc/models.yaml` | Mở cảnh báo AML -> hồ sơ HITL khi điểm xác suất từ mô hình `#12` (`aml-1/r04`, XGBoost) thỏa `score >= 0.05291630327701569` (Validation FAR = `0.1%`, Recall = `61.2%`, AP = `0.604`, D-052). **Không bao giờ tự động khóa tài khoản (D-008)**; chỉ thẩm định viên mới quyết định `dismiss` (`GREEN`), `watch` (`AMBER`), hoặc `lock` (`RED`). |
| `CHECK_ERROR` | Cảnh báo lỗi chấm điểm mô hình `#12` | `backend/ekyc/policy/engine.py::transaction_alert`, `backend/ekyc/contracts/alert.py` | Khi mô hình `#12` lỗi (`MODEL_MISSING`, `MODEL_HASH_MISMATCH`, `MODEL_UNREADABLE`) hoặc trả điểm không hữu hạn (`NaN`/`inf`), `T1` vẫn mở cảnh báo `flag = "CHECK_ERROR"` (`score = null`), xếp lên đầu hàng đợi thẩm định để không bao giờ bỏ lọt giao dịch. |

### 3.2. Nhóm `velocity` — 4 Luật Tốc Độ (B1, D-041)
Nguồn: `backend/ekyc/risk/aml/rules.py` và `backend/ekyc/risk/aml/labels.py`.
**Bản chất:** Là đặc trưng nhị phân (0/1) đầu vào cho mô hình `#12` (`aml-1/r04`) và là **bằng chứng trực quan** (`alert.velocity_rule_hits`), **không phải luật kích hoạt độc lập**. Tính trên từng khung 1 giờ đồng hồ `[hh:00, hh+1:00)`, loại trừ giao dịch tự chuyển (`from_account != to_account`), tiền quy đổi sang USD cents qua `fx_v1`.

| `rule_id` | Tên tiếng Việt | Hằng số thực tế | Logic chi tiết |
| --- | --- | --- | --- |
| `RAPID_FAN_OUT` | Phân tán tiền nhanh | `RAPID_FAN_OUT_MIN = 5` | Trong 1 giờ, tài khoản gửi (`from_account`) chuyển tiền đến từ **5 tài khoản khác nhau trở lên**. |
| `RAPID_FAN_IN` | Tiền dồn về nhanh | `RAPID_FAN_IN_MIN = 3` | Trong 1 giờ, tài khoản nhận (`to_account`) nhận tiền từ **3 tài khoản khác nhau trở lên**. |
| `BURST_OUT` | Chuyển liên tiếp | `BURST_OUT_MIN = 10` | Trong 1 giờ, tài khoản gửi thực hiện từ **10 giao dịch trở lên** sang các tài khoản khác. |
| `PASS_THROUGH` | Chuyển tiếp | `PASS_THROUGH_TENTHS = (9, 11)` | Trong 1 giờ, tài khoản gửi có nhận tiền từ các tài khoản khác (`received > 0`) và tổng tiền gửi đi nằm trong khoảng **90% đến 110%** tổng tiền đã nhận (so sánh chính xác theo cent USD nguyên). |

### 3.3. Nhóm `drift` — Giám sát trôi phân phối mô hình (E5)
| `rule_id` | Tên tiếng Việt | Nguồn mã nguồn | Logic chi tiết |
| --- | --- | --- | --- |
| `PSI_DRIFT_FLAG` | Cảnh báo trôi phân phối dữ liệu / điểm (PSI) | `backend/ekyc/risk/drift/psi.py` | Tính PSI (10 bin phân vị so với tập train, làm mượt `EPS = 1e-6`) trên `score_psi` và 5 đặc trưng `DRIFT_FEATURES` (`amount_usd_equiv`, `from_out_degree`, `from_fan_out`, `to_fan_in`, `from_n_txns`). Gắn cờ `drift_report.flagged = true` khi bất kỳ giá trị nào `> 0.2`. |

### 3.4. Nhóm `network` — Gom cụm mạng lưới cảnh báo
| `rule_id` | Tên tiếng Việt | Nguồn mã nguồn | Logic chi tiết |
| --- | --- | --- | --- |
| `AML_NETWORK_CLUSTER` | Gom cụm mạng lưới tài khoản nghi vấn | `backend/app/aml_network.py` | Gom các cảnh báo đang mở (`review_case.status != 'decided'`) thành thành phần liên thông khi hai tài khoản cảnh báo chuyển tiền trực tiếp cho nhau hoặc cùng giao dịch với một đối tác trung gian chung có số liên kết cảnh báo `<= 10` (`HUB = 10`). |

### 3.5. Nhóm `model_reason` — Các Mã Lý Do SHAP (TreeSHAP Reason Codes)
Nguồn: `backend/ekyc/risk/aml/labels.py` & `reasons.py` (25 mã lý do SHAP phi-velocity + 4 mã velocity = 29 `reason_code` phủ 71 đặc trưng đầu vào của `aml-1/r04`):
- **`graph` (D-042, `CAP = 50`):** `SHORT_CYCLE`, `REACH_IN_TWO_STEPS`, `REACH_OUT_TWO_STEPS`, `MANY_PATHS_IN`, `MANY_PATHS_OUT`.
- **`payment_format`:** `PAYMENT_FORMAT` (7 kênh, ACH chiếm ~85% ở val), `MULTI_PAYMENT_FORMAT`.
- **`currency`:** `MULTI_CURRENCY`, `CROSS_CURRENCY`.
- **`counterparty`:** `FAN_OUT_COUNTERPARTIES`, `FAN_IN_COUNTERPARTIES`, `MANY_COUNTERPARTIES`, `FAN_OUT_DAYS`, `FAN_IN_DAYS`, `COUNTERPARTIES_DAYS`.
- **`activity`:** `TXN_COUNT`, `TXN_COUNT_DAYS`, `ACTIVE_DAYS`, `PASS_THROUGH_DAYS`, `SENT_TODAY_SHARE`.
- **`amount` (ẩn số USD nội bộ khi hiển thị SHAP):** `AMOUNT_THIS_TXN`, `AMOUNT_SENT`, `AMOUNT_RECEIVED`, `AMOUNT_SENT_DAYS`, `AMOUNT_RECEIVED_DAYS`.

### 3.6. Tham chiếu văn bản pháp quy AML Việt Nam chuẩn hóa (dùng trong `lookup_banking_term`)
- **Luật Phòng, chống rửa tiền số 14/2022/QH15:**
  - **Điều 25:** Giao dịch có giá trị lớn phải báo cáo (theo mức do Thủ tướng Chính phủ quy định).
  - **Điều 26–33:** Báo cáo giao dịch đáng ngờ (STR), trong đó **Điều 28** quy định cụ thể các dấu hiệu đáng ngờ trong lĩnh vực ngân hàng (bao gồm dấu hiệu chia nhỏ giao dịch / chuyển tiền bất thường).
- **Thông tư 27/2025/TT-NHNN** (đã thay thế **Thông tư 09/2023/TT-NHNN**): Hướng dẫn thực hiện một số điều của Luật Phòng, chống rửa tiền (báo cáo giao dịch có giá trị lớn, báo cáo giao dịch đáng ngờ, chuyển tiền điện tử...).

---

## 4. Cấu Trúc UI Reviewer & Định Danh Phiên Làm Việc

Qua phân tích `frontend/src/routes/_layout.tsx`, `frontend/src/components/Common/Sidebar.tsx`, `frontend/src/lib/role.ts` và `frontend/src/hooks/useAuth.ts`:

1. **Ứng dụng Nhân viên (`APP === "staff"`):** Chạy trên host `admin.localhost:5173` (hoặc `?app=staff` ở chế độ mock), bắt buộc `user.role === "reviewer"`.
2. **Vị trí nhúng khung Chat UI:** Floating Copilot Drawer (cửa sổ trượt cạnh phải + nút mở nổi góc dưới phải) ngay trong nhánh `if (APP === "staff")` của `frontend/src/routes/_layout.tsx` để giữ nguyên `session_id` khi Reviewer chuyển giữa `/network`, `/overview`, `/accounts`, `/model`.
3. **Định danh (`reviewer_id` & `session_id`):**
   - `reviewer_id`: Backend đọc trực tiếp từ JWT qua dependency `ReviewerUser` (`current_user.id`). Bảng `chatbot_audit_logs` cố định `role = 'reviewer'` (bỏ RBAC).
   - `session_id`: Frontend tạo UUIDv4 (`crypto.randomUUID()`), lưu trong `sessionStorage` (`aml_copilot_session_id`).

---

## 5. Điểm Cần Nhóm Trưởng Chốt Nhanh Trước T+1h

1. **Prefix đường dẫn API (`/api/v1/chat` vs `/api/chat`):** Đề xuất chuẩn hóa `/api/v1/chat` và `/api/v1/feedback` (khớp `settings.API_V1_STR` và `generate-client.sh`), hoặc gắn thêm alias `/api/chat` & `/api/feedback` trên `app.main` nếu script đánh giá ngoài gọi thẳng `/api/chat`.
2. **Tuân thủ `Idempotency-Key` (D-039):** Cả `POST /api/chat` và `POST /api/feedback` đều khai báo `key: IdempotencyKey` + `once()` và gọi qua `sendOnce()` ở Frontend để vượt qua `tests/safety/test_idempotent_writes.py`.
3. **Quy ước ngày truy vấn (`calendar_mode`):** Mặc định `"business"` (khớp màn hình Reviewer), hỗ trợ `"file"` cho Eval tự động.
4. **Kiểm thử khớp Contract ở T+8h:** Cả Mock (`backend/tests/fixtures/chatbot_mock_tools.py`) và Real Tools (`backend/app/chatbot/registry.py`) đều được kiểm chứng bằng Pydantic contract (`backend/ekyc/contracts/chatbot.py` + `backend/tests/unit/test_chatbot_contract.py`, chạy trực tiếp trong `make check`); test SQL + Postgres đặt trong `backend/tests/integration/test_chatbot_tools_db.py`.

> Chi tiết phân công thư mục code, bảng dữ liệu, migration và mốc thời gian T+0h..T+14h cho Người 1, Người 2, Người 3 xem tại `chatbot/WORK_ALLOCATION.md`.
