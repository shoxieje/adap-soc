import type { AmlRules, LawBacklink, LegalRefOut, RuleDetail } from "@/client"
import { mockAmlRules, mockReadLaw } from "./copilot"

const mockReasonRules = [
  ["FAN_IN_COUNTERPARTIES", "Số người gửi đến trong 1 giờ"],
  ["FAN_OUT_COUNTERPARTIES", "Số người nhận trong 1 giờ"],
  ["TXN_COUNT", "Số lần chuyển đi trong 1 giờ"],
] as const

const extraRules: RuleDetail[] = [
  {
    rule_id: "RAPID_FAN_IN",
    name_vi: "Gom tiền nhanh",
    category: "velocity",
    role: "feature_and_evidence",
    exact_logic: "Nhận tiền từ ít nhất 3 tài khoản khác nhau trong một giờ.",
    parameters: { RAPID_FAN_IN_MIN: 3 },
    source_code_ref: "ekyc/risk/aml/rules.py",
    reviewer_guidance: "Xem các tài khoản gửi có liên quan với nhau hay không.",
    auto_locks_account: false,
  },
  {
    rule_id: "BURST_OUT",
    name_vi: "Chuyển dồn dập",
    category: "velocity",
    role: "feature_and_evidence",
    exact_logic: "Gửi ít nhất 10 giao dịch trong một giờ.",
    parameters: { BURST_OUT_MIN: 10 },
    source_code_ref: "ekyc/risk/aml/rules.py",
    reviewer_guidance: "Xem lịch sử gửi tiền trong khung giờ cảnh báo.",
    auto_locks_account: false,
  },
  ...mockReasonRules.map(
    ([rule_id, name_vi]): RuleDetail => ({
      rule_id,
      name_vi,
      category: "model_reason",
      role: "shap_reason_code",
      exact_logic: name_vi,
      parameters: {},
      source_code_ref: "ekyc/risk/aml/labels.py",
      reviewer_guidance: "Đối chiếu với các giao dịch trong khung giờ.",
      auto_locks_account: false,
    }),
  ),
]

export const mockShapCodes: Readonly<Record<string, string>> = {
  in_n: "FAN_IN_COUNTERPARTIES",
  out_n: "FAN_OUT_COUNTERPARTIES",
  n_out: "TXN_COUNT",
  pass: "PASS_THROUGH",
}

const ruleProvisions: Readonly<Record<string, string>> = {
  PASS_THROUGH: "LPCRT_2022/D28/K1",
  BURST_OUT: "LPCRT_2022/D28/K2",
  RAPID_FAN_IN: "LPCRT_2022/D28/K2",
  RAPID_FAN_OUT: "LPCRT_2022/D28/K2",
}

const law = mockReadLaw("LPCRT_2022")

function resolveMockRuleRefs(code: string): LegalRefOut[] {
  const node = law?.nodes.find((item) => item.ref === ruleProvisions[code])
  if (!law || !node) return []
  return [
    {
      ref: node.ref,
      doc_id: node.doc_id,
      doc_number: law.document.doc_number,
      title: law.document.title,
      path: node.path,
      source_url: node.source_url,
      effective_from: node.effective_from,
    },
  ]
}

const rules = [...mockAmlRules().rules, ...extraRules].map((rule) => ({
  ...rule,
  legal_refs: resolveMockRuleRefs(rule.rule_id),
  references: rule.references?.filter((ref) => ref.kind !== "law"),
}))

const rulesByCode = new Map(rules.map((rule) => [rule.rule_id, rule]))

export function mockRules(): AmlRules {
  return { rules }
}

export function mockRuleLegalRefs(code: string): LegalRefOut[] {
  return rulesByCode.get(code)?.legal_refs ?? []
}

export function mockLawReader(docId: string): ReturnType<typeof mockReadLaw> {
  const tree = mockReadLaw(docId)
  if (!tree) return undefined
  const cited_by: Record<string, LawBacklink[]> = {}
  for (const rule of rules) {
    for (const ref of rule.legal_refs) {
      if (ref.doc_id !== docId) continue
      cited_by[ref.ref] ??= []
      cited_by[ref.ref].push({
        kind: "rule",
        id: rule.rule_id,
        label: rule.name_vi,
      })
    }
  }
  if (docId === "LPCRT_2022") {
    const term: LawBacklink = {
      kind: "glossary",
      id: "chia_nho_giao_dich",
      label: "Chia nhỏ giao dịch",
    }
    for (const ref of [
      "LPCRT_2022/D28/K2",
      "LPCRT_2022/D29/K3",
      "LPCRT_2022/D33a/K1",
    ]) {
      cited_by[ref] ??= []
      cited_by[ref].push(term)
    }
  }
  return { ...tree, cited_by }
}
