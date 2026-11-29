# AML Reviewer Copilot — Kiến Trúc & Luồng Hoạt Động Hệ Thống

> **Phạm vi:** Trợ lý hội thoại chỉ đọc (Read-only Copilot) nhúng vào giao diện quản trị thẩm định viên (`APP === "staff"`, vai trò duy nhất `reviewer`).
> **Nguyên lý cốt lõi (kế thừa từ `AGENTS.md`):** *"LLMs only plan, ask and explain. Every number comes from deterministic code. Every decision comes from the deterministic policy or a human reviewer."*

---

## 1. Cấu Trúc Thư Mục `chatbot/`

Toàn bộ tài liệu thiết kế, hợp đồng I/O, phân công, bản mock và kiểm thử hợp đồng của hệ thống Chatbot được quản lý tập trung tại `chatbot/`:

| Tệp | Vai trò | Đối tượng sử dụng chính |
| --- | --- | --- |
| `README.md` | Tổng quan kiến trúc, luồng hoạt động, lý do thiết kế & hướng dẫn chạy contract test | Toàn nhóm |
| `WORK_ALLOCATION.md` | Phân chia công việc chi tiết, đường dẫn thư mục code, nguồn bảng/hàm replay, timeline 14h & DoD | Người 1, 2, 3 |
| `PHASE1_ANALYSIS_REPORT.md` | Kết quả phân tích sâu mã nguồn, schema DB AML thực tế & bộ quy chuẩn trích từ repo | Toàn nhóm |
| `domain_taxonomy.md` | 6 nhóm câu hỏi hợp lệ (`ALLOWED_*`), 8 nhóm bị cấm (`BLOCKED_*`) & mẫu câu từ chối cố định | Người 2, Người 3 |
| `tools_contract.json` | JSON Schema (Draft 2020-12) chuẩn LLM Function Calling cho 8 tool (5 tool 2A + 3 tool 2B) | Người 1, Người 2 |
| `guardrail_contract.json` | Hợp đồng I/O cho `input_guardrail` và `output_guardrail` | Người 2, Người 3 |
| `chat_api_contract.json` | Hợp đồng `POST /api/chat`, `POST /api/feedback`, bảng `chatbot_audit_logs` & 3 payload mẫu | Người 1, 2, 3 |
| `mock_tools.py` | Bản cài đặt mock chạy được cho đủ 8 tool (`ok`, `empty`, `not_found`, `error`) | Người 2 (T+4h–T+8h) |
| `test_tools_contract.py` | Bộ Contract Test dùng `jsonschema` — bắt buộc cả Mock và Real Tools đều pass trước khi ghép ở T+8h | Người 1, Người 2 |

---

## 2. Bốn Ràng Buộc Kiến Trúc Bắt Buộc

1. **100% Tool Calling — BỎ RAG hoàn toàn:** Không dùng Vector DB (`pgvector` chỉ dành cho `faceembedding` của eKYC), không Embedding, không Chunking. Cả truy vấn số liệu (2A) lẫn tra cứu quy chuẩn AML / thuật ngữ ngân hàng (2B) đều chạy qua Function Calling có cấu trúc.
2. **Không dùng Free Text-to-SQL:** Mọi truy vấn DB giao dịch AML (2A) đều là hàm SQL tham số hóa chỉ đọc (read-only), luôn lọc theo phiên `business_clock.is_current`, chặn dữ liệu tương lai `at < seen.until`, giữ nguyên tệ dạng `Decimal` và quy đổi USD qua bảng cố định `fx_v1`.
3. **Bỏ phân quyền RBAC phức tạp:** Chỉ phục vụ duy nhất 1 vai trò `reviewer` (xác thực qua `ReviewerUser` JWT sẵn có). Bảng `chatbot_audit_logs` lưu `reviewer_id`, `session_id` và cố định `role = 'reviewer'`.
4. **Domain-Locking tuyệt đối + Chỉ đọc (Read-only, D-008):**
   - Không tự động khóa/duyệt tài khoản (`BLOCKED_ACTION_EXECUTION_REQUEST`).
   - Không kết luận khẳng định "có phạm tội rửa tiền không" (`BLOCKED_CRIME_VERDICT_REQUEST`).
   - Từ chối mọi yêu cầu lách luật (`BLOCKED_EVASION_BYPASS`), Prompt Injection, rò rỉ PII/`is_laundering`, bịa số liệu tương lai, tư vấn tài chính cá nhân và câu hỏi ngoài lề.

