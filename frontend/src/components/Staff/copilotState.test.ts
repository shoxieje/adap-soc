/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import type { ChatCitation, ChatResponse } from "@/client"
import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  buildLegalQuery,
  buildSuggestions,
  copilotReducer,
  createInitialCopilotState,
  dedupeSources,
  describeToolStatus,
  describeToolStep,
  formatCellValue,
  formatContextLine,
  formatCopilotFollowup,
  formatDuration,
  formatIsoDay,
  formatScopeSummary,
  formatSourceDisplay,
  humanizeLegalRef,
  parseInlineNodes,
  parseMarkdownBlocks,
  percentBarValue,
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
  sanitizeMarkdownHref,
  stripMarkdownForSpeech,
  tokenizeLegalRefs,
  tokenizeRuleRefs,
} from "./copilotState"

describe("URL sanitization for safe Markdown and citations", () => {
  test("allows https and same-origin paths while blocking unsafe schemes and bypasses", () => {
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
    expect(
      sanitizeMarkdownHref("/rules?view=all#PASS_THROUGH", "https://app.test"),
    ).toEqual({
      href: "/rules?view=all#PASS_THROUGH",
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

    // Backslash and protocol-relative open-redirect bypasses
    expect(sanitizeMarkdownHref("/\\x")).toBeNull()
    expect(sanitizeMarkdownHref("/\\x", "https://app.example.com")).toBeNull()
    expect(sanitizeMarkdownHref("/\\x", "https://x")).toBeNull()
    expect(sanitizeMarkdownHref("/\\/x")).toBeNull()
    expect(sanitizeMarkdownHref("/\\/x", "https://app.example.com")).toBeNull()
    expect(sanitizeMarkdownHref("/\\evil.com")).toBeNull()
    expect(sanitizeMarkdownHref("/\\/evil.com")).toBeNull()
    expect(sanitizeMarkdownHref("//x")).toBeNull()
    expect(sanitizeMarkdownHref("//evil.example.com/phish")).toBeNull()
    expect(sanitizeMarkdownHref("///evil.example.com")).toBeNull()
    expect(sanitizeMarkdownHref("/rules/..//x", "https://app.test")).toBeNull()
    expect(
      sanitizeMarkdownHref("https://app.test//x", "https://app.test"),
    ).toBeNull()
    expect(sanitizeMarkdownHref("\\evil.example.com")).toBeNull()

    // Blocked schemes and entity-encoded schemes
    expect(sanitizeMarkdownHref("javascript:alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("JAVASCRIPT:alert(1)")).toBeNull()
    expect(
      sanitizeMarkdownHref("data:text/html,<script>alert(1)</script>"),
    ).toBeNull()
    expect(sanitizeMarkdownHref("vbscript:msgbox(1)")).toBeNull()
    expect(sanitizeMarkdownHref("&#106;avascript:alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("&#x6a;avascript:alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("javascript&#58;alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("java&#x09;script:alert(1)")).toBeNull()
    expect(sanitizeMarkdownHref("&#100;ata:text/html,hi")).toBeNull()
    expect(sanitizeMarkdownHref("http://insecure.example.com/doc")).toBeNull()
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
      "Xem [quy chuẩn](/rules), [Luật PCRT](https://chinhphu.vn/a.pdf), [bẫy](javascript:alert(1)), **Bỏ qua (`dismiss`)**, và *ghi chú*.",
    )
    expect(nodes).toEqual([
      { kind: "text", value: "Xem " },
      {
        kind: "link",
        href: "/rules",
        external: false,
        children: [{ kind: "text", value: "quy chuẩn" }],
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
  test("draws bars from declared percentages within the scale", () => {
    expect(percentBarValue("25.5%", "pct")).toBe(25.5)
    expect(percentBarValue(0, "pct")).toBe(0)
    expect(percentBarValue(25, "int")).toBeNull()
    expect(percentBarValue(-2, "pct")).toBeNull()
    expect(percentBarValue(101, "pct")).toBeNull()
    expect(percentBarValue(null, "pct")).toBeNull()
  })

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
      target: "Luật PCRT 2022, Điều 28, Khoản 1",
      status: { label: "Hoàn tất", tone: "ok" },
      duration: "1,2 s",
      latencyMs: 1200,
    })

    expect(
      describeToolStep({
        name: "search_legal_articles",
        status: "ok",
        latency_ms: 2,
        args_summary: "doc=QD11_2023",
      }).target,
    ).toBe("Quyết định 11/2023")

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
        label: "Luật PCRT › Điều 28",
        reference: "/laws/LPCRT_2022#LPCRT_2022/D28",
        source_url:
          "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf#page=18",
      }),
    ).toEqual({
      title: "Luật PCRT › Điều 28",
      subtitle: "Văn bản pháp lý",
      href: "/laws/LPCRT_2022#LPCRT_2022/D28",
      external: false,
      siteHost: null,
      lawReader: true,
    })

    // URL-less glossary and legal sources stay plain text (never fall back to /network)
    const plainGlossary = formatSourceDisplay({
      source_type: "banking_glossary",
      source_id: "structuring",
      label: "Chia nhỏ giao dịch (Structuring)",
      reference: "code:ekyc.risk.aml.glossary",
    })
    expect(plainGlossary).toEqual({
      title: "Chia nhỏ giao dịch (Structuring)",
      subtitle: "Từ điển nghiệp vụ",
      href: null,
      external: false,
      siteHost: null,
    })
    expect(plainGlossary.internalTo).toBeUndefined()

    const plainLegal = formatSourceDisplay({
      source_type: "legal_document",
      source_id: "LPCRT_2022/D28",
      label: "Luật PCRT 2022, Điều 28",
      reference: "LPCRT_2022/D28",
    })
    expect(plainLegal).toEqual({
      title: "Luật PCRT 2022, Điều 28",
      subtitle: "Văn bản pháp lý",
      href: null,
      external: false,
      siteHost: null,
    })
    expect(plainLegal.internalTo).toBeUndefined()

    // Unsafe external citation URL is not exposed as an external href or /network link
    const unsafe = formatSourceDisplay({
      source_type: "external_reference",
      source_id: "bad",
      label: "Link lỗi",
      reference: "javascript:alert(1)",
    })
    expect(unsafe.external).toBe(false)
    expect(unsafe.href).toBeNull()
    expect(unsafe.internalTo).toBeUndefined()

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

  test("humanizes internal legal refs and builds Vietnamese queries", () => {
    expect(humanizeLegalRef("LPCRT_2022/D28")).toBe("Luật PCRT 2022, Điều 28")
    expect(humanizeLegalRef("LPCRT_2022/D28/K1")).toBe(
      "Luật PCRT 2022, Điều 28, Khoản 1",
    )
    expect(humanizeLegalRef("LPCRT_2022/D33a/K1")).toBe(
      "Luật PCRT 2022, Điều 33a, Khoản 1",
    )
    expect(humanizeLegalRef("TT27_2025/D7/K2/Pa")).toBe(
      "Thông tư 27/2025, Điều 7, Khoản 2, Điểm a",
    )
    expect(humanizeLegalRef("QD11_2023/D3")).toBe("Quyết định 11/2023, Điều 3")
    expect(buildLegalQuery("LPCRT_2022/D28/K1")).toBe(
      "Luật PCRT 2022, Điều 28, Khoản 1 quy định gì?",
    )
    expect(buildLegalQuery("LPCRT_2022/D28")).toBe(
      "Luật PCRT 2022, Điều 28 quy định gì?",
    )
    expect(
      formatCopilotFollowup({ label: "Xem K1", query: "LPCRT_2022/D28/K1" }),
    ).toEqual({
      label: "Đọc Luật PCRT 2022, Điều 28, Khoản 1",
      query: "Luật PCRT 2022, Điều 28, Khoản 1 quy định gì?",
    })
  })
})

describe("cited AML rule reference tokenizer", () => {
  const citations: ChatCitation[] = [
    {
      source_type: "aml_rule",
      source_id: "PASS_THROUGH",
      label: "Luật tốc độ PASS_THROUGH",
      reference: "backend/ekyc/risk/aml/rules.py",
    },
    {
      source_type: "aml_rule",
      source_id: "T1",
      label: "Chính sách kích hoạt cảnh báo AML T1",
      reference: "backend/ekyc/policy/engine.py",
    },
    {
      source_type: "aml_rule",
      source_id: "list_aml_rules[0]",
      label: "Danh mục quy chuẩn AML",
      reference: "code:rules",
    },
    {
      source_type: "db_analytics",
      source_id: "RAPID_FAN_OUT",
      label: "Not an aml_rule citation",
      reference: "postgres:alert",
    },
  ]

  const citedRules = buildCitedRuleMap(citations, [
    {
      kind: "rule",
      rule_id: "PASS_THROUGH",
      name_vi: "Trung chuyển nhanh",
      category: "velocity",
      role: "feature_and_evidence",
      exact_logic: "Logic",
      reviewer_guidance: "Guidance",
      source_code_ref: "rules.py",
    },
  ])

  test("maps only valid aml_rule citations and prefers rule block name_vi over citation label", () => {
    expect(citedRules.size).toBe(2)
    expect(citedRules.get("PASS_THROUGH")).toEqual({
      ruleId: "PASS_THROUGH",
      href: "/rules#PASS_THROUGH",
      nameVi: "Trung chuyển nhanh",
    })
    expect(citedRules.get("T1")).toEqual({
      ruleId: "T1",
      href: "/rules#T1",
      nameVi: "Chính sách kích hoạt cảnh báo AML T1",
    })
    expect(citedRules.has("list_aml_rules[0]")).toBe(false)
    expect(citedRules.has("RAPID_FAN_OUT")).toBe(false)
  })

  test("tokenizes linked ids, leaves unknown and partial tokens plain, handles multiple and repeated ids", () => {
    expect(tokenizeRuleRefs("Xem PASS_THROUGH.", citedRules)).toEqual([
      { kind: "text", value: "Xem " },
      {
        kind: "rule",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: "." },
    ])

    // Unknown id stays plain text
    expect(
      tokenizeRuleRefs("So với RAPID_FAN_OUT và BURST_OUT.", citedRules),
    ).toEqual([{ kind: "text", value: "So với RAPID_FAN_OUT và BURST_OUT." }])

    // Partial tokens do not match
    expect(
      tokenizeRuleRefs(
        "PASS_THROUGH_DAYS và X_PASS_THROUGH và T10 không khớp PASS_THROUGH.",
        citedRules,
      ),
    ).toEqual([
      {
        kind: "text",
        value: "PASS_THROUGH_DAYS và X_PASS_THROUGH và T10 không khớp ",
      },
      {
        kind: "rule",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: "." },
    ])

    // Several ids and same id twice
    expect(
      tokenizeRuleRefs(
        "PASS_THROUGH kết hợp T1; PASS_THROUGH không tự khoá.",
        citedRules,
      ),
    ).toEqual([
      {
        kind: "rule",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: " kết hợp " },
      {
        kind: "rule",
        rule: {
          ruleId: "T1",
          href: "/rules#T1",
          nameVi: "Chính sách kích hoạt cảnh báo AML T1",
        },
      },
      { kind: "text", value: "; " },
      {
        kind: "rule",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: " không tự khoá." },
    ])
  })

  test("uses cited destinations inside code spans and instead of model-authored rule links", () => {
    const nodes = parseInlineNodes(
      "Luật `PASS_THROUGH` và `RAPID_FAN_OUT`, biểu thức `score >= T1`, liên kết [PASS_THROUGH](https://x.test) và [BURST_OUT](/rules#BURST_OUT).",
      undefined,
      citedRules,
    )
    expect(nodes).toEqual([
      { kind: "text", value: "Luật " },
      {
        kind: "ruleRef",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: " và " },
      { kind: "code", value: "RAPID_FAN_OUT" },
      { kind: "text", value: ", biểu thức " },
      {
        kind: "code",
        value: "score >= T1",
        segments: [
          { kind: "text", value: "score >= " },
          {
            kind: "rule",
            rule: {
              ruleId: "T1",
              href: "/rules#T1",
              nameVi: "Chính sách kích hoạt cảnh báo AML T1",
            },
          },
        ],
      },
      { kind: "text", value: ", liên kết " },
      {
        kind: "ruleRef",
        rule: {
          ruleId: "PASS_THROUGH",
          href: "/rules#PASS_THROUGH",
          nameVi: "Trung chuyển nhanh",
        },
      },
      { kind: "text", value: " và " },
      { kind: "text", value: "BURST_OUT" },
      { kind: "text", value: "." },
    ])
  })

  test("uses the citation even when a rule URL path or hash is percent-encoded", () => {
    expect(
      parseInlineNodes(
        "[Quy chuẩn](/%72ules#PASS%5FTHROUGH) [Mã khác](/%72ules#BURST_OUT)",
        "https://app.test",
        citedRules,
      ),
    ).toEqual([
      {
        kind: "link",
        href: "/rules#PASS_THROUGH",
        external: false,
        children: [{ kind: "text", value: "Quy chuẩn" }],
      },
      { kind: "text", value: " " },
      { kind: "text", value: "Mã khác" },
    ])
  })
})

describe("copilot conversation reducer", () => {
  const okResponse: ChatResponse = {
    message_id: "msg-1",
    status: "ok",
    answer_markdown: "Có **189** cảnh báo tại `PASS_THROUGH`.",
    blocks: [],
    scope: null,
    followups: [],
    citations: [],
    tools_called: [],
    latency_ms: 120,
  }

  test("handles send, answer, feedback, and live-region announcement", () => {
    let state = createInitialCopilotState("sess-1")
    state = copilotReducer(state, { type: "set_draft", draft: "  Tóm tắt  " })
    expect(state.draft).toBe("  Tóm tắt  ")

    // Blank send is ignored
    expect(
      copilotReducer(state, {
        type: "send",
        query: "   ",
        userTurnId: "u-0",
        now: 1000,
      }),
    ).toBe(state)

    state = copilotReducer(state, {
      type: "send",
      query: state.draft,
      userTurnId: "u-1",
      now: 1000,
    })
    expect(state.draft).toBe("")
    expect(state.pendingSince).toBe(1000)
    expect(state.turns).toEqual([
      { id: "u-1", role: "user", content: "Tóm tắt" },
    ])

    // Double send while pending is ignored
    expect(
      copilotReducer(state, {
        type: "send",
        query: "Câu khác",
        userTurnId: "u-2",
        now: 1100,
      }),
    ).toBe(state)

    state = copilotReducer(state, {
      type: "receive_answer",
      sessionId: "sess-1",
      response: okResponse,
    })
    expect(state.pendingSince).toBeNull()
    expect(state.turns).toHaveLength(2)
    expect(state.turns[1]?.id).toBe("msg-1")
    expect(state.announcement).toEqual({
      id: "msg-1",
      text: "Có 189 cảnh báo tại PASS_THROUGH.",
    })

    // Saving feedback updates only the matching turn
    state = copilotReducer(state, {
      type: "save_feedback",
      sessionId: "sess-1",
      messageId: "msg-1",
      rating: "up",
      comment: "Rõ ràng",
    })
    const answer = state.turns[1]
    expect(answer?.role === "assistant" && answer.feedback).toEqual({
      rating: "up",
      comment: "Rõ ràng",
    })

    // Retrying a successful answer is a no-op (never drops recorded answers)
    expect(
      copilotReducer(state, {
        type: "retry_error",
        errorTurnId: "msg-1",
        now: 2000,
      }),
    ).toBe(state)
  })

  test("handles error turns, retry on error only, new conversation, and stale-session guard", () => {
    let state = createInitialCopilotState("sess-1")
    state = copilotReducer(state, {
      type: "send",
      query: "Kiểm tra",
      userTurnId: "u-1",
      now: 1000,
    })

    // Stale answer/error from another session is ignored
    expect(
      copilotReducer(state, {
        type: "receive_answer",
        sessionId: "sess-old",
        response: okResponse,
      }),
    ).toBe(state)
    expect(
      copilotReducer(state, {
        type: "receive_error",
        sessionId: "sess-old",
        errorId: "err-old",
        message: "Lỗi cũ",
      }),
    ).toBe(state)

    state = copilotReducer(state, {
      type: "receive_error",
      sessionId: "sess-1",
      errorId: "err-1",
      message: "Chưa trả lời được yêu cầu này.",
    })
    expect(state.pendingSince).toBeNull()
    expect(state.turns).toHaveLength(2)
    const error = state.turns[1]
    expect(error?.role === "assistant" && error.response.status).toBe("error")
    expect(state.announcement).toEqual({
      id: "err-1",
      text: "Chưa trả lời được yêu cầu này.",
    })

    const sendingNext = copilotReducer(state, {
      type: "send",
      query: "Câu tiếp theo",
      userTurnId: "u-2",
      now: 1600,
    })
    const answered = copilotReducer(sendingNext, {
      type: "receive_answer",
      sessionId: "sess-1",
      response: okResponse,
    })
    expect(
      copilotReducer(answered, {
        type: "retry_error",
        errorTurnId: "err-1",
        now: 2000,
      }),
    ).toBe(answered)
    expect(
      copilotReducer(answered, {
        type: "receive_answer",
        sessionId: "sess-1",
        response: okResponse,
      }),
    ).toBe(answered)

    // Retry removes the error turn and marks pending again
    state = copilotReducer(state, {
      type: "retry_error",
      errorTurnId: "err-1",
      now: 2000,
    })
    expect(state.pendingSince).toBe(2000)
    expect(state.turns).toHaveLength(1)

    // Starting a new conversation resets turns and swaps sessionId; old responses are ignored
    const reset = copilotReducer(state, {
      type: "new_conversation",
      nextSessionId: "sess-2",
    })
    expect(reset.sessionId).toBe("sess-2")
    expect(reset.turns).toEqual([])
    expect(reset.pendingSince).toBeNull()
    expect(
      copilotReducer(reset, {
        type: "receive_answer",
        sessionId: "sess-1",
        response: okResponse,
      }),
    ).toBe(reset)

    expect(
      stripMarkdownForSpeech(
        "Xem [Luật PCRT](https://chinhphu.vn/a(b).pdf) và **Điều 28** (`PASS_THROUGH`).",
      ),
    ).toBe("Xem Luật PCRT và Điều 28 (PASS_THROUGH).")
  })
})

describe("legal links", () => {
  const citation = (ref: string): ChatCitation => ({
    source_type: "legal_document",
    source_id: ref,
    label: "Đường dẫn tới điều khoản",
    reference: `/laws/${ref.split("/")[0]}#${ref}`,
    source_url: "https://datafiles.chinhphu.vn/law.pdf#page=18",
  })
  const refs = buildCitedLegalMap([
    citation("LPCRT_2022/D28/K1"),
    citation("QD11_2023/D3"),
    citation("TT27_2025/D3"),
  ])

  test("resolves raw, article-first, clause-first and document-qualified refs", () => {
    for (const text of [
      "LPCRT_2022/D28/K1",
      "Điều 28 khoản 1 Luật PCRT",
      "khoản 1 Điều 28",
    ]) {
      expect(tokenizeLegalRefs(text, refs)).toEqual([
        {
          kind: "legalRef",
          value: text,
          legal: refs.get("lpcrt_2022/d28/k1")!,
        },
      ])
    }
    const text = "Xem Điều 3 Quyết định 11/2023."
    expect(tokenizeLegalRefs(text, refs).map((part) => part.value)).toEqual([
      "Xem ",
      "Điều 3 Quyết định 11/2023",
      ".",
    ])
    expect(
      parseInlineNodes(
        "**`LPCRT_2022/D28/K1`**",
        undefined,
        undefined,
        refs,
      )[0],
    ).toEqual({
      kind: "bold",
      children: [
        {
          kind: "legalRef",
          value: "LPCRT_2022/D28/K1",
          legal: refs.get("lpcrt_2022/d28/k1")!,
        },
      ],
    })
  })

  test("leaves ambiguous, missing and longer uncited refs as plain text", () => {
    for (const text of [
      "Điều 3",
      "khoản 2 Điều 28",
      "Điều 28 khoản 1 Thông tư 27/2025",
      "LPCRT_2022/D28/K1/Pa",
    ]) {
      expect(tokenizeLegalRefs(text, refs)).toEqual([
        { kind: "text", value: text },
      ])
    }
    expect(tokenizeLegalRefs("khoản 1 Điều 28", new Map())).toEqual([
      { kind: "text", value: "khoản 1 Điều 28" },
    ])
  })

  test("only a citation can set either link destination", () => {
    expect(
      buildCitedLegalMap([
        { ...citation("LPCRT_2022/D28/K1"), reference: "https://example.com" },
        {
          ...citation("QD11_2023/D3"),
          source_url: "https://example.com/law.pdf#page=18",
        },
      ]).size,
    ).toBe(0)
    expect(
      parseInlineNodes(
        "[Điều 28 khoản 2](https://example.com)",
        undefined,
        undefined,
        refs,
      ),
    ).toEqual([{ kind: "text", value: "Điều 28 khoản 2" }])
    expect(
      parseInlineNodes(
        "[đọc thêm](/laws/LPCRT_2022#LPCRT_2022/D28)",
        undefined,
        undefined,
        refs,
      ),
    ).toEqual([{ kind: "text", value: "đọc thêm" }])
    expect(
      parseInlineNodes(
        "[Điều 28 khoản 1](https://example.com)",
        undefined,
        undefined,
        refs,
      ),
    ).toEqual([
      {
        kind: "legalRef",
        value: "Điều 28 khoản 1",
        legal: refs.get("lpcrt_2022/d28/k1")!,
      },
    ])
  })
})
