/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"

import type { Span } from "@/api/types"
import { setLocale } from "@/lib/i18n"
import { agentLoopSummary, sumSpanMsByKind, traceShares } from "./Trace"

afterEach(() => setLocale("en"))

const sp = (
  id: string,
  parent: string | null,
  name: string,
  kind: Span["kind"],
  start_ms: number,
  dur_ms: number,
  attrs: Span["attrs"] = {},
): Span => ({
  id,
  parent,
  name,
  kind,
  start_ms,
  dur_ms,
  status: "ok",
  attrs,
})

describe("agentLoopSummary", () => {
  test("returns null when trace has no agent/llm/tool spans", () => {
    const spans: Span[] = [
      sp("s1", null, "onboarding.run", "step", 0, 500),
      sp("s2", "s1", "check.run", "check", 10, 400, { check: "ocr" }),
    ]
    expect(agentLoopSummary(spans, 500)).toBeNull()
  })

  test("collapses planner.step/investigator.wording wrappers with child llm.call and computes AI share", () => {
    const spans: Span[] = [
      sp("r", null, "replay.day", "step", 0, 1000),
      sp("i", "r", "investigator.run", "step", 10, 990),
      sp("p1", "i", "planner.step", "step", 10, 200),
      sp("l1", "p1", "llm.call", "llm", 15, 190, { outcome: "ok" }),
      sp("t1", "i", "tool.call", "tool", 210, 100, { tool: "window" }),
      sp("w", "i", "investigator.wording", "step", 310, 460),
      sp("l2", "w", "llm.call", "llm", 320, 450, { outcome: "ok" }),
    ]
    const out = agentLoopSummary(spans, 1000)
    expect(out).not.toBeNull()
    expect(out?.steps.map((s) => s.label)).toEqual([
      "Plan verification checks",
      "Tool: time window",
      "AI summary note",
    ])
    expect(out?.steps.map((s) => s.kind)).toEqual(["llm", "tool", "llm"])
    expect(out?.llmCalls).toBe(2)
    expect(out?.llmPct).toBe(64)

    setLocale("vi")
    expect(agentLoopSummary(spans, 1000)?.steps.map((s) => s.label)).toEqual([
      "Lập kế hoạch kiểm tra",
      "Công cụ: khung thời gian",
      "AI tóm tắt ghi chú",
    ])
  })

  test("uses llm_ms override when provided by backend TraceRow", () => {
    const spans: Span[] = [
      sp("p1", null, "planner.step", "step", 0, 200),
      sp("l1", "p1", "llm.call", "llm", 5, 190, { outcome: "ok" }),
    ]
    const out = agentLoopSummary(spans, 1000, 500)
    expect(out?.llmCalls).toBe(1)
    expect(out?.llmPct).toBe(50)
  })

  test("an LLM call that fell back or was blocked is not an AI call", () => {
    const spans: Span[] = [
      sp("r", null, "onboarding.run", "step", 0, 1000),
      sp("p1", "r", "planner.step", "step", 10, 5),
      sp("l1", "p1", "llm.call", "llm", 11, 1, { outcome: "fallback" }),
      sp("p2", "r", "planner.step", "step", 20, 5),
      sp("l2", "p2", "llm.call", "llm", 21, 1, { outcome: "blocked" }),
      sp("t1", "r", "tool.call", "tool", 30, 100, { tool: "window" }),
    ]
    const out = agentLoopSummary(spans, 1000)
    expect(out?.steps.map((s) => s.kind)).toEqual(["step", "step", "tool"])
    expect(out?.llmCalls).toBe(0)
    expect(out?.llmPct).toBe(0)
  })
})

describe("traceShares", () => {
  test("computes AI, tool and other percentages summing to 100", () => {
    expect(traceShares(1000, 640, 280)).toEqual({ llm: 64, tool: 28, other: 8 })
    expect(traceShares(1000, 0, 400)).toEqual({ llm: 0, tool: 40, other: 60 })
  })
})

describe("sumSpanMsByKind", () => {
  test("checks of one wave that overlap count their wall time once", () => {
    const spans: Span[] = [
      sp("r", null, "onboarding.run", "step", 0, 1000),
      sp("a", "r", "check.run", "check", 100, 400),
      sp("b", "r", "check.run", "check", 150, 300),
      sp("c", "r", "check.run", "check", 450, 150),
      sp("d", "r", "check.run", "check", 800, 100),
    ]
    expect(sumSpanMsByKind(spans).toolMs).toBe(600)
  })
})
