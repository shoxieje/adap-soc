# Brief dự án (nguồn gốc yêu cầu)

> Do quản lý dự án cung cấp. **Văn bản này là yêu cầu.** Mọi tài liệu khác chỉ diễn giải nó; khi có chỗ khác nhau, làm theo văn bản này.
> Giữ nguyên văn, không sửa chữ nào.

**Tên đề tài**
AI Agent KYC/eKYC & Xác minh Danh tính Tự động

**Mô tả bài toán**

📍 Thực trạng: Mở ví/tài khoản fintech yêu cầu định danh eKYC (CCCD, ảnh chân dung, đối chiếu) nhưng quy trình thủ công chậm, dễ sai sót và bị giả mạo giấy tờ. Trong vận hành dịch vụ tài chính số và ví điện tử thực tế, dữ liệu giao dịch có tần suất lớn, tỷ lệ mất cân bằng nhãn cao và hành vi gian lận/biến động dòng tiền liên tục thay đổi, đòi hỏi độ chính xác số học tuyệt đối và khả năng giải thích minh bạch.

🎯 Vấn đề: Bài toán đặt ra là làm thế nào để xây dựng AI Agent điều phối toàn bộ luồng eKYC: trích xuất thông tin giấy tờ (OCR), đối chiếu khuôn mặt, kiểm tra tính hợp lệ, phát hiện giả mạo/deepfake, đối chiếu blacklist, tự lập kế hoạch các bước xác minh và yêu cầu bổ sung khi thiếu; đồng thời tách biệt 100% tầng tính toán số học/dòng tiền/chấm điểm định lượng/phân tích đồ thị giao dịch bằng thuật toán xác định khỏi tầng suy luận của LLM, đồng thời tự động phát hiện bất thường, giải thích căn cứ rủi ro và hỗ trợ ra quyết định tài chính an toàn.

🔒 Ràng buộc: HITL BẮT BUỘC phê duyệt hồ sơ ở vùng rủi ro/nghi ngờ giả mạo trước khi kích hoạt tài khoản; CẤM LLM tự khẳng định khớp danh tính khi điểm khớp thấp; tuân thủ NHNN về định danh & PDPA về dữ liệu sinh trắc; chống gian lận giấy tờ; lưu vết audit. Tuyệt đối cấm LLM tự cộng trừ số tiền hoặc tự quyết định giao dịch/khóa tài khoản khi chưa qua bước xác nhận (HITL); mọi kết luận rủi ro/tín dụng phải có giải thích định lượng minh bạch (SHAP/rule trace).

**Techstack gợi ý**
- LLM điều phối + giải thích
- LangGraph cho luồng KYC nhiều bước & state
- OCR (Tesseract/VietOCR/mô hình vision) trích xuất CCCD
- face matching (DeepFace/InsightFace)
- mô hình phát hiện giả mạo
- code tool kiểm tra checksum CCCD/định dạng
- vector DB đối chiếu
- backend FastAPI
- PostgreSQL + lưu trữ mã hóa
- frontend React upload & wizard
- deploy cloud.
- Dữ liệu & benchmark thực tế tham chiếu: Bộ dữ liệu phòng chống tội phạm tài chính PaySim (giao dịch ví di động), IEEE-CIS Fraud Detection, IBM AMLSim / Elliptic Graph Dataset (đồ thị luồng tiền rửa tiền) và CelebA-Spoof / MIDV-500 (cho eKYC).

**Yêu cầu đầu ra gợi ý**

Cơ bản:
- Web deploy, đăng nhập, vai trò người dùng/nhân viên thẩm định
- luồng upload giấy tờ + selfie, agent OCR + đối chiếu khuôn mặt (dữ liệu mô phỏng), kết luận đạt/không đạt kèm giải thích.

Nâng cao:
- Agent tự yêu cầu bổ sung khi thiếu/mờ, chấm điểm rủi ro giả mạo, hàng đợi HITL cho thẩm định viên, memory hồ sơ, cảnh báo độ tin cậy, đối chiếu danh sách đen mô phỏng, audit log đầy đủ
- Kết hợp mô hình định lượng/đồ thị hoặc bộ giải tối ưu hóa tài chính xác định với tác tử điều tra/tư vấn có giải thích minh bạch, kiểm định chặt chẽ tỷ lệ báo động giả và độ an toàn trên tập dữ liệu chuẩn.
