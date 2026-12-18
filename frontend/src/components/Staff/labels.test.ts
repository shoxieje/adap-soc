/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"

import { setLocale } from "@/lib/i18n"
import { attrLabel, attrValue, spanLabel } from "./labels"

afterEach(() => {
  setLocale("en")
})

describe("spanLabel", () => {
  test("maps backend event names to plain English labels by default", () => {
    expect(spanLabel("onboarding.run")).toBe("Application verification")
    expect(spanLabel("replay.day")).toBe("Daily transaction scoring")
    expect(spanLabel("replay.window")).toBe("Daily transaction scoring")
    expect(spanLabel("planner.step")).toBe("Plan verification checks")
    expect(spanLabel("llm.call")).toBe("AI assistant call")
    expect(spanLabel("investigator.wording")).toBe("AI summary note")
    expect(spanLabel("review.decided")).toBe("Reviewer decision")
  })

  test("maps check.run using attrs.check", () => {
    expect(spanLabel("check.run", { check: "face_match" })).toBe("Face match")
    expect(spanLabel("check.run", { check: "quality_gate" })).toBe(
      "Document quality",
    )
    setLocale("vi")
    expect(spanLabel("check.run", { check: "face_match" })).toBe(
      "Khớp khuôn mặt",
    )
  })

  test("maps tool.call using attrs.tool", () => {
    expect(spanLabel("tool.call", { tool: "window" })).toBe("Tool: time window")
    expect(spanLabel("tool.call", { tool: "account_summary" })).toBe(
      "Tool: account summary",
    )
    expect(spanLabel("tool.call", { tool: "amount_totals" })).toBe(
      "Tool: amount totals",
    )
    expect(spanLabel("tool.call", { tool: "related_accounts" })).toBe(
      "Tool: related accounts",
    )
    expect(spanLabel("tool.call", { tool: "reasons" })).toBe(
      "Tool: risk factors",
    )
  })
})

describe("attrLabel and attrValue", () => {
  test("translates span attribute keys and known values", () => {
    expect(attrLabel("check")).toBe("Check")
    expect(attrLabel("case_id")).toBe("Case ID")
    expect(attrLabel("unknown_key")).toBe("unknown_key")

    expect(attrValue("check", "face_match")).toBe("Face match")
    expect(attrValue("tool", "window")).toBe("Tool: time window")
    expect(attrValue("outcome", "GREEN")).toBe("Green")
    expect(attrValue("outcome", "retake")).toBe("Retake ID photo")
    expect(attrValue("outcome", "blocked")).toBe("Blocked")
    expect(attrValue("status", "grey")).toBe("Needs review")
    expect(attrValue("alerts", 3)).toBe("3")
  })
})
