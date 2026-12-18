import type {
  AlertAction,
  Flag,
  LogEntry,
  ReviewAction,
  Transaction,
} from "@/api/types"
import { getLocale, localizedRecord, tx } from "@/lib/i18n"

export const FLAG_LABEL: Record<Flag, string> = localizedRecord<Flag>({
  BLACKLISTED: ["On watchlist", "Trong danh sách đen"],
  DUPLICATE_IDENTITY: ["Duplicate identity", "Trùng danh tính"],
  FORGED_DOCUMENT: ["Forged document", "Giấy tờ giả"],
  ID_RULE_VIOLATION: ["Invalid ID number rules", "Sai quy tắc số CCCD"],
  FACE_MISMATCH: ["Face does not match ID", "Khuôn mặt không khớp"],
  SPOOF_SUSPECTED: ["Suspected spoof attempt", "Nghi giả mạo người thật"],
  DEEPFAKE_SUSPECTED: ["Suspected altered video", "Nghi video giả"],
  SUSPICIOUS_ATTEMPTS: ["Unusual retry pattern", "Thử nhiều lần bất thường"],
  RETRY_EXHAUSTED: ["Photo retake limit reached", "Hết lượt chụp lại"],
  OCR_UNCERTAIN: ["Card text unclear", "Đọc thẻ chưa chắc"],
  CHECK_ERROR: ["Check error", "Kiểm tra bị lỗi"],
  CHECK_MISSING: ["Missing check", "Thiếu kiểm tra"],
  DOCUMENT_UNSUPPORTED: [
    "Unsupported document type",
    "Loại giấy tờ chưa được hỗ trợ",
  ],
  DOCUMENT_UNCERTAIN: [
    "Could not confirm document type",
    "Chưa xác định được loại giấy tờ",
  ],
  REVIEW_REQUESTED: ["Manual review requested", "Yêu cầu nhân viên thẩm định"],
})

export const CHECK_LABEL: Record<string, string> = localizedRecord({
  capture_quality: ["Image sharpness", "Độ rõ khung hình"],
  quality_gate: ["Document quality", "Chất lượng giấy tờ"],
  document_type: ["Document type & side", "Loại và mặt giấy tờ"],
  ocr: ["Card text reading", "Đọc chữ trên thẻ"],
  cccd_rules: ["ID number rules", "Quy tắc số CCCD"],
  forgery: ["Document forgery", "Giấy tờ giả"],
  blacklist: ["Watchlist", "Danh sách đen"],
  face_match: ["Face match", "Khớp khuôn mặt"],
  liveness: ["Live person check", "Người thật"],
  deepfake: ["Altered video check", "Video giả"],
  duplicate_face: ["Face on another application", "Khuôn mặt trùng hồ sơ khác"],
  attempt_pattern: ["Retry pattern", "Số lần thử"],
})

export const REVIEW_ACTION: Record<ReviewAction, string> =
  localizedRecord<ReviewAction>({
    approve: ["Approve", "Duyệt"],
    reject: ["Reject", "Từ chối"],
    request_documents: ["Request more documents", "Yêu cầu thêm giấy tờ"],
  })

export const ALERT_ACTION: Record<AlertAction, string> =
  localizedRecord<AlertAction>({
    dismiss: ["Dismiss", "Bỏ qua"],
    watch: ["Watch", "Theo dõi"],
    lock: ["Lock account", "Khoá tài khoản"],
  })

export const CHANNEL: Record<Transaction["channel"], string> = localizedRecord<
  Transaction["channel"]
>({
  transfer: ["Transfer", "Chuyển khoản"],
  qr: ["QR", "QR"],
  card: ["Card", "Thẻ"],
  deposit: ["Deposit", "Nạp tiền"],
  withdrawal: ["Withdrawal", "Rút tiền"],
})

export const ACTOR: Record<LogEntry["actor"], string> = localizedRecord<
  LogEntry["actor"]
>({
  policy: ["Policy", "Chính sách"],
  model: ["Model", "Mô hình"],
  rule: ["Rule", "Quy tắc"],
  agent: ["AI Assistant", "Trợ lý AI"],
  reviewer: ["Reviewer", "Người duyệt"],
  applicant: ["Customer", "Khách hàng"],
  system: ["System", "Hệ thống"],
})

/** The sentence the onboarding explainer appends to its text; the UI strips it (`withoutAiLabel`). */
export const AI_LABEL = "Do AI viết, không có giá trị quyết định"

/** A check's reason code, in plain reviewer language. An unknown code is not shown. */
export const REASON_LABEL: Record<string, string> = localizedRecord({
  FACE_SCORE_IN_GREY_ZONE: [
    "Borderline score — compare photos visually",
    "Điểm sát ngưỡng, nên so ảnh bằng mắt",
  ],
  DEEPFAKE_SCORE_IN_GREY_ZONE: [
    "Borderline score — review the recording",
    "Điểm sát ngưỡng, nên xem lại video",
  ],
  RECAPTURE_SUSPECTED: [
    "May be photographed from a screen or printout",
    "Có thể chụp lại từ màn hình hoặc bản in",
  ],
  FACE_ON_OTHER_ID: [
    "Face already appears on another application",
    "Khuôn mặt đã có trong hồ sơ khác",
  ],
})

