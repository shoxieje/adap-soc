import type { AmlRules, LawBacklink, LegalRefOut, RuleDetail } from "@/client"
import { tx } from "@/lib/i18n"
import { mockAmlRules, mockReadLaw } from "./assistant"

function buildExtraRules(): RuleDetail[] {
  const mockReasonRules: readonly (readonly [string, string, string])[] = [
    [
      "FAN_IN_COUNTERPARTIES",
      "Unique senders within 1 hour",
      "Số người gửi đến trong 1 giờ",
    ],
    [
      "FAN_OUT_COUNTERPARTIES",
      "Unique recipients within 1 hour",
      "Số người nhận trong 1 giờ",
    ],
    [
      "TXN_COUNT",
      "Outgoing transfers within 1 hour",
      "Số lần chuyển đi trong 1 giờ",
    ],
  ]

  return [
    {
      rule_id: "RAPID_FAN_IN",
      name_vi: tx("Rapid fan-in", "Gom tiền nhanh"),
      category: "velocity",
      role: "feature_and_evidence",
      exact_logic: tx(
        "Receives money from at least 3 different accounts within one hour.",
        "Nhận tiền từ ít nhất 3 tài khoản khác nhau trong một giờ.",
      ),
      parameters: { RAPID_FAN_IN_MIN: 3 },
      source_code_ref: "ekyc/risk/aml/rules.py",
      reviewer_guidance: tx(
        "Check whether the sending accounts are connected to each other.",
        "Xem các tài khoản gửi có liên quan với nhau hay không.",
      ),
      auto_locks_account: false,
    },
    {
      rule_id: "BURST_OUT",
      name_vi: tx("Rapid burst out", "Chuyển dồn dập"),
      category: "velocity",
      role: "feature_and_evidence",
      exact_logic: tx(
        "Sends at least 10 transactions within one hour.",
        "Gửi ít nhất 10 giao dịch trong một giờ.",
      ),
      parameters: { BURST_OUT_MIN: 10 },
      source_code_ref: "ekyc/risk/aml/rules.py",
      reviewer_guidance: tx(
        "Review the outgoing transfer history during the alert window.",
        "Xem lịch sử gửi tiền trong khung giờ cảnh báo.",
      ),
      auto_locks_account: false,
    },
    ...mockReasonRules.map(
      ([rule_id, en, vi]): RuleDetail => ({
        rule_id,
        name_vi: tx(en, vi),
        category: "model_reason",
        role: "shap_reason_code",
        exact_logic: tx(en, vi),
        parameters: {},
        source_code_ref: "ekyc/risk/aml/labels.py",
        reviewer_guidance: tx(
          "Cross-check against transactions within the time window.",
          "Đối chiếu với các giao dịch trong khung giờ.",
        ),
        auto_locks_account: false,
      }),
    ),
  ]
}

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

function buildRules() {
  return [...mockAmlRules().rules, ...buildExtraRules()].map((rule) => ({
    ...rule,
    legal_refs: resolveMockRuleRefs(rule.rule_id),
  }))
}

export function mockRules(): AmlRules {
  return { rules: buildRules() }
}

export function mockRuleLegalRefs(code: string): LegalRefOut[] {
  return resolveMockRuleRefs(code)
}

export function mockLawReader(docId: string): ReturnType<typeof mockReadLaw> {
  const tree = mockReadLaw(docId)
  if (!tree) return undefined
  const rules = buildRules()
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
      label: tx("Structuring", "Chia nhỏ giao dịch"),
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
