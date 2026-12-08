---
wordmark: Adap SOC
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

- Tên hiển thị là dòng chữ **Adap SOC**, đứng sau biểu tượng của sản phẩm, dùng phông chữ của giao
  diện, độ đậm vừa. **kiểm tra tự động**
- Biểu tượng là ô vuông bo góc nền xám nhạt chứa chín chấm xếp 3×3: tám chấm xám, một chấm san hô
  (`#FF5A5F`). Ý nghĩa: trong rất nhiều hồ sơ và giao dịch, chỉ một trường hợp cần người xem. Hình
  vẽ nằm ở `frontend/src/components/Common/Mark.tsx`, cùng hình với biểu tượng tab
  `frontend/public/favicon.svg`.
- Sản phẩm gồm hai luồng, luôn theo thứ tự này và quan trọng ngang nhau: **KYC** (người đăng ký
  mở tài khoản) rồi **AML** (giao dịch của họ được giám sát). Thanh điều hướng, bộ wireframe và
  buổi demo đều theo thứ tự đó.

## Màu

- Chỉ có giao diện sáng, theo bảng màu **Raycast Light**, và một màu thương hiệu duy nhất là **đỏ
  thẫm (Crimson)**. Nền trang, thẻ, bảng và thanh điều hướng đều màu trắng (`#FFFFFF`); chữ màu
  đen. Mọi sắc xám là màu đen với độ trong suốt thấp: đường viền mảnh, nền khi rê chuột, nền mục
  đang chọn, chữ phụ. Mục đang chọn chỉ đổi nền xám, không có vạch màu bên cạnh.
- Màu chính là Crimson-600 (`#C23B3B`). Crimson chỉ xuất hiện ở nút chính, viền tiêu điểm của nút, ô vuông
  của tên hiển thị, số đếm ở mục đang mở, gạch chân của thẻ đang chọn và kết luận RED. Vì mọi thứ
  khác là trắng và đen, màu đỏ luôn là điểm nhìn đầu tiên. Ô nhập liệu khi đang nhập chỉ
  đổi viền sang màu chữ, không có vòng sáng màu.
- Màu kết luận theo tông của Raycast: xanh lục (`#006B4F`, GREEN), hổ phách (`#F8A300`, AMBER) và
  đỏ thẫm (`#C23B3B`, RED), hiển thị dưới dạng nhãn nền pha nhạt có chấm màu đi kèm chữ.
- Hành động tác động trực tiếp lên tài khoản của người khác mà không hoàn tác được (khoá tài
  khoản, xoá dữ liệu) dùng Crimson-800 (`#6D1216`), luôn đặt sau hộp thoại xác nhận và khác hẳn
  nút chính. Các lựa chọn trong biểu mẫu quyết định (duyệt, từ chối, yêu cầu thêm giấy tờ) là nút
  thường; quyết định chỉ được ghi khi bấm nút chính.
- Biểu đồ dùng các mức đen trong suốt cho chuỗi thường và Crimson cho một chuỗi cần nhấn mạnh;
  chỉ dùng xanh lục, hổ phách, đỏ thẫm khi chuỗi dữ liệu chính là kết luận. Không dùng xanh dương
  hay tông màu thứ hai nào khác.
- Kết luận không bao giờ chỉ thể hiện bằng màu: chấm màu luôn đi kèm chữ.
- Giá trị màu chỉ nằm ở một chỗ, `frontend/src/index.css` (`:root`). Không nơi nào
  khác định nghĩa màu. Wireframe dùng `docs/design/wireframes/tokens.css`, là bản sao các biến
  của tệp đó. **kiểm tra tự động**

## Chữ và hình khối

- Dùng hai họ phông chữ tự lưu trữ nội bộ (không tải từ CDN): **Inter** (`--font-sans`, bản biến
  thiên có trục cỡ quang học cho chữ tiêu đề lớn, hỗ trợ đầy đủ tiếng Việt) cho giao diện và **JetBrains Mono**
  (`--font-mono`, độ đậm 400, 500) chỉ cho mã định danh, số tài khoản, điểm số, mã băm và mã nguồn.
  Bật chữ số đều cột (`tabular-nums`) trên toàn thân trang; số tiền và số đếm dùng phông sans.
  Không dùng họ phông nào khác. **kiểm tra tự động**
- Một độ bo góc duy nhất, 8px (`--radius: 0.5rem`), cho mọi nút, ô nhập, thẻ và bảng; nhãn trạng
  thái và thẻ nhỏ (chip) bo tròn hoàn toàn.
- Thứ bậc thể hiện bằng cỡ chữ, độ đậm và khoảng trống, không bằng khung viền dày hay đổ bóng trang
  trí. Nhóm nội dung bằng khoảng trống và đường kẻ mảnh; chỉ đóng khung những thứ là một khối
  (ô số liệu, bảng, ảnh, biểu mẫu). Đổ bóng chỉ xuất hiện trên thành phần nổi (trình đơn thả xuống, hộp thoại, ngăn trượt). Mỗi
  màn hình chỉ có một nút chính.

## Giọng văn

- **Tiếng Việt trước.** Mọi câu chữ cho người đăng ký và nhân viên đều bằng tiếng Việt. Chỉ giữ
  nguyên các chữ viết tắt ngành vẫn dùng: KYC, AML, OCR (tiếng Anh) và CCCD.
  **kiểm tra tự động** (`lang="vi"`)
- Rõ ràng và ngắn. Gọi người đăng ký là "bạn". Nói việc cần làm tiếp theo, không nói hệ thống đã
  hỏng ở đâu.
- Hướng dẫn phải cụ thể: "Ảnh bị loá, hãy nghiêng thẻ", không viết "Ảnh không hợp lệ".
- Lỗi về rủi ro dùng câu chữ chung chung. Không bao giờ cho người đăng ký thấy điểm, ngưỡng hay
  tên bước kiểm tra bị trượt (FR-6, S-9).
