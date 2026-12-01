// Pure helpers for AML Reviewer Copilot: session_id storage, safe Markdown parsing,
// and structured table cell formatting. Kept separate from React so bun test verifies them.

export const COPILOT_SESSION_KEY = "aml_copilot_session_id"

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

function defaultStorage(): StorageLike | null {
  try {
    return typeof sessionStorage !== "undefined" ? sessionStorage : null
  } catch {
    return null
  }
}

export function getOrCreateCopilotSessionId(
  storage: StorageLike | null = defaultStorage(),
  makeId: () => string = () => crypto.randomUUID(),
): string {
  const existing = storage?.getItem(COPILOT_SESSION_KEY)?.trim()
  if (existing) return existing
  const created = makeId()
  storage?.setItem(COPILOT_SESSION_KEY, created)
  return created
}

export function resetCopilotSessionId(
  storage: StorageLike | null = defaultStorage(),
  makeId: () => string = () => crypto.randomUUID(),
): string {
  const created = makeId()
  storage?.setItem(COPILOT_SESSION_KEY, created)
  return created
}

export function clearCopilotSession(
  storage: StorageLike | null = defaultStorage(),
): void {
  storage?.removeItem(COPILOT_SESSION_KEY)
}

export type InlineToken =
  | { kind: "text"; value: string }
  | { kind: "bold"; value: string }
  | { kind: "code"; value: string }
  | { kind: "italic"; value: string }

/** Parse inline bold (**x**), code (`x`) and italic (*x*) without HTML injection. */
export function parseInlineTokens(line: string): InlineToken[] {
  const tokens: InlineToken[] = []
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g
  let last = 0
  for (const match of line.matchAll(re)) {
    const idx = match.index ?? 0
    if (idx > last) {
      tokens.push({ kind: "text", value: line.slice(last, idx) })
    }
    const raw = match[0]
    if (raw.startsWith("**") && raw.endsWith("**")) {
      tokens.push({ kind: "bold", value: raw.slice(2, -2) })
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push({ kind: "code", value: raw.slice(1, -1) })
    } else if (raw.startsWith("*") && raw.endsWith("*")) {
      tokens.push({ kind: "italic", value: raw.slice(1, -1) })
    }
    last = idx + raw.length
  }
  if (last < line.length) {
    tokens.push({ kind: "text", value: line.slice(last) })
  }
  return tokens.length > 0 ? tokens : [{ kind: "text", value: line }]
}

export type MarkdownBlock =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "paragraph"; text: string }

/** Parse simple Markdown (headings, bullet/numbered lists, paragraphs) safely into blocks. */
export function parseMarkdownBlocks(markdown: string): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = []
  const lines = markdown.replace(/\r\n/g, "\n").split("\n")
  let listItems: string[] = []
  let paraLines: string[] = []

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ kind: "list", items: listItems })
      listItems = []
    }
  }
  const flushPara = () => {
    if (paraLines.length > 0) {
      blocks.push({ kind: "paragraph", text: paraLines.join(" ") })
      paraLines = []
    }
  }

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) {
      flushList()
      flushPara()
      continue
    }
    const heading = line.match(/^(#{1,3})\s+(.*)$/)
    if (heading) {
      flushList()
      flushPara()
      const level = Math.min(heading[1].length, 3) as 1 | 2 | 3
      blocks.push({ kind: "heading", level, text: heading[2].trim() })
      continue
    }
    const bullet = line.match(/^(?:[-*]|\d+\.)\s+(.*)$/)
    if (bullet) {
      flushPara()
      listItems.push(bullet[1].trim())
      continue
    }
    flushList()
    paraLines.push(line)
  }
  flushList()
  flushPara()
  return blocks
}

export function formatTableCell(
  value: string | number | boolean | null | undefined,
): string {
  if (value === null || value === undefined || value === "") return "–"
  if (typeof value === "boolean") return value ? "Có" : "Không"
  if (typeof value === "number") return value.toLocaleString("vi-VN")
  return String(value)
}

export type ToolCategory = "analytics" | "knowledge" | "other"

export interface ToolDescriptor {
  title: string
  purpose: string
  category: ToolCategory
}

