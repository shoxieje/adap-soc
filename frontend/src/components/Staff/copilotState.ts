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
