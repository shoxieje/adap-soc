// Pure helpers for the reviewer copilot: recursive safe Markdown parsing, format-aware
// cell formatting, tool/rule labels, scope summaries, and citation links. Kept apart from React for bun test.

import type { ChatDataScope } from "@/client"

export type InlineNode =
  | { kind: "text"; value: string }
  | { kind: "code"; value: string }
  | { kind: "bold"; children: InlineNode[] }
  | { kind: "italic"; children: InlineNode[] }

/** Parse inline `code`, **bold**, and *italic* recursively without HTML injection. */
export function parseInlineNodes(line: string): InlineNode[] {
  const nodes: InlineNode[] = []
  let i = 0
  let plainStart = 0

  const flushPlain = (end: number) => {
    if (end > plainStart) {
      nodes.push({ kind: "text", value: line.slice(plainStart, end) })
    }
  }

  while (i < line.length) {
    if (line[i] === "`") {
      const close = line.indexOf("`", i + 1)
      if (close > i + 1) {
        flushPlain(i)
        nodes.push({ kind: "code", value: line.slice(i + 1, close) })
        i = close + 1
        plainStart = i
        continue
      }
    }

    if (line.startsWith("**", i)) {
      const close = findClosingMarker(line, "**", i + 2)
      if (close > i + 2) {
        flushPlain(i)
        nodes.push({
          kind: "bold",
          children: parseInlineNodes(line.slice(i + 2, close)),
        })
        i = close + 2
        plainStart = i
        continue
      }
    }

    if (line[i] === "*" && !line.startsWith("**", i)) {
      const close = findClosingSingleStar(line, i + 1)
      if (close > i + 1) {
        flushPlain(i)
        nodes.push({
          kind: "italic",
          children: parseInlineNodes(line.slice(i + 1, close)),
        })
        i = close + 1
        plainStart = i
        continue
      }
    }

    i += 1
  }

  flushPlain(line.length)
  return nodes.length > 0 ? nodes : [{ kind: "text", value: line }]
}

function findClosingMarker(line: string, marker: string, from: number): number {
  let i = from
  while (i <= line.length - marker.length) {
    if (line[i] === "`") {
      const codeClose = line.indexOf("`", i + 1)
      if (codeClose !== -1) {
        i = codeClose + 1
        continue
      }
    }
    if (line.startsWith(marker, i)) {
      return i
    }
    i += 1
  }
  return -1
}

function findClosingSingleStar(line: string, from: number): number {
  let i = from
  while (i < line.length) {
    if (line[i] === "`") {
      const codeClose = line.indexOf("`", i + 1)
      if (codeClose !== -1) {
        i = codeClose + 1
        continue
      }
    }
    if (line.startsWith("**", i)) {
      const boldClose = findClosingMarker(line, "**", i + 2)
      if (boldClose !== -1) {
        i = boldClose + 2
        continue
      }
    }
    if (line[i] === "*") {
      return i
    }
    i += 1
  }
  return -1
}

export interface MarkdownListItem {
  text: string
  level: number
}

export type MarkdownBlock =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "list"; ordered: boolean; items: MarkdownListItem[] }
  | { kind: "paragraph"; text: string }

/** Parse headings, ordered/nested bullet lists, and paragraphs safely into blocks. */
export function parseMarkdownBlocks(markdown: string): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = []
  const lines = markdown.replace(/\r\n/g, "\n").split("\n")
  let listItems: MarkdownListItem[] = []
  let listOrdered = false
  let paraLines: string[] = []

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ kind: "list", ordered: listOrdered, items: listItems })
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
    const trimmed = rawLine.trim()
    if (!trimmed) {
      flushList()
      flushPara()
      continue
    }
    const heading = trimmed.match(/^(#{1,3})\s+(.*)$/)
    if (heading) {
      flushList()
      flushPara()
      const level = Math.min(heading[1].length, 3) as 1 | 2 | 3
      blocks.push({ kind: "heading", level, text: heading[2].trim() })
      continue
    }
    const listMatch = rawLine.match(/^(\s*)(?:([-*])|(\d+)\.)\s+(.*)$/)
    if (listMatch) {
      flushPara()
      const ordered = Boolean(listMatch[3])
      if (listItems.length > 0 && listOrdered !== ordered) {
        flushList()
      }
      listOrdered = ordered
      const indent = listMatch[1].replace(/\t/g, "  ").length
      const level = Math.min(Math.floor(indent / 2), 2)
      listItems.push({ text: listMatch[4].trim(), level })
      continue
    }
    flushList()
    paraLines.push(trimmed)
  }
  flushList()
  flushPara()
  return blocks
}

