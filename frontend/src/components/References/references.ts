import type { ChatCitation, ChatResponse, LegalRefOut } from "@/client"
import { getLocale, localizedRecord, tx } from "@/lib/i18n"

/**
 * Link only references vouched for by this object's server data: the assistant's
 * response citations, the alert's hits and their legal_refs, a rule's own
 * legal_refs, or the rules and glossary terms that cite a law-reader node.
 * Structured reason codes come from their own evidence rows. Link destinations
 * come from those records. Text alone never supplies a destination.
 */
const VALID_RULE_ID = /^[A-Za-z0-9_]+$/

export interface CitedRuleInfo {
  ruleId: string
  href: string
  nameVi: string | null
}

export type RuleTextSegment =
  | { kind: "text"; value: string }
  | { kind: "rule"; rule: CitedRuleInfo }

/**
 * Build the lookup map of linkable AML rule ids for ONE assistant response.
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

  return buildRuleMap(
    citations
      .filter((citation) => citation.source_type === "aml_rule")
      .map((citation) => ({
        ruleId: citation.source_id,
        nameVi: blockNames.get(citation.source_id) || citation.label.trim(),
      })),
  )
}

export function buildRuleMap(
  rows: Iterable<{ ruleId: string; nameVi?: string | null }>,
): Map<string, CitedRuleInfo> {
  const out = new Map<string, CitedRuleInfo>()
  for (const { ruleId, nameVi } of rows) {
    if (!VALID_RULE_ID.test(ruleId) || out.has(ruleId)) continue
    out.set(ruleId, {
      ruleId,
      href: `/rules#${ruleId}`,
      nameVi: nameVi || null,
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

const LEGAL_PATH = String.raw`(?:C[IVXLCDM]+(?:\/M\d+)?|D\d+[a-z]?(?:\/K\d+[a-z]?(?:\/P(?:dd|[a-z]))?)?)`
const LEGAL_ID = new RegExp(String.raw`^[A-Z][A-Z0-9_]+(?:\/${LEGAL_PATH})?$`)
const PDF_HOSTS = new Set(["datafiles.chinhphu.vn", "congbaocdn.chinhphu.vn"])
const RAW_LEGAL = String.raw`(?:[A-Z][A-Z0-9_]+\/${LEGAL_PATH}|LPCRT_2022|TT27_2025|QD11_2023)`
const DOC_NAME = String.raw`(?:Luật\s+(?:PCRT(?:\s+2022)?|Phòng,?\s+chống\s+rửa\s+tiền)|AML\s+Law(?:\s+2022)?|14/2022/QH15|(?:Thông\s+tư\s+|TT\s+|Circular\s+)?27/2025(?:/TT-NHNN)?|(?:Quyết\s+định\s+|QĐ\s+|Decision\s+)?11/2023(?:/QĐ-TTg)?)`
const PROVISION = [
  // Point and clause before the article, as in "điểm a khoản 1 Điều 28" or "Point a, Clause 1, Article 28".
  String.raw`(?:điểm\s+(?<rp>[a-zđ])[\s,]+)?khoản\s+(?<rk>\d+[a-z]?)[\s,]+điều\s+(?<rd>\d+[a-z]?)`,
  String.raw`điều\s+(?<d>\d+[a-z]?)(?:[\s,]+khoản\s+(?<k>\d+[a-z]?))?(?:[\s,]+điểm\s+(?<p>[a-zđ]))?`,
  String.raw`(?:point\s+(?<erp>[a-zđ])[\s,]+)?clause\s+(?<erk>\d+[a-z]?)[\s,]+article\s+(?<erd>\d+[a-z]?)`,
  String.raw`article\s+(?<ed>\d+[a-z]?)(?:[\s,]+clause\s+(?<ek>\d+[a-z]?))?(?:[\s,]+point\s+(?<ep>[a-zđ]))?`,
  // A relative reference needs a unique exact match in the object's citations.
  String.raw`điểm\s+(?<sp>[a-zđ])(?:[\s,]+khoản\s+(?<sk>\d+[a-z]?))?`,
  String.raw`khoản\s+(?<ck>\d+[a-z]?)`,
].join("|")
const LEGAL_MENTION = new RegExp(
  String.raw`(?<![\p{L}\p{M}\p{N}_/])(?:(?<raw>${RAW_LEGAL})|(?:(?<before>${DOC_NAME})[\s,]+)?(?:${PROVISION})(?:[\s,]+(?:(?:của|of)\s+)?(?<after>${DOC_NAME}))?|(?<document>${DOC_NAME}))(?![\p{L}\p{M}\p{N}_/])`,
  "giu",
)

export function officialPdfUrl(href: string | null | undefined): URL | null {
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
  return buildLegalMap(
    citations.flatMap((citation) => {
      const ref = citation.source_id
      return citation.source_type === "legal_document" &&
        citation.reference === legalReaderHref(ref) &&
        citation.source_url
        ? [{ ref, path: citation.label, source_url: citation.source_url }]
        : []
    }),
  )
}

function legalReaderHref(ref: string): string {
  return `/laws/${ref.split("/")[0]}#${ref}`
}

export function buildLegalMap(
  rows: Iterable<Pick<LegalRefOut, "ref" | "path" | "source_url">>,
): Map<string, CitedLegalInfo> {
  const result = new Map<string, CitedLegalInfo>()
  for (const { ref, path, source_url } of rows) {
    const source = officialPdfUrl(source_url)
    if (!LEGAL_ID.test(ref) || !source || !/^#page=[1-9]\d*$/.test(source.hash))
      continue
    result.set(ref.toLowerCase(), {
      ref,
      href: legalReaderHref(ref),
      sourceUrl: source.href,
      path,
    })
  }
  return result
}

export function namesLegalRef(text: string): boolean {
  return text.search(LEGAL_MENTION) >= 0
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
      const {
        raw,
        before,
        after,
        document,
        rd,
        rk,
        rp,
        d,
        k,
        p,
        erd,
        erk,
        erp,
        ed,
        ek,
        ep,
        sp,
        sk,
        ck,
      } = match.groups ?? {}
      let legal: CitedLegalInfo | undefined
      if (raw) {
        legal = citedLegal.get(raw.toLowerCase())
      } else if (document) {
        const doc = namedDocument(document)
        if (doc) legal = citedLegal.get(doc)
      } else {
        const firstDoc = namedDocument(before)
        const lastDoc = namedDocument(after)
        if (firstDoc && lastDoc && firstDoc !== lastDoc) continue
        const doc = firstDoc ?? lastDoc
        if (
          !doc &&
          /^[\s,]+(?:(?:của|of)\s+)?(?:Bộ luật|Luật|Thông tư|Quyết định|Nghị quyết|Nghị định|Law|Circular|Decision|Decree|Resolution)(?![\p{L}\p{M}\p{N}_])/iu.test(
            text.slice(match.index + match[0].length),
          )
        ) {
          continue
        }
        const article = rd ?? d ?? erd ?? ed
        const clause = rk ?? k ?? erk ?? ek ?? sk ?? ck
        const point = (rp ?? p ?? erp ?? ep ?? sp)?.toLowerCase()
        const suffix = [
          article && `/d${article}`,
          clause && `/k${clause}`,
          point && `/p${point === "đ" ? "dd" : point}`,
        ]
          .filter(Boolean)
          .join("")
          .toLowerCase()
        if (article && doc) {
          legal = citedLegal.get(doc + suffix)
        } else {
          const matches = [...citedLegal.entries()].filter(
            ([ref]) =>
              ref.endsWith(suffix) && (!doc || ref.startsWith(`${doc}/`)),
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

export interface References {
  citedRules?: ReadonlyMap<string, CitedRuleInfo>
  citedLegal?: ReadonlyMap<string, CitedLegalInfo>
}

export type RefSegment =
  | LegalTextSegment
  | { kind: "ruleRef"; rule: CitedRuleInfo }

export function tokenizeRefs(text: string, refs?: References): RefSegment[] {
  return tokenizeLegalRefs(text, refs?.citedLegal).flatMap(
    (legal): RefSegment[] =>
      legal.kind === "legalRef"
        ? [legal]
        : tokenizeRuleRefs(legal.value, refs?.citedRules).map((part) =>
            part.kind === "rule" ? { kind: "ruleRef", rule: part.rule } : part,
          ),
  )
}

const DOC_LABEL: Record<string, string> = localizedRecord({
  LPCRT_2022: ["AML Law 2022", "Luật PCRT 2022"],
  TT27_2025: ["Circular 27/2025", "Thông tư 27/2025"],
  QD11_2023: ["Decision 11/2023", "Quyết định 11/2023"],
})

/** Humanize an internal legal ref (`LPCRT_2022/D28/K1`) into the active locale. */
export function humanizeLegalRef(ref: string): string {
  const m = ref.match(
    /^([A-Z0-9_]+)\/D(\d+[A-Za-z]?)(?:\/K(\d+[A-Za-z]?))?(?:\/P([A-Za-z0-9]+))?$/,
  )
  if (!m) return DOC_LABEL[ref] ?? ref
  const doc = DOC_LABEL[m[1]] ?? tx("Legal document", "Văn bản pháp lý")
  const parts = [`${tx("Article", "Điều")} ${m[2]}`]
  if (m[3]) parts.push(`${tx("Clause", "Khoản")} ${m[3]}`)
  if (m[4]) parts.push(`${tx("Point", "Điểm")} ${m[4] === "dd" ? "đ" : m[4]}`)
  return `${doc}, ${parts.join(", ")}`
}

/** Label for a provision displayed on its own. */
export function legalRefLabel(ref: string): string {
  const [doc, provision] = humanizeLegalRef(ref).split(
    /, (?=(?:Điều|Article) )/,
  )
  if (!provision) return doc
  if (getLocale() === "vi") {
    return `${provision.replace(/, (Khoản|Điểm)/g, (_, part: string) => ` ${part.toLowerCase()}`)} ${doc}`
  }
  return `${provision}, ${doc}`
}