---

## 3. Kiến Trúc Tổng Thể (Component Architecture)

Thiết kế tuân thủ tuyệt đối luật tách lớp `S-13` trong `backend/pyproject.toml` (`ekyc.agent` bị cấm import `app`, `ekyc.risk`, `ekyc.policy`, `ekyc.contracts.decision`):

```mermaid
flowchart TB
    subgraph FE["Frontend — Reviewer UI (React 19 + TS)"]
        UI["CopilotDrawer.tsx<br/>(nhúng trong _layout.tsx, APP='staff')"]
        SESS["sessionStorage: aml_copilot_session_id<br/>sendOnce() + Idempotency-Key"]
        UI --> SESS
    end

    subgraph API["Backend API Layer (backend/app/api/routes/chat.py)"]
        AUTH["ReviewerUser (JWT)<br/>+ IdempotencyKey (D-039)"]
        CHAT_EP["POST /api/v1/chat<br/>(alias /api/chat nếu cần)"]
        FB_EP["POST /api/v1/feedback"]
        AUTH --> CHAT_EP
        AUTH --> FB_EP
    end

    subgraph AGENT["LLM & Guardrail Layer (backend/ekyc/agent/copilot/) — S-13 Isolated"]
        IG["Module 2C: input_guardrail<br/>(6 ALLOWED / 8 BLOCKED)"]
        ORCH["GĐ 3: Copilot Orchestrator<br/>(Tool Calling Planner + Synthesizer<br/>+ DisabledLLM Fallback)"]
        OG["Module 2C: output_guardrail<br/>(number_matches + D-008 + PII check)"]
        IG -- "allowed=true" --> ORCH
        ORCH --> OG
    end

    subgraph TOOLS["Deterministic Tools Layer (backend/app/chatbot/) — Injected Callables"]
        T2A["Module 2A: 5 Read-only Analytics Tools<br/>(tools_analytics.py)"]
        T2B["Module 2B: 3 Knowledge Tools — NO RAG<br/>(tools_knowledge.py)"]
        AUD["Audit Store<br/>(save_audit_log / save_feedback)"]
    end

    subgraph DATA["Data & Single Source of Truth"]
        PG[("PostgreSQL<br/>alert, bank_transaction, review_case,<br/>decision, drift_report, business_clock,<br/>chatbot_audit_logs")]
        CODE["Codebase Registries<br/>rules.py, labels.py, engine.py,<br/>models.yaml, psi.py, aml_network.py,<br/>fx-v1.json"]
    end

    SESS --> AUTH
    CHAT_EP --> IG
    ORCH -. "Injected callables<br/>(wrapper: status, data, meta)" .-> T2A
    ORCH -. "Injected callables<br/>(wrapper: status, data, meta)" .-> T2B
    T2A --> PG
    T2B --> CODE
    CHAT_EP --> AUD
    FB_EP --> AUD
    AUD --> PG
```

---

## 4. Luồng Hoạt Động Chi Tiết (End-to-End Request Flow)

