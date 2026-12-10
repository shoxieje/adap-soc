# Báo cáo tổng hợp các lỗi đã sửa (`fix_error_vu.md`)

- **Nhánh làm việc:** `FixSomeErorr` (tách từ `main` tại `4b2b0f4`).
- **Tổng số lỗi đã sửa:** **15 lỗi** (Lỗi 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 20, 23 theo danh sách trong `check_error.md`).
- **Lưu ý:** Không có thay đổi cấu trúc bảng DB / không thêm migration Alembic mới (`alembic heads` giữ nguyên `a3d7e9f12004`). Không thay đổi ranh giới tách lớp LLM/deterministic (`lint-imports`: `4 kept, 0 broken`).

---

## 1. Chi tiết từng lỗi đã sửa

### Nhóm Mức độ CAO (Bảo mật & Logic nghiệp vụ nghiêm trọng)

#### Lỗi 1: Validate Email quá lỏng — chấp nhận email ảo / sai tên miền như `aaaaaaaaaaa@g.cam`
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** Frontend (`signup.tsx`, `login.tsx`, `recover-password.tsx`, `UserInformation.tsx`, `AddUser.tsx`, `EditUser.tsx`), Backend (`backend/app/models.py`).
  - **Nguyên nhân:** `z.email()` và Pydantic `EmailStr` (mặc định `check_deliverability=False`) chỉ kiểm tra cú pháp bề mặt, cho phép email ảo/sai tên miền như `aaaaaaaaaaa@g.cam` đi qua cả Frontend lẫn Backend.
  - **Hậu quả:** Dễ tạo tài khoản bằng email rác/gõ nhầm, người dùng không thể nhận email khôi phục mật khẩu hoặc thông báo giao dịch.
- **Cách đã sửa:**
  - Tạo bộ kiểm tra & chuẩn hoá email dùng chung ở cả Backend (`backend/app/core/email_validation.py`) và Frontend (`frontend/src/lib/emailValidation.ts`):
    - Tự động `.trim()` và chuyển chữ thường (`normalize`), giới hạn tối đa `255` ký tự.
    - Chặn tên miền 1 ký tự (`g.cam`, `a.com`), chặn các lỗi gõ nhầm phổ biến (`.cam`, `.con`, `gamil.com`, `gmial.com`, ...) kèm thông báo gợi ý rõ ràng, chặn khoảng trắng/ký tự điều khiển và kiểm tra cấu trúc local-part / domain / TLD chặt hơn.
    - Thêm cờ cấu hình `VERIFY_EMAIL_MX: bool = False` trong `backend/app/core/config.py` (tắt mặc định trong dev/CI offline, có thể bật trên production để kiểm tra DNS/MX thực tế).
  - Gắn validator vào toàn bộ model email ở Backend (`backend/app/models.py`, `backend/app/crud.py` tra cứu không phân biệt hoa/thường `func.lower(User.email)`, `backend/app/api/routes/users.py`, `backend/app/api/routes/login.py`) và toàn bộ 6 form nhập email ở Frontend (`login.tsx`, `signup.tsx`, `recover-password.tsx`, `AddUser.tsx`, `EditUser.tsx`, `UserInformation.tsx`).
  - Thêm unit test: `backend/tests/unit/test_email_validation.py` và `frontend/src/lib/emailValidation.test.ts`.

---

#### Lỗi 2: Cho phép đổi trực tiếp Email (tên đăng nhập) trong trang Thông tin cá nhân không qua xác thực
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `frontend/src/components/UserSettings/UserInformation.tsx`, `backend/app/api/routes/users.py` (`PATCH /api/v1/users/me`).
  - **Nguyên nhân:** `email` là tên đăng nhập duy nhất và kênh khôi phục mật khẩu nhưng `PATCH /api/v1/users/me` cho đổi thẳng mà không xác thực mật khẩu hiện tại, không gửi OTP xác nhận email mới và không ghi audit.
  - **Hậu quả:** Tiềm ẩn chiếm đoạt tài khoản (Account Takeover) hoặc khoá tài khoản vĩnh viễn nếu gõ nhầm email mới.
