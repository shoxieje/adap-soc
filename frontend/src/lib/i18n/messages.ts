/**
 * Shared UI dictionary (plain, professional English default + Vietnamese).
 * Domain labels avoid technical jargon (e.g., "Manual review" instead of "HITL",
 * "Card reading" instead of "OCR", "AI Safeguards" instead of "Guardrails").
 */
export const MESSAGES = {
  // Navigation
  "nav.overview": ["Overview", "Tổng quan"],
  "nav.onboarding": ["Onboarding", "Mở tài khoản"],
  "nav.aml": ["AML", "Rửa tiền"],
  "nav.alerts": ["Alerts", "Cảnh báo"],
  "nav.accounts": ["Accounts", "Tài khoản"],
  "nav.transactions": ["Transactions", "Giao dịch"],
  "nav.aml_rules": ["AML Rules", "Quy chuẩn AML"],
  "nav.aml_assistant": ["AML Assistant", "Trợ lý AML"],
  "nav.models": ["Models", "Mô hình"],
  "nav.aml_model": ["AML Model", "Mô hình AML"],
  "nav.model_catalog": ["Model Catalog", "Kho mô hình"],
  "nav.evaluation": ["Evaluation", "Đánh giá"],
  "nav.ai_safeguards": ["AI Safeguards", "Lớp bảo vệ AI"],
  "nav.system": ["System", "Hệ thống"],
  "nav.monitoring": ["Monitoring", "Giám sát"],
  "nav.ai_activity": ["AI Activity", "Hoạt động AI"],
  "nav.ai_log": ["AI Log", "Nhật ký AI"],
  "nav.activity_log": ["Activity Log", "Nhật ký"],
  "nav.users": ["Users", "Người dùng"],
  "nav.admin": ["Admin", "Quản trị"],
  "nav.operations": ["Operations", "Vận hành"],
  "nav.staff": ["Staff", "Nhân viên"],
  "nav.go_to_page": ["Go to page", "Đi tới trang"],
  "nav.go_to_page_placeholder": ["Go to page…", "Đi tới trang…"],
  "nav.no_pages_found": ["No matching pages", "Không có trang nào"],
  "nav.open_menu": ["Open menu", "Mở menu"],
  "nav.staff_navigation": ["Staff navigation", "Điều hướng nhân viên"],

  // Account menu & common chrome
  "menu.account": ["Account", "Tài khoản"],
  "menu.settings": ["Settings", "Cài đặt"],
  "menu.guide": ["Walkthrough", "Hướng dẫn sử dụng"],
  "menu.logout": ["Sign out", "Đăng xuất"],
  "menu.language": ["Language", "Ngôn ngữ"],
  "menu.switch_to_vi": ["Tiếng Việt", "Tiếng Việt"],
  "menu.switch_to_en": ["English", "English"],

  // Common actions & states
  "common.save": ["Save", "Lưu"],
  "common.cancel": ["Cancel", "Huỷ"],
  "common.close": ["Close", "Đóng"],
  "common.confirm": ["Confirm", "Xác nhận"],
  "common.delete": ["Delete", "Xoá"],
  "common.edit": ["Edit", "Sửa"],
  "common.back": ["Back", "Quay lại"],
  "common.next": ["Next", "Tiếp theo"],
  "common.continue": ["Continue", "Tiếp tục"],
  "common.retry": ["Try again", "Thử lại"],
  "common.search": ["Search", "Tìm kiếm"],
  "common.loading": ["Loading…", "Đang tải…"],
  "common.all": ["All", "Tất cả"],
  "common.open": ["Open", "Đang chờ"],
  "common.decided": ["Decided", "Đã xử lý"],
  "common.none": ["None", "Không có"],
  "common.sample_data": ["Sample data", "Dữ liệu mẫu"],

  // Role switching & auth errors
  "role.wrong_app_staff": [
    "This is a customer account. Select Customer above.",
    "Đây là tài khoản khách hàng. Chọn Khách hàng ở trên.",
  ],
  "role.wrong_app_applicant": [
    "This is a staff account. Select Staff above.",
    "Đây là tài khoản nhân viên. Chọn Nhân viên ở trên.",
  ],

  // Email validation
  "validation.email.invalid_format": [
    "Enter a valid email address",
    "Email chưa đúng định dạng",
  ],
  "validation.email.too_long": [
    "Email address must be at most 255 characters",
    "Email tối đa 255 ký tự",
  ],
  "validation.email.typo_domain": [
    "Please check the email domain for a possible typo",
    "Tên miền email có thể bị gõ nhầm, vui lòng kiểm tra lại",
  ],
  "validation.email.disposable_domain": [
    "Temporary email addresses are not supported",
    "Không hỗ trợ địa chỉ email tạm thời",
  ],
  "validation.email.invalid_tld": [
    "Email domain ending is not valid",
    "Đuôi tên miền email không hợp lệ",
  ],
  "validation.email.invalid_domain": [
    "Email domain is not valid",
    "Tên miền email không hợp lệ",
  ],

  // Password & name validation
  "validation.password.required": [
    "Password cannot be empty or spaces only",
    "Mật khẩu không được để trống hoặc chỉ chứa dấu cách",
  ],
  "validation.password.edge_whitespace": [
    "Password cannot start or end with spaces",
    "Mật khẩu không được có dấu cách ở đầu hoặc cuối",
  ],
  "validation.password.control_char": [
    "Password contains invalid characters",
    "Mật khẩu chứa ký tự không hợp lệ",
  ],
  "validation.password.too_short": [
    "Password must be at least {min} characters",
    "Mật khẩu cần ít nhất {min} ký tự",
  ],
  "validation.password.too_long": [
    "Password must be at most {max} characters",
    "Mật khẩu tối đa {max} ký tự",
  ],
  "validation.password.too_common": [
    "This password is too common or easy to guess",
    "Mật khẩu quá phổ biến hoặc dễ đoán",
  ],
  "validation.password.weak_complexity": [
    "Password must include at least 1 uppercase letter, 1 lowercase letter, and 1 number",
    "Mật khẩu phải gồm ít nhất 1 chữ hoa, 1 chữ thường và 1 chữ số",
  ],
  "validation.password.enter": ["Enter your password", "Nhập mật khẩu"],
  "validation.name.required": ["Enter your full name", "Nhập họ và tên"],
  "validation.name.too_long": [
    "Full name must be at most {max} characters",
    "Họ và tên tối đa {max} ký tự",
  ],

  // Relative times & cost
  "time.just_now": ["just now", "vừa xong"],
  "time.minutes_ago": ["{n} min ago", "{n} phút trước"],
  "time.hours_ago": ["{n} hr ago", "{n} giờ trước"],
  "time.yesterday": ["yesterday", "hôm qua"],
  "time.days_ago": ["{n} days ago", "{n} ngày trước"],
  "format.unpriced_calls": [
    "{n} calls without a price",
    "{n} lượt chưa có giá",
  ],

  // API labels
  "api.onboarding": ["Onboarding", "Mở tài khoản"],
  "api.aml_alert": ["AML alert", "Cảnh báo rửa tiền"],
  "api.card_front": ["ID card front", "Mặt trước CCCD"],
  "api.card_back": ["ID card back", "Mặt sau CCCD"],
  "api.face_photo": ["Face photo", "Ảnh khuôn mặt"],
  "api.format.ACH": ["Bank transfer", "Chuyển khoản"],
  "api.format.Wire": ["Wire transfer", "Điện chuyển tiền"],
  "api.format.Cheque": ["Check", "Séc"],
  "api.format.Credit Card": ["Credit card", "Thẻ tín dụng"],
  "api.format.Cash": ["Cash", "Tiền mặt"],
  "api.format.Reinvestment": ["Reinvestment", "Tái đầu tư"],
  "api.format.Bitcoin": ["Bitcoin", "Bitcoin"],

  // Outcomes & decisions
  "outcome.GREEN": ["Green", "Xanh"],
  "outcome.AMBER": ["Amber", "Vàng"],
  "outcome.RED": ["Red", "Đỏ"],
  "outcome.error": ["Error", "Lỗi"],
  "outcome.retake": ["Retake ID photo", "Chụp lại thẻ"],
  "outcome.blocked": ["Blocked", "Bị chặn"],
  "outcome.refused": ["Declined to answer", "Từ chối trả lời"],
  "outcome.fallback": ["Standard template used", "Dùng bản soạn sẵn"],
  "outcome.ok": ["Passed", "Đạt"],

  // Review & alert actions
  "action.approve": ["Approve", "Duyệt"],
  "action.reject": ["Reject", "Từ chối"],
  "action.request_documents": [
    "Request more documents",
    "Yêu cầu thêm giấy tờ",
  ],
  "action.dismiss": ["Dismiss", "Bỏ qua"],
  "action.watch": ["Watch", "Theo dõi"],
  "action.lock": ["Lock account", "Khoá tài khoản"],
} as const satisfies Record<string, readonly [en: string, vi: string]>

export type MessageKey = keyof typeof MESSAGES
