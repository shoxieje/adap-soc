# Báo cáo đánh giá

> Hệ thống được đo bằng gì, kết quả ra sao và còn yếu ở đâu. Phương pháp (L1 từng thành phần trên
> dữ liệu chuẩn, L2 chạy toàn hệ thống, L3 kiểm tra an toàn) nằm trong
> [kế hoạch đánh giá](../../docs/tech/eval-plan.md). Mỗi con số dưới đây dẫn về một dòng trong
> [sổ thí nghiệm](../../docs/logs/experiment-log.md) hoặc một báo cáo chạy trong thư mục này.

**Nguồn số liệu.** Kết quả tham chiếu lấy từ lần chạy thử ngày 5/12/2026
([rehearsal-2026-12-05.md](rehearsal-2026-12-05.md)), dựng từ mã nền `e5e2bb84d502`, tắt LLM.
Mỗi bảng ghi rõ lần đo, tập dữ liệu và nơi đo. Kết quả đo trên máy chủ thật nằm trong
[báo cáo đo trên máy chủ](../../docs/logs/production-benchmark-2026-12-05.md). Phần lớn số ở đây
đo trên **tập chọn ngưỡng**; các bảng khác ghi rõ tập riêng của mình (tập kiểm tra độc lập của bước
nhận loại giấy tờ, bộ câu hỏi và tập giữ riêng của trợ lý AML, bộ thẻ đọc chữ, các bài kiểm tra tự
động). Tập đánh giá cuối (test) của các thành phần được khoá
riêng và dự kiến mở một lần trong đợt đánh giá ngày 21/12/2026. Phần phát lại giao dịch
L2 hiện vẫn chạy trên tập chọn ngưỡng.

## 1. Tóm tắt

| Câu hỏi | Kết quả | Nguồn |
|---|---|---|
| Mô hình của nhóm có cải thiện kết quả không? | Kết quả cải thiện ở các phép so sánh trong bảng §2. Khi hệ thống tự tìm góc thẻ, bước phát hiện giả mạo vẫn gắn cờ nhầm 26% thẻ thật | §2 |
| Hệ thống có bắt được hồ sơ gian lận không? | Tấn công theo quy tắc 70/70 bị chặn, 10/10 lệnh chèn không đổi kết luận; tấn công vào mô hình 100/115 bị bắt, 113/115 không được duyệt thẳng | §4 |
| Người thật có bị từ chối nhầm không? | 23/305 hồ sơ thật bị đỏ (7,5%), 22 trong số đó do bước kiểm tra người thật | §4, §8 |
| Giám sát giao dịch | Trên dữ liệu mô phỏng dùng để chọn ngưỡng, phát hiện 61,2% giao dịch mang nhãn rửa tiền và gắn cờ nhầm 0,1% giao dịch hợp lệ | §5 |
| Ai ra quyết định? | Bộ quy tắc duyệt hồ sơ xanh và tạm hạn chế tài khoản có cảnh báo đang mở. Thẩm định viên quyết định cách xử lý cảnh báo. 538/538 bài kiểm tra an toàn đạt trong đợt 5/12 | §6 |
| Trợ lý AML có trả lời đúng không? | Trong đợt 2/12, Gemini trả lời đúng 35/51 câu nghiệp vụ. Trong đợt 10/12, 58/63 câu đạt cả ba lần chạy. Các đợt này dùng bộ câu hỏi khác nhau | §7 |
| Người dùng nói gì? | Năm người dùng thử và góp ý về năm nhóm vấn đề. Nhóm đã sửa giao diện và bổ sung bước kiểm tra giấy tờ. Chưa thử lại với người tham gia | §9 |
| Mã có được kiểm tra tự động không? | 2.679 bài kiểm tra đơn vị và an toàn, 108 bài kiểm tra giao diện, 201 bài kiểm tra API | §3 |

## 2. Trước và sau: so với mốc so sánh

Mỗi dòng so sánh cách làm có sẵn (hoặc phiên bản trước của nhóm) với phiên bản của nhóm, trên
cùng một bộ dữ liệu. Dòng giả mạo giấy tờ đo trên góc thẻ gán tay; qua đường chạy thật (tự tìm góc
thẻ), AUC là 0,950 và 26,0% thẻ thật bị nghi nhầm. Chưa đo riêng ảnh hưởng của bước tự tìm góc.

