# Demo Day: slide thuyết trình và video

Hạn: mốc C6 (trưa thứ Tư 23/12/2026); chạy thử thứ Ba 22/12. Người phụ trách: Lead (slide, kịch
bản demo); mỗi thành viên viết slide cho phần mình làm.

| Tệp | Nội dung | Ở đâu |
|---|---|---|
| `pitch_deck.pptx` | 10 slide | Thư mục này |
| Video demo | Tối đa 5 phút, các luồng chính trên địa chỉ công khai | Dán đường dẫn vào đây (YouTube hoặc Google Drive); không đưa tệp video lên git |

## Các slide

1. **Tiêu đề**: Agentic KYC/AML, thành viên nhóm
2. **Bài toán**: eKYC thủ công chậm và dễ bị giả mạo; giám sát giao dịch cần con số chính xác và phần giải thích ([brief](../docs/product/brief.md))
3. **Giải pháp**: agent lập kế hoạch, hỏi thêm và giải thích; mã xác định tính toán; bộ quy tắc hoặc thẩm định viên quyết định
4. **Demo**: mở tài khoản (ra GREEN, phải chụp lại, chuyển thẩm định viên) và một cảnh báo giao dịch kèm ghi chú điều tra
5. **Kiến trúc**: [sơ đồ hệ thống](../docs/architecture_diagram.md)
6. **Công nghệ**: FastAPI, React, LangGraph, PostgreSQL + pgvector, XGBoost + SHAP
7. **Kết quả**: tỷ lệ báo động giả kèm khoảng tin cậy 95%, kết quả kiểm tra an toàn L3 ([báo cáo đánh giá](../eval/results/report.md))
8. **Thị trường**: mở tài khoản ví điện tử và fintech tại Việt Nam
9. **Nhóm**: ai làm phần nào ([RACI](../docs/team/raci.md))
10. **Tiếp theo**: muốn đưa vào dùng thật thì cần thêm gì

## Video

- [ ] Bài toán (dưới 30 giây)
- [ ] Mở tài khoản trực tiếp: một người đăng ký hợp lệ, một lần phải chụp lại, một thẻ giả bị chuyển vào hàng đợi thẩm định (2–3 phút)
- [ ] Một cảnh báo giao dịch: SHAP và bằng chứng từ đồ thị, ghi chú điều tra, thẩm định viên quyết định (1 phút)
- [ ] Quy tắc tách biệt và kết quả đánh giá (dưới 30 giây)
