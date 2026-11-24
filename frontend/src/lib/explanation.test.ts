import { describe, expect, test } from "bun:test"

import { explanationView } from "./explanation"

describe("explanationView", () => {
  test("an onboarding summary keeps its line breaks as text, not as JSON", () => {
    expect(explanationView({ summary: "line1\nline2" })).toEqual({
      kind: "summary",
      text: "line1\nline2",
    })
  })

  test("an alert explanation is its scored transactions", () => {
    const items = [
      {
        transaction_id: "t1",
        score: 0.9,
        contributions: [{ feature: "f", value: 1, shap: 0.4 }],
      },
    ]
    expect(explanationView({ model_version: "aml-1/r02", items })).toEqual({
      kind: "transactions",
      modelVersion: "aml-1/r02",
      items,
    })
  })

  test("nothing attached, or a shape we do not know, is nothing", () => {
    expect(explanationView(null)).toBeNull()
    expect(explanationView({ other: 1 })).toBeNull()
  })
})
