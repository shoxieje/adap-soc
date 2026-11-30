/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import {
  COPILOT_SESSION_KEY,
  clearCopilotSession,
  formatTableCell,
  getOrCreateCopilotSessionId,
  parseInlineTokens,
  parseMarkdownBlocks,
  resetCopilotSessionId,
  type StorageLike,
} from "./copilotState"

function memoryStorage(): StorageLike {
  const map = new Map<string, string>()
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => {
      map.set(k, v)
    },
    removeItem: (k) => {
      map.delete(k)
    },
  }
}

describe("copilot session_id lifecycle", () => {
  test("creates and persists one session_id across reads", () => {
    const store = memoryStorage()
    let counter = 0
    const makeId = () => `sess-${++counter}`

    const first = getOrCreateCopilotSessionId(store, makeId)
    const second = getOrCreateCopilotSessionId(store, makeId)
    expect(first).toBe("sess-1")
    expect(second).toBe("sess-1")
    expect(store.getItem(COPILOT_SESSION_KEY)).toBe("sess-1")
  })

  test("reset rotates session_id and clear removes it", () => {
    const store = memoryStorage()
    let counter = 0
    const makeId = () => `sess-${++counter}`

    getOrCreateCopilotSessionId(store, makeId)
    const rotated = resetCopilotSessionId(store, makeId)
    expect(rotated).toBe("sess-2")
    expect(store.getItem(COPILOT_SESSION_KEY)).toBe("sess-2")

    clearCopilotSession(store)
    expect(store.getItem(COPILOT_SESSION_KEY)).toBeNull()
  })
})

describe("safe Markdown parser", () => {
  test("parses headings, lists, and paragraphs", () => {
    const md = [
      "### Tổng hợp cảnh báo AML",
      "",
      "- **Số cảnh báo:** 164",
      "- Kênh `ACH` chiếm 82.66%",
      "",
      "*Lưu ý: chế độ chỉ đọc.*",
    ].join("\n")

    const blocks = parseMarkdownBlocks(md)
    expect(blocks).toEqual([
      { kind: "heading", level: 3, text: "Tổng hợp cảnh báo AML" },
      {
        kind: "list",
        items: ["**Số cảnh báo:** 164", "Kênh `ACH` chiếm 82.66%"],
      },
      { kind: "paragraph", text: "*Lưu ý: chế độ chỉ đọc.*" },
    ])
  })

  test("parses inline bold, code, and italic without HTML execution", () => {
    const tokens = parseInlineTokens(
      "Luật `PASS_THROUGH` có **90%–110%** (*D-041*).",
    )
    expect(tokens).toEqual([
      { kind: "text", value: "Luật " },
      { kind: "code", value: "PASS_THROUGH" },
      { kind: "text", value: " có " },
      { kind: "bold", value: "90%–110%" },
      { kind: "text", value: " (" },
      { kind: "italic", value: "D-041" },
      { kind: "text", value: ")." },
    ])
  })

  test("formats structured table cells cleanly", () => {
    expect(formatTableCell(null)).toBe("–")
    expect(formatTableCell(undefined)).toBe("–")
    expect(formatTableCell(true)).toBe("Có")
    expect(formatTableCell(false)).toBe("Không")
    expect(formatTableCell("11,240,120.00")).toBe("11,240,120.00")
  })
})
