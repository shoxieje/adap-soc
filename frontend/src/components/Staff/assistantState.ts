import { isAxiosError } from "axios"
import { money } from "@/lib/format"
// Pure helpers for the reviewer assistant: safe Markdown parsing and URL validation,
// format-aware cell formatting, context & suggestion
// builders, tool step formatting, scope summaries, rule labels (shared with /rules),
// citation formatting, and the conversation state reducer (a stored conversation loads from
// the API; the state holds the open one).

import type {
  AssistantContext,
  ChatCitation,
  ChatDataScope,
  ChatFeedbackRequest,
  ChatFollowup,
  ChatResponse,
  ChatToolCall,
  Conversation,
} from "@/client"

import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  type CitedLegalInfo,
  type CitedRuleInfo,
  humanizeLegalRef,
  namesLegalRef,
  officialPdfUrl,
  type RefSegment,
  tokenizeRefs,
  tokenizeRuleRefs,
} from "@/components/References/references"

import { formatIsoDay } from "@/lib/format"
import { intlLocale, localizedRecord, tx } from "@/lib/i18n"

// ------------------------------------------------------------------ URL safety

interface SafeHref {
  href: string
  external: boolean
}

const FALLBACK_ORIGIN = "https://assistant.internal.invalid"

function hasControlChar(value: string): boolean {
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i)
    if (code <= 0x1f || code === 0x7f) return true
  }
  return false
}

/**
 * Validate a link target for Markdown and tool references.
 * Resolves internal paths with `new URL(trimmed, origin)` and requires `url.origin === origin`
 * (blocking `/\evil.com`, `/\/evil.com`, `//evil.com`), allows `https:` external links, and
 * rejects `javascript:`, `data:`, entity-encoded schemes, cross-origin `http:`, and control chars.
 */
export function sanitizeMarkdownHref(
  rawUrl: string | null | undefined,
  currentOrigin?: string,
): SafeHref | null {
  if (!rawUrl) return null
  const trimmed = rawUrl.trim()
  if (!trimmed || hasControlChar(trimmed)) return null

  if (trimmed.startsWith("#")) {
    return trimmed.length > 1 ? { href: trimmed, external: false } : null
  }

  const rootRelative = trimmed.startsWith("/")
  if (
    rootRelative ? /^\/[/\\]/.test(trimmed) : !/^https?:\/\//i.test(trimmed)
  ) {
    return null
  }

  const origin = currentOrigin ?? FALLBACK_ORIGIN
  let parsed: URL
  try {
    parsed = new URL(trimmed, origin)
  } catch {
    return null
  }

  if (parsed.origin === origin && (currentOrigin || rootRelative)) {
    // Removing the origin must still leave a path, even after dot-segment normalization.
    if (parsed.pathname.startsWith("//")) return null
    return {
      href: `${parsed.pathname}${parsed.search}${parsed.hash}`,
      external: false,
    }
  }

  if (!rootRelative && parsed.protocol === "https:") {
    return { href: parsed.href, external: true }
  }

  return null
}

const RULE_LIKE_LABEL =
  /(?<![\p{L}\p{M}\p{N}_])[A-Z][A-Z\d_]*[_\d][A-Z\d_]*(?![\p{L}\p{M}\p{N}_])/u

// ------------------------------------------------------------------ safe Markdown

export type InlineNode =
  | RefSegment
  | { kind: "code"; value: string }
  | { kind: "bold"; children: InlineNode[] }
  | { kind: "italic"; children: InlineNode[] }
  | { kind: "link"; href: string; external: boolean; children: InlineNode[] }