- **Cách đã sửa:**
  - Áp dụng **Phương án 1 (khuyến nghị cho eKYC)**: khoá trường `email` ở chế độ chỉ đọc (không cho sửa trên `/users/me`).
  - Backend: Định nghĩa `UserUpdateMe(BaseModel)` với `ConfigDict(extra="forbid")` trong `backend/app/models.py` chỉ cho phép trường `full_name`; mọi request gửi kèm `email` lên `PATCH /api/v1/users/me` sẽ bị từ chối với `422 Unprocessable Entity`. Xoá logic cập nhật `email` trong `update_user_me` (`backend/app/api/routes/users.py`).
  - Frontend: Khoá trường email dạng chỉ đọc trong `frontend/src/components/UserSettings/UserInformation.tsx`, chỉ gửi `full_name` khi lưu; đồng bộ mock API trong `frontend/src/mock/adapter.ts`.
  - Cập nhật integration/E2E test (`backend/tests/integration/api/routes/test_users.py`, `frontend/tests/user-settings.spec.ts`) và thêm unit test `backend/tests/unit/test_user_update_me.py`.

---

#### Lỗi 3: Không có Rate Limiting / chống Brute-force cho các form xác thực
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/login.py`, `backend/app/api/routes/users.py` (`POST /signup`).
  - **Mô tả:** Các endpoint `POST /login/access-token`, `POST /password-recovery`, `POST /reset-password/`, `POST /users/signup` không giới hạn tốc độ gọi theo IP/email và không khoá tạm sau nhiều lần nhập sai mật khẩu → dễ bị brute-force, spam email, đăng ký hàng loạt.
- **Cách đã sửa:**
  - Xây dựng bộ giới hạn tần suất sliding-window + khoá tạm brute-force tại `backend/app/core/rate_limit.py` (trả `429 Too Many Requests` kèm header `Retry-After`).
  - Thêm cấu hình `AUTH_RATE_LIMIT_ENABLED: bool = True` trong `backend/app/core/config.py`.
  - Tích hợp `auth_limiter` vào 4 endpoint:
    - `POST /api/v1/login/access-token` (giới hạn theo IP + khoá tạm theo email khi sai liên tiếp, reset bộ đếm khi đăng nhập hoặc đổi mật khẩu thành công).
    - `POST /api/v1/password-recovery` (theo IP & email).
    - `POST /api/v1/reset-password/` (theo IP).
    - `POST /api/v1/users/signup` (theo IP).
  - Thêm fixture tự động reset limiter giữa các test trong `backend/tests/integration/conftest.py` và thêm unit test `backend/tests/unit/test_rate_limit.py`.

---

#### Lỗi 5: Token đặt lại mật khẩu có thể dùng lại nhiều lần (Token Replay)
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/login.py` (`POST /reset-password/`).
  - **Mô tả:** Chỉ kiểm tra chữ ký và hạn của JWT mà không vô hiệu hoá token sau lần sử dụng đầu tiên → trong thời hạn `EMAIL_RESET_TOKEN_EXPIRE_HOURS`, cùng một link reset có thể dùng lại nhiều lần.
- **Cách đã sửa:**
  - Trong `backend/app/utils.py`:
    - Gắn thêm claim `purpose: "password_reset"` (ngăn dùng nhầm access token để reset mật khẩu) và `pwd_fp` = HMAC-SHA256 của `user.hashed_password` (không lộ hash gốc) vào JWT reset mật khẩu.
    - Thêm `verify_password_reset_token_for_user(...)` so sánh hằng thời gian `hmac.compare_digest` giữa `pwd_fp` trong token và mật khẩu hiện tại trong DB.
  - Trong `backend/app/api/routes/login.py` (`reset_password`): khoá dòng `User` bằng `SELECT ... FOR UPDATE` trước khi kiểm tra và cập nhật mật khẩu để chống race condition gọi song song cùng một token. Ngay sau khi đổi mật khẩu thành công, `hashed_password` thay đổi nên token cũ tự động vô hiệu vĩnh viễn.
  - Thêm test replay trong `backend/tests/integration/api/routes/test_login.py` và unit test `backend/tests/unit/test_password_reset_token.py`.

