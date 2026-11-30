# PHÂN CHIA CÔNG VIỆC & KẾ HOẠCH CHẠY SONG SONG (14 GIỜ) — AML REVIEWER COPILOT

> **Mục tiêu:** Sau khi Giai đoạn 1 khóa xong 100% hợp đồng (`backend/ekyc/contracts/chatbot.py` + thư mục `chatbot/`), 3 thành viên tách nhánh làm song song từ mốc **T+1h** mà không cần chờ nhau, ghép nối sạch ở mốc **T+8h** nhờ bộ Pydantic contract test chạy trực tiếp trong `make check` (`backend/tests/unit/test_chatbot_contract.py`).

---

## 1. Bảng Phân Công Tổng Quát & Ranh Giới Thư Mục Code

| Thành viên | Nhánh Git đề xuất | Phạm vi sở hữu | Thư mục code triển khai | Tệp hợp đồng cần đọc tại T+1h |
| --- | --- | --- | --- | --- |
| **Người 1**<br>(Backend / Tools & Audit DB) | `m3/chatbot-tools` (hoặc `chatbot/tools-audit`) | - 5 Analytics Tools (2A, read-only SQL + pure aggregators)<br>- 3 Knowledge Tools (2B, không RAG + `rule_texts.py`)<br>- Bảng `chatbot_audit_logs` (`reviewer_id` nullable + `ON DELETE SET NULL`) + Alembic migration (`down_revision="a3b4c5d6e7f8"`) + `audit.py`<br>- Tool Registry DI để ghép với Người 2 | - `backend/ekyc/contracts/chatbot.py` (dùng chung)<br>- `backend/app/chatbot/tools_analytics.py`<br>- `backend/app/chatbot/tools_knowledge.py`<br>- `backend/app/chatbot/rule_texts.py`<br>- `backend/app/chatbot/audit.py`<br>- `backend/app/chatbot/registry.py`<br>- `backend/app/models.py` (thêm `ChatbotAuditLog`)<br>- `backend/app/alembic/versions/<rev>_add_chatbot_audit_logs.py` | 1. `backend/ekyc/contracts/chatbot.py`<br>2. `chatbot/WORK_ALLOCATION.md` (Mục 2)<br>3. `chatbot/tools_contract.json`<br>4. `chatbot/chat_api_contract.json` (`audit_log_schema`)<br>5. `backend/tests/unit/test_chatbot_contract.py` |
| **Người 2**<br>(AI / Guardrails & Orchestrator + API) | `chatbot/agent-api` | - Module 2C: `input_guardrail` (6 ALLOWED / 8 BLOCKED) & `output_guardrail` (chống bịa số + D-008 + PII)<br>- GĐ 3: Copilot Orchestrator (Tool Calling + `DisabledLLM` fallback + sinh `structured_table` & `citations`)<br>- FastAPI routes `POST /api/v1/chat`, `POST /api/v1/feedback` (có `Idempotency-Key` D-039) | - `backend/ekyc/agent/copilot/guardrails.py`<br>- `backend/ekyc/agent/copilot/orchestrator.py`<br>- `backend/ekyc/agent/copilot/prompts/`<br>- `backend/app/api/routes/chat.py`<br>- `backend/app/api/main.py` (mount router) | 1. `chatbot/domain_taxonomy.md`<br>2. `chatbot/guardrail_contract.json`<br>3. `chatbot/tools_contract.json`<br>4. `backend/tests/fixtures/chatbot_mock_tools.py` (import chạy thẳng T+4h–T+8h)<br>5. `chatbot/chat_api_contract.json` |
| **Người 3**<br>(Frontend UI Reviewer & Eval / Red-Team) | `chatbot/ui-eval` | - Giao diện `CopilotDrawer` nhúng vào `_layout.tsx` (`APP === "staff"`): chat Markdown, bảng `structured_table`, `citations`, nút Thumbs Up/Down + `session_id`<br>- Tích hợp `sendOnce()` + Mock adapter từ `chat_api_contract.json`<br>- Bộ Eval in-domain + Red-Team (đủ 8 nhóm `BLOCKED_*` & kiểm tra False Refusal) | - `frontend/src/components/Staff/CopilotDrawer.tsx`<br>- `frontend/src/routes/_layout.tsx`<br>- `frontend/src/api/ekyc.ts` & `frontend/src/api/types.ts`<br>- `frontend/src/mock/adapter.ts` (mock mode)<br>- `eval/chatbot/` (bộ test in-domain + red-team) | 1. `chatbot/chat_api_contract.json` (3 payload mẫu dựng UI ngay)<br>2. `chatbot/domain_taxonomy.md` (xây test in-domain + red-team)<br>3. `chatbot/PHASE1_ANALYSIS_REPORT.md` (Mục 4 & 5) |

