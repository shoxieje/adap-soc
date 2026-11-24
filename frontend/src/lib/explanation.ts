// What a case page shows as evidence. The API sends `explanation` as an open object: the AI
// summary of an onboarding case ({ summary }), or the TreeSHAP terms of an alert
// ({ model_version, items }, ekyc/contracts/alert.py `AlertExplanation`).

export type Contribution = {
  feature: string
  value: number | null
  shap: number
}
export type ScoredTransaction = {
  transaction_id: string
  score: number
  contributions: Contribution[]
}

export type ExplanationView =
  | { kind: "summary"; text: string }
  | { kind: "transactions"; modelVersion: string; items: ScoredTransaction[] }
  | null

export function explanationView(
  explanation: { [key: string]: unknown } | null | undefined,
): ExplanationView {
  if (!explanation) return null
  if (typeof explanation.summary === "string") {
    return { kind: "summary", text: explanation.summary }
  }
  if (Array.isArray(explanation.items)) {
    return {
      kind: "transactions",
      modelVersion: String(explanation.model_version ?? ""),
      items: explanation.items as ScoredTransaction[],
    }
  }
  return null
}