---

#### Lỗi 6: Email template không bật `autoescape` & gửi mật khẩu plaintext qua email
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/utils.py`, `backend/app/api/routes/users.py`.
  - **Mô tả:** `jinja2.Template(...)` không bật `autoescape=True` (nguy cơ HTML Injection); khi Admin tạo user (`POST /users/`), hệ thống gửi thẳng mật khẩu plaintext trong email.
- **Cách đã sửa:**
  - Trong `backend/app/utils.py`: Chuyển sang `jinja2.Environment(autoescape=select_autoescape(["html", "xml"]))` cho `render_email_template`, đồng thời làm sạch ký tự xuống dòng (`\r`, `\n`) trong tiêu đề email (`Subject`) để chống email header injection.
  - Thay đổi `backend/app/email-templates/new_account.html`, `generate_new_account_email(...)` và `POST /api/v1/users/` (`backend/app/api/routes/users.py`): **bỏ gửi mật khẩu plaintext**, thay bằng liên kết đặt mật khẩu dùng 1 lần (`setup_token` tạo bằng `generate_password_reset_token`).
  - Thêm unit test: `backend/tests/unit/test_email_security.py`.

---

#### Lỗi 7: Endpoint quên mật khẩu nhận email qua URL path & không validate `EmailStr`
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/login.py` (`POST /password-recovery/{email}`).
  - **Mô tả:** Tham số `email: str` đặt trên URL path làm lộ PII vào access log của server/proxy và không kiểm tra `EmailStr`.
- **Cách đã sửa:**
  - Định nghĩa schema `PasswordRecoveryRequest(BaseModel)` (`extra="forbid"`, `email: EmailStr` kèm validator email chặt) trong `backend/app/models.py`.
  - Chuyển cả 2 endpoint sang nhận JSON body:
    - `POST /api/v1/password-recovery`
    - `POST /api/v1/password-recovery-html-content`
  - Sinh lại OpenAPI client (`frontend/src/client/`), cập nhật `frontend/src/routes/recover-password.tsx`, `backend/tests/safety/test_idempotent_writes.py` và `backend/tests/integration/api/routes/test_login.py`.

---

### Nhóm Mức độ TRUNG BÌNH (Validate đầu vào & Đồng bộ Frontend–Backend)

#### Lỗi 8: Mật khẩu chấp nhận chuỗi toàn dấu cách (`"        "`) & không kiểm tra độ mạnh
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `signup.tsx`, `reset-password.tsx`, `ChangePassword.tsx`, `AddUser.tsx`, `EditUser.tsx`, `backend/app/models.py`.
  - **Mô tả:** Chỉ kiểm tra `min_length=8`, nên chuỗi `"        "` hoặc mật khẩu yếu `"12345678"` vẫn vượt qua cả Frontend lẫn Backend.
- **Cách đã sửa:**
  - Tạo bộ kiểm tra độ mạnh mật khẩu đồng nhất ở Backend (`backend/app/core/password_validation.py`) và Frontend (`frontend/src/lib/passwordValidation.ts`):
    - Độ dài `8–128` ký tự, chặn chuỗi toàn khoảng trắng và khoảng trắng ở đầu/cuối.
    - Yêu cầu có đủ chữ hoa (`A–Z`), chữ thường (`a–z`) và chữ số (`0–9`).
    - Riêng form đăng nhập (`login.tsx`) và ô mật khẩu hiện tại (`ChangePassword.tsx`) dùng `existingPasswordSchema` để người dùng có mật khẩu cũ vẫn đăng nhập/đổi mật khẩu được.
  - Gắn validator vào `UserCreate`, `UserRegister`, `UserUpdate`, `UpdatePassword`, `NewPassword` trong `backend/app/models.py`; điều chỉnh `init_db` (`backend/app/core/db.py`) để vẫn tương thích mật khẩu dev `changethis` của superuser khi khởi tạo DB.
  - Thêm unit test: `backend/tests/unit/test_password_validation.py`, `frontend/src/lib/passwordValidation.test.ts` và cập nhật helper tạo mật khẩu mạnh trong các integration/E2E test (`test_users.py`, `test_login.py`, `test_user.py`, `test_captures.py`, `test_traces.py`, `random.ts`).

