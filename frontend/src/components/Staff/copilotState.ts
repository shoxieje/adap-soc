// Pure helpers for the reviewer copilot: safe Markdown parsing and URL validation,
// format-aware cell formatting, context & suggestion builders, tool step formatting,
// scope summaries, rule labels (shared with /rules), and citation formatting.

import type {
  ChatCitation,
  ChatDataScope,
  ChatToolCall,
  CopilotContext,
} from "@/client"

// ------------------------------------------------------------------ URL safety

interface SafeHref {
  href: string
  external: boolean
}

function hasControlChar(value: string): boolean {
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i)
    if (code <= 0x1f || code === 0x7f) return true
  }
  return false
}

interface OriginConstructor {
  from: (value: string) => { isSameOrigin: (other: unknown) => boolean }
}

function isSameOriginUrl(url: URL, currentOrigin: string): boolean {
  try {
    const originApi = (globalThis as { Origin?: OriginConstructor }).Origin
    if (originApi?.from) {
      return originApi
        .from(url.href)
        .isSameOrigin(originApi.from(currentOrigin))
    }
    const base = new URL(currentOrigin)
    return (
      url.origin !== "null" &&
      base.origin !== "null" &&
      url.origin === base.origin
    )
  } catch {
    return false
  }
}

/**
 * Validate a link target for Markdown and tool references.
 * Allows only `https:` external links and same-origin paths/anchors; rejects
 * `javascript:`, `data:`, `http:` (cross-origin), protocol-relative `//`, and control chars.
 */
export function sanitizeMarkdownHref(
  rawUrl: string | null | undefined,
  currentOrigin?: string,
): SafeHref | null {
  if (!rawUrl) return null
  const trimmed = rawUrl.trim()
  if (!trimmed || hasControlChar(trimmed)) return null
  if (trimmed.startsWith("//")) return null

  if (trimmed.startsWith("#")) {
    return trimmed.length > 1 ? { href: trimmed, external: false } : null
  }
  if (trimmed.startsWith("/")) {
    return { href: trimmed, external: false }
  }

  let parsed: URL
  try {
    parsed = new URL(trimmed)
  } catch {
    return null
  }

  if (currentOrigin && isSameOriginUrl(parsed, currentOrigin)) {
    return {
      href: `${parsed.pathname}${parsed.search}${parsed.hash}` || "/",
      external: false,
    }
  }

  if (parsed.protocol === "https:" && parsed.hostname) {
    return { href: parsed.href, external: true }
  }

  return null
}

// ------------------------------------------------------------------ safe Markdown

export type InlineNode =
  | { kind: "text"; value: string }
  | { kind: "code"; value: string }
  | { kind: "bold"; children: InlineNode[] }
  | { kind: "italic"; children: InlineNode[] }
  | { kind: "link"; href: string; external: boolean; children: InlineNode[] }

