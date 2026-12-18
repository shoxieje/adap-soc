/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"
import { AxiosError, AxiosHeaders } from "axios"

import type { ChatCitation, ChatResponse, Conversation } from "@/client"
import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  humanizeLegalRef,
} from "@/components/References/references"
import { formatIsoDay } from "@/lib/format"
import { setLocale } from "@/lib/i18n"
import { sendOnce } from "@/lib/idempotent"
import {
  assistantReducer,
  buildLegalQuery,
  buildSuggestions,
  chatFailureText,
  createInitialAssistantState,
  describeToolStatus,
  describeToolStep,
  formatAssistantFollowup,
  formatCellValue,
  formatContextLine,
  formatScopeSummary,
  groupReasons,
  groupSources,
  isConversationBusy,
  parseInlineNodes,
  parseMarkdownBlocks,
  percentBarValue,
  RULE_CATEGORY_LABEL,
  RULE_ROLE_LABEL,
  retryOnConversationBusy,
  sanitizeMarkdownHref,
  stripMarkdownForSpeech,
} from "./assistantState"

afterEach(() => setLocale("en"))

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
      "Xem [quy chuẩn](/rules), [Tài liệu](https://chinhphu.vn/a.pdf), [bẫy](javascript:alert(1)), **Bỏ qua (`dismiss`)**, và *ghi chú*.",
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
        children: [{ kind: "text", value: "Tài liệu" }],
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

  test("formats dates and numeric cells in English default and Vietnamese locale", () => {
    expect(formatIsoDay("2022-09-08")).toBe("Sep 8, 2022")
    expect(formatIsoDay("not-a-date")).toBe("not-a-date")

    expect(formatCellValue(null)).toBe("–")
    expect(formatCellValue(undefined)).toBe("–")
    expect(formatCellValue(true, "bool")).toBe("Yes")
    expect(formatCellValue(false, "bool")).toBe("No")
    expect(formatCellValue("Có", "bool")).toBe("Yes")
    expect(formatCellValue("2022-09-08", "date")).toBe("Sep 8, 2022")
    expect(formatCellValue(482773, "int")).toBe("482,773")
    expect(formatCellValue("164", "int")).toBe("164")
    expect(formatCellValue("14820450.00", "usd")).toBe("14,820,450 USD")
    expect(formatCellValue("14820450.05", "usd")).toBe("14,820,450 USD")
    expect(formatCellValue("6035579638.46", "usd")).toBe("6,035,579,638 USD")
    expect(formatCellValue("999.5", "usd")).toBe("999.50 USD")
    expect(formatCellValue("2477288687.5", "decimal")).toBe("2,477,288,688")
    expect(formatCellValue("236.57", "decimal")).toBe("236.57")
    expect(formatCellValue("82.66%", "pct")).toBe("82.66%")
    expect(formatCellValue(0.034, "pct")).toBe("0.034%")
    expect(formatCellValue(0.9891, "score")).toBe("0.9891")
    expect(formatCellValue("0.236", "score")).toBe("0.236")

    setLocale("vi")
    expect(formatIsoDay("2022-09-08")).toBe("08/09/2022")
    expect(formatCellValue(true, "bool")).toBe("Có")
    expect(formatCellValue(false, "bool")).toBe("Không")
    expect(formatCellValue(482773, "int")).toBe("482.773")
    expect(formatCellValue("999.5", "usd")).toBe("999,50 USD")
    expect(formatCellValue("82.66%", "pct")).toBe("82,66%")
  })

  test("builds empty state context line with replay days, rule count, and legal doc count", () => {
    expect(formatContextLine(undefined)).toBeNull()
    expect(
      formatContextLine({
        has_data: true,
        run_id: "run_1",
        business_start: "2026-11-26",
        business_end: "2026-11-29",
        rule_count: 33,
        legal_doc_count: 3,
      }),
    ).toBe(
      "Searching alerts (Nov 26, 2026 – Nov 29, 2026), 33 AML rules and 3 AML legal documents.",
    )
    expect(
      formatContextLine({
        has_data: false,
        rule_count: 33,
        legal_doc_count: 3,
      }),
    ).toBe(
      "Searching 33 AML rules and 3 AML legal documents (no transaction data yet).",
    )
  })

  test("empty state suggestions carry no hardcoded dates and adapt when data is absent", () => {
    const withData = buildSuggestions({
      has_data: true,
      business_start: "2026-11-26",
      business_end: "2026-11-29",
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
    expect(withData[0].query).toContain("latest day")
    expect(withoutData[0].query).not.toContain("latest day")
  })

  test("formats data scope summary in English default without internal jargon", () => {
    expect(formatScopeSummary(null)).toBeNull()
    expect(
      formatScopeSummary({
        calendar_mode: "file",
        start_date: "2022-09-07",
        end_date: "2022-09-10",
        fx_version: "fx_v1",
        is_mock: true,
      }),
    ).toBe("Sep 7, 2022 – Sep 10, 2022 · Estimated USD · Simulated data")
    expect(
      formatScopeSummary({
        calendar_mode: "business",
        start_date: "2026-11-29",
        end_date: "2026-11-29",
      }),
    ).toBe("Nov 29, 2026")
    expect(RULE_CATEGORY_LABEL.velocity).toBe("Velocity rules")
    expect(RULE_ROLE_LABEL.feature_and_evidence).toBe("Signal & evidence")
  })
})