---

#### Lỗi 9: Frontend thiếu giới hạn độ dài tối đa (`max`) & thiếu `.trim()` cho Email/Mật khẩu/Họ tên
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `login.tsx`, `signup.tsx`, `recover-password.tsx`, `reset-password.tsx`, `ChangePassword.tsx`, `AddUser.tsx`, `EditUser.tsx`.
  - **Mô tả:** Backend giới hạn `email <= 255`, `password <= 128`, `full_name <= 255` nhưng Frontend không đặt `.max(...)` tương ứng và không `.trim()` ô email/họ tên.
- **Cách đã sửa:**
  - Đồng bộ toàn bộ 7 form Frontend dùng chung `emailSchema()` (`.trim().max(255)`), `newPasswordSchema()` / `optionalPasswordSchema()` / `existingPasswordSchema()` (`.max(128)`) và `fullNameSchema()` (`.trim().max(255)`), gắn thuộc tính `maxLength` tương ứng trên input.

---

#### Lỗi 10: Lệch giới hạn `full_name` (30 ký tự) ở trang Thông tin cá nhân
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `frontend/src/components/UserSettings/UserInformation.tsx`.
  - **Mô tả:** Đặt `max(30)` trong khi `signup.tsx` và Backend cho phép tới `255` ký tự → họ tên tiếng Việt dài hơn 30 ký tự không lưu được.
- **Cách đã sửa:**
  - Thay schema `full_name` trong `UserInformation.tsx` bằng `fullNameSchema()` (`.trim()`, `max 255`), đồng bộ hoàn toàn với `signup.tsx` và Backend `UserUpdateMe`.

---

#### Lỗi 11: Nhiều trường bắt buộc chấp nhận chuỗi chỉ gồm khoảng trắng (`"   "`)
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `frontend/src/routes/signup.tsx` (`full_name`), `backend/app/api/routes/cases.py` (`DecisionIn.reason_code`), `backend/ekyc/contracts/chatbot_api.py` (`ChatRequest.query`, `ConversationRename.title`).
  - **Mô tả:** Chỉ kiểm tra `min_length=1` mà không `.strip()` / `.trim()`, cho phép gửi chuỗi chỉ gồm dấu cách.
- **Cách đã sửa:**
  - Backend: Thêm validator `.strip()` + kiểm tra rỗng trên:
    - `DecisionIn.reason_code` (`backend/app/api/routes/cases.py`)
    - `ChatRequest.session_id`, `ChatRequest.query`, `ChatFeedbackRequest.message_id`, `ConversationRename.title` (`backend/ekyc/contracts/chatbot_api.py`)
    - `NewPassword.token` và `UserRegister.full_name` (`backend/app/models.py`)
  - Frontend: `signup.tsx` dùng `fullNameSchema({ required: true })` (tự `.trim()` trước khi kiểm tra không rỗng).
  - Thêm unit test: `backend/tests/unit/test_blank_string_validation.py`.

---

#### Lỗi 12: Các lỗi validate trên Form Chuyển tiền
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `frontend/src/components/Home/TransferFlow.tsx`.
  - **Mô tả:** Không chặn tự chuyển cho chính mình; dùng `Number(...)` mất độ chính xác khi nhập số ≥ 16 chữ số; không giới hạn `maxLength` số tài khoản và gọi `findPayee` ngay mỗi lần gõ (không debounce).
- **Cách đã sửa:**
  - Tách logic validate sang `frontend/src/components/Home/transferValidation.ts` và áp dụng trong `frontend/src/components/Home/TransferFlow.tsx` + `frontend/src/mock/adapter.ts`:
    - Chặn tự chuyển tiền cho chính tài khoản nguồn (`isSelfTransfer`).
    - Phân tích số tiền bằng `BigInt`, giới hạn tối đa **15 chữ số** (`<= Number.MAX_SAFE_INTEGER`) để tránh sai lệch làm tròn số học.
    - Giới hạn số tài khoản tối đa `24` ký tự (`maxLength={24}`), debounce tra cứu `findPayee` **350ms** (có huỷ timeout cũ tránh spam request & race condition) và chặn double-submit khi đang chuyển tiền.
  - Thêm unit test: `frontend/src/components/Home/transferValidation.test.ts`.