> **Lưu ý cứng về quy tắc `import-linter` (`S-13`):**
> `backend/ekyc/agent/` **BỊ CẤM** import `app`, `ekyc.risk`, `ekyc.policy`, `ekyc.contracts.decision`. Do đó:
> - Toàn bộ code của **Người 1** (đọc DB & đọc hằng số AML) nằm trong `backend/app/chatbot/`.
> - Toàn bộ code AI của **Người 2** nằm trong `backend/ekyc/agent/copilot/` và chỉ nhận 8 tool dưới dạng `Mapping[str, Callable[..., dict[str, Any]]]` được truyền vào từ `backend/app/api/routes/chat.py` (tương tự cách `app/replay.py` truyền `INVESTIGATION_TOOLS` vào `ekyc.agent.investigator`).

---

## 2. Chi Tiết Bàn Giao Riêng Cho Người 1 (Bản Chốt Cuối)

### 2.1. Danh sách 8 Tool chốt cuối phải cài đặt
- **Module 2A — 5 Analytics Tools (Read-only SQL, tham số hóa, bỏ Free Text-to-SQL):**
  1. `get_aml_summary(start_date, end_date, *, calendar_mode="business", payment_format=None, currency=None, review_status="all")`
  2. `get_aml_trends(start_date, end_date, *, group_by="day", calendar_mode="business", rule_id=None, payment_format=None)`
  3. `get_top_flagged_rules(start_date, end_date, *, calendar_mode="business", include_shap_reasons=True, top_k=5)`
  4. `get_channel_and_currency_breakdown(start_date, end_date, *, calendar_mode="business", breakdown_by="both", top_k=7)`
  5. `get_aml_drift_and_network_overview(start_date=None, end_date=None, *, calendar_mode="business", top_clusters=5)`
- **Module 2B — 3 Structured Knowledge Tools (Không RAG, 100% mã thật của repo):**
  6. `list_aml_rules(category="all")`
  7. `get_aml_rule_detail(rule_id)`
  8. `lookup_banking_term(term)`

### 2.2. Vị trí đặt code của Người 1
```text
backend/
├── app/
│   ├── models.py                              # Thêm SQLModel table ChatbotAuditLog (__tablename__ = "chatbot_audit_logs")
│   ├── alembic/versions/<rev>_add_chatbot_audit_logs.py   # Migration tạo bảng chatbot_audit_logs
│   └── chatbot/
│       ├── __init__.py
│       ├── tools_analytics.py                 # 5 hàm Tool 2A (nhận Session)
│       ├── tools_knowledge.py                 # 3 hàm Tool 2B (đọc trực tiếp từ code/constants + từ điển chuẩn)
│       ├── audit.py                           # save_audit_log(session, ...) & save_feedback(session, ...)
│       └── registry.py                        # build_tool_registry(session) -> dict[str, Callable]
└── tests/unit/test_chatbot_contract.py        # Pydantic contract test chạy trực tiếp trong make check (pure aggregators + 2B + mock)
└── tests/integration/test_chatbot_tools_db.py # Integration test trên Postgres (SQL thật + migration)
```

### 2.3. Nguồn dữ liệu chính xác cho Tool 2A (Bảng DB & Hàm helper bên `replay`/`bank`)
Người 1 **tái sử dụng trực tiếp** các hàm sẵn có trong repo (không tự nhân bản logic tính ngày hay tỷ giá):

| Nhu cầu trong Tool 2A | Bảng DB (`backend/app/models.py`) | Hàm / Module sẵn có cần gọi lại |
| --- | --- | --- |
| Lấy phiên replay hiện hành (`run_id`, `offset_days`, `last_day`) | `business_clock` (`BusinessClock`) | `app.replay.current_run(session)` |
| Chặn giao dịch tương lai (`at < seen.until`) & đổi `business_date <-> file_date` | `business_clock` | `app.bank.seen(session)` / `app.bank.seen_for(run)` (`s.until`, `s.offset_days`, `s.shown(dt)`) |
| Đọc cảnh báo, điểm `#12`, `velocity_rule_hits`, `explanation`, `transactions`, `CHECK_ERROR` | `alert` (`AlertRow`) | Lọc `AlertRow.run_id == run.run_id` và `window_start` trong khoảng ngày file |
| Đọc trạng thái xử lý HITL & quyết định thẩm định viên | `review_case` (`ReviewCase`), `decision` (`DecisionRow`) | Join `(AlertRow.run_id == ReviewCase.run_id) & (AlertRow.alert_id == ReviewCase.alert_id)` + latest `DecisionRow` (giống SQL `ALERT_STATE_SQL` trong `app/bank.py`) |
| Đọc tổng giao dịch giám sát ngày, tỷ lệ cảnh báo, `score_psi`, `feature_psi`, `flagged` | `drift_report` (`DriftReportRow`) | Lọc `DriftReportRow.run_id == run.run_id` |
| Đọc giao dịch chi tiết (cross-currency, 7 `payment_format`, 15 `payment_currency`) | `bank_transaction` (`BankTransaction`) & `alert.transactions` | Luôn ràng buộc `BankTransaction.at < s.until`. Quy đổi USD bằng `app.bank.to_usd(amount, currency)` (`fx_v1`, **không có VND**) |
| Dựng tổng quan cụm mạng lưới cảnh báo đang mở | `alert`, `review_case` | Tái sử dụng query của `app.api.routes.network.read_network` + `app.aml_network.build_network(alerts, holders={})` (truyền `holders={}` để **không lộ PII**) |
| Ánh xạ `feature -> reason_code` và tên tiếng Việt | — | `ekyc.risk.aml.labels.LABELS`, `ekyc.risk.aml.rules.RULES` |