describe("tool steps and citations", () => {
  test("describes real tool steps with localized label, target and status", () => {
    expect(describeToolStatus("ok")).toEqual({ label: "Done", tone: "ok" })
    expect(describeToolStatus("empty").tone).toBe("empty")
    expect(describeToolStatus("not_found").tone).toBe("not_found")
    expect(describeToolStatus("error")).toEqual({
      label: "Error",
      tone: "error",
    })

    expect(
      describeToolStep({
        name: "get_aml_trends",
        status: "ok",
        latency_ms: 34,
        args_summary: "2022-09-07..2022-09-10 (file) · group_by=payment_format",
      }),
    ).toEqual({
      label: "Analyze alert trends",
      target: "Sep 7, 2022 – Sep 10, 2022 · by payment channel",
      status: { label: "Done", tone: "ok" },
    })

    expect(
      describeToolStep({
        name: "get_legal_article",
        status: "ok",
        latency_ms: 1200,
        args_summary: "ref=LPCRT_2022/D28/K1",
      }),
    ).toEqual({
      label: "Read legal article",
      target: "AML Law 2022, Article 28, Clause 1",
      status: { label: "Done", tone: "ok" },
    })

    expect(
      describeToolStep({
        name: "search_legal_articles",
        status: "ok",
        latency_ms: 2,
        args_summary: "doc=QD11_2023",
      }).target,
    ).toBe("Decision 11/2023")

    expect(
      describeToolStep({
        name: "get_aml_rule_detail",
        status: "not_found",
        latency_ms: 4,
        args_summary: "rule=unknown",
      }),
    ).toEqual({
      label: "Look up AML rule",
      target: "",
      status: { label: "Not found", tone: "not_found" },
    })

    // Unknown tool falls back cleanly without leaking snake_case
    expect(
      describeToolStep({
        name: "some_new_tool",
        status: "ok",
        latency_ms: 9,
        args_summary: null,
      }).label,
    ).toBe("Data lookup")
  })

  test("groups sources by the place they lead to, each once", () => {
    const law = (ref: string, label: string) => ({
      source_type: "legal_document" as const,
      source_id: ref,
      label,
      reference: `/laws/LPCRT_2022#${ref}`,
      source_url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/x.pdf#page=18",
    })
    expect(
      groupSources([
        {
          source_type: "db_analytics",
          source_id: "get_aml_summary[0]",
          label: "Tổng hợp cảnh báo AML",
          reference: "postgres:alert",
        },
        {
          source_type: "db_analytics",
          source_id: "get_aml_drift_and_network_overview[0]",
          label: "Độ trôi và mạng lưới",
          reference: "postgres:drift_report",
        },
        law("LPCRT_2022/D28", "Luật PCRT › Điều 28"),
        law("LPCRT_2022/D29", "Luật PCRT › Điều 29"),
        law("LPCRT_2022/D28", "Luật PCRT › Điều 28"),
        {
          source_type: "aml_rule",
          source_id: "PASS_THROUGH",
          label: "Chuyển tiếp",
          reference: "code:rules",
        },
        {
          source_type: "banking_glossary",
          source_id: "structuring",
          label: "Chia nhỏ giao dịch",
          reference: "",
        },
        {
          source_type: "external_reference",
          source_id: "fatf",
          label: "FATF Recommendations",
          reference: "https://www.fatf-gafi.org/en/recommendations.html",
        },
      ]),
    ).toEqual([
      {
        key: "data:/network",
        kind: "data",
        title: "AML Alerts",
        href: "/network",
        items: ["Tổng hợp cảnh báo AML"],
      },
      {
        key: "data:/model",
        kind: "data",
        title: "AML Model · score shift",
        href: "/model",
        items: ["Độ trôi và mạng lưới"],
      },
      {
        key: "law:LPCRT_2022",
        kind: "law",
        title: "AML Law 2022",
        href: "/laws/LPCRT_2022#LPCRT_2022/D28",
        items: ["Article 28", "Article 29"],
      },
      {
        key: "rule",
        kind: "rule",
        title: "AML Rules",
        href: "/rules#PASS_THROUGH",
        items: ["PASS_THROUGH · Chuyển tiếp"],
      },
      {
        key: "glossary",
        kind: "glossary",
        title: "Banking Glossary",
        href: null,
        items: ["Chia nhỏ giao dịch"],
      },
      {
        key: "web:fatf-gafi.org",
        kind: "web",
        title: "fatf-gafi.org",
        href: "https://www.fatf-gafi.org/en/recommendations.html",
        host: "fatf-gafi.org",
        items: ["FATF Recommendations"],
      },
    ])
  })

  test("a source with no safe page to open is kept, unlinked", () => {
    const [unsafe, unread] = groupSources([
      {
        source_type: "external_reference",
        source_id: "bad",
        label: "Link lỗi",
        reference: "javascript:alert(1)",
      },
      {
        source_type: "legal_document",
        source_id: "LPCRT_2022/D28",
        label: "Luật PCRT 2022, Điều 28",
        reference: "LPCRT_2022/D28",
      },
    ])
    expect(unsafe.href).toBeNull()
    expect(unsafe.host).toBeUndefined()
    expect(unread.href).toBeNull()
    expect(unread.items).toEqual(["Article 28"])
  })

  test("humanizes internal legal refs and builds localized queries", () => {
    expect(humanizeLegalRef("LPCRT_2022/D28")).toBe("AML Law 2022, Article 28")
    expect(humanizeLegalRef("LPCRT_2022/D28/K1")).toBe(
      "AML Law 2022, Article 28, Clause 1",
    )
    expect(humanizeLegalRef("LPCRT_2022/D33a/K1")).toBe(
      "AML Law 2022, Article 33a, Clause 1",
    )
    expect(humanizeLegalRef("TT27_2025/D7/K2/Pa")).toBe(
      "Circular 27/2025, Article 7, Clause 2, Point a",
    )
    expect(humanizeLegalRef("QD11_2023/D3")).toBe("Decision 11/2023, Article 3")
    expect(buildLegalQuery("LPCRT_2022/D28/K1")).toBe(
      "What does AML Law 2022, Article 28, Clause 1 cover?",
    )
    expect(buildLegalQuery("LPCRT_2022/D28")).toBe(
      "What does AML Law 2022, Article 28 cover?",
    )
    expect(
      formatAssistantFollowup({ label: "View K1", query: "LPCRT_2022/D28/K1" }),
    ).toEqual({
      label: "Read AML Law 2022, Article 28, Clause 1",
      query: "What does AML Law 2022, Article 28, Clause 1 cover?",
    })

    setLocale("vi")
    expect(humanizeLegalRef("LPCRT_2022/D28/K1")).toBe(
      "Luật PCRT 2022, Điều 28, Khoản 1",
    )
    expect(buildLegalQuery("LPCRT_2022/D28/K1")).toBe(
      "Luật PCRT 2022, Điều 28, Khoản 1 quy định gì?",
    )
    expect(
      formatAssistantFollowup({ label: "Xem K1", query: "LPCRT_2022/D28/K1" }),
    ).toEqual({
      label: "Đọc Luật PCRT 2022, Điều 28, Khoản 1",
      query: "Luật PCRT 2022, Điều 28, Khoản 1 quy định gì?",
    })
  })
})