---

#### Lỗi 13: Tìm kiếm `ILIKE` không escape ký tự wildcard (`%`, `_`) và không giới hạn độ dài `q`
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/bank.py` (và rà soát thêm `backend/app/api/routes/traces.py`).
  - **Mô tả:** `q` không có `max_length` và nối thẳng vào `f"%{q.strip()}%"`, khiến ký tự `%`/`_` làm sai ngữ nghĩa tìm kiếm và chuỗi quá dài dễ làm chậm DB.
- **Cách đã sửa:**
  - Thêm `escape_ilike_pattern(...)` (escape `\`, `%`, `_` với `ESCAPE '\'`) và `MAX_SEARCH_LENGTH = 120` trong `backend/app/api/routes/bank.py` (`build_account_search_filter`, `Query("", max_length=120)`).
  - Đồng bộ giới hạn `max_length=120` cho tham số `q` tại các endpoint tìm kiếm trong `backend/app/api/routes/traces.py` (`list_traces`, `list_ai_calls`, `list_trace_users`).
  - Thêm unit test: `backend/tests/unit/test_search_validation.py`.

---

### Nhóm Mức độ THẤP & Nhóm Bảo mật / Quyền riêng tư (PDPA/AML) Backend

#### Lỗi 15: Thiếu chặn double-submit ở một số form & gửi thừa trường
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `reset-password.tsx`, `ChangePassword.tsx`, `AddUser.tsx`, `EditUser.tsx`, `DecisionForm.tsx` (và mở rộng sang `UserInformation.tsx`, `DeleteConfirmation.tsx`, `DeleteUser.tsx`).
  - **Mô tả:** Thiếu guard `if (mutation.isPending) return`, `ChangePassword.tsx` gửi thừa `confirm_password` & chưa kiểm tra mật khẩu mới trùng mật khẩu cũ ở client, `DecisionForm.tsx` chưa disable nút xác nhận khi đang gửi.
- **Cách đã sửa:**
  - Thêm `if (mutation.isPending) return` trong `onSubmit` của `reset-password.tsx`, `ChangePassword.tsx`, `UserInformation.tsx`, `AddUser.tsx`, `EditUser.tsx`, `DeleteConfirmation.tsx`, `DeleteUser.tsx`.
  - Ở `ChangePassword.tsx`: chỉ gửi `{ current_password, new_password }` (bỏ `confirm_password`), thêm rule Zod báo ngay trên form nếu mật khẩu mới trùng mật khẩu hiện tại.
  - Ở `DecisionForm.tsx`: thêm `disabled={pending}` cho cả `AlertDialogCancel` và `AlertDialogAction`, kèm guard `if (pending) return`.

---

