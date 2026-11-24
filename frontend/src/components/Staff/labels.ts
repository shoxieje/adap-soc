import type {
  AlertAction,
  Flag,
  LogEntry,
  ReviewAction,
  Transaction,
} from "@/api/types"

export const FLAG_LABEL: Record<Flag, string> = {
  BLACKLISTED: "Trong danh sách đen",
  DUPLICATE_IDENTITY: "Trùng danh tính",
  FORGED_DOCUMENT: "Giấy tờ giả",
  ID_RULE_VIOLATION: "Sai quy tắc số CCCD",
  FACE_MISMATCH: "Khuôn mặt không khớp",
  SPOOF_SUSPECTED: "Nghi giả mạo người thật",
  DEEPFAKE_SUSPECTED: "Nghi video giả",
  SUSPICIOUS_ATTEMPTS: "Thử nhiều lần bất thường",
  RETRY_EXHAUSTED: "Hết lượt chụp lại",
  OCR_UNCERTAIN: "Đọc thẻ chưa chắc",
  CHECK_ERROR: "Kiểm tra bị lỗi",
  CHECK_MISSING: "Thiếu kiểm tra",
}

export const CHECK_LABEL: Record<string, string> = {
  quality_gate: "Chất lượng ảnh",
  ocr: "Đọc chữ trên thẻ",
  cccd_rules: "Quy tắc số CCCD",
  forgery: "Giấy tờ giả",
  blacklist: "Danh sách đen",
  face_match: "Khớp khuôn mặt",
  liveness: "Người thật",
  deepfake: "Video giả",
  duplicate_face: "Khuôn mặt trùng hồ sơ khác",
  attempt_pattern: "Số lần thử",
}

export const REVIEW_ACTION: Record<ReviewAction, string> = {
  approve: "Duyệt",
  reject: "Từ chối",
  request_documents: "Yêu cầu thêm giấy tờ",
}

export const ALERT_ACTION: Record<AlertAction, string> = {
  dismiss: "Bỏ qua",
  watch: "Theo dõi",
  lock: "Khoá tài khoản",
}

export const CHANNEL: Record<Transaction["channel"], string> = {
  transfer: "Chuyển khoản",
  qr: "QR",
  card: "Thẻ",
  deposit: "Nạp tiền",
  withdrawal: "Rút tiền",
}

export const ACTOR: Record<LogEntry["actor"], string> = {
  policy: "Chính sách",
  model: "Mô hình",
  rule: "Quy tắc",
  agent: "Trợ lý AI",
  reviewer: "Người duyệt",
  applicant: "Khách hàng",
  system: "Hệ thống",
}

export const AI_LABEL = "Trợ lý AI · chỉ để tham khảo"

/** A check's reason code, in the reviewer's words. An unknown code is not shown. */
export const REASON_LABEL: Record<string, string> = {
  FACE_SCORE_IN_GREY_ZONE: "Điểm sát ngưỡng, nên so ảnh bằng mắt",
  DEEPFAKE_SCORE_IN_GREY_ZONE: "Điểm sát ngưỡng, nên xem lại video",
  RECAPTURE_SUSPECTED: "Có thể chụp lại từ màn hình hoặc bản in",
  FACE_ON_OTHER_ID: "Khuôn mặt đã có trong hồ sơ khác",
}

/** A span's name in the reviewer's words; `check.<name>` reads as the check. */
export const SPAN_LABEL: Record<string, string> = {
  onboarding: "Kiểm tra hồ sơ",
  policy: "Chính sách quyết định",
  "agent.explainer": "Trợ lý AI viết ghi chú",
  "agent.investigator": "Trợ lý AI điều tra",
  "tool.read_checks": "Đọc kết quả kiểm tra",
  "tool.transactions": "Đọc giao dịch",
  "tool.counterparties": "Tra người nhận, người gửi",
  "tool.graph": "Lần theo dòng tiền",
  "note.template": "Viết ghi chú theo mẫu",
  "llm.generate": "Mô hình ngôn ngữ viết lại",
  "guard.note": "Soát số liệu trong ghi chú",
  "aml.alert": "Cảnh báo rửa tiền",
  features: "Tính đặc trưng giao dịch",
  "model.score": "Mô hình chấm điểm",
  rules: "Chạy quy tắc",
  rule: "Quy tắc",
  "alert.open": "Mở cảnh báo",
}

export const spanLabel = (name: string) =>
  name.startsWith("check.")
    ? (CHECK_LABEL[name.slice(6)] ?? name)
    : (SPAN_LABEL[name] ?? name)