/** Tool names emitted as `tool.call` + `attrs.tool`. */
export const TOOL_LABEL: Record<string, string> = localizedRecord({
  window: ["Tool: time window", "Công cụ: khung thời gian"],
  account_summary: ["Tool: account summary", "Công cụ: tóm tắt tài khoản"],
  amount_totals: ["Tool: amount totals", "Công cụ: tổng tiền"],
  related_accounts: ["Tool: related accounts", "Công cụ: tài khoản liên quan"],
  reasons: ["Tool: risk factors", "Công cụ: lý do"],
  read_checks: [
    "Tool: read verification checks",
    "Công cụ: đọc kết quả các bước",
  ],
  // The AML assistant's tools (backend/app/chatbot/registry.py).
  get_aml_summary: ["Tool: alert summary", "Công cụ: tổng quan cảnh báo"],
  get_aml_trends: ["Tool: alert trends", "Công cụ: xu hướng cảnh báo"],
  get_top_flagged_rules: [
    "Tool: most-triggered rules",
    "Công cụ: quy tắc báo nhiều nhất",
  ],
  get_channel_and_currency_breakdown: [
    "Tool: channel & currency breakdown",
    "Công cụ: chia theo kênh và tiền tệ",
  ],
  get_aml_drift_and_network_overview: [
    "Tool: score shift & network overview",
    "Công cụ: độ lệch điểm và mạng lưới",
  ],
  list_aml_rules: ["Tool: list AML rules", "Công cụ: danh sách quy tắc"],
  get_aml_rule_detail: ["Tool: AML rule details", "Công cụ: chi tiết quy tắc"],
  lookup_banking_term: ["Tool: banking glossary", "Công cụ: tra thuật ngữ"],
  get_legal_outline: ["Tool: legal outline", "Công cụ: mục lục văn bản luật"],
  get_legal_article: ["Tool: read legal article", "Công cụ: đọc điều luật"],
  search_legal_articles: [
    "Tool: search legal articles",
    "Công cụ: tìm điều luật",
  ],
  list_legal_documents: [
    "Tool: list legal documents",
    "Công cụ: danh sách văn bản luật",
  ],
})

/** A span's name in plain reviewer language; backend event names + mock names. */
export const SPAN_LABEL: Record<string, string> = localizedRecord({
  "onboarding.run": ["Application verification", "Kiểm tra hồ sơ"],
  "replay.day": ["Daily transaction scoring", "Chấm điểm một ngày giao dịch"],
  "replay.window": [
    "Daily transaction scoring",
    "Chấm điểm một ngày giao dịch",
  ],
  "planner.step": ["Plan verification checks", "Lập kế hoạch kiểm tra"],
  "llm.call": ["AI assistant call", "Gọi mô hình ngôn ngữ"],
  "investigator.run": ["AI alert investigation", "Trợ lý AI điều tra"],
  "investigator.wording": ["AI summary note", "AI tóm tắt ghi chú"],
  "review.decided": ["Reviewer decision", "Người duyệt quyết định"],
  "check.run": ["Verification check", "Kiểm tra"],
  "tool.call": ["Tool call", "Công cụ"],
  onboarding: ["Application verification", "Kiểm tra hồ sơ"],
  policy: ["Policy outcome", "Ra kết quả"],
  "agent.explainer": ["AI summary note", "Trợ lý AI viết ghi chú"],
  "assistant.chat": ["AML Assistant conversation", "Hội thoại Trợ lý AML"],
  "agent.investigator": ["AI alert investigation", "Trợ lý AI điều tra"],
  "tool.read_checks": [
    "Tool: read verification checks",
    "Công cụ: đọc kết quả các bước",
  ],
  "tool.transactions": ["Tool: read transactions", "Công cụ: đọc giao dịch"],
  "tool.counterparties": [
    "Tool: look up senders & recipients",
    "Công cụ: tra người nhận, người gửi",
  ],
  "tool.graph": ["Tool: trace money flow", "Công cụ: lần theo dòng tiền"],
  "guard.note": ["Verify numbers in note", "Kiểm tra số liệu trong ghi chú"],
  rule: ["Rule", "Quy tắc"],
})

export const spanLabel = (
  name: string,
  attrs?: Record<string, string | number>,
) => {
  if (name === "check.run" && attrs?.check)
    return CHECK_LABEL[String(attrs.check)] ?? String(attrs.check)
  if (name === "tool.call" && attrs?.tool)
    return (
      TOOL_LABEL[String(attrs.tool)] ??
      `${tx("Tool", "Công cụ")}: ${attrs.tool}`
    )
  if (name === "rule" && attrs?.["quy tắc"]) return String(attrs["quy tắc"])
  return SPAN_LABEL[name] ?? name
}