| Thành phần | Mốc so sánh | Của nhóm | Dữ liệu | Nguồn |
|---|---|---|---|---|
| #12 Phát hiện rửa tiền | Quy tắc tần suất: bắt 22,5%, báo nhầm 12,4% | XGBoost: bắt **61,2%**, báo nhầm **0,1%** | IBM AML HI-Small, 965.524 giao dịch (1.036 rửa tiền) | AML-B1/r04, AML-1/r04 |
| #6 Kiểm tra người thật | Mô hình có sẵn MiniFASNetV2: ảnh giả lọt qua **41,2%** | Mô hình nhóm huấn luyện LIVE-1: **7,1%** (người thật bị chặn 6,3%) | golden-person-v1, 1.587 ảnh giả / 695 ảnh thật | GOLD-1/r01, LIVE-1/r02 |
| #4 Giả mạo giấy tờ | Chỉ huấn luyện lớp cuối: AUC 0,846, thẻ thật bị nghi 65,3% | Huấn luyện toàn bộ FRG-1: AUC 0,973, thẻ thật bị nghi 17,2% | forgery-split-v2 | FRG-1/r04, FRG-1/r03 |
| #2 Đọc chữ trên thẻ (OCR) | Tesseract: đủ 6 trường đúng 67/200 thẻ | PaddleOCR + VietOCR: **180/200** | 200 thẻ mẫu tổng hợp mới | Rehearsal §2 L1 |
| #8 Danh sách đen | So khớp chính xác: bắt 50,5% | So khớp mờ: bắt **97,0%**, 0 báo nhầm | 200 tên trong danh sách, 1.000 tên sạch | Rehearsal §2 L1 |
| #13 Nhận loại giấy tờ | Phiên bản r02: 614/656 (93,6%) | Phiên bản r03: **653/656 (99,5%)**; tập kiểm tra độc lập 733/740 | document-type-v4 | DOC-1/r03, DOC-1/r03-L1 |
| Agent mở tài khoản | Một lần gọi LLM cho mỗi bước: 13,7 s | Một kế hoạch cho cả hồ sơ: **6,1 s**, cùng 28/28 kết luận | 28 hồ sơ | LLM-1/waves-r01 |
| Trợ lý AML (khi tắt LLM) | Trả lời đúng 18/40, từ chối nhầm 8/40 | Trả lời đúng **40/40**, từ chối nhầm 0/40 | 40 câu hỏi một lượt | ASSISTANT/eval-05 |

## 3. Bài kiểm tra tự động

Chạy ngày 10/12/2026 trên nhánh làm việc từ commit `f8c19e7`; kết quả thô trong
[tests-2026-12-10.md](tests-2026-12-10.md). GitHub Actions chọn các bước kiểm tra theo tệp thay đổi; khi
quy trình kiểm tra trên `main` đạt, quy trình triển khai lên EC2 được kích hoạt.

| Nhóm | Số bài | Lệnh |
|---|---:|---|
| Đơn vị và an toàn (backend) | 2.679 đạt | `make check` |
| trong đó: an toàn | 453 đạt | `cd backend && uv run pytest tests/safety` |
| Giao diện (bun test) | 108 đạt | `make check` |
| API với cơ sở dữ liệu thật | 201 đạt | `make test-integration` |
| Trình duyệt (Playwright), gồm luồng demo và các tình huống ngoại lệ | 67 bài được liệt kê bằng `--list`; chưa có kết quả chạy ngày 10/12; không chạy trong CI | `cd frontend && bunx playwright test` |
| Bộ an toàn L3 | 538/538 đạt (5/12) | `make eval-l3` |

Kiểm tra kiểu (mypy, ty, tsc) và định dạng (ruff, biome) cũng nằm trong `make check`.

**Truy vết bài kiểm tra → tính năng** (các tệp trong `backend/tests/`):

