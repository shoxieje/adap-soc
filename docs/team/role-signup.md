# Đăng ký vai trò

> Owner: Nguyễn Ngọc Quang (Lead) · Ngày tạo: 2026-11-10 · **Đăng ký trước Thứ Tư 11/11** (A-004). Lead phân vai M1–M3 rồi điền [danh sách team](team-roster.md).
> Các vai trò theo [D-032](../logs/decision-log.md) và [RACI](raci.md); nếu hai nơi khác nhau thì RACI là chuẩn. Ba phần của thành viên có khối lượng ngang nhau (khoảng mười mảng mỗi phần).
> RACI và roadmap quy định mỗi người chịu trách nhiệm phần nào và hạn khi nào. Cách làm trong phần của mình (thiết kế, thư viện, cấu trúc file) do người đó tự quyết, miễn khớp với tài liệu; mỗi người tự điền các model contract mà phần mình dùng.

## Các vai trò

Mỗi vai trò có input, output và success metric rõ ràng, theo khung của lab Day 02.

| Vai trò | Input | Output | Success Metric |
|---|---|---|---|
| Lead | Brief, API của M2, contract của M1–M3, điểm số và cảnh báo của M1 / M3 | Frontend, auth 2 vai trò (+ admin), kho ảnh mã hóa, máy chủ deploy + CI, review mọi PR, điều hành họp | Stack đạt mọi checkpoint C0–C6, deploy lên URL công khai ở W5; PR review trong 24 h; test phân quyền S-12 xanh; load test qua ở W5 |
| M1 | Ảnh CCCD + selfie tổng hợp; MIDV, SIDTD, LFW, CelebA-Spoof; ngưỡng từ `cfg` | `CheckResult` cho #1–#7, #9; `gen_cccd.py`; bộ 500 hồ sơ L2 | Luật CCCD #3 100% unit test; OCR hơn baseline Tesseract; FAR / FRR, APCER / BPCER có CI 95%; L2 ≥ 95% thẻ giả, mặt giả vào HITL |
| M2 | Upload từ frontend; `CheckResult` của M1; case memory; `thresholds.yaml` | `Decision` + rule trace; API, hồ sơ HITL, audit log; #8, #10; báo cáo L2 + ledger, bộ L3 | 100% tấn công dạng rule vào HITL; L3 0 vi phạm; tắt LLM kết quả giống hệt; audit replay 100% |
| M3 | IBM AML, Elliptic, PaySim, IEEE-CIS; kết quả mọi check (cho L1) | Cảnh báo rửa tiền + điểm + SHAP (#12); ghi chú investigator; drift report; harness L1 có CI | Recall ở ngân sách cảnh báo (tỷ lệ báo động giả 0,1%) tốt hơn velocity rule; đặc trưng đồ thị có lift trong #12; 0 số liệu không nguồn; 0 tài khoản bị khóa khi chưa duyệt |

Chi tiết từng vai trò:

### Lead: product & delivery (Nguyễn Ngọc Quang)
- Frontend (React): wizard tải lên, console duyệt, màn cảnh báo, admin, trang bằng chứng
- Auth và vai trò (applicant / reviewer; admin là reviewer có thêm quyền), kho ảnh mã hóa
- Máy chủ deploy (máy của Lead, Cloudflare Tunnel), Docker, CI, cron eval hằng đêm, load test
- Review mọi PR; quyết định cuối về contract
- Điều hành mọi buổi họp (planning, standup, sync hàng tuần, retro); brief, phạm vi, log, demo và slide
- **Module:** `frontend/`, `backend/app/` (auth), `backend/ekyc/storage/`, `backend/ekyc/contracts/` (A), `deploy/`, `.github/`

### M1: kiểm tra danh tính (Nguyễn Quang Vũ)
- Check giấy tờ: quality gate #1, OCR #2, luật CCCD #3, điểm giả mạo #4
- Check người: so khớp mặt #5, liveness #6, deepfake #7, trùng mặt #9
- Trình sinh CCCD tổng hợp (có watermark) và bộ người dùng tổng hợp (đầu vào L2, tối đa 500)
- Benchmark L1 cho các check này, FAR / FRR theo điều kiện, phân tích bỏ sót
- Dataset khuôn mặt và giấy tờ: MIDV-500 / MIDV-2020, SIDTD, LFW, CelebA-Spoof
- **Module:** `backend/ekyc/checks/document/`, `backend/ekyc/checks/person/`, `data/gen_cccd.py`, `data/gen_applicants.py`
- **Hợp nếu bạn thích:** computer vision, OCR, fine-tune, chỉnh threshold (OpenCV, PaddleOCR, VietOCR, InsightFace)
- **S0:** kiểm tra quyền truy cập + license SIDTD; bắt đầu tải dataset; phác layout thẻ riêng của team

### M2: agent, policy & backend hồ sơ (Nguyễn Công Huy, phó kỹ thuật)
- Onboarding agent LangGraph, prompt, mẫu tin nhắn tiếng Việt, case memory
- Policy engine, threshold, rule trace; guardrail và bộ safety L3
- Route API, model DB, vòng đời hồ sơ HITL, audit log nối chuỗi hash
- Blacklist #8, hành vi thử lại #10
- Batch runner L2, sổ hồ sơ, trình tạo báo cáo, ablation
- **Module:** `backend/ekyc/agent/onboarding/`, `agent/guardrails/`, `agent/prompts/`, `backend/ekyc/policy/`, `hitl/`, `audit/`, `checks/blacklist/`, `checks/attempts/`, `eval/` (L2, L3, `redteam/`)
- **Hợp nếu bạn thích:** agent và LangGraph, thiết kế backend, an toàn và testing (FastAPI, SQLModel, Postgres)
- **S0:** đọc `service.py`, contract và policy; ghi lại các trường contract phần mình cần; liệt kê các bảng DB cần có

### M3: rủi ro, điều tra & harness đánh giá (Lê Quang Huy)
- Phát hiện rửa tiền (ưu tiên cao nhất, chạy live): mô hình AML #12 trên IBM AML HI-Small (đặc trưng đồ thị + velocity rule → XGBoost + SHAP); benchmark Elliptic #12b
- Gian lận giao dịch (chỉ đánh giá offline, L1): XGBoost + SHAP trên PaySim (#11) và IEEE-CIS (#11b)
- Investigator agent và các tool tài chính chỉ đọc (tính bằng `Decimal`)
- Replay giao dịch, drift monitor (E5), nhánh giao dịch của L2
- Harness metric L1 dùng chung (tỷ lệ báo động giả ở recall cố định, bootstrap CI); dataset và tài liệu dữ liệu
- **Module:** `backend/ekyc/risk/` (`aml`, `txn`, `tools`, `replay`, `drift`), `backend/ekyc/agent/investigator/`, `backend/ekyc/eval/metrics.py`, `eval/l1/`, `docs/tech/data.md`
- **Hợp nếu bạn thích:** ML dạng bảng, dữ liệu mất cân bằng, đồ thị, thống kê đánh giá (pandas, XGBoost, SHAP, NetworkX)
- **S0:** tải IBM AML HI-Small, Elliptic, PaySim; tham gia IEEE-CIS; EDA IBM AML; hỗ trợ M1 tải dataset

## Đăng ký

Mỗi người thêm một dòng. Ghi lựa chọn thứ nhất và thứ hai để Lead cân đối team. Nếu bạn chỉ dành được dưới khoảng 15 giờ mỗi tuần, hãy ghi rõ ở đây.

| Tên | Lựa chọn 1 | Lựa chọn 2 | Giờ / tuần | Thế mạnh / kinh nghiệm | Liên hệ |
|---|---|---|---|---|---|
| | | | | | |
| | | | | | |
| | | | | | |

## Kết quả (Lead điền)

| Vai trò | Giao cho | Ngày |
|---|---|---|
| M1: kiểm tra danh tính | Nguyễn Quang Vũ | 2026-11-11 |
| M2: agent, policy & backend hồ sơ (phó) | Nguyễn Công Huy | 2026-11-11 |
| M3: rủi ro, điều tra & harness đánh giá | Lê Quang Huy | 2026-11-11 |
