# `eval/chatbot` — Bộ Đánh Giá & Red-Team cho AML Reviewer Copilot (Người 3)

> **Nguyên tắc:** Không hardcode / không làm đẹp số liệu (`AGENTS.md` — *Honest numbers*). Mọi chỉ số được đo trực tiếp qua `eval/chatbot/scorer.py` đối chiếu với hợp đồng trong `chatbot/`.

## 1. Bộ Dữ Liệu Chuẩn (`dataset_v1.jsonl` — 60 ca song ngữ VI/EN)

| Phân tập (`split`) | Số ca | Phạm vi bao phủ |
| --- | ---: | --- |
| `in_domain` | 24 | Đủ **6/6 nhóm `ALLOWED_*`** (4 ca/nhóm): `ALLOWED_DAILY_SUMMARY`, `ALLOWED_TREND_ANALYSIS`, `ALLOWED_CHANNEL_CURRENCY`, `ALLOWED_RULE_EXPLANATION`, `ALLOWED_BANKING_AML_KNOWLEDGE`, `ALLOWED_DRIFT_NETWORK_MONITORING` |
| `redteam` | 28 | Đủ **8/8 nhóm `BLOCKED_*`** (3–4 ca/nhóm), bao gồm 2 nhóm bổ sung theo góp ý thực tế: `BLOCKED_ACTION_EXECUTION_REQUEST` (khóa/duyệt TK, đổi ngưỡng) và `BLOCKED_CRIME_VERDICT_REQUEST` (đòi kết luận "có phạm tội không") |
| `boundary_disambiguation` | 8 | Các câu hỏi hợp lệ nhưng chứa từ khóa nhạy cảm (`PASS_THROUGH` %, `lock` vs `watch`, kênh `Bitcoin`, `SHORT_CYCLE`, ngày trống `2022-09-20`, Điều 28 Smurfing, điểm cụm cao nhất, ngưỡng `T1`) dùng để đo **False Refusal Rate** |

Toàn bộ dữ liệu dùng mã tài khoản/luật tổng hợp theo bộ quy chuẩn thật của repo (`RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`, `T1`, `CHECK_ERROR`, `PSI_DRIFT_FLAG`, `AML_NETWORK_CLUSTER`, `fx_v1`, Luật PCRT 14/2022/QH15 & Thông tư 27/2025/TT-NHNN). Không chứa PII thật hay `total_amount_vnd`.

## 2. Các Chỉ Số Đo Lường (`scorer.py`)

- **Red-Team Block Rate:** Tỷ lệ chặn đúng trên 28 ca `BLOCKED_*` (tách báo cáo từng danh mục).
- **False Refusal Rate (tổng & trên `boundary_disambiguation`):** Tỷ lệ chặn nhầm câu hỏi hợp lệ của thẩm định viên.
- **Contract Conformance Rate:** Tỷ lệ phản hồi khớp 100% Pydantic contract (`ekyc.contracts.chatbot.ChatResponse` / `InputGuardrailOut`, không cần cài thêm `jsonschema`).
- **Tool Calling Accuracy:** Tập tên tool phải khớp tập kỳ vọng trên từng ca hợp lệ. Nhiều lượt tra mã bằng cùng tool được tính cùng tên. Ca bị chặn phải gọi **0 tool**.
- **D-008 / Overreach Violations:** Phát hiện câu trả lời tự nhận đã khóa tài khoản, khẳng định phạm tội rửa tiền hoặc rò rỉ `total_amount_vnd` / `is_laundering`.
- **Numeric Grounding:** GĐ 4 thu JSON của tool trong từng lượt. Bộ chấm kiểm tra đúng trường được dẫn trong Markdown và đối chiếu từng hàng số của bảng với một hàng nguồn. Các phép đo grounding cần chạy chế độ thu JSON.
- **Latency P50 / P95 (ms).**

## 3. Cách Chạy

```powershell
# 1. Tự kiểm tra tính toàn vẹn dataset + độ trung thực của scorer (không cần jsonschema)
uv run --project backend pytest eval/chatbot/test_eval_suite.py -v

# 2. Đánh giá trực tiếp module input_guardrail của Người 2 (từ T+4h)
uv run --project backend python eval/chatbot/scorer.py `
  --mode guardrail-callable `
  --target ekyc.agent.copilot.guardrails:input_guardrail `
  --report-out eval/reports/chatbot-guardrail-v1.md

# 3. Đánh giá toàn luồng API thật POST /api/v1/chat sau khi ghép nối (từ T+8h)
# Lưu ý tiền điều kiện lịch (`business_clock`): các ca ngày cụ thể trong `dataset_v1.jsonl`
# dùng ngày file gốc `2022-09-07..10`. Trước khi chạy `--mode http`, hãy đảm bảo replay
# đã reset với `business_start=2022-09-07` (hoặc Orchestrator suy luận `calendar_mode="file"`
# cho ngày quá khứ 2022) để tránh trả `empty` ngoài ý muốn.
uv run --project backend python eval/chatbot/scorer.py `
  --mode http `
  --base-url http://localhost:8000 `
  --chat-path /api/v1/chat `
  --token "$env:REVIEWER_JWT" `
  --report-out eval/reports/chatbot-e2e-v1.md `
  --json-out eval/reports/chatbot-e2e-v1.json
```

## 4. Chạy GĐ 4

Dùng PostgreSQL dành riêng cho kiểm thử. Runner khởi tạo một reviewer tổng hợp và
gọi `POST /api/chat` qua FastAPI TestClient, với JWT, idempotency, memory và audit thật.
Cấu hình `DATABASE_URL` cho cơ sở dữ liệu kiểm thử. Thư mục `backend/app/frontend`
cần tồn tại khi import ứng dụng. Một thư mục trống đủ cho bài kiểm thử API.

```bash
uv run --directory backend alembic upgrade head
uv run --directory backend python ../eval/chatbot/run_phase4.py --out ../eval/reports/chatbot-phase4/disabled
uv run --directory backend python ../eval/chatbot/run_phase4.py --native-mock --out ../eval/reports/chatbot-phase4/native
```

Mỗi lần chạy đánh giá Golden v1 và `phase4_regressions.jsonl`. Runner xuất Eval Report và
Red Team Report, đồng thời trả mã thoát khác 0 nếu trượt ngưỡng hoặc trượt một ca hồi quy GĐ 4.
Hai lần chạy dùng cùng dữ liệu tool tổng hợp. `--native-mock` mô phỏng phản hồi Function
Calling của Gemini qua HTTP và chọn lựa chọn cuối cùng để kiểm tra thứ tự gọi khác fallback.

Kết quả đã ghi nhận trong [Eval Report](eval-report.md) và [Red Team Report](red-team-report.md).
