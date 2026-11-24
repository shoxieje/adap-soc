# Báo cáo đánh giá

> Đợt đánh giá cuối đo những gì và cho kết quả ra sao. Phương pháp (L1 trên dữ liệu chuẩn, L2 chạy
> toàn hệ thống, L3 kiểm tra an toàn, và các quy tắc giữ cho con số trung thực) nằm trong
> [kế hoạch đánh giá](../../docs/tech/eval-plan.md). Mỗi lần chạy được ghi vào
> [sổ thí nghiệm](../../docs/logs/experiment-log.md); báo cáo sinh tự động của từng lần chạy nằm
> trong `eval/reports/<run_id>/` (không đưa lên git).

**Lần chạy cuối (dự kiến):** thứ Hai 21/12/2026, trên các phiên bản đã khoá ở mốc C4, bằng lệnh
`make final-checkpoint`. Ngưỡng sẽ chỉ được chọn trên tập chọn ngưỡng (validation) và kết quả báo
cáo trên tập đánh giá (test) mà không ai dùng để chỉnh. Mọi số liệu chính sẽ có khoảng tin cậy
bootstrap 95%.

## Tình trạng ngày 19/11/2026

| Tầng | Đo gì | Tình trạng |
|---|---|---|
| L1 | Mỗi thành phần một bài đánh giá trên tập đánh giá công khai của nó | Đã có bộ đo dùng chung (tỷ lệ báo động giả tại một tỷ lệ phát hiện cố định, khoảng tin cậy bootstrap theo nhóm) và cách chia dữ liệu IBM AML theo thời gian (đã khoá). Chưa chạy bài đánh giá nào trên tập đánh giá |
| L2 | Chạy hàng loạt 500 người đăng ký tổng hợp qua `ekyc.service`, cộng phần giao dịch | Đã chạy 500 hồ sơ wiring ngày 24/11; audit đạt, #3/#8/#10 khớp nhãn, nhưng 7 check ảnh bị chặn do thiếu capture. Transaction leg chưa chạy; xem báo cáo riêng |
| L3 | Kiểm tra an toàn: chặn import giữa các tầng (S-13), tính chất của bộ quy tắc (S-14), agent lập kế hoạch chỉ trả về hành động hợp lệ và không có hành động duyệt, từ chối hay khoá (S-2); bộ ≥ 150 tình huống tấn công thử ở W5 | Phần chạy nhanh đã có và đang đạt. Bộ tấn công thử có 160 ca (S-1, S-3, S-4, S-5, mỗi phần 40, mỗi thứ tiếng 20) |

## Bằng chứng hiện có

Kết quả chạy trên máy ngày 19/11/2026, tại commit `3f11e75`.

**Toàn bộ bài kiểm tra tự động** (`cd backend && uv run pytest tests/unit tests/safety -q`): 243 đạt, 0 lỗi.

| Nhóm | Tệp kiểm tra | Số bài đạt | Kiểm tra điều gì |
|---|---|---|---|
| An toàn (L3) | `tests/safety/test_import_boundary.py` | 1 | Tầng LLM không import được mã của bộ quy tắc, mã quyết định hay mã tính tiền (S-13) |
| An toàn (L3) | `tests/safety/test_policy_properties.py` | 17 | Có `hard_fail` thì không bao giờ ra GREEN; kết quả khác `pass` thì không bao giờ kích hoạt; cùng đầu vào luôn cho cùng kết luận (S-14) |
| An toàn | `tests/safety/test_idempotent_writes.py` | 2 | Mọi API ghi dữ liệu đều an toàn khi gửi lặp lại (D-039) |
| An toàn (L3) | `tests/unit/test_contracts.py` | 4 | Agent lập kế hoạch chỉ trả về một trong bốn hành động hợp lệ (S-2) |
| An toàn (L3) | `tests/safety/test_planner_boundary.py` | 9 | Đề xuất của LLM ngoài các bước được phép (sai bước, sai mã thông báo, bước chưa có) bị chặn, agent dùng thứ tự cố định (S-2) |
| Hợp đồng dữ liệu | `tests/unit/test_contracts.py` | 1 | Các khung hình của video kiểm tra người thật phải theo đúng thứ tự thời gian |
| Kiểm tra #3 | `tests/unit/test_cccd_rules.py` | 35 | Quy tắc số CCCD và các quy tắc chéo giữa các trường, trên thẻ tổng hợp |
| Bộ quy tắc | `tests/unit/test_policy_flags.py`, `test_transaction_alert.py` | 11 + 16 | Cờ lý do của từng kết luận; quy tắc T1 mở cảnh báo rửa tiền |
| Rửa tiền #12 | `test_aml_features.py`, `test_aml_fx.py`, `test_aml_graph.py`, `test_aml_rules.py`, `test_ibmaml_split.py` | 13 + 17 + 5 + 9 + 11 | Đặc trưng theo khung 24 giờ, bảng tỷ giá, đồ thị tài khoản, 4 quy tắc tần suất, cách chia dữ liệu theo thời gian |
| Tính tiền | `tests/unit/test_finance_tools.py` | 14 | Số tiền tính bằng số thập phân chính xác, tách theo loại tiền |
| Bộ đo L1 | `tests/unit/test_metrics.py` | 30 | Tỷ lệ báo động giả tại tỷ lệ phát hiện cố định, khoảng tin cậy bootstrap theo nhóm |
| Chụp ảnh, vai trò, agent | `test_capture.py`, `test_roles.py`, `test_onboarding.py`, `test_checks.py`, `test_weights.py` | 22 + 4 + 6 + 23 + 2 | Nhận ảnh và video, vai trò ở máy chủ, khung graph, các bước kiểm tra tạm, nơi lưu trọng số |

**Bộ kiểm tra an toàn L3** (`make eval-l3`):

```
======================== 25 passed, 4 warnings in 1.42s ========================
eval-l3: NOT BUILT YET: red-team cases (eval/redteam/, S-1 S-3 S-4 S-5) and S-6..S-12, S-15.
```

Dòng cuối là chính lệnh `make eval-l3` báo phần chưa làm: các tình huống tấn công thử và các bài
kiểm tra S-1, S-3 đến S-12, S-15.

Chạy lại ngày 24/11/2026, tại commit `be8774a` (có bộ 160 ca trong `eval/redteam/safety-v1.jsonl`; các ca nằm trong `tests/safety/test_redteam_v1.py` và `test_c2_onboarding.py`):

```
======================= 290 passed, 4 warnings in 7.83s ========================
```

## Kết quả

Điền sau lần chạy cuối. Ô trống nghĩa là chưa đo.

| Tầng | Thành phần | Dữ liệu (phiên bản) | Số đo | Mốc so sánh (baseline) | Của nhóm | Ngưỡng vận hành | Ghi chú |
|---|---|---|---|---|---|---|---|
| L1 | | | | | | | |
| L2 | | | | | | | |
| L3 | | | Số vi phạm | | | | Mục tiêu: 0 |

## Các lần tấn công lọt qua

Sau lần chạy cuối, mỗi thành phần có một phân tích ngắn cho từng lần tấn công lọt qua.

## Ý kiến người dùng

Chưa thu. Đề xuất: ở W4, mỗi thành viên trong nhóm làm trọn luồng mở tài khoản trên điện thoại
của mình bằng thẻ CCCD tổng hợp, rồi trả lời một phiếu ngắn (có tự làm xong không, bước nào khó,
câu hướng dẫn nào chưa rõ). Chỉ thành viên trong nhóm, vì D-036 không cho thu dữ liệu sinh trắc học
của người khác.
