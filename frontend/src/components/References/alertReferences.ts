import type { AmlAlert } from "@/api/types"
import { buildLegalMap, buildRuleMap, type References } from "./references"

export function alertReferences(
  rules: AmlAlert["rules"],
): Required<References> {
  return {
    citedRules: buildRuleMap(
      rules.map(({ code, label }) => ({ ruleId: code, nameVi: label })),
    ),
    citedLegal: buildLegalMap(rules.flatMap((rule) => rule.legal_refs)),
  }
}