#### Lỗi 20: `DELETE /api/v1/users/me` vượt qua khoá lưu giữ AML 5 năm & rò rỉ file ảnh mã hoá trên ổ đĩa
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/users.py` (`DELETE /users/me` so với `POST /users/me/erase`).
  - **Mô tả:** `DELETE /users/me` xoá thẳng bản ghi `User` mà không kiểm tra `has_verified_session` (`LEGAL_HOLD` 5 năm theo Luật PCRT 14/2022/QH15), không xoá blob ảnh trong `ImageStore` (rò rỉ file ảnh CCCD/khuôn mặt vĩnh viễn trên ổ đĩa), không chặn khi có phiên `submitted` đang chạy và không ghi `AuditEvent`.
- **Cách đã sửa:**
  - Trong `backend/app/privacy.py`: Thêm `has_submitted_session`, `LegalHoldError`, `SessionInProgressError`, `ACCOUNT_DELETED = "privacy.account_deleted"` và hàm `erase_and_delete_user(...)`:
    - Khoá dòng `User` (`FOR UPDATE`) chống race condition xoá đồng thời.
    - Chặn với `409 {"code": "LEGAL_HOLD"}` nếu tài khoản đã có phiên eKYC được xác minh (giữ hồ sơ AML 5 năm).
    - Chặn với `409 {"code": "SESSION_IN_PROGRESS"}` nếu có phiên `submitted` đang được `worker-checks` xử lý.
    - Gọi `erase_onboarding` cho toàn bộ phiên chưa xác minh + thu thập các bản ghi `Capture` nháp chưa gắn phiên (trừ capture dùng chung với user khác).
    - Ghi sự kiện `privacy.account_deleted` vào `SqlAuditLog` (chỉ chứa `user_id`, số phiên/capture đã xoá — không chứa PII), xoá `User`, `commit()`, và chỉ gọi `delete_blobs(img_store, pending_blobs)` **sau khi commit thành công**.
  - Áp dụng chung cho cả `DELETE /api/v1/users/me` và `DELETE /api/v1/users/{user_id}` (`backend/app/api/routes/users.py`).
  - Lưu ý về `Idempotency-Key`: giữ `DELETE /users/me` trong `TEMPLATE_WRITES` và dùng khoá dòng `FOR UPDATE` thay vì `once()`, vì `IdempotencyRecord.owner_id` có `FK -> user.id ON DELETE CASCADE` (xoá `User` sẽ xoá luôn bản ghi idempotency và retry sẽ nhận `404` ngay từ `get_current_user`).
  - Frontend (`frontend/src/utils.ts`): Mở rộng `extractErrorMessage` để hiển thị thông báo dễ hiểu cho `LEGAL_HOLD` và `SESSION_IN_PROGRESS`.
  - Thêm test: `backend/tests/unit/test_delete_user_me.py`, `backend/tests/integration/test_privacy.py`, `frontend/src/utils.test.ts`.

---

#### Lỗi 23: Endpoint đọc ảnh `/api/v1/images/{token}` hardcode `media_type="image/jpeg"`
- **Thông tin lỗi (từ `check_error.md`):**
  - **Vị trí:** `backend/app/api/routes/images.py`.
  - **Mô tả:** Upload cho phép cả JPEG và PNG nhưng endpoint trả ảnh luôn hardcode `Content-Type: image/jpeg` kèm `X-Content-Type-Options: nosniff` → trình duyệt nghiêm ngặt có thể lỗi khi hiển thị ảnh PNG.
- **Cách đã sửa:**
  - Thêm `detect_image_media_type(data: bytes)` trong `backend/app/api/routes/images.py` đọc magic bytes đầu file (`PNG` → `image/png`, `JPEG` → `image/jpeg`, `WEBP` → `image/webp`, còn lại → `application/octet-stream`).
  - Thêm unit test trong `backend/tests/unit/test_image_links.py`.

---

## 2. Tổng kết mức độ ảnh hưởng đến hệ thống

### A. Ảnh hưởng tới Database & Kiến trúc lõi: **KHÔNG CÓ (Zero-impact)**
- **0 thay đổi schema DB / 0 migration Alembic mới:** `alembic heads` giữ nguyên `a3d7e9f12004`. Có thể deploy trực tiếp lên DB hiện có mà không cần chạy migration.
- **0 thay đổi ranh giới AI / Policy / ML:** Không chạm vào `backend/ekyc/agent/`, `backend/ekyc/policy/`, `backend/ekyc/checks/`, `backend/ekyc/risk/`. Hợp đồng kiến trúc `lint-imports` giữ nguyên **`4 kept, 0 broken`**.
- **Luồng đăng nhập JWT hiện tại giữ nguyên:** Không thay đổi cơ chế `localStorage` / Bearer token hay thời hạn token (Lỗi 22 đã được giữ nguyên logic gốc theo yêu cầu).

### B. Các thay đổi có tác động LỚN (Breaking API / Nghiệp vụ cần lưu ý)
1. **Breaking API ở 2 endpoint quên mật khẩu (Lỗi 7):**
   - `POST /api/v1/password-recovery/{email}` → đổi thành `POST /api/v1/password-recovery` (JSON body `{"email": "..."}`).
   - `POST /api/v1/password-recovery-html-content/{email}` → đổi thành `POST /api/v1/password-recovery-html-content` (JSON body `{"email": "..."}`).
   - Frontend SDK (`frontend/src/client/`) và `recover-password.tsx` đã được cập nhật đồng bộ; mọi client ngoài hoặc script curl cũ cần cập nhật theo đường dẫn/body mới.
2. **Thay đổi hành vi Xoá tài khoản (Lỗi 20):**
   - Tài khoản đã hoàn tất eKYC (`approved` / `GREEN`) sẽ nhận **`409 {"code": "LEGAL_HOLD"}`** khi gọi `DELETE /api/v1/users/me` hoặc `DELETE /api/v1/users/{user_id}` (không thể xoá để bảo toàn hồ sơ AML 5 năm).
   - Tài khoản đang có phiên `submitted` chờ worker xử lý sẽ nhận **`409 {"code": "SESSION_IN_PROGRESS"}`**.
3. **Thay đổi luồng tạo tài khoản qua Admin & đặt lại mật khẩu (Lỗi 5, 6):**
   - Email tạo tài khoản mới (`POST /api/v1/users/`) không còn gửi mật khẩu plaintext mà gửi link đặt mật khẩu dùng 1 lần.
   - Link đặt lại mật khẩu tự vô hiệu ngay sau lần đổi mật khẩu đầu tiên.
4. **Khoá đổi Email ở trang cá nhân (Lỗi 2):**
   - `PATCH /api/v1/users/me` chỉ còn nhận `full_name`; gửi kèm `email` sẽ bị trả `422`.
5. **Rate limiting trên các endpoint xác thực (Lỗi 3):**
   - Gọi lặp nhanh vào `/login/access-token`, `/password-recovery`, `/reset-password/`, `/users/signup` sẽ nhận `429 Too Many Requests`.
   - Bộ đếm lưu trong RAM từng process (phù hợp môi trường single-worker hiện tại; nếu scale nhiều worker sau này cần chuyển sang Redis/DB). Có thể tắt nhanh trong môi trường test bằng `AUTH_RATE_LIMIT_ENABLED=false`.

### C. Các thay đổi có tác động VỪA & NHỎ (Tương thích ngược tốt)
- **Validate Email & Mật khẩu mạnh (Lỗi 1, 8, 9, 10):**
  - Chỉ áp dụng quy tắc mật khẩu mạnh cho đăng ký mới, đổi mật khẩu, đặt lại mật khẩu và admin tạo/đổi mật khẩu user. Tài khoản cũ có mật khẩu yếu vẫn đăng nhập bình thường (`existingPasswordSchema`).
  - `VERIFY_EMAIL_MX` mặc định `False` để không làm gãy dev/CI offline; chỉ bật `True` trên production nếu máy chủ có quyền truy vấn DNS ngoài.
- **Chặn chuỗi chỉ khoảng trắng, sửa form chuyển tiền, escape `ILIKE`, chặn double-submit, sửa MIME ảnh PNG (Lỗi 11, 12, 13, 15, 23):**
  - Toàn bộ đều tương thích ngược với dữ liệu hiện có, tăng tính ổn định và trải nghiệm người dùng mà không thay đổi luồng nghiệp vụ chính.

### D. Trạng thái kiểm thử hiện tại
- **Đã pass (raw output):**
  - Backend: `ruff check`, `mypy`, `ty check`, `lint-imports` (`4 kept, 0 broken`), toàn bộ unit test & safety test mới/liên quan (`30 passed` ở lần chạy cuối cùng).
  - Frontend: `biome check`, `bun test src` (`118 pass, 0 fail` trên 19 file test), `tsc -p tsconfig.build.json --noEmit`.
- **Khuyến nghị trước khi merge PR:** Chạy bổ sung `make test-integration` (yêu cầu Docker Postgres) và bộ Playwright E2E để xác nhận toàn trình trên môi trường có DB thật.
