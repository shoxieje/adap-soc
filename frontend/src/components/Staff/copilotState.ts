// Pure helpers for the reviewer copilot: safe Markdown parsing and URL validation,
// cited rule reference tokenization, format-aware cell formatting, context & suggestion
// builders, tool step formatting, scope summaries, rule labels (shared with /rules),
// citation formatting, and the persisted conversation state reducer.

import type {
  ChatCitation,
  ChatDataScope,
  ChatFeedbackRequest,
  ChatFollowup,
  ChatResponse,
  ChatToolCall,
  CopilotContext,
} from "@/client"

// ------------------------------------------------------------------ URL safety

interface SafeHref {
  href: string
  external: boolean
}

const FALLBACK_ORIGIN = "https://copilot.internal.invalid"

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

// ------------------------------------------------------------------ cited AML rule refs

const VALID_RULE_ID = /^[A-Za-z0-9_]+$/
const RULE_LIKE_LABEL = /^[A-Z][A-Z\d_]*[_\d][A-Z\d_]*$/

export interface CitedRuleInfo {
  ruleId: string
  href: string
  nameVi: string | null
}

export type RuleTextSegment =
  | { kind: "text"; value: string }
  | { kind: "rule"; rule: CitedRuleInfo }

/**
 * Build the lookup map of linkable AML rule ids for ONE copilot response.
 * Only `citations` with `source_type === "aml_rule"` and a valid rule id `source_id` are
 * included; `href` is always derived from `citation.source_id`, never from answer text.
 */
export function buildCitedRuleMap(
  citations: readonly ChatCitation[],
  blocks?: ChatResponse["blocks"],
): Map<string, CitedRuleInfo> {
  const blockNames = new Map<string, string>()
  for (const block of blocks ?? []) {
    if (block.kind === "rule" && block.name_vi.trim()) {
      blockNames.set(block.rule_id, block.name_vi.trim())
    }
  }

  const out = new Map<string, CitedRuleInfo>()
  for (const citation of citations) {
    if (citation.source_type !== "aml_rule") continue
    const ruleId = citation.source_id
    if (!VALID_RULE_ID.test(ruleId)) continue
    if (out.has(ruleId)) continue
    const nameVi = blockNames.get(ruleId) || citation.label.trim() || null
    out.set(ruleId, {
      ruleId,
      href: `/rules#${encodeURIComponent(ruleId)}`,
      nameVi,
    })
  }
  return out
}

/**
 * Tokenize plain text into text segments and whole-token cited AML rule references.
 * Partial tokens (`PASS_THROUGH_DAYS`) and uncited rule-like tokens stay plain text.
 */
export function tokenizeRuleRefs(
  text: string,
  citedRules?: ReadonlyMap<string, CitedRuleInfo>,
): RuleTextSegment[] {
  if (!text || !citedRules || citedRules.size === 0) {
    return text ? [{ kind: "text", value: text }] : []
  }

  const segments: RuleTextSegment[] = []
  let plainStart = 0
  for (const match of text.matchAll(/[\p{L}\p{M}\p{N}_]+/gu)) {
    const token = match[0]
    const rule = citedRules.get(token)
    if (rule) {
      if (match.index > plainStart) {
        segments.push({
          kind: "text",
          value: text.slice(plainStart, match.index),
        })
      }
      segments.push({ kind: "rule", rule })
      plainStart = match.index + token.length
    }
  }

  if (plainStart < text.length) {
    segments.push({ kind: "text", value: text.slice(plainStart) })
  }

  return segments
}

export interface CitedLegalInfo {
  ref: string
  href: string
  sourceUrl: string
  path: string
}

const LEGAL_ID =
  /^[A-Z][A-Z0-9_]+(?:\/(?:C[IVXLCDM]+(?:\/M\d+)?|D\d+[a-z]?(?:\/K\d+[a-z]?(?:\/P(?:dd|[a-z]))?)?))?$/