```mermaid
sequenceDiagram
    autonumber
    actor Reviewer as Chuyên viên thẩm định (Reviewer)
    participant UI as CopilotDrawer (Frontend)
    participant API as FastAPI (/api/v1/chat)
    participant IG as input_guardrail (2C)
    participant Orch as Orchestrator (GĐ 3)
    participant Tools as Tools 2A / 2B (Injected)
    participant OG as output_guardrail (2C)
    participant DB as PostgreSQL (AML + chatbot_audit_logs)

    Reviewer->>UI: Nhập câu hỏi (vd: "Tóm tắt cảnh báo ngày 2022-09-08")
    UI->>API: POST /api/v1/chat {session_id, query}<br/>Headers: Bearer JWT + Idempotency-Key
    API->>API: Xác thực ReviewerUser -> lấy reviewer_id từ JWT

    API->>IG: input_guardrail({query, session_id})
    alt allowed == false (thuộc 8 nhóm BLOCKED_*)
        IG-->>API: {allowed: false, category, refusal_message, latency_ms}
        API->>DB: INSERT chatbot_audit_logs (status='refused', role='reviewer')
        API-->>UI: {message_id, status: "refused", answer_markdown: refusal_message, tools_called: []}
        UI-->>Reviewer: Hiển thị thông điệp từ chối chuẩn
    else allowed == true (thuộc 6 nhóm ALLOWED_*)
        IG-->>API: {allowed: true, category, confidence, latency_ms}
        API->>Orch: run_copilot(query, category, injected_tools)
        Orch->>Orch: Lập kế hoạch gọi 1..2 Tool (LLMClient hoặc deterministic router khi LLM off)
        Orch->>Tools: Gọi Tool 2A/2B với tham số đã validate
        Tools->>DB: Truy vấn Read-only (lọc current_run, at < seen.until, fx_v1)
        DB-->>Tools: Kết quả chính xác (Decimal / int / float)
        Tools-->>Orch: {status: "ok|empty|not_found|error", data: {...}, meta: {source, latency_ms}}
        Orch->>Orch: Tạo draft_answer + structured_table + citations từ tool_outputs
        Orch->>OG: output_guardrail({draft_answer, tool_outputs})
        alt passed == false (lệch số / cộng khác tiền tệ / khẳng định phạm tội / nói đã khóa TK)
            OG-->>Orch: {passed: false, issues: [...], final_answer: safe_deterministic_answer}
        else passed == true
            OG-->>Orch: {passed: true, issues: [], final_answer: draft_answer}
        end
        Orch-->>API: Kết quả cuối (status, answer_markdown, structured_table, citations, tools_called)
        API->>DB: INSERT chatbot_audit_logs (role='reviewer', tools_called, issues, latency_ms)
        API-->>UI: Trả ChatResponse (JSON)
        UI-->>Reviewer: Render Markdown + Bảng dữ liệu + Citations + Nút Thumbs Up/Down
    end

    opt Reviewer gửi đánh giá
        Reviewer->>UI: Bấm Thumbs Up/Down + nhận xét
        UI->>API: POST /api/v1/feedback {message_id, rating, comment} (sendOnce)
        API->>DB: UPDATE chatbot_audit_logs SET feedback_rating, feedback_comment, feedback_at
        API-->>UI: {saved: true, message_id}
    end
```

---

## 5. Danh Sách 8 Tool Đã Chốt & Thiết Kế Chuẩn Hóa

### 5.1. Module 2A — 5 Analytics Tools (Read-only SQL)
1. **`get_aml_summary`**: Tổng hợp số cảnh báo `T1`, số giao dịch bị gắn cờ, tỷ lệ cảnh báo, cảnh báo `CHECK_ERROR`, tổng tiền **nguyên tệ (`Decimal`)** + quy đổi **`fx_v1` USD**, phân rã trạng thái `review_case` (`open`/`claimed`/`decided`) và quyết định `decision` (`GREEN_dismiss`/`AMBER_watch`/`RED_lock`).
2. **`get_aml_trends`**: Chuỗi thời gian biến động theo `day | payment_format | velocity_rule | currency`, **tự tính sẵn `delta_pct`** (ngày sau vs ngày trước và toàn giai đoạn) để LLM không phải tự tính nhẩm.
3. **`get_top_flagged_rules`**: Xếp hạng 4 luật tốc độ thật (`RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`) từ `alert.velocity_rule_hits` và top mã lý do TreeSHAP dương từ `alert.explanation`.
4. **`get_channel_and_currency_breakdown`**: Phân rã theo 7 kênh thanh toán thật (`ACH`, `Bitcoin`, `Cash`, `Cheque`, `Credit Card`, `Reinvestment`, `Wire`), 15 loại tiền tệ gốc (không có VND), và tỷ lệ giao dịch đổi tiền (`cross_currency`).
5. **`get_aml_drift_and_network_overview`**: Tổng hợp trôi phân phối ngày từ `drift_report` (`PSI > 0.2`) và tổng quan các cụm mạng lưới đang mở từ `aml_network` (không trả PII khách hàng).