/** Parse inline `code`, `[label](url)`, `**bold**`, and `*italic*` without HTML injection. */
export function parseInlineNodes(
  line: string,
  currentOrigin?: string,
): InlineNode[] {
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

    if (line[i] === "[") {
      const parsedLink = readMarkdownLink(line, i)
      if (parsedLink) {
        flushPlain(i)
        const children = parseInlineNodes(parsedLink.label, currentOrigin)
        const safe = sanitizeMarkdownHref(parsedLink.url, currentOrigin)
        if (safe) {
          nodes.push({
            kind: "link",
            href: safe.href,
            external: safe.external,
            children,
          })
        } else {
          nodes.push(...children)
        }
        i = parsedLink.nextIndex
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
          children: parseInlineNodes(line.slice(i + 2, close), currentOrigin),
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
          children: parseInlineNodes(line.slice(i + 1, close), currentOrigin),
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

function readMarkdownLink(
  line: string,
  start: number,
): { label: string; url: string; nextIndex: number } | null {
  let i = start + 1
  let bracketDepth = 1
  while (i < line.length && bracketDepth > 0) {
    if (line[i] === "`") {
      const codeClose = line.indexOf("`", i + 1)
      if (codeClose !== -1) {
        i = codeClose + 1
        continue
      }
    }
    if (line[i] === "[") bracketDepth += 1
    else if (line[i] === "]") bracketDepth -= 1
    i += 1
  }
  if (bracketDepth !== 0) return null
  const labelEnd = i - 1
  if (labelEnd <= start + 1 || line[labelEnd + 1] !== "(") return null

  let j = labelEnd + 2
  let parenDepth = 1
  while (j < line.length && parenDepth > 0) {
    if (line[j] === "(") parenDepth += 1
    else if (line[j] === ")") parenDepth -= 1
    j += 1
  }
  if (parenDepth !== 0) return null

  const label = line.slice(start + 1, labelEnd)
  const url = line.slice(labelEnd + 2, j - 1)
  return { label, url, nextIndex: j }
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

interface MarkdownListItem {
  text: string
  level: number
}

type MarkdownBlock =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "list"; ordered: boolean; items: MarkdownListItem[] }
  | { kind: "blockquote"; lines: string[] }
  | { kind: "code"; language: string; code: string }
  | { kind: "paragraph"; text: string }

/** Parse headings, ordered/nested lists, blockquotes, fenced code, and paragraphs safely. */
export function parseMarkdownBlocks(markdown: string): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = []
  const lines = markdown.replace(/\r\n/g, "\n").split("\n")
  let listItems: MarkdownListItem[] = []
  let listOrdered = false
  let quoteLines: string[] = []
  let paraLines: string[] = []
  let inFence = false
  let fenceLang = ""
  let fenceLines: string[] = []

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ kind: "list", ordered: listOrdered, items: listItems })
      listItems = []
    }
  }
  const flushQuote = () => {
    if (quoteLines.length > 0) {
      blocks.push({ kind: "blockquote", lines: quoteLines })
      quoteLines = []
    }
  }
  const flushPara = () => {
    if (paraLines.length > 0) {
      blocks.push({ kind: "paragraph", text: paraLines.join(" ") })
      paraLines = []
    }
  }
  const flushAll = () => {
    flushList()
    flushQuote()
    flushPara()
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()

    if (inFence) {
      if (trimmed.startsWith("```")) {
        blocks.push({
          kind: "code",
          language: fenceLang,
          code: fenceLines.join("\n"),
        })
        inFence = false
        fenceLang = ""
        fenceLines = []
      } else {
        fenceLines.push(rawLine)
      }
      continue
    }

    const fenceOpen = trimmed.match(/^```([A-Za-z0-9_-]*)\s*$/)
    if (fenceOpen) {
      flushAll()
      inFence = true
      fenceLang = fenceOpen[1] ?? ""
      fenceLines = []
      continue
    }

    if (!trimmed) {
      flushAll()
      continue
    }

    const heading = trimmed.match(/^(#{1,6})\s+(.*)$/)
    if (heading) {
      flushAll()
      const level = Math.min(heading[1].length, 3) as 1 | 2 | 3
      blocks.push({ kind: "heading", level, text: heading[2].trim() })
      continue
    }

    const quote = trimmed.match(/^>\s?(.*)$/)
    if (quote) {
      flushList()
      flushPara()
      quoteLines.push(quote[1].trim())
      continue
    }

    const listMatch = rawLine.match(/^(\s*)(?:([-*])|(\d+)\.)\s+(.*)$/)
    if (listMatch) {
      flushQuote()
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
    flushQuote()
    paraLines.push(trimmed)
  }

  if (inFence) {
    blocks.push({
      kind: "code",
      language: fenceLang,
      code: fenceLines.join("\n"),
    })
  }
  flushAll()
  return blocks
}

// ------------------------------------------------------------------ formatting

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/

/** Format an ISO `YYYY-MM-DD` date into Vietnamese `dd/mm/yyyy`. */
export function formatIsoDay(iso: string): string {
  const m = iso.match(ISO_DATE)
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso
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
  if (format === "date" && typeof value === "string") {
    return formatIsoDay(value)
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
      return num.toLocaleString("vi-VN", { maximumFractionDigits: 4 })
    }
  }
  if (typeof value === "number") return value.toLocaleString("vi-VN")
  return String(value)
}

/** Format latency concisely in ms (<1s) or Vietnamese decimal seconds (>=1s). */
export function formatDuration(ms: number): string {
  const safe = Math.max(0, Math.round(ms))
  if (safe < 1000) return `${safe} ms`
  return `${(Math.round(safe / 100) / 10).toFixed(1).replace(".", ",")} s`
}

// ------------------------------------------------------------------ empty state & scope

interface CopilotSuggestion {
  label: string
  query: string
}

const DATA_SUGGESTIONS: readonly CopilotSuggestion[] = [
  {
    label: "Tóm tắt cảnh báo ngày gần nhất",
    query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
  },
  {
    label: "Xu hướng và luật tốc độ nổi bật",
    query:
      "So sánh xu hướng cảnh báo các ngày gần nhất và giải thích luật tốc độ nổi bật nhất",
  },
  {
    label: "Độ trôi mô hình và mạng lưới",
    query: "Kiểm tra độ trôi mô hình và các cụm mạng lưới đang mở",
  },
  {
    label: "Điều 28 Luật PCRT quy định gì?",
    query: "Điều 28 Luật PCRT quy định gì?",
  },
]

const CATALOG_ONLY_SUGGESTIONS: readonly CopilotSuggestion[] = [
  {
    label: "Danh mục quy chuẩn AML",
    query: "Liệt kê các quy chuẩn AML đang áp dụng",
  },
  {
    label: "Giải thích quy chuẩn PASS_THROUGH",
    query: "Giải thích quy chuẩn PASS_THROUGH",
  },
  {
    label: "Điều 28 Luật PCRT quy định gì?",
    query: "Điều 28 Luật PCRT quy định gì?",
  },
  {
    label: "Structuring là gì?",
    query: "Structuring là gì trong phòng chống rửa tiền?",
  },
]

/** Suggestions for the empty state: no hardcoded dates; adapts when no replay data is loaded. */
export function buildSuggestions(
  ctx?: CopilotContext,
): readonly CopilotSuggestion[] {
  if (ctx && !ctx.has_data) return CATALOG_ONLY_SUGGESTIONS
  return DATA_SUGGESTIONS
}

/** One short line summarizing what data, rules, and legal documents are available. */
export function formatContextLine(ctx?: CopilotContext): string | null {
  if (!ctx) return null
  const catalog = `${ctx.rule_count.toLocaleString("vi-VN")} quy chuẩn AML và ${ctx.legal_doc_count.toLocaleString("vi-VN")} văn bản pháp lý PCRT`
  if (ctx.has_data && ctx.file_start && ctx.file_end) {
    const start = formatIsoDay(ctx.file_start)
    const end = formatIsoDay(ctx.file_end)
    const range = start === end ? start : `${start} – ${end}`
    return `Tra cứu cảnh báo (${range}), ${catalog}.`
  }
  return `Tra cứu ${catalog} (chưa có dữ liệu giao dịch).`
}

export function formatScopeSummary(
  scope: ChatDataScope | null | undefined,
): string | null {
  if (!scope) return null
  const parts: string[] = []
  if (scope.start_date && scope.end_date) {
    const start = formatIsoDay(scope.start_date)
    const end = formatIsoDay(scope.end_date)
    parts.push(start === end ? start : `${start} – ${end}`)
  } else if (scope.available_start_date && scope.available_end_date) {
    const start = formatIsoDay(scope.available_start_date)
    const end = formatIsoDay(scope.available_end_date)
    parts.push(`Dữ liệu sẵn có: ${start === end ? start : `${start} – ${end}`}`)
  }
  if (scope.fx_version) {
    parts.push("USD ước tính")
  }
  if (scope.is_mock) {
    parts.push("Dữ liệu mô phỏng")
  }
  return parts.length > 0 ? parts.join(" · ") : null
}

// ------------------------------------------------------------------ rule labels (shared with /rules)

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

// ------------------------------------------------------------------ work line / tool steps

export interface ToolStatusMeta {
  label: string
  tone: "ok" | "empty" | "not_found" | "error"
}

export function describeToolStatus(
  status: ChatToolCall["status"],
): ToolStatusMeta {
  if (status === "ok") return { label: "Hoàn tất", tone: "ok" }
  if (status === "empty") return { label: "Không có dữ liệu", tone: "empty" }
  if (status === "not_found")
    return { label: "Không tìm thấy", tone: "not_found" }
  return { label: "Lỗi", tone: "error" }
}

const TOOL_STEP_LABEL: Record<string, string> = {
  get_aml_summary: "Tổng hợp cảnh báo AML",
  get_aml_trends: "Phân tích xu hướng cảnh báo",
  get_top_flagged_rules: "Xếp hạng quy chuẩn nổi bật",
  get_channel_and_currency_breakdown: "Phân bổ kênh và nguyên tệ",
  get_aml_drift_and_network_overview: "Kiểm tra độ trôi và mạng lưới",
  list_aml_rules: "Danh mục quy chuẩn AML",
  get_aml_rule_detail: "Tra cứu quy chuẩn AML",
  lookup_banking_term: "Tra cứu từ điển nghiệp vụ",
  get_legal_article: "Đọc điều khoản pháp lý",
  search_legal_articles: "Tìm điều khoản pháp lý",
  list_legal_documents: "Danh mục văn bản pháp lý",
}

const GROUP_BY_LABEL: Record<string, string> = {
  day: "theo ngày",
  payment_format: "theo kênh thanh toán",
  currency: "theo tiền tệ",
  velocity_rule: "theo luật tốc độ",
}

const BREAKDOWN_BY_LABEL: Record<string, string> = {
  both: "kênh và tiền tệ",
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

function humanizeLegalRef(ref: string): string {
  const m = ref.match(
    /^([A-Z0-9_]+)\/D(\d+)(?:\/K(\d+))?(?:\/P([A-Za-z0-9]+))?$/,
  )
  if (!m) return ref
  const doc = DOC_LABEL[m[1]] ?? m[1]
  const parts = [`Điều ${m[2]}`]
  if (m[3]) parts.push(`Khoản ${m[3]}`)
  if (m[4]) parts.push(`Điểm ${m[4]}`)
  return `${doc} (${parts.join(", ")})`
}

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
    } else if (key === "ref") {
      out.push(humanizeLegalRef(val))
    } else if (key === "term") {
      out.push(val.replace(/_/g, " "))
    } else {
      out.push(val)
    }
  }
  return out.join(" · ")
}

interface ToolStepView {
  label: string
  target: string
  status: ToolStatusMeta
  duration: string
  latencyMs: number
}

/** Readable Vietnamese description of one real tool step: label, target, status, and latency. */
export function describeToolStep(call: ChatToolCall): ToolStepView {
  return {
    label: TOOL_STEP_LABEL[call.name] ?? "Tra cứu dữ liệu",
    target: humanizeArgsSummary(call.args_summary),
    status: describeToolStatus(call.status),
    duration: formatDuration(call.latency_ms),
    latencyMs: Math.max(0, Math.round(call.latency_ms)),
  }
}

// ------------------------------------------------------------------ sources / citations

type InternalRoute = "/rules" | "/network" | "/model"

interface SourceDisplay {
  title: string
  subtitle: string
  href: string | null
  external: boolean
  siteHost: string | null
  internalTo?: InternalRoute
  internalHash?: string
}

const INTERNAL_SUBTITLE: Record<InternalRoute, string> = {
  "/rules": "Quy chuẩn AML",
  "/network": "Rửa tiền",
  "/model": "Mô hình",
}

function resolveCitationHref(citation: {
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
    citation.source_type === "banking_glossary" ||
    citation.source_type === "legal_document" ||
    citation.source_type === "external_reference"
  ) {
    const safe = sanitizeMarkdownHref(citation.reference)
    return safe?.external ? safe.href : null
  }
  return null
}

/** User-facing source entry: resolves to either an internal staff screen or an `https:` external site. */
export function formatSourceDisplay(citation: ChatCitation): SourceDisplay {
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

/** Deduplicate formatted sources by destination and title while preserving order. */
export function dedupeSources(citations: ChatCitation[]): SourceDisplay[] {
  const seen = new Set<string>()
  const out: SourceDisplay[] = []
  for (const citation of citations) {
    const item = formatSourceDisplay(citation)
    const key = `${item.href ?? item.internalTo ?? ""}::${item.title}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push(item)
  }
  return out
}
