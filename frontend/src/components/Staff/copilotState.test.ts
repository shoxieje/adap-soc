/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import {
  describeCopilotTool,
  describeToolStatus,
  formatDuration,
  formatTableCell,
  parseInlineTokens,
  parseMarkdownBlocks,
  resolveCitationHref,
} from "./copilotState"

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

describe("agent thinking stages and tool metadata", () => {
  test("describes all 12 AML, legal & web tools with Vietnamese title and purpose", () => {
    const tools = [
      "get_aml_summary",
      "get_aml_trends",
      "get_top_flagged_rules",
      "get_channel_and_currency_breakdown",
      "get_aml_drift_and_network_overview",
      "list_aml_rules",
      "get_aml_rule_detail",
      "lookup_banking_term",
      "get_legal_article",
      "search_legal_articles",
      "list_legal_documents",
    ]
    for (const name of tools) {
      const info = describeCopilotTool(name)
      expect(info.title).not.toBe(name)
      expect(info.purpose.length).toBeGreaterThan(20)
      expect(["analytics", "knowledge"]).toContain(info.category)
    }

    const unknown = describeCopilotTool("custom_future_tool")
    expect(unknown.title).toBe("custom_future_tool")
    expect(unknown.category).toBe("other")
  })

  test("maps tool statuses, duration formatting and citation links", () => {
    expect(describeToolStatus("ok")).toEqual({ label: "Hoàn tất", tone: "ok" })
    expect(describeToolStatus("empty").tone).toBe("empty")
    expect(describeToolStatus("not_found").tone).toBe("not_found")
    expect(describeToolStatus("error").tone).toBe("error")

    expect(formatDuration(0)).toBe("0 ms")
    expect(formatDuration(245)).toBe("245 ms")
    expect(formatDuration(1450)).toBe("1,5s")

    expect(
      resolveCitationHref({
        source_type: "aml_rule",
        source_id: "PASS_THROUGH",
        reference: "code:ekyc.risk.aml.rules",
      }),
    ).toBe("/rules#PASS_THROUGH")

    expect(
      resolveCitationHref({
        source_type: "aml_rule",
        source_id: "list_aml_rules[0]",
        reference: "code:ekyc.risk.aml.rules",
      }),
    ).toBe("/rules")

    expect(
      resolveCitationHref({
        source_type: "legal_document",
        source_id: "LPCRT_2022/D28",
        reference:
          "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
      }),
    ).toBe(
      "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
    )

    expect(
      resolveCitationHref({
        source_type: "db_analytics",
        source_id: "get_aml_summary[0]",
        reference: "db:alert",
      }),
    ).toBeNull()
  })
})
