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
  DOCUMENT_UNSUPPORTED: "Loại giấy tờ chưa được hỗ trợ",
  DOCUMENT_UNCERTAIN: "Chưa xác định được loại giấy tờ",
  REVIEW_REQUESTED: "Yêu cầu nhân viên thẩm định",
}

export const CHECK_LABEL: Record<string, string> = {
  capture_quality: "Độ rõ khung hình",
  quality_gate: "Chất lượng giấy tờ",
  document_type: "Loại và mặt giấy tờ",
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

/** The sentence the onboarding explainer appends to its text; the UI strips it (`withoutAiLabel`). */
export const AI_LABEL = "Do AI viết, không có giá trị quyết định"

/** A check's reason code, in the reviewer's words. An unknown code is not shown. */
export const REASON_LABEL: Record<string, string> = {
  FACE_SCORE_IN_GREY_ZONE: "Điểm sát ngưỡng, nên so ảnh bằng mắt",
  DEEPFAKE_SCORE_IN_GREY_ZONE: "Điểm sát ngưỡng, nên xem lại video",
  RECAPTURE_SUSPECTED: "Có thể chụp lại từ màn hình hoặc bản in",
  FACE_ON_OTHER_ID: "Khuôn mặt đã có trong hồ sơ khác",
}

/** Tool names emitted as `tool.call` + `attrs.tool`. */
export const TOOL_LABEL: Record<string, string> = {
  window: "Công cụ: khung thời gian",
  account_summary: "Công cụ: tóm tắt tài khoản",
  amount_totals: "Công cụ: tổng tiền",
  related_accounts: "Công cụ: tài khoản liên quan",
  reasons: "Công cụ: lý do",
  read_checks: "Công cụ: đọc kết quả các bước",
  // The AML assistant's tools (backend/app/chatbot/registry.py).
  get_aml_summary: "Công cụ: tổng quan cảnh báo",
  get_aml_trends: "Công cụ: xu hướng cảnh báo",
  get_top_flagged_rules: "Công cụ: quy tắc báo nhiều nhất",
  get_channel_and_currency_breakdown: "Công cụ: chia theo kênh và tiền tệ",
  get_aml_drift_and_network_overview: "Công cụ: độ trôi và mạng lưới",
  list_aml_rules: "Công cụ: danh sách quy tắc",
  get_aml_rule_detail: "Công cụ: chi tiết quy tắc",
  lookup_banking_term: "Công cụ: tra thuật ngữ",
  get_legal_outline: "Công cụ: mục lục văn bản luật",
  get_legal_article: "Công cụ: đọc điều luật",
  search_legal_articles: "Công cụ: tìm điều luật",
  list_legal_documents: "Công cụ: danh sách văn bản luật",
}

/** A span's name in the reviewer's words; backend event names + mock names. */
export const SPAN_LABEL: Record<string, string> = {
  "onboarding.run": "Kiểm tra hồ sơ",
  "replay.day": "Chấm điểm một ngày giao dịch",
  "replay.window": "Chấm điểm một ngày giao dịch",
  "planner.step": "Lập kế hoạch kiểm tra",
  "llm.call": "Gọi mô hình ngôn ngữ",
  "investigator.run": "Trợ lý AI điều tra",
  "investigator.wording": "AI tóm tắt ghi chú",
  "review.decided": "Người duyệt quyết định",
  "check.run": "Kiểm tra",
  "tool.call": "Công cụ",
  onboarding: "Kiểm tra hồ sơ",
  policy: "Ra kết quả",
  "agent.explainer": "Trợ lý AI viết ghi chú",
  "assistant.chat": "Hội thoại Trợ lý AML",
  "agent.investigator": "Trợ lý AI điều tra",
  "tool.read_checks": "Công cụ: đọc kết quả các bước",
  "tool.transactions": "Công cụ: đọc giao dịch",
  "tool.counterparties": "Công cụ: tra người nhận, người gửi",
  "tool.graph": "Công cụ: lần theo dòng tiền",
  "guard.note": "Kiểm tra số liệu trong ghi chú",
  rule: "Quy tắc",
}

export const spanLabel = (
  name: string,
  attrs?: Record<string, string | number>,
) => {
  if (name === "check.run" && attrs?.check)
    return CHECK_LABEL[String(attrs.check)] ?? String(attrs.check)
  if (name === "tool.call" && attrs?.tool)
    return TOOL_LABEL[String(attrs.tool)] ?? `Công cụ: ${attrs.tool}`
  if (name === "rule" && attrs?.["quy tắc"]) return String(attrs["quy tắc"])
  return SPAN_LABEL[name] ?? name
}

/** An LLM prompt (one agent) in the reviewer's words, and the area it works in. */
export const AGENT_LABEL: Record<string, { name: string; where: string }> = {
  "planner_system/v1": { name: "Lập kế hoạch kiểm tra", where: "Mở tài khoản" },
  "reviewer_explanation/v1": {
    name: "Tóm tắt cho thẩm định viên",
    where: "Mở tài khoản",
  },
  "investigator_system/v2": { name: "Điều tra cảnh báo", where: "Rửa tiền" },
  "assistant_system/v1": { name: "Trả lời câu hỏi", where: "Trợ lý AML" },
  "assistant_title/v1": { name: "Đặt tiêu đề hội thoại", where: "Trợ lý AML" },
  // Earlier assistant prompts, still on the traces recorded before the tool loop.
  "assistant_router/v2": { name: "Chọn công cụ", where: "Trợ lý AML" },
  "assistant_summary/v1": { name: "Tóm tắt câu trả lời", where: "Trợ lý AML" },
  "assistant_input_guardrail/v1": {
    name: "Lọc câu hỏi",
    where: "Trợ lý AML",
  },
}

/** An agent's name; an unknown prompt id shows as it is. */
export const agentName = (promptId: string | null) =>
  promptId ? (AGENT_LABEL[promptId]?.name ?? promptId) : "—"

export const OUTCOME_LABEL: Record<string, string> = {
  GREEN: "Xanh",
  AMBER: "Vàng",
  RED: "Đỏ",
  error: "Lỗi",
  retake: "Chụp lại thẻ",
  blocked: "Bị chặn",
  refused: "Từ chối trả lời",
  fallback: "Dùng bản soạn sẵn",
  ok: "Đạt",
}

export const ATTR_LABEL: Record<string, string> = {
  check: "Kiểm tra",
  tool: "Công cụ",
  status: "Trạng thái",
  outcome: "Kết quả",
  alerts: "Số cảnh báo",
  case_id: "Mã hồ sơ",
  model: "Mô hình",
  reason: "Lý do",
  flag: "Cờ cảnh báo",
  rules: "Quy tắc",
  day: "Ngày",
  card_retakes: "Số lần chụp lại",
  window: "Khung thời gian",
  count: "Số lượng",
  business_date: "Ngày nghiệp vụ",
  cases_opened: "Hồ sơ mở",
  check_error_alerts: "Cảnh báo lỗi",
  score: "Điểm",
  latency_ms: "Thời gian xử lý (ms)",
  model_version: "Phiên bản mô hình",
  cold_start: "Khởi động nguội",
  policy_version: "Phiên bản chính sách",
  decided_by: "Bên quyết định",
}

const STATUS_VALUE_LABEL: Record<string, string> = {
  pass: "Đạt",
  grey: "Cần xem",
  fail: "Không đạt",
  error: "Lỗi",
  ok: "Đạt",
  flag: "Cảnh báo",
}

export const attrLabel = (key: string) => ATTR_LABEL[key] ?? key

export const attrValue = (key: string, val: string | number): string => {
  const s = String(val)
  if (key === "check") return CHECK_LABEL[s] ?? s
  if (key === "tool") return TOOL_LABEL[s] ?? s
  if (key === "outcome") return OUTCOME_LABEL[s] ?? s
  if (key === "status") return STATUS_VALUE_LABEL[s] ?? s
  if (key === "flag") return FLAG_LABEL[s as Flag] ?? s
  return s
}