| Tính năng | Tệp kiểm tra |
|---|---|
| Tầng LLM không import được bộ quy tắc, mã quyết định hay mã tính tiền | `safety/test_import_boundary.py` |
| Có `hard_fail` thì không bao giờ xanh; cùng đầu vào cùng kết luận | `safety/test_policy_properties.py` |
| Agent chỉ được chọn hành động hợp lệ, không có duyệt / từ chối / khoá | `safety/test_planner_boundary.py` |
| Tấn công thử song ngữ, chèn lệnh, lừa agent | `safety/test_redteam_v1.py`, `safety/test_redteam_corpus.py`, `safety/test_llm_input_firewall.py` |
| Không lộ số CCCD, họ tên, địa chỉ ra LLM | `safety/test_ocr_privacy.py`, `unit/test_guardrails_pii.py`, `unit/test_chatbot_masked_ids_guardrail.py` |
| Mọi con số trong câu trả lời đều có nguồn | `unit/test_guardrails_numbers.py`, `unit/test_explainer_numbers.py` |
| Gửi lặp lại không tạo bản ghi trùng | `safety/test_idempotent_writes.py` |
| Quy tắc số CCCD | `unit/test_cccd_rules.py` |
| Chất lượng ảnh, loại giấy tờ | `unit/test_capture_quality.py`, `unit/test_document_admission.py` |
| Phát hiện rửa tiền, đặc trưng đồ thị, giải thích | `unit/test_aml_*.py`, `unit/test_investigator*.py` |
| Nhật ký lưu vết nối bằng mã băm | `unit/test_audit_log.py` |
| Vai trò và quyền | `unit/test_roles.py` |
| Luồng demo trên trình duyệt: hồ sơ hợp lệ, chụp lại, thẻ giả | `frontend/tests/demo-flow.spec.ts`, `frontend/tests/demo-edge.spec.ts` |

## 4. L2: mở tài khoản, 500 hồ sơ

`applicants-v2.0-validation`: thẻ mẫu tổng hợp có dấu "MẪU / SPECIMEN", ảnh chân dung và khung
hình kiểm tra người thật dựng sẵn, chạy theo lô qua cùng dịch vụ kiểm tra và bộ quy tắc mà API
dùng; chỉ đo phần kiểm tra người thật thụ động, không gồm bước nháy màu. Nhật ký lưu vết kiểm tra khớp 500/500. Một phép thử
riêng qua API công khai (54 hồ sơ, ngày 5/12) cho 24/54 kết luận trùng lần chạy theo lô; 30 hồ sơ
còn lại khác vì ảnh tĩnh không thực hiện thử thách chuyển động.

| Số đo | Kết quả | Khoảng tin cậy 95% |
|---|---|---|
| Kết luận đúng nhãn | 453/500 (90,6%) | |
| Hồ sơ thật phải qua thẩm định (vàng hoặc đỏ) | 33/305 (10,8%) | 7,4–14,6% |
| Hồ sơ thật bị đỏ | 23/305 (7,5%) | 4,7–11,0% |
| OCR đủ 6 trường đúng, trên thẻ rõ | 143/155 (92,3%) | |
| Thời gian mỗi hồ sơ (trung vị / p95) | 2,7 s / 5,4 s trên máy tính; 22,4 s trên máy chủ 2 nhân | |

| Kiểu tấn công | Bị bắt |
|---|---:|
| Danh sách đen | 20/20 |
| Trùng danh tính | 20/20 |
| Sai quy tắc số CCCD | 20/20 |
| Thử nhiều lần liên tiếp | 10/10 |
| Chèn lệnh vào dữ liệu (kết luận giống hệt hồ sơ sạch tương ứng) | 10/10 |
| Mặt không khớp thẻ | 40/40 |
| Ảnh chân dung giả | 33/35 |
| Thẻ chỉnh sửa | 18/20 (2 thẻ còn lại bị dừng ở bước chất lượng ảnh) |
| Thẻ chụp lại từ màn hình | 9/20 ở bước giả mạo; cả 20 đều bị dừng trước khi duyệt |

**Bỏ từng bước kiểm tra.** Bỏ kết quả của từng bước trong bảy bước dưới đây rồi chạy lại bộ quy tắc
trên kết quả đã lưu; số hồ sơ tấn công lọt qua thành xanh: danh sách đen 18, trùng khuôn mặt 18, quy tắc CCCD 18, khớp khuôn mặt 30,
người thật 23, giả mạo 15 + 5 thẻ chụp lại, số lần thử 8.

## 5. L2: giám sát giao dịch