export type CellFormat =
  | "text"
  | "int"
  | "decimal"
  | "pct"
  | "usd"
  | "score"
  | "bool"
  | "code"
  | "date"

function parseNumeric(value: string | number): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null
  const trimmed = value.trim().replace(/%$/, "")
  const ungrouped = /^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(trimmed)
    ? trimmed.replace(/,/g, "")
    : trimmed
  if (!/^[+-]?\d+(?:\.\d+)?$/.test(ungrouped)) return null
  const num = Number(ungrouped)
  return Number.isFinite(num) ? num : null
}

/** Format a cell or KPI value consistently in Vietnamese locale according to its declared format. */
export function formatCellValue(
  value: string | number | boolean | null | undefined,
  format: CellFormat = "text",
): string {
  if (value === null || value === undefined || value === "") return "–"
  if (format === "bool" || typeof value === "boolean") {
    if (typeof value === "boolean") return value ? "Có" : "Không"
    return value === "Có" || value === "true" ? "Có" : "Không"
  }
  if (
    format === "int" ||
    format === "usd" ||
    format === "decimal" ||
    format === "pct" ||
    format === "score"
  ) {
    const num = parseNumeric(value)
    if (num !== null) {
      if (format === "int") {
        return num.toLocaleString("vi-VN", { maximumFractionDigits: 0 })
      }
      if (format === "usd") {
        return `${num.toLocaleString("vi-VN", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })} USD`
      }
      if (format === "pct") {
        return `${num.toLocaleString("vi-VN", { maximumFractionDigits: 4 })}%`
      }
      if (format === "score") {
        return num.toLocaleString("vi-VN", { maximumFractionDigits: 4 })
      }
      return num.toLocaleString("vi-VN", { maximumFractionDigits: 4 })
    }
  }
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
    title: "Liệt kê văn bản pháp lý PCRT",
    purpose:
      "Hiển thị danh mục các văn bản luật, nghị định, thông tư PCRT trong kho luật kèm tình trạng hiệu lực và nguồn gốc.",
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

/** A citation's link: a rule opens `/rules#<rule_id>`, analytics opens its staff screen,
 * and a legal/glossary/external reference opens its `https://` address. */
export function resolveCitationHref(citation: {
  source_type: string
  source_id: string
  reference: string
}): string | null {
  if (citation.source_type === "aml_rule") {
    const ruleId = citation.source_id.trim()
    return /^[A-Za-z0-9_]+$/.test(ruleId)
      ? `/rules#${encodeURIComponent(ruleId)}`
      : "/rules"
  }
  if (citation.source_type === "db_analytics") {
    const sid = citation.source_id
    if (sid.startsWith("get_top_flagged_rules")) return "/rules"
    if (sid.startsWith("get_aml_drift")) return "/model"
    return "/network"
  }
  if (
    (citation.source_type === "banking_glossary" ||
      citation.source_type === "legal_document" ||
      citation.source_type === "external_reference") &&
    citation.reference.startsWith("https://")
  ) {
    return citation.reference
  }
  return null
}

export const RULE_CATEGORY_LABEL: Record<string, string> = {
  policy: "Chính sách và ngưỡng",
  velocity: "Luật tốc độ",
  drift: "Độ trôi mô hình",
  network: "Mạng lưới",
  model_reason: "Lý do của mô hình",
}

export const RULE_ROLE_LABEL: Record<string, string> = {
  alert_trigger: "Mở cảnh báo",
  error_flag: "Cờ lỗi kiểm tra",
  feature_and_evidence: "Đặc trưng và bằng chứng",
  monitoring_flag: "Cờ giám sát",
  network_grouping: "Gom cụm mạng lưới",
  shap_reason_code: "Lý do SHAP",
}

export const RULE_PARAM_LABEL: Record<string, string> = {
  threshold: "Ngưỡng kích hoạt",
  c1_threshold: "Ngưỡng C1",
  model_version: "Phiên bản mô hình",
  model_sha256: "Mã băm mô hình",
  comparison: "Điều kiện so sánh",
  window: "Khung thời gian",
  window_hours: "Khung thời gian (giờ)",
  min_share: "Tỷ lệ tối thiểu",
  min_counterparties: "Số đối tác tối thiểu",
  self_transfer_excluded: "Loại trừ tự chuyển",
  RAPID_FAN_OUT_MIN: "Số tài khoản nhận tối thiểu",
  RAPID_FAN_IN_MIN: "Số tài khoản gửi tối thiểu",
  BURST_OUT_MIN: "Số giao dịch gửi tối thiểu",
  PASS_THROUGH_TENTHS: "Khoảng tỷ lệ (phần mười)",
  ratio_range_pct: "Khoảng tỷ lệ (%)",
  PSI_FLAG_THRESHOLD: "Ngưỡng cảnh báo PSI",
  HUB: "Ngưỡng loại trừ hub",
  fx_version: "Bảng tỷ giá",
  flag: "Mã cờ",
}

export function formatScopeSummary(
  scope: ChatDataScope | null | undefined,
): string | null {
  if (!scope) return null
  const parts: string[] = []
  if (scope.start_date && scope.end_date) {
    const window =
      scope.start_date === scope.end_date
        ? scope.start_date
        : `${scope.start_date} – ${scope.end_date}`
    const cal =
      scope.calendar_mode === "file"
        ? "lịch file"
        : scope.calendar_mode === "business"
          ? "lịch nghiệp vụ"
          : null
    parts.push(cal ? `${window} (${cal})` : window)
  } else if (scope.available_start_date && scope.available_end_date) {
    parts.push(
      `Dữ liệu sẵn có: ${scope.available_start_date} – ${scope.available_end_date}`,
    )
  }
  if (scope.fx_version) {
    parts.push(`USD ước tính (${scope.fx_version})`)
  }
  if (scope.is_mock) {
    parts.push("Dữ liệu mô phỏng")
  }
  return parts.length > 0 ? parts.join(" · ") : null
}

const TOOL_STEP_VERB: Record<string, string> = {
  get_aml_summary: "Đã tổng hợp cảnh báo AML",
  get_aml_trends: "Đã xem xu hướng cảnh báo",
  get_top_flagged_rules: "Đã xếp hạng quy chuẩn nổi bật",
  get_channel_and_currency_breakdown: "Đã phân tích kênh và nguyên tệ",
  get_aml_drift_and_network_overview: "Đã kiểm tra độ trôi và mạng lưới",
  list_aml_rules: "Đã xem danh mục quy chuẩn",
  get_aml_rule_detail: "Đã tra quy chuẩn",
  lookup_banking_term: "Đã tra từ điển nghiệp vụ",
  get_legal_article: "Đã đọc điều khoản pháp lý",
  search_legal_articles: "Đã tìm điều khoản pháp lý",
  list_legal_documents: "Đã xem danh mục văn bản pháp lý",
}

const GROUP_BY_LABEL: Record<string, string> = {
  day: "theo ngày",
  payment_format: "theo kênh thanh toán",
  currency: "theo tiền tệ",
  velocity_rule: "theo luật tốc độ",
}

const BREAKDOWN_BY_LABEL: Record<string, string> = {
  payment_format: "kênh thanh toán",
  currency: "tiền tệ",
}

const REVIEW_STATUS_LABEL: Record<string, string> = {
  open: "đang mở",
  in_review: "đang thẩm định",
  decided: "đã quyết định",
}

const DOC_LABEL: Record<string, string> = {
  LPCRT_2022: "Luật PCRT 2022",
  TT27_2025: "Thông tư 27/2025",
  QD11_2023: "Quyết định 11/2023",
}

const formatIsoDay = (iso: string) =>
  `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`

function humanizeArgsSummary(raw: string | null | undefined): string {
  if (!raw) return ""
  const out: string[] = []
  for (const part of raw.split(" · ")) {
    const token = part.trim()
    if (!token) continue
    const rangeMatch = token.match(
      /^(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?(?:\s+\((?:file|business)\))?$/,
    )
    if (rangeMatch) {
      const start = formatIsoDay(rangeMatch[1])
      const end = rangeMatch[2] ? formatIsoDay(rangeMatch[2]) : null
      out.push(end && end !== start ? `${start} – ${end}` : start)
      continue
    }
    const eqIdx = token.indexOf("=")
    if (eqIdx === -1) {
      out.push(token)
      continue
    }
    const key = token.slice(0, eqIdx)
    const val = token.slice(eqIdx + 1)
    if (key === "top" || (key === "rule" && val === "unknown")) continue
    if (key === "group_by") {
      out.push(GROUP_BY_LABEL[val] ?? val)
    } else if (key === "breakdown_by") {
      if (BREAKDOWN_BY_LABEL[val]) out.push(BREAKDOWN_BY_LABEL[val])
    } else if (key === "review_status") {
      out.push(REVIEW_STATUS_LABEL[val] ?? val)
    } else if (key === "category") {
      out.push(RULE_CATEGORY_LABEL[val] ?? val)
    } else if (key === "doc") {
      out.push(DOC_LABEL[val] ?? val)
    } else if (key === "term") {
      out.push(val.replace(/_/g, " "))
    } else {
      out.push(val)
    }
  }
  return out.join(" · ")
}

export interface ToolStepCopy {
  verb: string
  object: string
}

/** Human-readable one-line copy for a tool execution step (no raw snake_case names or key= prefixes). */
export function describeToolStep(call: {
  name: string
  status: string
  args_summary?: string | null
}): ToolStepCopy {
  const verb = TOOL_STEP_VERB[call.name] ?? "Đã tra cứu dữ liệu"
  const parts: string[] = []
  const humanArgs = humanizeArgsSummary(call.args_summary)
  if (humanArgs) parts.push(humanArgs)
  if (call.status === "empty") parts.push("không có dữ liệu")
  else if (call.status === "not_found") parts.push("không tìm thấy")
  else if (call.status === "error") parts.push("không thành công")
  return { verb, object: parts.join(" · ") }
}

export type InternalRoute = "/rules" | "/network" | "/model"

export interface SourceDisplay {
  title: string
  subtitle: string
  href: string | null
  external: boolean
  siteHost: string | null
  internalTo?: InternalRoute
  internalHash?: string
}

const INTERNAL_SUBTITLE: Record<InternalRoute, string> = {
  "/rules": "Agentic KYC/AML · Quy chuẩn AML",
  "/network": "Agentic KYC/AML · Rửa tiền",
  "/model": "Agentic KYC/AML · Mô hình",
}

/** User-facing source entry: always resolves to either our website or an external website. */
export function formatSourceDisplay(citation: {
  source_type: string
  source_id: string
  label: string
  reference: string
}): SourceDisplay {
  const href = resolveCitationHref(citation)
  if (href?.startsWith("https://")) {
    let host: string | null = null
    try {
      host = new URL(href).hostname
    } catch {
      host = null
    }
    return {
      title: citation.label,
      subtitle: host ?? href,
      href,
      external: true,
      siteHost: host,
    }
  }

  let internalTo: InternalRoute = "/network"
  let internalHash: string | undefined
  if (href?.startsWith("/rules")) {
    internalTo = "/rules"
    if (href.startsWith("/rules#")) {
      internalHash = decodeURIComponent(href.slice("/rules#".length))
    }
  } else if (href === "/model") {
    internalTo = "/model"
  }

  const subtitle =
    citation.source_type === "aml_rule" &&
    /^[A-Za-z0-9_]+$/.test(citation.source_id)
      ? `${INTERNAL_SUBTITLE[internalTo]} · ${citation.source_id}`
      : INTERNAL_SUBTITLE[internalTo]

  return {
    title: citation.label,
    subtitle,
    href,
    external: false,
    siteHost: null,
    internalTo,
    internalHash,
  }
}