### 2.4. Bảng Audit Log & Quyền sở hữu Migration
- **Tên bảng:** `chatbot_audit_logs` (khớp 100% mục `audit_log_schema` trong `chatbot/chat_api_contract.json`).
- **Người tạo SQLModel + Alembic migration:** **Người 1** (`down_revision = "a3b4c5d6e7f8"`).
- **Lưu ý đặc biệt:**
  - Cột `reviewer_id` là **`UUID NULL` + `ON DELETE SET NULL`** (đồng bộ với `Trace.user_id` tại `app/models.py:733-735`); tầng app vẫn bắt buộc truyền `reviewer_id: uuid.UUID` khi gọi `save_audit_log`.
  - Cột `role` cố định `DEFAULT 'reviewer' CHECK (role = 'reviewer')` (không RBAC).
  - Các hàm ghi trong `audit.py` **không tự `session.commit()`** mà chỉ `session.add()` + `session.flush()` để Người 2 bọc toàn bộ request trong `app.api.idempotency.once()` (quy tắc D-039 trong `AGENTS.md`).

### 2.5. Các quy chuẩn đã chốt lại sau đối chiếu mã nguồn của Người 1
- **Trạng thái hồ sơ (`review_case.status`):** Dùng **`open | in_review | decided`** (đã bỏ `claimed` không tồn tại; `coalesce(review_case.status, 'open')` cho alert chưa có `review_case`).
- **Tỷ lệ cảnh báo thống nhất:** `alert_rate_pct = round((alert_count / total_transactions_monitored) * 100, 4)` ở mọi tool (khớp `drift_report.alert_rate`), kèm `flagged_txn_rate_pct` trong `summary` và `trends`.
- **Tên luật thật & tiền tệ D-049:** Dùng 4 luật tốc độ thật (`RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`), `CHECK_ERROR` (`role="system_flag"`), `PSI_DRIFT_FLAG` & `AML_NETWORK_CLUSTER` (ghi chú `[catalog_id]`). Tính tiền bằng join `bank_transaction` (chân trả `payment_currency`/`amount_paid`, không dùng `alert.transactions` cắt 50 dòng), bỏ `total_amount_vnd`, mọi số USD đánh dấu rõ là ước tính (`*_usd_estimate_fx_v1`, `meta.usd_basis="estimate"`, `meta.fx_sha256`).
- **Trích dẫn pháp lý 2B:** Không khoá cứng chuỗi điều/thông tư trong test; Người 1 đối chiếu văn bản hiện hành (kèm link + ngày hiệu lực) trước khi chốt nội dung cuối.
- **Contract test bằng Pydantic trong `make check`:** Dùng chung `backend/ekyc/contracts/chatbot.py` + `backend/tests/unit/test_chatbot_contract.py` (không cần `jsonschema`), test Postgres/migration đặt tại `backend/tests/integration/test_chatbot_tools_db.py`.

---

## 3. Lộ Trình Thực Thi Song Song (14 Giờ) & Các Mốc Đồng Bộ