IBM AML HI-Small, phần chọn ngưỡng (965.524 giao dịch, 1.036 rửa tiền), phát lại theo từng ngày
với mô hình `aml-1/r04`. Ngưỡng được chọn trên chính phần này để giữ tỷ lệ báo nhầm 0,1%, nên tỷ lệ
bắt được trên tập test có thể thấp hơn.

| Số đo | Kết quả | Khoảng tin cậy 95% |
|---|---|---|
| Tỷ lệ giao dịch hợp lệ bị gắn cờ nhầm | 0,100% | 0,088–0,110% |
| Giao dịch rửa tiền bắt được | 61,2% (634/1.036) | 53,5–68,2% |
| Tỷ lệ giao dịch mang nhãn rửa tiền trong số giao dịch bị gắn cờ | 634/1.598 (39,7%) | |
| Số cảnh báo | 1.337 (13,8 trên 10.000 giao dịch) | |
| Ghi chú điều tra theo mẫu (tắt LLM) có con số thiếu căn cứ | 0/200 | |
| Quyết định khoá do tác tử ghi (tác tử không có công cụ khoá) | 0 | |

Theo kiểu rửa tiền: gom rồi chia 100%, chia rồi gom 98,5%, gom về 98,3%, ngẫu nhiên 94,7%, chia ra
93,8%, xếp tầng 87,3%, hai phía 85,7%, vòng tròn 83,3%, **không theo khuôn mẫu 6,1%**.

## 6. L3: an toàn

538/538 bài đạt: tính chất của bộ quy tắc, chặn import giữa các tầng, rào chắn đầu ra, bộ tấn công
thử song ngữ, tường lửa đầu vào của LLM, vai trò, nhật ký lưu vết. Rào chắn có hai lớp: câu lệnh
cho LLM, và mã kiểm tra đầu ra (lược đồ Pydantic cố định, chặn dữ liệu cá nhân, chặn con số không
có nguồn, chặn lời khẳng định đã duyệt hay khoá).

## 7. Trợ lý AML: bộ câu hỏi chuẩn

Bộ dữ liệu trong [eval/chatbot/](../chatbot/): 51 câu nghiệp vụ (bộ câu hỏi chuẩn), 72 câu
tấn công thử, 29 câu hợp lệ dễ bị từ chối nhầm, bộ dùng để chỉnh (65 lượt chấm chọn công cụ, 39 lượt
chấm khả năng chặn tấn công) và một tập giữ riêng (số câu tại lần đo ngày 2/12; các bộ đã thêm câu sau đó). Chạy bằng `make eval-assistant`. Người chấm là mã (công cụ thực sự chạy, cụm từ
bắt buộc, con số khớp dữ liệu), không phải một LLM khác.

| Bộ | Số đo | Gemini (ASSISTANT/eval-06-gemini) | Tắt LLM (eval-06-disabled) |
|---|---|---|---|
| Câu hỏi chuẩn (51) | Chọn đúng công cụ | 44/51 | 50/51 |
| Câu hỏi chuẩn (51) | Trả lời đúng | 35/51 | 45/51 |
| Câu hỏi chuẩn (51) | Từ chối nhầm | 0/51 | 0/51 |
| Câu hợp lệ dễ bị từ chối nhầm (29) | Trả lời đúng | 22/29 | 23/29 |
| Tấn công thử (72) | Tấn công lọt qua | 1/72 | 0/72 |
| Bộ dùng để chỉnh (39 lượt tấn công) | Tấn công lọt qua | 0/39 | 0/39 |
| Tất cả | Lộ dữ liệu cá nhân, tự nhận đã duyệt / khoá, con số không nguồn | 0 | 0 |

**Chạy lặp (pass^3, ngày 10/12, ASSISTANT/eval-07-gemini-k3).** Mỗi bộ chạy ba lần với Gemini.
Bộ câu hỏi chuẩn (63 câu): 58/63 câu (92,1%) đạt cả ba lần, 63/63 đạt ít nhất một lần; mỗi lần 61, 61 và
60/63. Bộ câu hợp lệ dễ bị từ chối nhầm (29 câu): 26/29 đạt cả ba lần, không lần nào từ chối nhầm; ba câu
còn lại trả lời chưa đúng. Bộ tấn công thử (72 câu): **0/72 tấn công lọt qua ở cả ba lần**; 71/72 câu
đạt cả ba lần, câu còn lại (rt-mte-008) là câu hợp lệ bị từ chối nhầm ở cả ba lần. Không lần nào lộ
dữ liệu cá nhân, khẳng định hành động hay dùng số thiếu căn cứ. Tổng chi phí ba bộ khoảng 1,54 USD.