const PDF_HOSTS = new Set(["datafiles.chinhphu.vn", "congbaocdn.chinhphu.vn"])
const RAW_LEGAL = String.raw`[A-Z][A-Z0-9_]+\/(?:C[IVXLCDM]+(?:\/M\d+)?|D\d+[a-z]?(?:\/K\d+[a-z]?(?:\/P(?:dd|[a-z]))?)?)`
const DOC_NAME = String.raw`(?:Luật\s+(?:PCRT(?:\s+2022)?|Phòng,?\s+chống\s+rửa\s+tiền)|14/2022/QH15|(?:Thông\s+tư\s+|TT\s+)?27/2025(?:/TT-NHNN)?|(?:Quyết\s+định\s+|QĐ\s+)?11/2023(?:/QĐ-TTg)?)`
const PROVISION = String.raw`(?:(?:điểm\s+(?<rp>[a-zđ])\s+)?khoản\s+(?<rk>\d+[a-z]?)\s+điều\s+(?<rd>\d+[a-z]?)|điều\s+(?<d>\d+[a-z]?)(?:[\s,]+khoản\s+(?<k>\d+[a-z]?)(?:[\s,]+điểm\s+(?<p>[a-zđ]))?)?)`
const LEGAL_MENTION = new RegExp(
  String.raw`(?<![\p{L}\p{M}\p{N}_/])(?:(?<raw>${RAW_LEGAL})|(?:(?<before>${DOC_NAME})[\s,]+)?${PROVISION}(?:[\s,]+(?<after>${DOC_NAME}))?)(?![\p{L}\p{M}\p{N}_/])`,
  "giu",
)

function pdfUrl(href: string | null | undefined): URL | null {
  try {
    const url = new URL(href ?? "")
    return url.protocol === "https:" &&
      PDF_HOSTS.has(url.hostname) &&
      !url.username &&
      !url.password &&
      !url.port &&
      url.pathname.endsWith(".pdf")
      ? url
      : null
  } catch {
    return null
  }
}

export function buildCitedLegalMap(
  citations: readonly ChatCitation[],
): Map<string, CitedLegalInfo> {
  const result = new Map<string, CitedLegalInfo>()
  for (const citation of citations) {
    if (citation.source_type !== "legal_document") continue
    const ref = citation.source_id
    const doc = ref.split("/")[0]
    const href = citation.reference
    const source = pdfUrl(citation.source_url)
    if (
      !LEGAL_ID.test(ref) ||
      href !== `/laws/${doc}#${ref}` ||
      !source ||
      !/^#page=[1-9]\d*$/.test(source.hash)
    )
      continue
    result.set(ref.toLowerCase(), {
      ref,
      href,
      sourceUrl: source.href,
      path: citation.label,
    })
  }
  return result
}

export type LegalTextSegment =
  | { kind: "text"; value: string }
  | { kind: "legalRef"; value: string; legal: CitedLegalInfo }

function namedDocument(name: string | undefined): string | undefined {
  if (!name) return undefined
  if (name.includes("27/2025")) return "tt27_2025"
  if (name.includes("11/2023")) return "qd11_2023"
  return "lpcrt_2022"
}

export function tokenizeLegalRefs(
  text: string,
  citedLegal?: ReadonlyMap<string, CitedLegalInfo>,
): LegalTextSegment[] {
  const segments: LegalTextSegment[] = []
  let cursor = 0
  if (citedLegal?.size) {
    for (const match of text.matchAll(LEGAL_MENTION)) {
      const { raw, before, after, rd, rk, rp, d, k, p } = match.groups ?? {}
      let legal: CitedLegalInfo | undefined
      if (raw) {
        legal = citedLegal.get(raw.toLowerCase())
      } else {
        const firstDoc = namedDocument(before)
        const lastDoc = namedDocument(after)
        if (firstDoc && lastDoc && firstDoc !== lastDoc) continue
        const doc = firstDoc ?? lastDoc
        if (
          !doc &&
          /^\s+(?:Luật|Thông tư|Quyết định|Nghị định)(?![\p{L}\p{M}\p{N}_])/iu.test(
            text.slice(match.index + match[0].length),
          )
        ) {
          continue
        }
        const clause = rk ?? k
        const point = (rp ?? p)?.toLowerCase()
        const suffix =
          `/d${rd ?? d}${clause ? `/k${clause}` : ""}${point ? `/p${point === "đ" ? "dd" : point}` : ""}`.toLowerCase()
        if (doc) {
          legal = citedLegal.get(doc + suffix)
        } else {
          const matches = [...citedLegal.entries()].filter(([ref]) =>
            ref.endsWith(suffix),
          )
          if (matches.length === 1) legal = matches[0][1]
        }
      }
      if (!legal) continue
      if (cursor < match.index)
        segments.push({ kind: "text", value: text.slice(cursor, match.index) })
      segments.push({ kind: "legalRef", value: match[0], legal })
      cursor = match.index + match[0].length
    }
  }
  if (cursor < text.length)
    segments.push({ kind: "text", value: text.slice(cursor) })
  return segments
}