- Nội dung do LLM viết hiển thị như văn bản thường, không nhãn và không nền riêng (FR-11). Người
  đọc tự hiểu đó là phần giải thích; chỉ trang mở đầu của Trợ lý AML có một dòng nhỏ: "Trợ lý có
  thể sai. Mọi quyết định do thẩm định viên đưa ra."

## Bố cục

- Trang giới thiệu (`/`) là trang công khai, chung cho cả hai ứng dụng. Nền trắng, chữ đen; màu
  sắc đến từ những thứ chuyển động: quả cầu chấm với các đường tiền bay, vòng tiền, các nhãn kiểm
  tra và khung màu mờ phía sau danh sách cảnh báo. Câu chuyện kể theo cuộn trang: mở tài khoản,
  hồ sơ được duyệt khắp Việt Nam, tiền bắt đầu chảy, một vòng tiền bị đánh dấu, AI tóm tắt và nhân
  viên quyết định. Quả cầu luôn vẽ quần đảo Hoàng Sa và Trường Sa là một phần của Việt Nam.
- Trang đăng nhập, đăng ký và đặt lại mật khẩu chiếm toàn cửa sổ ở cả hai ứng dụng, không nằm trong
  khung điện thoại: biểu mẫu bên trái, quả cầu xoay trong một ô màu bên phải (từ màn hình rộng trở
  lên).
- Màn hình của người đăng ký là một ứng dụng ngân hàng trên điện thoại (rộng 390px), mỗi màn một
  việc, nút chính ở dưới cùng, thanh thẻ Trang chủ / Lịch sử / Hỗ trợ ở đáy. Trên máy tính, ứng
  dụng nằm trong khung điện thoại vẽ giữa màn hình, nút điều khiển demo đặt bên cạnh; các bước
  quay camera trực tiếp vẫn mở toàn cửa sổ. Trên điện thoại thật thì không có khung.
- Màn hình của nhân viên thiết kế cho máy tính (rộng từ 1280px, khung nội dung tối đa 1440px).
  Không có thanh bên: một thanh trên cùng màu trắng gồm tên hiển thị và nhãn môi trường (Dev hay
  Production, do API trả về), các mục Tổng quan, Mở tài khoản, Rửa tiền, Trợ lý AML, MLOps, Giám
  sát, Quản trị, và ô "Đi tới trang" (⌘K). Mở tài khoản và Rửa tiền kèm số việc đang chờ: số ở mục
  đang mở nền Crimson, ở mục khác nền xám nhạt. Thanh trên không có nền xám: mục đang mở là chữ
  đậm với gạch chân Crimson; các trang con của một mục là hàng thẻ gạch chân ngay dưới thanh (Rửa
  tiền: Cảnh báo, Tài khoản, Quy chuẩn AML; Giám sát: Hoạt động AI, Nhật ký AI, Nhật ký, Người
  dùng; Quản trị: Vận hành, Nhân viên). Mọi nhân viên thấy mọi mục.
- Nhân viên đăng nhập vào trang Tổng quan, nơi việc của thẩm định viên đứng trước: hai ô số đếm
  việc đang chờ kèm mức khẩn (số hồ sơ Đỏ, Vàng và hồ sơ chờ lâu nhất; số cụm và điểm cao nhất),
  rồi "Cần xử lý ngay" hai cột (hồ sơ chờ duyệt, Đỏ trước rồi Vàng, chờ lâu trước; năm cụm tài
  khoản rủi ro nhất, mỗi dòng mở thẳng hồ sơ hay cụm đó), cuối cùng một dải sức khoẻ AI 7 ngày
  (lượt chạy, lượt gọi AI có trả lời, lượt chạy dùng bản soạn sẵn, chi phí). Số liệu AI chi tiết
  theo khoảng thời gian nằm ở Giám sát › Hoạt động AI.
- Thẩm định một hồ sơ: trang danh sách hồ sơ đang chờ, rồi mỗi hồ sơ là một trang rộng đủ màn hình
  có nút hồ sơ trước, hồ sơ tiếp. Trên cùng là nhận định của AI và mỗi kiểm tra một chấm màu; giữa
  là ba ảnh và thông tin trên thẻ; cột phải cố định là ô quyết định rồi danh sách kiểm tra, kiểm
  tra chưa đạt đứng đầu. Các bước xử lý thu gọn ở cuối trang.

## Hình ảnh

- Không có người thật, thẻ thật hay số CCCD thật, trong wireframe hay ở bất kỳ đâu. Khung camera
  và ảnh là ô xám giữ chỗ có ghi nhãn.
- Mọi hình vẽ CCCD dùng bố cục riêng của nhóm và có dấu "MẪU / SPECIMEN – SYNTHETIC" nhìn thấy
  rõ. **kiểm tra tự động**

## Không bao giờ

- Thêm một màu nhấn thứ hai ngoài Crimson, dải màu chuyển sắc (ngoại trừ thang rủi ro mạng lưới từ
  Crimson-50 đến Crimson-700, thẻ số dư, nền sau khung điện thoại của ứng dụng người đăng ký, và
  trang giới thiệu cùng ô quả cầu của trang đăng nhập, nơi bảng màu riêng nằm trong
  `frontend/src/components/Landing/landing.css`),
  hay đổ bóng trên thẻ và nút tĩnh để làm nổi bật.
- Viết màu, phông chữ hay độ bo góc bằng giá trị cụ thể thay vì dùng biến đã định nghĩa.
- Câu chữ đổ lỗi cho người đăng ký hoặc để lộ vì sao một bước kiểm tra rủi ro bị trượt.