const TOOL_CATALOG: Record<string, ToolDescriptor> = {
  get_aml_summary: {
    title: "Tổng hợp cảnh báo & khối lượng AML",
    purpose:
      "Đọc tổng số giao dịch giám sát, số cảnh báo, tỷ lệ cảnh báo, tổng tiền nguyên tệ kèm ước tính USD (fx_v1) và tiến độ thẩm định HITL.",
    category: "analytics",
  },
  get_aml_trends: {
    title: "Phân tích xu hướng theo thời gian",
    purpose:
      "So sánh chuỗi biến động số cảnh báo, mức tăng/giảm so với ngày trước theo ngày, kênh thanh toán, luật tốc độ hoặc loại tiền tệ.",
    category: "analytics",
  },
  get_top_flagged_rules: {
    title: "Xếp hạng quy chuẩn & lý do nổi bật",
    purpose:
      "Thống kê các luật tốc độ và mã lý do SHAP xuất hiện nhiều nhất cùng điểm rủi ro trung bình trong khoảng ngày yêu cầu.",
    category: "analytics",
  },
  get_channel_and_currency_breakdown: {
    title: "Phân bổ kênh thanh toán & nguyên tệ",
    purpose:
      "Phân rã giao dịch bị gắn cờ theo 7 kênh thanh toán (ACH, Wire, Bitcoin...) và 15 nguyên tệ kèm tỷ trọng giao dịch xuyên tiền tệ.",
    category: "analytics",
  },
  get_aml_drift_and_network_overview: {
    title: "Giám sát trôi mô hình (PSI) & cụm mạng lưới",
    purpose:
      "Kiểm tra chỉ số trôi phân phối mô hình (PSI > 0.2) theo ngày và tổng quan các cụm tài khoản đang có cảnh báo mở.",
    category: "analytics",
  },
  list_aml_rules: {
    title: "Liệt kê danh mục quy chuẩn AML",
    purpose:
      "Đọc danh mục 33 quy chuẩn AML thật trong mã nguồn theo nhóm (policy, velocity, drift, network, model_reason).",
    category: "knowledge",
  },
  get_aml_rule_detail: {
    title: "Tra cứu chi tiết quy chuẩn & ngưỡng",
    purpose:
      "Đọc công thức, ngưỡng kích hoạt thực tế từ mã nguồn hệ thống và hướng dẫn thẩm định viên (không tự khóa tài khoản).",
    category: "knowledge",
  },
  lookup_banking_term: {
    title: "Tra cứu từ điển nghiệp vụ & pháp lý AML",
    purpose:
      "Tra cứu định nghĩa thuật ngữ ngân hàng/AML chuẩn hóa, liên hệ trong hệ thống và trích dẫn văn bản pháp lý liên quan.",
    category: "knowledge",
  },
  get_legal_article: {
    title: "Đọc nguyên văn điều khoản pháp lý",
    purpose:
      "Truy xuất nguyên văn điều, khoản hoặc điểm của văn bản pháp luật phòng chống rửa tiền Việt Nam cùng hiệu lực áp dụng.",
    category: "knowledge",
  },
  search_legal_articles: {
    title: "Tìm kiếm điều khoản trong kho luật AML",
    purpose:
      "Tìm các điều, khoản phù hợp theo từ khóa hoặc cụm từ trong kho văn bản pháp quy PCRT (Luật 14/2022/QH15, Nghị định, Thông tư).",
    category: "knowledge",
  },
  list_legal_documents: {
    title: "Liệt kê văn bản pháp lý PCRT trong CSDL",
    purpose:
      "Hiển thị danh mục các văn bản luật, nghị định, thông tư PCRT hiện có trong cơ sở dữ liệu kèm tình trạng hiệu lực và nguồn gốc.",
    category: "knowledge",
  },
  search_banking_web: {
    title: "Tra cứu kiến thức ngân hàng trên Internet",
    purpose:
      "Tìm kiếm thông tin nghiệp vụ ngân hàng và tài chính công khai từ Internet khi kho dữ liệu nội bộ chưa có.",
    category: "knowledge",
  },
}

/** Human-readable Vietnamese title and purpose explaining what each AML tool does. */
export function describeCopilotTool(name: string): ToolDescriptor {
  return (
    TOOL_CATALOG[name] ?? {
      title: name,
      purpose: "Truy vấn dữ liệu chỉ đọc từ công cụ AML đã cấp phép.",
      category: "other",
    }
  )
}

export interface ToolStatusMeta {
  label: string
  tone: "ok" | "empty" | "not_found" | "error"
}

export function describeToolStatus(
  status: "ok" | "empty" | "not_found" | "error",
): ToolStatusMeta {
  if (status === "ok") return { label: "Hoàn tất", tone: "ok" }
  if (status === "empty") return { label: "Không có dữ liệu", tone: "empty" }
  if (status === "not_found")
    return { label: "Không tìm thấy", tone: "not_found" }
  return { label: "Lỗi công cụ", tone: "error" }
}

/** Format latency concisely in ms (<1s) or Vietnamese decimal seconds (>=1s). */
export function formatDuration(ms: number): string {
  const safe = Math.max(0, Math.round(ms))
  if (safe < 1000) return `${safe} ms`
  return `${(Math.round(safe / 100) / 10).toFixed(1).replace(".", ",")}s`
}

export interface ThinkingStage {
  id: string
  title: string
  detail: string
}

/** Resolve a clickable URL for a citation, including deep-links to `/aml-rules#<rule_id>`. */
export function resolveCitationHref(
  citation: {
    source_type: string
    source_id: string
    reference: string
  },
  apiBase = "",
): string | null {
  if (citation.source_type === "aml_rule") {
    const base = `${apiBase.replace(/\/+$/, "")}/aml-rules`
    const ruleId = citation.source_id.trim()
    if (ruleId && !ruleId.includes("[") && !ruleId.includes(" ")) {
      return `${base}#${encodeURIComponent(ruleId)}`
    }
    return base
  }
  if (
    (citation.source_type === "banking_glossary" ||
      citation.source_type === "legal_document") &&
    citation.reference.startsWith("https://")
  ) {
    return citation.reference
  }
  return null
}

/** Honest pipeline stages displayed inside the live Thinking disclosure while waiting for HTTP response. */
export const THINKING_STAGES: readonly ThinkingStage[] = [
  {
    id: "router",
    title: "Phân tích yêu cầu & chọn công cụ",
    detail:
      "Xác định ý định câu hỏi, khoảng thời gian và các công cụ tra cứu phù hợp.",
  },
  {
    id: "tools",
    title: "Thực thi công cụ tra cứu dữ liệu",
    detail:
      "Đọc số liệu xác định, quy chuẩn ngưỡng từ mã nguồn, kho luật và từ điển nghiệp vụ.",
  },
  {
    id: "present",
    title: "Tổng hợp câu trả lời & nguồn trích dẫn",
    detail:
      "Tạo bản tóm tắt, bảng dữ liệu và liên kết nguồn tham chiếu trực tiếp.",
  },
]
