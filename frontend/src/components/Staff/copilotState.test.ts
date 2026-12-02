/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import {
  describeCopilotTool,
  describeToolStatus,
  describeToolStep,
  formatCellValue,
  formatDuration,
  formatScopeSummary,
  formatSourceDisplay,
  parseInlineNodes,
  parseMarkdownBlocks,
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
  resolveCitationHref,
} from "./copilotState"

describe("safe Markdown parser", () => {
  test("parses headings, nested/ordered lists, and paragraphs", () => {
    const md = [
      "### Tổng hợp cảnh báo AML",
      "",
      "- **Số cảnh báo:** 164",
      "  - Kênh `ACH` chiếm 82.66%",
      "1. Bước một",
      "2. Bước hai",
      "",
      "*Lưu ý: chế độ chỉ đọc.*",
    ].join("\n")

    const blocks = parseMarkdownBlocks(md)
    expect(blocks).toEqual([
      { kind: "heading", level: 3, text: "Tổng hợp cảnh báo AML" },
      {
        kind: "list",
        ordered: false,
        items: [
          { text: "**Số cảnh báo:** 164", level: 0 },
          { text: "Kênh `ACH` chiếm 82.66%", level: 1 },
        ],
      },
      {
        kind: "list",
        ordered: true,
        items: [
          { text: "Bước một", level: 0 },
          { text: "Bước hai", level: 0 },
        ],
      },
      { kind: "paragraph", text: "*Lưu ý: chế độ chỉ đọc.*" },
    ])
  })

  test("parses nested bold with code and italic without leaking backticks", () => {
    const nodes = parseInlineNodes(
      "Quyết định **Bỏ qua (`dismiss`)**, **Theo dõi (*watch*)**, và `PASS_THROUGH`.",
    )
    expect(nodes).toEqual([
      { kind: "text", value: "Quyết định " },
      {
        kind: "bold",
        children: [
          { kind: "text", value: "Bỏ qua (" },
          { kind: "code", value: "dismiss" },
          { kind: "text", value: ")" },
        ],
      },
      { kind: "text", value: ", " },
      {
        kind: "bold",
        children: [
          { kind: "text", value: "Theo dõi (" },
          { kind: "italic", children: [{ kind: "text", value: "watch" }] },
          { kind: "text", value: ")" },
        ],
      },
      { kind: "text", value: ", và " },
      { kind: "code", value: "PASS_THROUGH" },
      { kind: "text", value: "." },
    ])
  })

  test("formats numbers and backend numeric strings cleanly across all formats", () => {
    expect(formatCellValue(null)).toBe("–")
    expect(formatCellValue(undefined)).toBe("–")
    expect(formatCellValue(true, "bool")).toBe("Có")
    expect(formatCellValue(false, "bool")).toBe("Không")
    expect(formatCellValue("Có", "bool")).toBe("Có")
    expect(formatCellValue(482773, "int")).toBe("482.773")
    expect(formatCellValue("164", "int")).toBe("164")
    expect(formatCellValue("14820450.00", "usd")).toBe("14.820.450,00 USD")
    expect(formatCellValue("82.66%", "pct")).toBe("82,66%")
    expect(formatCellValue(0.034, "pct")).toBe("0,034%")
    expect(formatCellValue(0.9891, "score")).toBe("0,9891")
    expect(formatCellValue("0.236", "score")).toBe("0,236")
  })
})

describe("agent thinking stages and tool metadata", () => {
  test("describes all 11 AML & legal tools with Vietnamese title and purpose", () => {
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
    ).toBe("/network")

    expect(
      resolveCitationHref({
        source_type: "external_reference",
        source_id: "PASS_THROUGH",
        reference: "https://en.wikipedia.org/wiki/Money_laundering",
      }),
    ).toBe("https://en.wikipedia.org/wiki/Money_laundering")
  })

  test("formats data scope summary and maps rule labels", () => {
    expect(formatScopeSummary(null)).toBeNull()
    expect(
      formatScopeSummary({
        calendar_mode: "file",
        start_date: "2022-09-07",
        end_date: "2022-09-10",
        fx_version: "fx_v1",
        is_mock: true,
      }),
    ).toBe(
      "2022-09-07 – 2022-09-10 (lịch file) · USD ước tính (fx_v1) · Dữ liệu mô phỏng",
    )
    expect(
      formatScopeSummary({
        calendar_mode: "business",
        start_date: "2026-11-29",
        end_date: "2026-11-29",
      }),
    ).toBe("2026-11-29 (lịch nghiệp vụ)")
    expect(RULE_CATEGORY_LABEL.velocity).toBe("Luật tốc độ")
    expect(RULE_ROLE_LABEL.feature_and_evidence).toBe("Đặc trưng và bằng chứng")
    expect(RULE_PARAM_LABEL.PSI_FLAG_THRESHOLD).toBe("Ngưỡng cảnh báo PSI")
  })

  test("formats Adap-style human tool steps and clean sources", () => {
    expect(
      describeToolStep({
        name: "get_aml_trends",
        status: "ok",
        args_summary: "2022-09-07..2022-09-10 (file) · group_by=payment_format",
      }),
    ).toEqual({
      verb: "Đã xem xu hướng cảnh báo",
      object: "07/09/2022 – 10/09/2022 · theo kênh thanh toán",
    })

    expect(
      describeToolStep({
        name: "get_aml_rule_detail",
        status: "not_found",
        args_summary: "rule=unknown",
      }),
    ).toEqual({
      verb: "Đã tra quy chuẩn",
      object: "không tìm thấy",
    })

    expect(
      formatSourceDisplay({
        source_type: "db_analytics",
        source_id: "get_aml_summary[0]",
        label: "Tổng hợp cảnh báo AML",
        reference: "postgres:alert,review_case,decision,drift_report",
      }),
    ).toEqual({
      title: "Tổng hợp cảnh báo AML",
      subtitle: "Agentic KYC/AML · Rửa tiền",
      href: "/network",
      external: false,
      siteHost: null,
      internalTo: "/network",
      internalHash: undefined,
    })

    expect(
      formatSourceDisplay({
        source_type: "aml_rule",
        source_id: "PASS_THROUGH",
        label: "Chi tiết quy chuẩn AML",
        reference: "code:ekyc.risk.aml.rules",
      }),
    ).toEqual({
      title: "Chi tiết quy chuẩn AML",
      subtitle: "Agentic KYC/AML · Quy chuẩn AML · PASS_THROUGH",
      href: "/rules#PASS_THROUGH",
      external: false,
      siteHost: null,
      internalTo: "/rules",
      internalHash: "PASS_THROUGH",
    })

    expect(
      formatSourceDisplay({
        source_type: "legal_document",
        source_id: "LPCRT_2022/D28",
        label: "14/2022/QH15 · Điều 28",
        reference:
          "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
      }),
    ).toEqual({
      title: "14/2022/QH15 · Điều 28",
      subtitle: "datafiles.chinhphu.vn",
      href: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
      external: true,
      siteHost: "datafiles.chinhphu.vn",
    })
  })
})