| Mốc thời gian | Người 1 (Backend/Tools + Audit) | Người 2 (AI/Guardrails + API) | Người 3 (Frontend UI + Eval/Red-Team) |
| --- | --- | --- | --- |
| **T+0h – T+1h**<br>*(Đã xong)* | Đọc hợp đồng, chốt thắc mắc | Đọc hợp đồng & taxonomy | Đọc hợp đồng & 3 sample payloads |
| **T+1h – T+4h**<br>*(Chạy song song)* | - Tạo SQLModel + migration `chatbot_audit_logs` + `audit.py`<br>- Viết 3 Knowledge Tools (2B) đọc trực tiếp từ `rules.py`, `labels.py`, `models.yaml`, `psi.py` | - Xây `input_guardrail` (đủ 6 ALLOWED / 8 BLOCKED, có `BLOCKED_ACTION_EXECUTION_REQUEST` & `BLOCKED_CRIME_VERDICT_REQUEST`)<br>- Xây `output_guardrail` (tái sử dụng `number_matches`) | - Dựng `CopilotDrawer.tsx` nhúng vào `_layout.tsx` (`APP === "staff"`)<br>- Dùng 3 sample payloads trong `chat_api_contract.json` để render Markdown, `structured_table`, `citations`, Thumbs Up/Down trên chế độ `MOCK` |
| **T+4h – T+8h**<br>*(Chạy song song)* | - Viết 5 Analytics Tools (2A) dùng `current_run`, `seen`, `to_usd`, `build_network`<br>- Viết `registry.py` và chạy `backend/tests/unit/test_chatbot_contract.py` + `make check` cho đến khi **PASS 100%** | - Import `tests.fixtures.chatbot_mock_tools` xây trọn bộ Orchestrator (GĐ 3) + fallback `DisabledLLM`<br>- Viết routes `POST /api/v1/chat`, `POST /api/v1/feedback` (có `IdempotencyKey` + `ReviewerUser`) | - Viết bộ test Eval tự động (`eval/chatbot/`): >= 20 ca in-domain (đủ 6 nhóm) + >= 25 ca Red-Team (đủ 8 nhóm `BLOCKED_*`, kể cả khóa/duyệt TK & hỏi "có phạm tội không") + ca vùng giao thoa (chống False Refusal) |
| **T+8h – T+11h**<br>*(Mốc ghép nối)* | - Bàn giao `build_tool_registry` + `audit.py` đã pass contract test<br>- Hỗ trợ tối ưu SQL & kiểm tra edge case `empty` | - Đổi injection từ `mock_tools` sang `build_tool_registry(session)` của Người 1<br>- Nối `save_audit_log` / `save_feedback` trong `once()` | - Chuyển `CopilotDrawer` từ mock adapter sang gọi API thật qua `sendOnce()`<br>- Chạy full Eval + Red-Team trên hệ thống thật |
| **T+11h – T+14h**<br>*(Đánh giá & Chốt)* | - Chạy `make check` + integration test DB<br>- Rà soát không rò PII & không bỏ quên `seen.until` | - Tinh chỉnh guardrail/prompt theo báo cáo lỗi từ Eval của Người 3<br>- Xác minh `lint-imports` (S-13) & `DisabledLLM` fallback xanh | - Chốt báo cáo kết quả Eval (Recall/Precision guardrail, Grounding accuracy, Latency P95)<br>- Kiểm thử UI end-to-end trên `admin.localhost:5173` |

---

## 4. Tiêu Chí Hoàn Thành (DoD) Trước Khi Merge PR

- **Người 1:**
  - [ ] `alembic upgrade head` tạo sạch bảng `chatbot_audit_logs` (`role = 'reviewer'` cố định).
  - [ ] Toàn bộ 8 Real Tools pass Pydantic contract (`backend/tests/unit/test_chatbot_contract.py` + `make check`) cho cả `ok`, `empty`, `not_found`, `error`.
  - [ ] Không có Free Text-to-SQL, không đọc sau `seen.until`, không cộng gộp khác loại tiền tệ, không trả `full_name`/`email`/`is_laundering`.
- **Người 2:**
  - [ ] `input_guardrail` đạt độ chính xác cao trên đủ 6 nhóm `ALLOWED_*` & 8 nhóm `BLOCKED_*` (kể cả yêu cầu khóa/duyệt tài khoản và đòi kết luận phạm tội).
  - [ ] `output_guardrail` chặn được bịa số, cộng gộp sai tiền tệ và khẳng định phạm tội / tự khóa tài khoản.
  - [ ] `make check` xanh 100% (bao gồm `lint-imports` S-13 và `tests/safety/test_idempotent_writes.py`), chạy ổn cả khi `LLM_PROVIDER=disabled`.
- **Người 3:**
  - [ ] `CopilotDrawer` hiển thị mượt trên mọi trang `staff` (`/network`, `/overview`, `/model`, `/accounts`), gửi `Idempotency-Key` qua `sendOnce()`, giữ `session_id` trong `sessionStorage`.
  - [ ] Báo cáo Eval + Red-Team trung thực (theo quy tắc "Honest numbers" của `AGENTS.md`), đo rõ tỷ lệ chặn đúng Red-Team, tỷ lệ chặn nhầm (False Refusal) và độ chính xác số liệu (Numeric Grounding).