function decodeLinkPart(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

function ruleHashFromHref(href: string): string | undefined {
  const match = href.match(/^([^?#]+)(?:\?[^#]*)?#(.+)$/)
  if (match && /^\/rules\/?$/i.test(decodeLinkPart(match[1]))) {
    return decodeLinkPart(match[2])
  }
}

/** Parse inline `code`, `[label](url)`, `**bold**`, `*italic*`, and cited rule ids without HTML injection. */
export function parseInlineNodes(
  line: string,
  currentOrigin?: string,
  citedRules?: ReadonlyMap<string, CitedRuleInfo>,
  citedLegal?: ReadonlyMap<string, CitedLegalInfo>,
): InlineNode[] {
  const nodes: InlineNode[] = []
  let i = 0
  let plainStart = 0

  const flushPlain = (end: number) => {
    if (end <= plainStart) return
    nodes.push(
      ...tokenizeRefs(line.slice(plainStart, end), { citedRules, citedLegal }),
    )
  }

  while (i < line.length) {
    if (line[i] === "`") {
      const close = line.indexOf("`", i + 1)
      if (close > i + 1) {
        flushPlain(i)
        const codeValue = line.slice(i + 1, close)
        const [first, ...rest] = tokenizeRefs(codeValue, {
          citedRules,
          citedLegal,
        })
        nodes.push(
          first.kind !== "text" && rest.length === 0
            ? first
            : { kind: "code", value: codeValue },
        )
        i = close + 1
        plainStart = i
        continue
      }
    }

    if (line[i] === "[") {
      const parsedLink = readMarkdownLink(line, i)
      if (parsedLink) {
        flushPlain(i)
        const children = parseInlineNodes(
          parsedLink.label,
          currentOrigin,
          citedRules,
          citedLegal,
        )
        const safe = sanitizeMarkdownHref(parsedLink.url, currentOrigin)
        const ruleTarget =
          safe && !safe.external ? ruleHashFromHref(safe.href) : undefined
        const destination = ruleTarget
          ? citedRules?.get(ruleTarget)?.href
          : safe?.href
        // The citation owns the destination even when the model supplies link syntax.
        const containsRule = tokenizeRuleRefs(
          parsedLink.label,
          citedRules,
        ).some((segment) => segment.kind === "rule")
        if (
          safe &&
          destination &&
          !containsRule &&
          !namesLegalRef(parsedLink.label.replace(/[`*]/g, "")) &&
          !officialPdfUrl(safe.href) &&
          !/^\/laws(?:[/?#]|$)/i.test(decodeLinkPart(safe.href)) &&
          !RULE_LIKE_LABEL.test(parsedLink.label.trim().replace(/[`*]/g, ""))
        ) {
          nodes.push({
            kind: "link",
            href: destination,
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
          children: parseInlineNodes(
            line.slice(i + 2, close),
            currentOrigin,
            citedRules,
            citedLegal,
          ),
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
          children: parseInlineNodes(
            line.slice(i + 1, close),
            currentOrigin,
            citedRules,
            citedLegal,
          ),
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

type CellValue = string | number | boolean | null | undefined

export function percentBarValue(
  value: CellValue,
  format: CellFormat,
): number | null {
  if (
    format !== "pct" ||
    (typeof value !== "number" && typeof value !== "string")
  ) {
    return null
  }
  const percent = parseNumeric(value)
  return percent !== null && percent >= 0 && percent <= 100 ? percent : null
}

/** Format a cell or KPI value consistently in the active locale according to its declared format. */
export function formatCellValue(
  value: CellValue,
  format: CellFormat = "text",
): string {
  if (value === null || value === undefined || value === "") return "–"
  if (format === "bool" || typeof value === "boolean") {
    if (typeof value === "boolean")
      return value ? tx("Yes", "Có") : tx("No", "Không")
    return value === "Có" || value === "Yes" || value === "true"
      ? tx("Yes", "Có")
      : tx("No", "Không")
  }
  if (format === "date" && typeof value === "string") {
    return formatIsoDay(value)
  }
  const loc = intlLocale()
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
        return num.toLocaleString(loc, { maximumFractionDigits: 0 })
      }
      // An amount from 1,000 up reads without its cents.
      const large = Math.abs(num) >= 1000
      if (format === "usd") return money(large ? Math.round(num) : num, "USD")
      if (format === "pct") {
        return `${num.toLocaleString(loc, { maximumFractionDigits: 4 })}%`
      }
      return num.toLocaleString(loc, {
        maximumFractionDigits: format === "decimal" && large ? 0 : 4,
      })
    }
  }
  if (typeof value === "number") return value.toLocaleString(loc)
  return String(value)
}

export interface ReasonGroup {
  /** The feature family, e.g. "Hình thức thanh toán"; empty for a reason with no family. */
  label: string
  values: string[]
}

/** A cluster's reasons as the model's explainer writes them ("Hình thức thanh toán: ACH;
 * Hình thức thanh toán: Bitcoin · Số tiền của giao dịch"), one group per family with its
 * values in first-seen order, so a family repeated across reasons reads once. */
export function groupReasons(text: string): ReasonGroup[] {
  const groups = new Map<string, ReasonGroup>()
  for (const part of text.split(/\s·\s|;\s*/)) {
    const reason = part.trim()
    if (!reason) continue
    const colon = reason.indexOf(": ")
    const label = colon > 0 ? reason.slice(0, colon).trim() : reason
    const value = colon > 0 ? reason.slice(colon + 2).trim() : ""
    const group = groups.get(label) ?? { label, values: [] }
    if (value && !group.values.includes(value)) group.values.push(value)
    groups.set(label, group)
  }
  return [...groups.values()]
}

// ------------------------------------------------------------------ empty state & scope

interface AssistantSuggestion {
  label: string
  query: string
}

/** Suggestions for the empty state: no hardcoded dates; adapts when no replay data is loaded. */
export function buildSuggestions(
  ctx?: AssistantContext,
): readonly AssistantSuggestion[] {
  if (ctx && !ctx.has_data) {
    return [
      {
        label: tx("AML rules catalog", "Danh mục quy chuẩn AML"),
        query: tx(
          "List all active AML rules",
          "Liệt kê các quy chuẩn AML đang áp dụng",
        ),
      },
      {
        label: tx(
          "Explain the PASS_THROUGH rule",
          "Giải thích quy chuẩn PASS_THROUGH",
        ),
        query: tx(
          "Explain the PASS_THROUGH rule",
          "Giải thích quy chuẩn PASS_THROUGH",
        ),
      },
      {
        label: tx(
          "What does Article 28 of AML Law cover?",
          "Điều 28 Luật PCRT quy định gì?",
        ),
        query: tx(
          "What does Article 28 of the AML Law require?",
          "Điều 28 Luật PCRT quy định gì?",
        ),
      },
      {
        label: tx("What is structuring?", "Structuring là gì?"),
        query: tx(
          "What is structuring in anti-money laundering?",
          "Structuring là gì trong phòng chống rửa tiền?",
        ),
      },
    ]
  }
  return [
    {
      label: tx("Latest day alert summary", "Tóm tắt cảnh báo ngày gần nhất"),
      query: tx(
        "Summarize AML alerts and channel breakdown for the latest day",
        "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
      ),
    },
    {
      label: tx(
        "Trends & top velocity rules",
        "Xu hướng và luật tốc độ nổi bật",
      ),
      query: tx(
        "Compare recent alert trends and explain the top velocity rule",
        "So sánh xu hướng cảnh báo các ngày gần nhất và giải thích luật tốc độ nổi bật nhất",
      ),
    },
    {
      label: tx("Score shift & alert network", "Độ lệch điểm và nhóm cảnh báo"),
      query: tx(
        "Check score shift and open alert groups",
        "Kiểm tra độ lệch điểm và các nhóm cảnh báo đang mở",
      ),
    },
    {
      label: tx(
        "What does Article 28 of AML Law cover?",
        "Điều 28 Luật PCRT quy định gì?",
      ),
      query: tx(
        "What does Article 28 of the AML Law require?",
        "Điều 28 Luật PCRT quy định gì?",
      ),
    },
  ]
}

/** One short line summarizing what data, rules, and legal documents are available. */
export function formatContextLine(ctx?: AssistantContext): string | null {
  if (!ctx) return null
  const loc = intlLocale()
  const rules = ctx.rule_count.toLocaleString(loc)
  const docs = ctx.legal_doc_count.toLocaleString(loc)
  const catalog = tx(
    `${rules} AML rules and ${docs} AML legal documents`,
    `${rules} quy chuẩn AML và ${docs} văn bản pháp lý PCRT`,
  )
  if (ctx.has_data && ctx.business_start && ctx.business_end) {
    const start = formatIsoDay(ctx.business_start)
    const end = formatIsoDay(ctx.business_end)
    const range = start === end ? start : `${start} – ${end}`
    return tx(
      `Searching alerts (${range}), ${catalog}.`,
      `Tra cứu cảnh báo (${range}), ${catalog}.`,
    )
  }
  return tx(
    `Searching ${catalog} (no transaction data yet).`,
    `Tra cứu ${catalog} (chưa có dữ liệu giao dịch).`,
  )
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
    const range = start === end ? start : `${start} – ${end}`
    parts.push(tx(`Available data: ${range}`, `Dữ liệu sẵn có: ${range}`))
  }
  if (scope.fx_version) {
    parts.push(tx("Estimated USD", "USD ước tính"))
  }
  if (scope.is_mock) {
    parts.push(tx("Simulated data", "Dữ liệu mô phỏng"))
  }
  return parts.length > 0 ? parts.join(" · ") : null
}

// ------------------------------------------------------------------ rule labels (shared with /rules)

export const RULE_CATEGORY_LABEL: Record<string, string> = localizedRecord({
  policy: ["Policy & thresholds", "Chính sách và ngưỡng"],
  velocity: ["Velocity rules", "Luật tốc độ"],
  drift: ["Score shift", "Độ lệch điểm"],
  network: ["Network", "Mạng lưới"],
  model_reason: ["Risk factors", "Lý do của mô hình"],
})

export const RULE_ROLE_LABEL: Record<string, string> = localizedRecord({
  alert_trigger: ["Alert trigger", "Mở cảnh báo"],
  error_flag: ["Check error flag", "Cờ lỗi kiểm tra"],
  feature_and_evidence: ["Signal & evidence", "Đặc trưng và bằng chứng"],
  monitoring_flag: ["Monitoring flag", "Cờ giám sát"],
  network_grouping: ["Network grouping", "Gom cụm mạng lưới"],
  shap_reason_code: ["Risk factor", "Yếu tố rủi ro"],
})

// ------------------------------------------------------------------ work line / tool steps

export interface ToolStatusMeta {
  label: string
  tone: "ok" | "empty" | "not_found" | "error"
}

export function describeToolStatus(
  status: ChatToolCall["status"],
): ToolStatusMeta {
  if (status === "ok") return { label: tx("Done", "Hoàn tất"), tone: "ok" }
  if (status === "empty")
    return { label: tx("No data", "Không có dữ liệu"), tone: "empty" }
  if (status === "not_found")
    return { label: tx("Not found", "Không tìm thấy"), tone: "not_found" }
  return { label: tx("Error", "Lỗi"), tone: "error" }
}

const TOOL_STEP_LABEL: Record<string, string> = localizedRecord({
  get_aml_summary: ["Summarize AML alerts", "Tổng hợp cảnh báo AML"],
  get_aml_trends: ["Analyze alert trends", "Phân tích xu hướng cảnh báo"],
  get_top_flagged_rules: [
    "Rank top triggered rules",
    "Xếp hạng quy chuẩn nổi bật",
  ],
  get_channel_and_currency_breakdown: [
    "Channel & currency breakdown",
    "Phân bổ kênh và nguyên tệ",
  ],
  get_aml_drift_and_network_overview: [
    "Check score shift & network",
    "Kiểm tra độ lệch điểm và mạng lưới",
  ],
  list_aml_rules: ["List AML rules", "Danh mục quy chuẩn AML"],
  get_aml_rule_detail: ["Look up AML rule", "Tra cứu quy chuẩn AML"],
  lookup_banking_term: [
    "Look up banking glossary",
    "Tra cứu từ điển nghiệp vụ",
  ],
  get_legal_article: ["Read legal article", "Đọc điều khoản pháp lý"],
  search_legal_articles: ["Search legal articles", "Tìm điều khoản pháp lý"],
  list_legal_documents: ["List legal documents", "Danh mục văn bản pháp lý"],
  get_legal_outline: ["Legal document outline", "Mục lục văn bản pháp lý"],
})

const GROUP_BY_LABEL: Record<string, string> = localizedRecord({
  day: ["by day", "theo ngày"],
  payment_format: ["by payment channel", "theo kênh thanh toán"],
  currency: ["by currency", "theo tiền tệ"],
  velocity_rule: ["by velocity rule", "theo luật tốc độ"],
})

const BREAKDOWN_BY_LABEL: Record<string, string> = localizedRecord({
  both: ["channel & currency", "kênh và tiền tệ"],
  payment_format: ["payment channel", "kênh thanh toán"],
  currency: ["currency", "tiền tệ"],
})

const REVIEW_STATUS_LABEL: Record<string, string> = localizedRecord({
  open: ["open", "đang mở"],
  in_review: ["in review", "đang thẩm định"],
  decided: ["decided", "đã quyết định"],
})

/** Build a natural question in the active locale from an internal legal ref. */
export function buildLegalQuery(ref: string): string {
  const label = humanizeLegalRef(ref)
  return tx(`What does ${label} cover?`, `${label} quy định gì?`)
}

/** Follow-ups to show under an answer: readable labels, and no clause the answer already shows. */
export function visibleFollowups(res: {
  followups?: ChatFollowup[] | null
  blocks?: ReadonlyArray<{
    kind?: string
    entries?: ReadonlyArray<{ ref: string }>
  }> | null
}): ChatFollowup[] {
  const shown = (res.blocks ?? []).flatMap((b) =>
    b.kind === "legal" ? (b.entries ?? []).map((e) => e.ref) : [],
  )
  return (res.followups ?? [])
    .filter(
      (f) =>
        !shown.some((ref) => f.query === ref || f.query.startsWith(`${ref}/`)),
    )
    .map(formatAssistantFollowup)
}

export function formatAssistantFollowup(followup: ChatFollowup): ChatFollowup {
  const ref = humanizeLegalRef(followup.query)
  return ref === followup.query
    ? followup
    : {
        label: tx(`Read ${ref}`, `Đọc ${ref}`),
        query: buildLegalQuery(followup.query),
      }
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
      out.push(humanizeLegalRef(token))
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
    } else if (key === "doc" || key === "ref") {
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
}

/** Readable localized description of one real tool step: label, target and status. */
export function describeToolStep(call: ChatToolCall): ToolStepView {
  return {
    label: TOOL_STEP_LABEL[call.name] ?? tx("Data lookup", "Tra cứu dữ liệu"),
    target: humanizeArgsSummary(call.args_summary),
    status: describeToolStatus(call.status),
  }
}

// ------------------------------------------------------------------ sources / citations

export type SourceKind = "data" | "rule" | "law" | "glossary" | "web"

/** One place an answer leaned on: a page of this app, a law, or a website, with what of it
 * was read. Opened in a new tab; `href` is null for a source with no page to open. */
export interface SourceGroup {
  key: string
  kind: SourceKind
  title: string
  /** What was read there, in first-cited order. */
  items: string[]
  href: string | null
  /** A website's host, for its mark. */
  host?: string
}

/** The page that shows what each data tool read; a tool not named here reads alerts. */
function dataPageFor(toolName: string): { href: string; title: string } {
  if (toolName === "get_aml_drift_and_network_overview") {
    return {
      href: "/model",
      title: tx("AML Model · score shift", "Mô hình AML · độ lệch điểm"),
    }
  }
  if (toolName === "get_top_flagged_rules") {
    return { href: "/rules", title: tx("AML Rules", "Quy chuẩn AML") }
  }
  return { href: "/network", title: tx("AML Alerts", "Cảnh báo rửa tiền") }
}

function sourceOf(c: ChatCitation): Omit<SourceGroup, "items"> & {
  item: string
} {
  if (c.source_type === "db_analytics") {
    const page = dataPageFor(c.source_id.replace(/\[\d+\]$/, ""))
    return {
      key: `data:${page.href}`,
      kind: "data",
      title: page.title,
      href: page.href,
      item: c.label,
    }
  }
  if (c.source_type === "aml_rule") {
    const rule = buildCitedRuleMap([c]).get(c.source_id)
    return {
      key: "rule",
      kind: "rule",
      title: tx("AML Rules", "Quy chuẩn AML"),
      href: rule?.href ?? null,
      item: c.label === c.source_id ? c.label : `${c.source_id} · ${c.label}`,
    }
  }
  if (c.source_type === "legal_document") {
    const legal = buildCitedLegalMap([c]).get(c.source_id.toLowerCase())
    const [doc, provision] = humanizeLegalRef(c.source_id).split(
      /, (?=(?:Điều|Article) )/,
    )
    return {
      key: `law:${c.source_id.split("/")[0]}`,
      kind: "law",
      title: doc,
      href: legal ? legal.href : null,
      item: provision ?? doc,
    }
  }
  if (c.source_type === "banking_glossary") {
    return {
      key: "glossary",
      kind: "glossary",
      title: tx("Banking Glossary", "Từ điển nghiệp vụ"),
      href: null,
      item: c.label,
    }
  }
  const safe = sanitizeMarkdownHref(c.reference)
  const href = safe?.external ? safe.href : null
  let host = ""
  try {
    host = href ? new URL(href).hostname.replace(/^www\./, "") : ""
  } catch {
    host = ""
  }
  return {
    key: host ? `web:${host}` : `web:${c.label}`,
    kind: "web",
    title: host || c.label,
    href,
    host: host || undefined,
    item: c.label,
  }
}

/** An answer's citations as the places they came from, each once, in first-cited order: a
 * law's articles under the law, the rules under the rules page, a site's pages under the
 * site. A group links to the first thing cited in it. */
export function groupSources(
  citations: readonly ChatCitation[],
): SourceGroup[] {
  const groups = new Map<string, SourceGroup>()
  for (const c of citations) {
    const { item, ...place } = sourceOf(c)
    const group = groups.get(place.key)
    if (!group) {
      groups.set(place.key, { ...place, items: [item] })
    } else if (!group.items.includes(item)) {
      group.items.push(item)
      group.href ??= place.href
    }
  }
  return [...groups.values()]
}

// ------------------------------------------------------------------ conversation state

export type ChatFeedbackRating = ChatFeedbackRequest["rating"]

interface SavedFeedback {
  rating: ChatFeedbackRating
  comment: string
}

type ChatTurn =
  | { id: string; role: "user"; content: string }
  | {
      id: string
      role: "assistant"
      content: string
      response: ChatResponse
      feedback?: SavedFeedback
    }

export interface AssistantConversationState {
  sessionId: string
  /** A stored conversation whose turns have not arrived yet. */
  loading: boolean
  turns: ChatTurn[]
  draft: string
  pendingSince: number | null
  announcement: { id: string; text: string } | null
}

export type AssistantAction =
  | { type: "set_draft"; draft: string }
  | { type: "send"; query: string; userTurnId: string; now: number }
  | { type: "receive_answer"; sessionId: string; response: ChatResponse }
  | {
      type: "receive_error"
      sessionId: string
      errorId: string
      message: string
    }
  | { type: "retry_error"; errorTurnId: string; now: number }
  | { type: "open_conversation"; sessionId: string; stored: boolean }
  | { type: "load_conversation"; conversation: Conversation }
  | {
      type: "save_feedback"
      sessionId: string
      messageId: string
      rating: ChatFeedbackRating
      comment: string
    }

/** Strip light Markdown formatting so screen-reader live announcements read cleanly. */
export function stripMarkdownForSpeech(markdown: string): string {
  const readInline = (nodes: InlineNode[]): string =>
    nodes
      .map((node) => {
        if ("children" in node) return readInline(node.children)
        if (node.kind === "ruleRef") return node.rule.ruleId
        return node.value
      })
      .join("")

  return parseMarkdownBlocks(markdown)
    .map((block) => {
      if (block.kind === "code") return block.code
      const lines =
        block.kind === "list"
          ? block.items.map((item) => item.text)
          : block.kind === "blockquote"
            ? block.lines
            : [block.text]
      return lines.map((line) => readInline(parseInlineNodes(line))).join(" ")
    })
    .join(" ")
    .replace(/\s+/g, " ")
    .trim()
}

export function createInitialAssistantState(
  sessionId: string,
  stored = false,
): AssistantConversationState {
  return {
    sessionId,
    loading: stored,
    turns: [],
    draft: "",
    pendingSince: null,
    announcement: null,
  }
}

/** Pure state machine for assistant turns, retries (error turns only), feedback, and stale-session guards. */
export function assistantReducer(
  state: AssistantConversationState,
  action: AssistantAction,
): AssistantConversationState {
  switch (action.type) {
    case "set_draft":
      return action.draft === state.draft
        ? state
        : { ...state, draft: action.draft }

    case "send": {
      const query = action.query.trim()
      if (!query || state.pendingSince !== null || state.loading) return state
      return {
        ...state,
        turns: [
          ...state.turns,
          { id: action.userTurnId, role: "user", content: query },
        ],
        draft: "",
        pendingSince: action.now,
        announcement: null,
      }
    }

    case "receive_answer": {
      if (action.sessionId !== state.sessionId || state.pendingSince === null)
        return state
      const res = action.response
      return {
        ...state,
        pendingSince: null,
        turns: [
          ...state.turns,
          {
            id: res.message_id,
            role: "assistant",
            content: res.answer_markdown,
            response: res,
          },
        ],
        announcement: {
          id: res.message_id,
          text: stripMarkdownForSpeech(res.answer_markdown),
        },
      }
    }

    case "receive_error": {
      return assistantReducer(state, {
        type: "receive_answer",
        sessionId: action.sessionId,
        response: {
          message_id: action.errorId,
          status: "error",
          answer_markdown: action.message,
          citations: [],
          tools_called: [],
          latency_ms: 0,
        },
      })
    }

    case "retry_error": {
      if (state.pendingSince !== null) return state
      const target = state.turns[state.turns.length - 1]
      if (
        target?.role !== "assistant" ||
        target.id !== action.errorTurnId ||
        target.response.status !== "error" ||
        state.turns[state.turns.length - 2]?.role !== "user"
      )
        return state
      return {
        ...state,
        turns: state.turns.slice(0, -1),
        pendingSince: action.now,
        announcement: null,
      }
    }

    case "open_conversation":
      return createInitialAssistantState(action.sessionId, action.stored)

    case "load_conversation": {
      const { conversation } = action
      if (conversation.id !== state.sessionId || !state.loading) return state
      return {
        ...state,
        loading: false,
        turns: conversation.turns.flatMap(
          ({ question, response, feedback }): ChatTurn[] => [
            { id: `q-${response.message_id}`, role: "user", content: question },
            {
              id: response.message_id,
              role: "assistant",
              content: response.answer_markdown,
              response,
              feedback: feedback
                ? { rating: feedback.rating, comment: feedback.comment ?? "" }
                : undefined,
            },
          ],
        ),
      }
    }

    case "save_feedback":
      if (action.sessionId !== state.sessionId) return state
      return {
        ...state,
        turns: state.turns.map((t) =>
          t.role === "assistant" && t.id === action.messageId
            ? {
                ...t,
                feedback: {
                  rating: action.rating,
                  comment: action.comment,
                },
              }
            : t,
        ),
      }
  }
}

// ------------------------------------------------------------------ send & failure handling

/** True when the server rejected a chat turn because another turn of the same conversation
 * saved first (409 CONVERSATION_BUSY). */
export function isConversationBusy(error: unknown): boolean {
  if (!isAxiosError(error) || error.response?.status !== 409) return false
  const detail = (
    error.response.data as { detail?: { code?: unknown } } | undefined
  )?.detail
  return detail?.code === "CONVERSATION_BUSY"
}

/** Re-send once when a concurrent turn overtook this one (each call runs through sendOnce
 * with a fresh Idempotency-Key). */
export async function retryOnConversationBusy<T>(
  send: () => Promise<T>,
): Promise<T> {
  try {
    return await send()
  } catch (error) {
    if (!isConversationBusy(error)) throw error
    return await send()
  }
}

export function chatFailureText(error: unknown): string {
  const status = isAxiosError(error) ? error.response?.status : undefined
  if (status === 401 || status === 403) {
    return tx(
      "Your session has expired or you do not have access to the AML Assistant.",
      "Phiên đăng nhập đã hết hạn hoặc bạn không có quyền dùng Trợ lý AML.",
    )
  }
  if (isConversationBusy(error)) {
    return tx(
      "This conversation is being updated in another tab. Please try again.",
      "Cuộc trò chuyện này đang được cập nhật ở tab khác. Vui lòng thử lại.",
    )
  }
  if (status === 409) {
    return tx(
      "Another question in this conversation was just processed. Please try again.",
      "Một câu hỏi khác trong cuộc trò chuyện này vừa được xử lý. Vui lòng thử lại.",
    )
  }
  if (status === 422) {
    return tx(
      "Question is too long (maximum 2,000 characters). Please shorten it and try again.",
      "Câu hỏi quá dài (tối đa 2.000 ký tự). Vui lòng rút ngắn rồi gửi lại.",
    )
  }
  return tx(
    "Could not answer this request. Please try again.",
    "Chưa trả lời được yêu cầu này. Vui lòng thử lại.",
  )
}
