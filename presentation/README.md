# Demo Day: slide thuyết trình và video

Hạn: mốc C6 (trưa thứ Tư 23/12/2026); chạy thử thứ Ba 22/12. Người phụ trách: Lead (slide, kịch
bản demo); mỗi thành viên viết slide cho phần mình làm.

| Tệp | Nội dung | Ở đâu |
|---|---|---|
| `Agentic-KYC-AML.pptx` | 15 slide, mở được bằng PowerPoint hoặc PowerPoint trên web | Thư mục này |
| `Agentic-KYC-AML.pdf` | Cùng bộ slide, bản PDF | Thư mục này |
| Video demo | Tối đa 5 phút, các luồng chính trên địa chỉ công khai | Dán đường dẫn vào đây (YouTube hoặc Google Drive); không đưa tệp video lên git |

## Các slide

1. **Tiêu đề**: Adap SOC, Agentic KYC/AML; thành viên nhóm
2. **01 Vấn đề**: nhanh thì dễ bị lừa, kỹ thì chậm; 482.751 giao dịch cần rà trong một ngày, cứ 981 giao dịch có 1 là rửa tiền (bộ giao dịch mô phỏng của IBM)
3. **02 Giải pháp**: hành trình của một khách hàng (mở tài khoản, giám sát giao dịch); AI điều phối, điều tra và trả lời, không tự tính toán, không tự quyết định, không thấy dữ liệu cá nhân; tắt AI đi, kết quả vẫn giống hệt
4. **03 eKYC**: 12 bước kiểm tra trả lời bốn câu hỏi, ra xanh, vàng hoặc đỏ; ảnh giả lọt qua bước kiểm tra người thật giảm từ 41% xuống 7%; 733/740, 100/100, 141/141, 0,14%
5. **04 AML**: nhân viên bỏ qua, theo dõi hoặc khoá tài khoản; XGBoost so với quy tắc cũ trên 965.524 giao dịch mô hình chưa từng học: bắt được 22% → 61%, báo nhầm 124 → 1 trên 1.000 giao dịch
6. **05 Kết luận**: mọi con số đều kiểm chứng được, mọi quyết định đều có người chịu trách nhiệm; hỏi và đáp

## Video

- [ ] Bài toán (dưới 30 giây)
- [ ] Mở tài khoản trực tiếp: một người đăng ký hợp lệ, một lần phải chụp lại, một thẻ giả bị chuyển vào hàng đợi thẩm định (2–3 phút)
- [ ] Một cảnh báo giao dịch: SHAP và bằng chứng từ đồ thị, ghi chú điều tra, thẩm định viên quyết định (1 phút)
- [ ] Quy tắc tách biệt và kết quả đánh giá (dưới 30 giây)
