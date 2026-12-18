import { afterEach, describe, expect, test } from "bun:test"
import type { ChatCitation } from "@/client"
import { setLocale } from "@/lib/i18n"
import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  buildLegalMap,
  buildRuleMap,
  humanizeLegalRef,
  legalRefLabel,
  tokenizeLegalRefs,
  tokenizeRefs,
  tokenizeRuleRefs,
} from "./references"

afterEach(() => setLocale("en"))

const refs = {
  citedRules: buildRuleMap([{ ruleId: "PASS_THROUGH", nameVi: "Chuyển tiếp" }]),
  citedLegal: buildLegalMap([
    {
      ref: "LPCRT_2022/D28/K1",
      path: "Luật PCRT › Điều 28 › Khoản 1",
      source_url: "https://datafiles.chinhphu.vn/law.pdf#page=18",
    },
  ]),
}

test("one object vouches for whole rule codes and exact provisions in the same text", () => {
  const parts = tokenizeRefs(
    "PASS_THROUGH_DAYS, BURST_OUT và PASS_THROUGH theo Điều 28 khoản 1 Luật PCRT. Xem khoản 2 Điều 28.",
    refs,
  )
  expect(parts).toEqual([
    { kind: "text", value: "PASS_THROUGH_DAYS, BURST_OUT và " },
    {
      kind: "ruleRef",
      rule: {
        ruleId: "PASS_THROUGH",
        nameVi: "Chuyển tiếp",
        href: "/rules#PASS_THROUGH",
      },
    },
    { kind: "text", value: " theo " },
    {
      kind: "legalRef",
      value: "Điều 28 khoản 1 Luật PCRT",
      legal: {
        ref: "LPCRT_2022/D28/K1",
        path: "Luật PCRT › Điều 28 › Khoản 1",
        href: "/laws/LPCRT_2022#LPCRT_2022/D28/K1",
        sourceUrl: "https://datafiles.chinhphu.vn/law.pdf#page=18",
      },
    },
    { kind: "text", value: ". Xem khoản 2 Điều 28." },
  ])
})

test("a named point links only when its scope identifies one exact vouched provision", () => {
  const first = {
    ref: "LPCRT_2022/D28/K1/Pa",
    path: "Luật PCRT › Điều 28 › Khoản 1 › Điểm a",
    source_url: "https://datafiles.chinhphu.vn/law.pdf#page=18",
  }
  const other = { ...first, ref: "LPCRT_2022/D29/K1/Pa" }
  for (const value of [
    "điểm a",
    "điểm a khoản 1 Điều 28",
    "Điều 28, khoản 1, điểm a",
  ]) {
    const parts = tokenizeRefs(value, { citedLegal: buildLegalMap([first]) })
    expect(parts).toMatchObject([
      { kind: "legalRef", value, legal: { ref: first.ref } },
    ])
  }
  for (const value of [
    "điểm a",
    "Điều 28, khoản 1, điểm b",
    "điểm a khoản 2 Điều 28",
    "trướcđiểm a",
    "điểm abc",
    "Điều 28 khoản 1 điểm a của Luật khác",
  ]) {
    expect(
      tokenizeRefs(value, { citedLegal: buildLegalMap([first, other]) }),
    ).toEqual([{ kind: "text", value }])
  }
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
})

describe("cited legal refs", () => {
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
  })

  test("resolves English legal mentions and localizes ref labels", () => {
    for (const text of [
      "Article 28, Clause 1 of AML Law 2022",
      "AML Law 2022, Article 28, Clause 1",
      "Clause 1, Article 28",
    ]) {
      expect(tokenizeLegalRefs(text, refs)).toEqual([
        {
          kind: "legalRef",
          value: text,
          legal: refs.get("lpcrt_2022/d28/k1")!,
        },
      ])
    }
    expect(humanizeLegalRef("LPCRT_2022/D28/K1")).toBe(
      "AML Law 2022, Article 28, Clause 1",
    )
    expect(legalRefLabel("LPCRT_2022/D28/K1")).toBe(
      "Article 28, Clause 1, AML Law 2022",
    )
    setLocale("vi")
    expect(humanizeLegalRef("LPCRT_2022/D28/K1")).toBe(
      "Luật PCRT 2022, Điều 28, Khoản 1",
    )
    expect(legalRefLabel("LPCRT_2022/D28/K1")).toBe(
      "Điều 28 khoản 1 Luật PCRT 2022",
    )
  })
})