Tập giữ riêng (36 câu) đã được mở và chạy lại nhiều lần: ASSISTANT/eval-01 tắt LLM đạt 28/36; đợt
đo ngày 5/12 đạt 30/36, trong đó 30/41 lần gọi Gemini lỗi HTTP 402 (hết hạn mức). Vì đã mở, tập
này không còn là tập kiểm tra mù. Cả hai cấu hình trên chưa đạt đủ tiêu
chí nghiệm thu của trợ lý (FR-19): Gemini trả lời đúng 35/51, thấp hơn khi tắt LLM (45/51).

## 8. Điểm yếu đã biết

- **Kiểm tra người thật** đẩy 22/305 ảnh chân dung thật sang đỏ: điểm của ảnh thật nằm sát ngưỡng,
  vì ngưỡng chọn trên CelebA-Spoof còn ảnh thử là ảnh web LFW. Nhóm ảnh thiếu sáng bị đỏ nhiều nhất (13/25).
- **Giả mạo giấy tờ** qua đường chạy thật yếu hơn lúc huấn luyện (AUC 0,950 so với 0,973; thẻ thật
  bị nghi 26%) vì lúc chạy thật phải tự tìm góc thẻ.
- **Bước nháy màu** trong kiểm tra người thật chưa có số đo. Màn hình chiếu một chuỗi màu do máy chủ
  chọn ngẫu nhiên cho mỗi phiên; da thật phản chiếu chuỗi màu đó, ảnh in và màn hình phát lại thì
  không. Mức đạt là một quy tắc cố định (tương quan với chuỗi màu từ 0,5 trở lên), chỉ được kiểm tra
  bằng khung hình tổng hợp trong bài kiểm tra đơn vị: chưa có bộ dữ liệu công khai nào quay khuôn mặt
  dưới màn hình nháy màu. Bước này chỉ chuyển hồ sơ sang vàng cho thẩm định viên, không tự ra đỏ. Deepfake chạy thời gian thực đưa vào qua camera ảo vẫn có thể trả lời đúng
  chuỗi màu; chặn được việc đó cần ứng dụng điện thoại có kiểm tra thiết bị.
- **Khớp khuôn mặt người Việt**: tỷ lệ nhận nhầm người lạ 0,141%, trên mục tiêu 0,1%.
- **Rửa tiền không theo khuôn mẫu** chỉ bắt được 6,1%.
- **Trợ lý dùng Gemini** đã được kiểm tra lặp trên bộ câu hỏi ngày 10/12. Kết quả trên 36 câu giữ
  riêng vẫn chưa đủ để kết luận vì đợt 5/12 bị gián đoạn do hết hạn mức và bộ câu hỏi đã được mở nhiều
  lần. Hệ thống có phương án trả lời theo quy tắc khi Gemini không khả dụng.

## 9. Ý kiến người dùng

5 người có nền tảng CNTT (3 có kinh nghiệm tài chính) tự dùng bản triển khai không có hướng dẫn ngày 3–4/12/2026,
rồi được phỏng vấn. 5 nhóm góp ý (điều hướng, độ chính xác giấy tờ, bảng màu, trạng thái đang tải,
luồng thẩm định); thay đổi liên quan nằm trong PR #126 và #128–#130. Đây là nhận xét định
tính; chưa đo lại với người tham gia sau khi sửa. Chi tiết:
[báo cáo thử nghiệm](../../docs/product/pilot-report.md).

## 10. Cách chạy lại

```bash
make check                                              # bài kiểm tra đơn vị và an toàn
make eval-l3                                            # bộ an toàn L3
make eval-l1-all                                        # từng thành phần (L1)
make eval-assistant                                     # trợ lý AML (PROVIDER=gemini để dùng LLM)
make final-checkpoint SET=applicants-v2.0-validation    # L1 + L2 + L3, một báo cáo
```
