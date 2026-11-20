---
wordmark: Agentic KYC/AML
language: vi
tokens: frontend/src/index.css
requirements: docs/product/prd.md
watermark: MẪU / SPECIMEN – SYNTHETIC
---

# Nhận diện thương hiệu

Quy định giao diện và giọng văn của mọi màn hình và wireframe. Người phụ trách: Lead. Các mục ghi
**kiểm tra tự động** được công cụ kiểm tra wireframe (`check.py` của skill wireframe) kiểm tra trên mọi wireframe; các mục còn lại cũng bắt buộc, nhưng do người duyệt kiểm tra. Các wireframe
nằm trong [wireframes/](wireframes/).

## Tên

- Tên hiển thị là dòng chữ **Agentic KYC/AML**, dùng phông chữ của giao diện, độ đậm vừa. Không
  có ảnh logo. **kiểm tra tự động**
- Sản phẩm gồm hai luồng, luôn theo thứ tự này và quan trọng ngang nhau: **KYC** (người đăng ký
  mở tài khoản) rồi **AML** (giao dịch của họ được giám sát). Thanh điều hướng, bộ wireframe và
  buổi demo đều theo thứ tự đó.

## Màu

- Đơn sắc. Đen, trắng và các sắc xám tạo nên toàn bộ giao diện.
- Màu duy nhất là ba chấm kết luận (GREEN, AMBER, RED) và màu đỏ trên nút tác động trực tiếp lên
  tài khoản của người khác mà không hoàn tác được: khoá tài khoản, xoá dữ liệu. Các lựa chọn trong
  biểu mẫu quyết định (duyệt, từ chối, yêu cầu thêm giấy tờ) là nút thường; quyết định chỉ được ghi
  khi bấm nút chính. Vì vậy màu luôn có nghĩa là rủi ro hoặc nguy hiểm, không bao giờ để trang trí.
- Kết luận không bao giờ chỉ thể hiện bằng màu: chấm màu luôn đi kèm chữ.
- Giá trị màu chỉ nằm ở một chỗ, `frontend/src/index.css` (`:root` và `.dark`). Không nơi nào
  khác định nghĩa màu. Wireframe dùng `docs/design/wireframes/tokens.css`, là bản sao các biến
  của tệp đó. **kiểm tra tự động**

## Chữ và hình khối

- Dùng phông chữ của hệ điều hành (`--font-sans`, `--font-mono`), để tiếng Việt hiển thị đúng và
  không phải tải gì. Không dùng họ phông nào khác. **kiểm tra tự động**
- Một độ bo góc duy nhất, 6px (`--radius`), cho mọi nút, thẻ và khung giữ chỗ.
- Thứ bậc thể hiện bằng cỡ chữ, độ đậm và khoảng trống, không bằng màu hay đường viền. Mỗi màn
  hình chỉ có một nút chính.

## Giọng văn

- **Tiếng Việt trước.** Mọi câu chữ cho người đăng ký và nhân viên đều bằng tiếng Việt. Chỉ giữ
  nguyên các chữ viết tắt ngành vẫn dùng: KYC, AML, OCR (tiếng Anh) và CCCD.
  **kiểm tra tự động** (`lang="vi"`)
- Rõ ràng và ngắn. Gọi người đăng ký là "bạn". Nói việc cần làm tiếp theo, không nói hệ thống đã
  hỏng ở đâu.
- Hướng dẫn phải cụ thể: "Ảnh bị loá, hãy nghiêng thẻ", không viết "Ảnh không hợp lệ".
- Lỗi về rủi ro dùng câu chữ chung chung. Không bao giờ cho người đăng ký thấy điểm, ngưỡng hay
  tên bước kiểm tra bị trượt (FR-6, S-9).
- Mọi nội dung do LLM viết đều ghi "Do AI viết, không có giá trị quyết định" (FR-11).

## Bố cục

- Màn hình của người đăng ký thiết kế cho điện thoại trước (rộng 390px), mỗi màn một việc, nút
  chính ở dưới cùng.
- Màn hình của nhân viên (thẩm định viên, quản trị viên) thiết kế cho máy tính (rộng 1280px):
  hàng đợi bên trái, hồ sơ bên phải.

## Hình ảnh

- Không có người thật, thẻ thật hay số CCCD thật, trong wireframe hay ở bất kỳ đâu. Khung camera
  và ảnh là ô xám giữ chỗ có ghi nhãn.
- Mọi hình vẽ CCCD dùng bố cục riêng của nhóm và có dấu "MẪU / SPECIMEN – SYNTHETIC" nhìn thấy
  rõ. **kiểm tra tự động**

## Không bao giờ

- Thêm một màu nhấn thứ hai, dải màu chuyển sắc, hay đổ bóng để làm nổi bật.
- Viết màu, phông chữ hay độ bo góc bằng giá trị cụ thể thay vì dùng biến đã định nghĩa.
- Câu chữ đổ lỗi cho người đăng ký hoặc để lộ vì sao một bước kiểm tra rủi ro bị trượt.