### 5.2. Module 2B — 3 Structured Knowledge Tools (Không RAG)
6. **`list_aml_rules`**: Liệt kê danh mục quy chuẩn theo nhóm `all | policy | velocity | drift | network | model_reason`.
7. **`get_aml_rule_detail`**: Tra cứu định nghĩa chính xác, hằng số ngưỡng từ code (`T1`, `CHECK_ERROR`, `RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`, `PSI_DRIFT_FLAG`, `AML_NETWORK_CLUSTER`, `SHORT_CYCLE`, `PASS_THROUGH_DAYS`, `SENT_TODAY_SHARE`, `CROSS_CURRENCY`, `PAYMENT_FORMAT`), nguồn mã và lưu ý thẩm định (`auto_locks_account: false`).
8. **`lookup_banking_term`**: Tra cứu từ điển chuẩn hóa thuật ngữ AML/ngân hàng (`smurfing` — Điều 28 Luật PCRT 2022, `large_value_txn` & `str` — Luật PCRT 2022 & Thông tư 27/2025/TT-NHNN thay thế TT 09/2023/TT-NHNN, `layering`, `mule_account`, `treeshap`, `fx_v1`, `hitl_alert_actions`, `psi_drift`).

### 5.3. Chuẩn Wrapper Bắt Buộc Cho Mọi Tool
```json
{
  "status": "ok | empty | not_found | error",
  "data": {},
  "meta": {
    "source": "string",
    "latency_ms": 0
  }
}
```
- `ok`: Có dữ liệu hợp lệ (bắt buộc khớp `data_schema` của tool trong `tools_contract.json`).
- `empty`: Tham số hợp lệ nhưng DB không có bản ghi trong khoảng ngày/bộ lọc (kèm `meta.available_date_range` để Orchestrator báo trung thực).
- `not_found`: Mã quy chuẩn hoặc thuật ngữ không tồn tại (kèm danh sách `suggestions` để tự hiệu chỉnh).
- `error`: Sai định dạng tham số (vd `start_date > end_date`, enum không hợp lệ) hoặc lỗi nội bộ.

---

## 6. Cách Chạy Bộ Contract Test (`jsonschema`)

Cả bản Mock (`chatbot/mock_tools.py`) lẫn bộ Real Tools của Người 1 (`backend/app/chatbot/registry.py`) đều phải vượt qua cùng một bộ kiểm thử `chatbot/test_tools_contract.py` trước khi ghép ở mốc **T+8h**:

```bash
# 1. Chạy contract test trên Mock Tools (mặc định)
cd backend
uv run --with jsonschema pytest ../chatbot/test_tools_contract.py -v

# 2. Chạy contract test trên Real Tools (tại T+8h, sau khi Người 1 hoàn thiện)
# Truyền đường dẫn module:attribute chứa dict tool callables qua biến môi trường
CHATBOT_TOOL_REGISTRY="app.chatbot.registry:build_test_registry" \
  uv run --with jsonschema pytest ../chatbot/test_tools_contract.py -v
```

Ngoài ra, có thể chạy nhanh self-test độc lập của `mock_tools.py`:
```bash
cd backend && uv run python ../chatbot/mock_tools.py
```