/** An AI agent prompt in plain reviewer language, and the area it serves. */
const AGENT_ENTRIES: Record<
  string,
  { name: readonly [string, string]; where: readonly [string, string] }
> = {
  "planner_system/v1": {
    name: ["Check planner", "Lập kế hoạch kiểm tra"],
    where: ["Onboarding", "Mở tài khoản"],
  },
  "reviewer_explanation/v1": {
    name: ["Reviewer summary", "Tóm tắt cho thẩm định viên"],
    where: ["Onboarding", "Mở tài khoản"],
  },
  "investigator_system/v2": {
    name: ["Alert investigator", "Điều tra cảnh báo"],
    where: ["AML", "Rửa tiền"],
  },
  "assistant_system/v1": {
    name: ["Question answering", "Trả lời câu hỏi"],
    where: ["AML Assistant", "Trợ lý AML"],
  },
  "assistant_title/v1": {
    name: ["Conversation naming", "Đặt tiêu đề hội thoại"],
    where: ["AML Assistant", "Trợ lý AML"],
  },
  // Earlier assistant prompts, still on the traces recorded before the tool loop.
  "assistant_router/v2": {
    name: ["Tool selection", "Chọn công cụ"],
    where: ["AML Assistant", "Trợ lý AML"],
  },
  "assistant_summary/v1": {
    name: ["Answer summary", "Tóm tắt câu trả lời"],
    where: ["AML Assistant", "Trợ lý AML"],
  },
  "assistant_input_guardrail/v1": {
    name: ["Question screening", "Lọc câu hỏi"],
    where: ["AML Assistant", "Trợ lý AML"],
  },
}

export const AGENT_LABEL: Record<string, { name: string; where: string }> =
  new Proxy(
    {},
    {
      get(_t, prop) {
        if (typeof prop !== "string") return undefined
        const entry = AGENT_ENTRIES[prop]
        if (!entry) return undefined
        const i = getLocale() === "vi" ? 1 : 0
        return { name: entry.name[i], where: entry.where[i] }
      },
      ownKeys() {
        return Object.keys(AGENT_ENTRIES)
      },
    },
  )

/** An agent's name; an unknown prompt id shows as it is. */
export const agentName = (promptId: string | null) =>
  promptId ? (AGENT_LABEL[promptId]?.name ?? promptId) : "—"

export const OUTCOME_LABEL: Record<string, string> = localizedRecord({
  GREEN: ["Green", "Xanh"],
  AMBER: ["Amber", "Vàng"],
  RED: ["Red", "Đỏ"],
  error: ["Error", "Lỗi"],
  retake: ["Retake ID photo", "Chụp lại thẻ"],
  blocked: ["Blocked", "Bị chặn"],
  refused: ["Declined to answer", "Từ chối trả lời"],
  fallback: ["Standard template used", "Dùng bản soạn sẵn"],
  ok: ["Passed", "Đạt"],
})

export const ATTR_LABEL: Record<string, string> = localizedRecord({
  check: ["Check", "Kiểm tra"],
  tool: ["Tool", "Công cụ"],
  status: ["Status", "Trạng thái"],
  outcome: ["Outcome", "Kết quả"],
  alerts: ["Alerts", "Số cảnh báo"],
  case_id: ["Case ID", "Mã hồ sơ"],
  model: ["Model", "Mô hình"],
  reason: ["Reason", "Lý do"],
  flag: ["Flag", "Cờ cảnh báo"],
  rules: ["Rules", "Quy tắc"],
  day: ["Date", "Ngày"],
  card_retakes: ["Card retakes", "Số lần chụp lại"],
  window: ["Time window", "Khung thời gian"],
  count: ["Count", "Số lượng"],
  business_date: ["Business date", "Ngày nghiệp vụ"],
  cases_opened: ["Cases opened", "Hồ sơ mở"],
  check_error_alerts: ["Error alerts", "Cảnh báo lỗi"],
  score: ["Score", "Điểm"],
  latency_ms: ["Duration (ms)", "Thời gian xử lý (ms)"],
  model_version: ["Model version", "Phiên bản mô hình"],
  cold_start: ["First run after startup", "Lần chạy đầu sau khởi động"],
  policy_version: ["Policy version", "Phiên bản chính sách"],
  decided_by: ["Decided by", "Bên quyết định"],
})

const STATUS_VALUE_LABEL: Record<string, string> = localizedRecord({
  pass: ["Passed", "Đạt"],
  grey: ["Needs review", "Cần xem"],
  fail: ["Failed", "Không đạt"],
  error: ["Error", "Lỗi"],
  ok: ["Passed", "Đạt"],
  flag: ["Flagged", "Cảnh báo"],
})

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