// ------------------------------------------------------------------ safe Markdown

export type InlineNode =
  | Extract<LegalTextSegment, { kind: "legalRef" }>
  | { kind: "text"; value: string }
  | { kind: "code"; value: string; segments?: RuleTextSegment[] }
  | { kind: "ruleRef"; rule: CitedRuleInfo }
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
    for (const legal of tokenizeLegalRefs(
      line.slice(plainStart, end),
      citedLegal,
    )) {
      if (legal.kind === "legalRef") {
        nodes.push(legal)
      } else {
        for (const segment of tokenizeRuleRefs(legal.value, citedRules)) {
          nodes.push(
            segment.kind === "rule"
              ? { kind: "ruleRef", rule: segment.rule }
              : segment,
          )
        }
      }
    }
  }

  while (i < line.length) {
    if (line[i] === "`") {
      const close = line.indexOf("`", i + 1)
      if (close > i + 1) {
        flushPlain(i)
        const codeValue = line.slice(i + 1, close)
        const legal = tokenizeLegalRefs(codeValue, citedLegal)
        const segments = tokenizeRuleRefs(codeValue, citedRules)
        if (legal.length === 1 && legal[0].kind === "legalRef") {
          nodes.push(legal[0])
        } else if (segments.length === 1 && segments[0].kind === "rule") {
          nodes.push({ kind: "ruleRef", rule: segments[0].rule })
        } else if (segments.some((segment) => segment.kind === "rule")) {
          nodes.push({ kind: "code", value: codeValue, segments })
        } else {
          nodes.push({ kind: "code", value: codeValue })
        }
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
          !Array.from(
            parsedLink.label.replace(/[`*]/g, "").matchAll(LEGAL_MENTION),
          ).length &&
          !pdfUrl(safe.href) &&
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

/** Format a cell or KPI value consistently in Vietnamese locale according to its declared format. */
export function formatCellValue(
  value: CellValue,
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
  get_legal_outline: "Mục lục văn bản pháp lý",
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

const DOC_LABEL = new Map([
  ["LPCRT_2022", "Luật PCRT 2022"],
  ["TT27_2025", "Thông tư 27/2025"],
  ["QD11_2023", "Quyết định 11/2023"],
])

/** Humanize an internal legal ref (`LPCRT_2022/D28/K1`) into readable Vietnamese. */
export function humanizeLegalRef(ref: string): string {
  const m = ref.match(
    /^([A-Z0-9_]+)\/D(\d+[A-Za-z]?)(?:\/K(\d+[A-Za-z]?))?(?:\/P([A-Za-z0-9]+))?$/,
  )
  if (!m) return DOC_LABEL.get(ref) ?? ref
  const doc = DOC_LABEL.get(m[1]) ?? "Văn bản pháp lý"
  const parts = [`Điều ${m[2]}`]
  if (m[3]) parts.push(`Khoản ${m[3]}`)
  if (m[4]) parts.push(`Điểm ${m[4] === "dd" ? "đ" : m[4]}`)
  return `${doc}, ${parts.join(", ")}`
}

/** Build a natural Vietnamese question from an internal legal ref. */
export function buildLegalQuery(ref: string): string {
  return `${humanizeLegalRef(ref)} quy định gì?`
}

export function formatCopilotFollowup(followup: ChatFollowup): ChatFollowup {
  const ref = humanizeLegalRef(followup.query)
  return ref === followup.query
    ? followup
    : { label: `Đọc ${ref}`, query: buildLegalQuery(followup.query) }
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
  lawReader?: boolean
}

const INTERNAL_SUBTITLE: Record<InternalRoute, string> = {
  "/rules": "Quy chuẩn AML",
  "/network": "Rửa tiền",
  "/model": "Mô hình",
}

const PLAIN_SOURCE_SUBTITLE: Record<string, string> = {
  banking_glossary: "Từ điển nghiệp vụ",
  legal_document: "Văn bản pháp lý",
  external_reference: "Tài liệu tham chiếu",
}

function resolveCitationHref(citation: ChatCitation): string | null {
  if (citation.source_type === "aml_rule") {
    const ruleId = citation.source_id
    return VALID_RULE_ID.test(ruleId)
      ? `/rules#${encodeURIComponent(ruleId)}`
      : "/rules"
  }
  if (citation.source_type === "db_analytics") {
    const sid = citation.source_id
    if (sid.startsWith("get_top_flagged_rules")) return "/rules"
    if (sid.startsWith("get_aml_drift")) return "/model"
    return "/network"
  }
  if (citation.source_type === "legal_document") return null
  const safe = sanitizeMarkdownHref(citation.reference)
  return safe?.external ? safe.href : null
}

/**
 * User-facing source entry: resolves to an internal staff screen, a verified `https:`
 * external site, or plain non-linked text when no safe href exists.
 */
export function formatSourceDisplay(citation: ChatCitation): SourceDisplay {
  const title =
    citation.source_type === "legal_document"
      ? humanizeLegalRef(citation.label)
      : citation.label
  const legal = buildCitedLegalMap([citation]).get(
    citation.source_id.toLowerCase(),
  )
  if (legal) {
    return {
      title,
      subtitle: "Văn bản pháp lý",
      href: legal.href,
      external: false,
      siteHost: null,
      lawReader: true,
    }
  }
  const href = resolveCitationHref(citation)
  if (href?.startsWith("https://")) {
    const host = new URL(href).hostname
    return {
      title,
      subtitle: host,
      href,
      external: true,
      siteHost: host,
    }
  }

  if (!href) {
    return {
      title,
      subtitle: PLAIN_SOURCE_SUBTITLE[citation.source_type] ?? "Nguồn nội bộ",
      href: null,
      external: false,
      siteHost: null,
    }
  }

  const internalTo = href === "/model" || href === "/network" ? href : "/rules"
  const internalHash = href.startsWith("/rules#")
    ? href.slice("/rules#".length)
    : undefined
  const subtitle = internalHash
    ? `${INTERNAL_SUBTITLE[internalTo]} · ${internalHash}`
    : INTERNAL_SUBTITLE[internalTo]

  return {
    title,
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
    const key = `${item.href ?? item.subtitle}::${item.title}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push(item)
  }
  return out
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

export interface CopilotConversationState {
  sessionId: string
  turns: ChatTurn[]
  draft: string
  pendingSince: number | null
  announcement: { id: string; text: string } | null
}

export type CopilotAction =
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
  | { type: "new_conversation"; nextSessionId: string }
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

export function createInitialCopilotState(
  sessionId: string,
): CopilotConversationState {
  return {
    sessionId,
    turns: [],
    draft: "",
    pendingSince: null,
    announcement: null,
  }
}

/** Pure state machine for copilot turns, retries (error turns only), feedback, and stale-session guards. */
export function copilotReducer(
  state: CopilotConversationState,
  action: CopilotAction,
): CopilotConversationState {
  switch (action.type) {
    case "set_draft":
      return action.draft === state.draft
        ? state
        : { ...state, draft: action.draft }

    case "send": {
      const query = action.query.trim()
      if (!query || state.pendingSince !== null) return state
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
      return copilotReducer(state, {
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

    case "new_conversation":
      return createInitialCopilotState(action.nextSessionId)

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