describe("cited rule refs in Markdown", () => {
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
      { kind: "code", value: "score >= T1" },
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

describe("assistant conversation reducer", () => {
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
    let state = createInitialAssistantState("sess-1")
    state = assistantReducer(state, { type: "set_draft", draft: "  Tóm tắt  " })
    expect(state.draft).toBe("  Tóm tắt  ")

    // Blank send is ignored
    expect(
      assistantReducer(state, {
        type: "send",
        query: "   ",
        userTurnId: "u-0",
        now: 1000,
      }),
    ).toBe(state)

    state = assistantReducer(state, {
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
      assistantReducer(state, {
        type: "send",
        query: "Câu khác",
        userTurnId: "u-2",
        now: 1100,
      }),
    ).toBe(state)

    state = assistantReducer(state, {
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
    state = assistantReducer(state, {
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
      assistantReducer(state, {
        type: "retry_error",
        errorTurnId: "msg-1",
        now: 2000,
      }),
    ).toBe(state)
  })

  test("handles error turns, retry on error only, opening a conversation, and stale-session guard", () => {
    let state = createInitialAssistantState("sess-1")
    state = assistantReducer(state, {
      type: "send",
      query: "Kiểm tra",
      userTurnId: "u-1",
      now: 1000,
    })

    // Stale answer/error from another session is ignored
    expect(
      assistantReducer(state, {
        type: "receive_answer",
        sessionId: "sess-old",
        response: okResponse,
      }),
    ).toBe(state)
    expect(
      assistantReducer(state, {
        type: "receive_error",
        sessionId: "sess-old",
        errorId: "err-old",
        message: "Lỗi cũ",
      }),
    ).toBe(state)

    state = assistantReducer(state, {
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

    const sendingNext = assistantReducer(state, {
      type: "send",
      query: "Câu tiếp theo",
      userTurnId: "u-2",
      now: 1600,
    })
    const answered = assistantReducer(sendingNext, {
      type: "receive_answer",
      sessionId: "sess-1",
      response: okResponse,
    })
    expect(
      assistantReducer(answered, {
        type: "retry_error",
        errorTurnId: "err-1",
        now: 2000,
      }),
    ).toBe(answered)
    expect(
      assistantReducer(answered, {
        type: "receive_answer",
        sessionId: "sess-1",
        response: okResponse,
      }),
    ).toBe(answered)

    // Retry removes the error turn and marks pending again
    state = assistantReducer(state, {
      type: "retry_error",
      errorTurnId: "err-1",
      now: 2000,
    })
    expect(state.pendingSince).toBe(2000)
    expect(state.turns).toHaveLength(1)

    // Opening another conversation resets turns and swaps sessionId; old responses are ignored
    const reset = assistantReducer(state, {
      type: "open_conversation",
      sessionId: "sess-2",
      stored: false,
    })
    expect(reset.sessionId).toBe("sess-2")
    expect(reset.turns).toEqual([])
    expect(reset.pendingSince).toBeNull()
    expect(
      assistantReducer(reset, {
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

describe("stored conversations", () => {
  const stored: Conversation = {
    id: "sess-9",
    title: "Quy chuẩn PASS_THROUGH",
    turns: [
      {
        question: "Giải thích PASS_THROUGH",
        response: {
          message_id: "m-1",
          status: "ok",
          answer_markdown: "PASS_THROUGH là luật chuyển tiếp.",
          citations: [],
          tools_called: [],
          latency_ms: 10,
        },
        feedback: { rating: "down", comment: null },
      },
    ],
  }

  test("a stored conversation loads its turns once, and only into its own id", () => {
    const opened = assistantReducer(createInitialAssistantState("sess-1"), {
      type: "open_conversation",
      sessionId: "sess-9",
      stored: true,
    })
    expect(opened.loading).toBe(true)
    expect(
      assistantReducer(opened, {
        type: "send",
        query: "Câu hỏi",
        userTurnId: "u-1",
        now: 1,
      }),
    ).toBe(opened)
    expect(
      assistantReducer(opened, {
        type: "load_conversation",
        conversation: { ...stored, id: "sess-other" },
      }),
    ).toBe(opened)

    const loaded = assistantReducer(opened, {
      type: "load_conversation",
      conversation: stored,
    })
    expect(loaded.loading).toBe(false)
    expect(loaded.turns).toEqual([
      { id: "q-m-1", role: "user", content: "Giải thích PASS_THROUGH" },
      {
        id: "m-1",
        role: "assistant",
        content: "PASS_THROUGH là luật chuyển tiếp.",
        response: stored.turns[0].response,
        feedback: { rating: "down", comment: "" },
      },
    ])
    expect(
      assistantReducer(loaded, {
        type: "load_conversation",
        conversation: stored,
      }),
    ).toBe(loaded)
  })

  test("a new conversation is not loading", () => {
    expect(createInitialAssistantState("sess-1").loading).toBe(false)
  })
})

describe("cited legal refs in Markdown", () => {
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

  test("resolves formatted refs", () => {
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

  test("only a citation can set the Markdown link destination", () => {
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

describe("CONVERSATION_BUSY retry and failure text", () => {
  const config = { headers: new AxiosHeaders() }
  const httpError = (status: number, detail?: unknown) =>
    new AxiosError(String(status), "ERR_BAD_RESPONSE", config, null, {
      status,
      statusText: "",
      headers: {},
      config,
      data: detail === undefined ? {} : { detail },
    })

  test("identifies only 409 CONVERSATION_BUSY", () => {
    expect(
      isConversationBusy(httpError(409, { code: "CONVERSATION_BUSY" })),
    ).toBe(true)
    expect(
      isConversationBusy(httpError(409, { code: "IDEMPOTENCY_IN_PROGRESS" })),
    ).toBe(false)
    expect(isConversationBusy(httpError(409, "CONVERSATION_BUSY"))).toBe(false)
    expect(
      isConversationBusy(httpError(500, { code: "CONVERSATION_BUSY" })),
    ).toBe(false)
    expect(isConversationBusy(new Error("boom"))).toBe(false)
  })

  test("re-sends once via sendOnce under a new idempotency key on CONVERSATION_BUSY", async () => {
    const keys: string[] = []
    let failed = false
    const result = await retryOnConversationBusy(() =>
      sendOnce(
        async (headers) => {
          keys.push(headers["Idempotency-Key"])
          if (!failed) {
            failed = true
            throw httpError(409, { code: "CONVERSATION_BUSY" })
          }
          return "ok"
        },
        async () => {},
      ),
    )
    expect(result).toBe("ok")
    expect(keys.length).toBe(2)
    expect(keys[0]).not.toBe(keys[1])
  })

  test("stops after one retry and surfaces the another-tab message", async () => {
    const keys: string[] = []
    let caught: unknown
    try {
      await retryOnConversationBusy(() =>
        sendOnce(
          async (headers) => {
            keys.push(headers["Idempotency-Key"])
            throw httpError(409, { code: "CONVERSATION_BUSY" })
          },
          async () => {},
        ),
      )
    } catch (err) {
      caught = err
    }
    expect(keys.length).toBe(2)
    expect(keys[0]).not.toBe(keys[1])
    expect(isConversationBusy(caught)).toBe(true)
    expect(chatFailureText(caught)).toBe(
      "This conversation is being updated in another tab. Please try again.",
    )
    setLocale("vi")
    expect(chatFailureText(caught)).toBe(
      "Cuộc trò chuyện này đang được cập nhật ở tab khác. Vui lòng thử lại.",
    )
  })

  test("does not retry other errors under a new key", async () => {
    let calls = 0
    await expect(
      retryOnConversationBusy(async () => {
        calls += 1
        throw httpError(422, { code: "INVALID_QUERY" })
      }),
    ).rejects.toBeInstanceOf(AxiosError)
    expect(calls).toBe(1)
  })
})

describe("groupReasons", () => {
  test("merges a family repeated across reasons, keeping first-seen order", () => {
    expect(
      groupReasons(
        "Hình thức thanh toán: ACH; Hình thức thanh toán: Bitcoin · Số tiền của giao dịch · Hình thức thanh toán: ACH",
      ),
    ).toEqual([
      { label: "Hình thức thanh toán", values: ["ACH", "Bitcoin"] },
      { label: "Số tiền của giao dịch", values: [] },
    ])
  })

  test("a value holding parentheses or commas stays whole", () => {
    expect(
      groupReasons(
        "Hình thức thanh toán: chuyển khoản ngân hàng (wire, SWIFT)",
      ),
    ).toEqual([
      {
        label: "Hình thức thanh toán",
        values: ["chuyển khoản ngân hàng (wire, SWIFT)"],
      },
    ])
  })

  test("empty text has no reasons", () => {
    expect(groupReasons("  ")).toEqual([])
  })
})
