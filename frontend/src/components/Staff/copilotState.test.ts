/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import {
  buildSuggestions,
  dedupeSources,
  describeToolStatus,
  describeToolStep,
  formatCellValue,
  formatContextLine,
  formatDuration,
  formatIsoDay,
  formatScopeSummary,
  formatSourceDisplay,
  parseInlineNodes,
  parseMarkdownBlocks,
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
  sanitizeMarkdownHref,
} from "./copilotState"

describe("URL sanitization for safe Markdown and citations", () => {
  test("allows https and same-origin paths while blocking unsafe schemes", () => {
    expect(
      sanitizeMarkdownHref("https://datafiles.chinhphu.vn/doc.pdf"),
    ).toEqual({
      href: "https://datafiles.chinhphu.vn/doc.pdf",
      external: true,
    })
    expect(sanitizeMarkdownHref("/rules#PASS_THROUGH")).toEqual({
      href: "/rules#PASS_THROUGH",
      external: false,
    })
    expect(sanitizeMarkdownHref("#section-1")).toEqual({
      href: "#section-1",
      external: false,
    })
    expect(
      sanitizeMarkdownHref(
        "https://app.example.com/rules#T1",
        "https://app.example.com",
      ),
    ).toEqual({
      href: "/rules#T1",
      external: false,
    })
    expect(
      sanitizeMarkdownHref(
        "http://localhost:5173/network",
        "http://localhost:5173",
      ),
    ).toEqual({
      href: "/network",
      external: false,
    })

    // Blocked schemes and spoofing vectors
    expect(sanitizeMarkdownHref("javascript:alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("JAVASCRIPT:alert(1)")).toBeNull()
    expect(
      sanitizeMarkdownHref("data:text/html,<script>alert(1)</script>"),
    ).toBeNull()
    expect(sanitizeMarkdownHref("vbscript:msgbox(1)")).toBeNull()
    expect(sanitizeMarkdownHref("http://insecure.example.com/doc")).toBeNull()
    expect(sanitizeMarkdownHref("//evil.example.com/phish")).toBeNull()
    expect(sanitizeMarkdownHref("mailto:user@example.com")).toBeNull()
    expect(sanitizeMarkdownHref("https://example.com/\u0000bad")).toBeNull()
    expect(sanitizeMarkdownHref("")).toBeNull()
  })
})

describe("safe Markdown parser", () => {
  test("parses headings, nested/ordered lists, blockquotes, fenced code, and paragraphs", () => {
    const md = [
      "### Tổng hợp cảnh báo AML",
      "",
      "- **Số cảnh báo:** 164",
      "  - Kênh `ACH` chiếm 82,66%",
      "1. Bước một",
      "2. Bước hai",
      "",
      "> Trích Điều 28 Luật PCRT",
      "",
      "```",
      "PASS_THROUGH",
      "```",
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
          { text: "Kênh `ACH` chiếm 82,66%", level: 1 },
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
      { kind: "blockquote", lines: ["Trích Điều 28 Luật PCRT"] },
      { kind: "code", language: "", code: "PASS_THROUGH" },
      { kind: "paragraph", text: "*Lưu ý: chế độ chỉ đọc.*" },
    ])
  })

  test("parses nested bold, italic, code, and safe links while disarming unsafe links", () => {
    const nodes = parseInlineNodes(
      "Xem [PASS_THROUGH](/rules#PASS_THROUGH), [Luật PCRT](https://chinhphu.vn/a.pdf), [bẫy](javascript:alert(1)), **Bỏ qua (`dismiss`)**, và *ghi chú*.",
    )
    expect(nodes).toEqual([
      { kind: "text", value: "Xem " },
      {
        kind: "link",
        href: "/rules#PASS_THROUGH",
        external: false,
        children: [{ kind: "text", value: "PASS_THROUGH" }],
      },
      { kind: "text", value: ", " },
      {
        kind: "link",
        href: "https://chinhphu.vn/a.pdf",
        external: true,
        children: [{ kind: "text", value: "Luật PCRT" }],
      },
      { kind: "text", value: ", " },
      { kind: "text", value: "bẫy" },
      { kind: "text", value: ", " },
      {
        kind: "bold",
        children: [
          { kind: "text", value: "Bỏ qua (" },
          { kind: "code", value: "dismiss" },
          { kind: "text", value: ")" },
        ],
      },
      { kind: "text", value: ", và " },
      { kind: "italic", children: [{ kind: "text", value: "ghi chú" }] },
      { kind: "text", value: "." },
    ])
  })

  test("keeps raw HTML as plain text tokens without interpreting tags", () => {
    const payload = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    expect(parseInlineNodes(payload)).toEqual([
      { kind: "text", value: payload },
    ])
  })
})

describe("formatting, empty state context, and suggestions", () => {
  test("formats dates, durations, and numeric cells in Vietnamese locale", () => {
    expect(formatIsoDay("2022-09-08")).toBe("08/09/2022")
    expect(formatIsoDay("not-a-date")).toBe("not-a-date")

    expect(formatDuration(0)).toBe("0 ms")
    expect(formatDuration(245)).toBe("245 ms")
    expect(formatDuration(1450)).toBe("1,5 s")

    expect(formatCellValue(null)).toBe("–")
    expect(formatCellValue(undefined)).toBe("–")
    expect(formatCellValue(true, "bool")).toBe("Có")
    expect(formatCellValue(false, "bool")).toBe("Không")
    expect(formatCellValue("Có", "bool")).toBe("Có")
    expect(formatCellValue("2022-09-08", "date")).toBe("08/09/2022")
    expect(formatCellValue(482773, "int")).toBe("482.773")
    expect(formatCellValue("164", "int")).toBe("164")
    expect(formatCellValue("14820450.00", "usd")).toBe("14.820.450,00 USD")
    expect(formatCellValue("82.66%", "pct")).toBe("82,66%")
    expect(formatCellValue(0.034, "pct")).toBe("0,034%")
    expect(formatCellValue(0.9891, "score")).toBe("0,9891")
    expect(formatCellValue("0.236", "score")).toBe("0,236")
  })

  test("builds empty state context line with replay days, rule count, and legal doc count", () => {
    expect(formatContextLine(undefined)).toBeNull()
    expect(
      formatContextLine({
        has_data: true,
        run_id: "run_1",
        file_start: "2022-09-07",
        file_end: "2022-09-10",
        rule_count: 33,
        legal_doc_count: 3,
      }),
    ).toBe(
      "Tra cứu cảnh báo (07/09/2022 – 10/09/2022), 33 quy chuẩn AML và 3 văn bản pháp lý PCRT.",
    )
    expect(
      formatContextLine({
        has_data: false,
        rule_count: 33,
        legal_doc_count: 3,
      }),
    ).toBe(
      "Tra cứu 33 quy chuẩn AML và 3 văn bản pháp lý PCRT (chưa có dữ liệu giao dịch).",
    )
  })

  test("empty state suggestions carry no hardcoded dates and adapt when data is absent", () => {
    const withData = buildSuggestions({
      has_data: true,
      file_start: "2022-09-07",
      file_end: "2022-09-10",
      rule_count: 33,
      legal_doc_count: 3,
    })
    const withoutData = buildSuggestions({
      has_data: false,
      rule_count: 33,
      legal_doc_count: 3,
    })
    expect(withData.length).toBe(4)
    expect(withoutData.length).toBe(4)
    for (const s of [...withData, ...withoutData]) {
      expect(s.label).not.toMatch(/\d{4}-\d{2}-\d{2}|\d{2}\/\d{2}\/\d{4}/)
      expect(s.query).not.toMatch(/\d{4}-\d{2}-\d{2}|\d{2}\/\d{2}\/\d{4}/)
    }
    expect(withData[0].query).toContain("ngày gần nhất")
    expect(withoutData[0].query).not.toContain("ngày gần nhất")
  })

  test("formats data scope summary in Vietnamese without internal jargon", () => {
    expect(formatScopeSummary(null)).toBeNull()
    expect(
      formatScopeSummary({
        calendar_mode: "file",
        start_date: "2022-09-07",
        end_date: "2022-09-10",
        fx_version: "fx_v1",
        is_mock: true,
      }),
    ).toBe("07/09/2022 – 10/09/2022 · USD ước tính · Dữ liệu mô phỏng")
    expect(
      formatScopeSummary({
        calendar_mode: "business",
        start_date: "2026-11-29",
        end_date: "2026-11-29",
      }),
    ).toBe("29/11/2026")
    expect(RULE_CATEGORY_LABEL.velocity).toBe("Luật tốc độ")
    expect(RULE_ROLE_LABEL.feature_and_evidence).toBe("Đặc trưng và bằng chứng")
    expect(RULE_PARAM_LABEL.PSI_FLAG_THRESHOLD).toBe("Ngưỡng cảnh báo PSI")
  })
})

describe("tool steps and citations", () => {
  test("describes real tool steps with Vietnamese label, target, status, and latency", () => {
    expect(describeToolStatus("ok")).toEqual({ label: "Hoàn tất", tone: "ok" })
    expect(describeToolStatus("empty").tone).toBe("empty")
    expect(describeToolStatus("not_found").tone).toBe("not_found")
    expect(describeToolStatus("error")).toEqual({ label: "Lỗi", tone: "error" })

    expect(
      describeToolStep({
        name: "get_aml_trends",
        status: "ok",
        latency_ms: 34,
        args_summary: "2022-09-07..2022-09-10 (file) · group_by=payment_format",
      }),
    ).toEqual({
      label: "Phân tích xu hướng cảnh báo",
      target: "07/09/2022 – 10/09/2022 · theo kênh thanh toán",
      status: { label: "Hoàn tất", tone: "ok" },
      duration: "34 ms",
      latencyMs: 34,
    })

    expect(
      describeToolStep({
        name: "get_legal_article",
        status: "ok",
        latency_ms: 1200,
        args_summary: "ref=LPCRT_2022/D28/K1",
      }),
    ).toEqual({
      label: "Đọc điều khoản pháp lý",
      target: "Luật PCRT 2022 (Điều 28, Khoản 1)",
      status: { label: "Hoàn tất", tone: "ok" },
      duration: "1,2 s",
      latencyMs: 1200,
    })

    expect(
      describeToolStep({
        name: "get_aml_rule_detail",
        status: "not_found",
        latency_ms: 4,
        args_summary: "rule=unknown",
      }),
    ).toEqual({
      label: "Tra cứu quy chuẩn AML",
      target: "",
      status: { label: "Không tìm thấy", tone: "not_found" },
      duration: "4 ms",
      latencyMs: 4,
    })

    // Unknown tool falls back cleanly without leaking snake_case
    expect(
      describeToolStep({
        name: "some_new_tool",
        status: "ok",
        latency_ms: 9,
        args_summary: null,
      }).label,
    ).toBe("Tra cứu dữ liệu")
  })

  test("formats and deduplicates internal and external sources safely", () => {
    expect(
      formatSourceDisplay({
        source_type: "db_analytics",
        source_id: "get_aml_summary[0]",
        label: "Tổng hợp cảnh báo AML",
        reference: "postgres:alert,review_case",
      }),
    ).toEqual({
      title: "Tổng hợp cảnh báo AML",
      subtitle: "Rửa tiền",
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
      subtitle: "Quy chuẩn AML · PASS_THROUGH",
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

    // Unsafe external citation URL is not exposed as an external href
    const unsafe = formatSourceDisplay({
      source_type: "external_reference",
      source_id: "bad",
      label: "Link lỗi",
      reference: "javascript:alert(1)",
    })
    expect(unsafe.external).toBe(false)
    expect(unsafe.href).toBeNull()

    const deduped = dedupeSources([
      {
        source_type: "aml_rule",
        source_id: "PASS_THROUGH",
        label: "PASS_THROUGH",
        reference: "code:rules",
      },
      {
        source_type: "aml_rule",
        source_id: "PASS_THROUGH",
        label: "PASS_THROUGH",
        reference: "code:rules",
      },
    ])
    expect(deduped).toHaveLength(1)
  })
})
