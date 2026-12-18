/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import type { TraceDetail } from "@/api/types"
import {
  buildOverview,
  investigatorTrace,
  kycTrace,
  MOCK_LLM_MODEL,
  PRICE_PER_M,
  queryAiCalls,
  queryTraces,
  queryTraceUsers,
  replayDayTrace,
  summarizeTrace,
} from "./trace"

describe("mock span shapes and llm usage", () => {
  test("kycTrace AMBER emits onboarding.run with a planner.step that plans, the checks in waves, then a finishing planner.step", () => {
    const spans = kycTrace("KYC-0002", [], "AMBER", "R3")
    expect(spans[0]?.name).toBe("onboarding.run")
    expect(spans[0]?.kind).toBe("step")

    const checks = spans.filter((s) => s.name === "check.run")
    expect(checks.length).toBe(12)
    expect(checks.slice(0, 3).map((s) => s.attrs.check)).toEqual([
      "capture_quality",
      "document_type",
      "quality_gate",
    ])
    expect(
      checks.every(
        (s) => s.kind === "check" && typeof s.attrs.check === "string",
      ),
    ).toBe(true)

    const planners = spans.filter((s) => s.name === "planner.step")
    expect(planners.length).toBeGreaterThanOrEqual(2)

    const llms = spans.filter((s) => s.name === "llm.call")
    expect(llms.length).toBeGreaterThanOrEqual(2)
    for (const llm of llms) {
      expect(llm.kind).toBe("llm")
      expect(llm.attrs.prompt_id).toBeDefined()
      if (llm.attrs.outcome === "fallback") {
        // The provider did not answer: no model, no tokens, no cost.
        expect([llm.model, llm.tokens_in, llm.cost_usd]).toEqual([
          null,
          0,
          null,
        ])
        continue
      }
      expect(llm.attrs.outcome).toBe("ok")
      expect(llm.model).toBe(MOCK_LLM_MODEL)
      expect(llm.tokens_in).toBeGreaterThanOrEqual(400)
      expect(llm.tokens_out).toBeGreaterThanOrEqual(40)
      const expected =
        ((llm.tokens_in ?? 0) * PRICE_PER_M.in +
          (llm.tokens_out ?? 0) * PRICE_PER_M.out) /
        1e6
      expect(llm.cost_usd).toBeCloseTo(expected, 10)
    }
    expect(spans.filter((s) => s.name !== "llm.call" && s.model)).toEqual([])
    // Deterministic across reads.
    expect(kycTrace("KYC-0002", [], "AMBER", "R3")).toEqual(spans)
  })

  test("kycTrace GREEN has no llm span and null cost_usd", () => {
    const spans = kycTrace("KYC-0001", [], "GREEN", null)
    expect(spans[0]?.name).toBe("onboarding.run")
    expect(spans.find((s) => s.name === "llm.call")).toBeUndefined()
    const sum = summarizeTrace(spans)
    expect(sum.tokens_in).toBe(0)
    expect(sum.tokens_out).toBe(0)
    expect(sum.cost_usd).toBeNull()
    expect(sum.llm_ms).toBe(0)
    expect(sum.tool_ms).toBeGreaterThan(0)
  })

  test("replayDayTrace nests investigator.run with 5 tool.call spans and investigator.wording -> llm.call", () => {
    const spans = replayDayTrace("2026-11-25", [
      {
        id: "AML-0001",
        score: 0.81,
        threshold: 0.583,
        rules: ["Rapid fan-in"],
        txns: 7,
      },
    ])
    expect(spans[0]?.name).toBe("replay.day")
    expect(spans[0]?.attrs.alerts).toBe(1)

    const inv = spans.find((s) => s.name === "investigator.run")
    expect(inv).toBeDefined()
    expect(inv?.parent).toBe(spans[0]?.id)

    const tools = spans.filter((s) => s.name === "tool.call")
    expect(tools.map((t) => t.attrs.tool)).toEqual([
      "window",
      "account_summary",
      "amount_totals",
      "related_accounts",
      "reasons",
    ])
    expect(tools.every((t) => t.kind === "tool")).toBe(true)

    const wording = spans.find((s) => s.name === "investigator.wording")
    expect(wording).toBeDefined()
    const wordingLlm = spans.find(
      (s) => s.name === "llm.call" && s.parent === wording?.id,
    )
    expect(wordingLlm?.model).toBe(MOCK_LLM_MODEL)
    expect(wordingLlm?.cost_usd).toBeGreaterThan(0)
  })

  test("investigatorTrace builds standalone investigator spans for alert detail", () => {
    const spans = investigatorTrace(
      "AML-0001",
      0.81,
      0.583,
      ["Rapid fan-in"],
      7,
    )
    expect(spans[0]?.name).toBe("investigator.run")
    expect(spans[0]?.parent).toBeNull()
  })
})

function sampleDetails(): TraceDetail[] {
  const mk = (
    id: string,
    name: string,
    subject_id: string,
    user_id: string | null,
    user_name: string | null,
    outcome: string | null,
    started_at: string,
    spans: ReturnType<typeof kycTrace>,
  ): TraceDetail => ({
    trace: {
      trace_id: id,
      name,
      subject_id,
      user_id,
      user_name,
      started_at,
      outcome,
      ...summarizeTrace(spans),
    },
    spans,
  })
  return [
    mk(
      "tr-KYC-0001",
      "onboarding.run",
      "KYC-0001",
      "u-1",
      "Nguyễn Văn An",
      "GREEN",
      "2026-11-24T10:00:00.000Z",
      kycTrace("KYC-0001", [], "GREEN", null),
    ),
    mk(
      "tr-KYC-0002",
      "onboarding.run",
      "KYC-0002",
      "u-1",
      "Nguyễn Văn An",
      "AMBER",
      "2026-11-25T08:00:00.000Z",
      kycTrace("KYC-0002", [], "AMBER", "R3"),
    ),
    mk(
      "tr-KYC-0003",
      "onboarding.run",
      "KYC-0003",
      "u-2",
      "Trần Thị Bình",
      "RED",
      "2026-11-25T09:00:00.000Z",
      kycTrace("KYC-0003", [], "RED", "R1"),
    ),
    mk(
      "tr-day-2026-11-25",
      "replay.day",
      "2026-11-25",
      null,
      null,
      null,
      "2026-11-25T11:00:00.000Z",
      replayDayTrace("2026-11-25", [
        {
          id: "AML-0001",
          score: 0.9,
          threshold: 0.583,
          rules: ["Rapid fan-in"],
          txns: 5,
        },
      ]),
    ),
  ]
}

describe("queryTraces", () => {
  test("computes cross-filtered facets over rows left by the other filter", () => {
    const details = sampleDetails()
    const res = queryTraces(details, {
      name: ["onboarding.run"],
      outcome: ["RED"],
    })
    expect(res.items.map((x) => x.subject_id)).toEqual(["KYC-0003"])
    expect(res.total).toBe(1)
    const nameCounts = Object.fromEntries(
      (res.facets?.name ?? []).map((f) => [f.value, f.count]),
    )
    expect(nameCounts).toEqual({ "onboarding.run": 1 })
    const outcomeCounts = Object.fromEntries(
      (res.facets?.outcome ?? []).map((f) => [f.value, f.count]),
    )
    expect(outcomeCounts).toEqual({ GREEN: 1, AMBER: 1, RED: 1 })
  })

  test("filters by q, user_id, sorts and pages", () => {
    const details = sampleDetails()
    expect(queryTraces(details, { q: "bình" }).items[0]?.subject_id).toBe(
      "KYC-0003",
    )
    expect(queryTraces(details, { q: "2026-11-25" }).items[0]?.subject_id).toBe(
      "2026-11-25",
    )
    const byUser = queryTraces(details, {
      user_id: "u-1",
      sort: "tokens",
      dir: "desc",
      offset: 0,
      limit: 1,
    })
    expect(byUser.total).toBe(2)
    expect(byUser.items[0]?.subject_id).toBe("KYC-0002")
  })
})

describe("queryTraceUsers & buildOverview", () => {
  test("groups traces by non-null user and skips null costs in sums", () => {
    const details = sampleDetails()
    // Add a user with only a GREEN (null-cost) trace to prove cost_usd stays null.
    const greenOnly: TraceDetail = {
      trace: {
        trace_id: "tr-KYC-0009",
        name: "onboarding.run",
        subject_id: "KYC-0009",
        user_id: "u-green",
        user_name: "Lê Minh Xanh",
        started_at: "2026-11-25T07:00:00.000Z",
        outcome: "GREEN",
        ...summarizeTrace(kycTrace("KYC-0009", [], "GREEN", null)),
      },
      spans: kycTrace("KYC-0009", [], "GREEN", null),
    }
    const res = queryTraceUsers([...details, greenOnly], {
      sort: "traces",
      dir: "desc",
    })
    expect(res.total).toBe(3)
    expect(res.items[0]).toMatchObject({
      user_id: "u-1",
      user_name: "Nguyễn Văn An",
      traces: 2,
      first_at: "2026-11-24T10:00:00.000Z",
      last_at: "2026-11-25T08:00:00.000Z",
    })
    expect(res.items[0]?.cost_usd).toBeGreaterThan(0)
    expect(res.items.find((u) => u.user_id === "u-green")?.cost_usd).toBeNull()
  })

  test("builds overview with latency p50/p95/shares, by_name p95_ms and by_model calls", () => {
    const details = sampleDetails()
    const ov = buildOverview(
      details,
      {},
      Date.parse("2026-11-25T12:00:00.000Z"),
    )
    expect(ov.traces).toBe(4)
    expect(ov.spans).toBe(details.reduce((a, d) => a + d.trace.spans, 0))
    expect(ov.latency.p50_ms).toBeGreaterThan(0)
    expect(ov.latency.p95_ms).toBeGreaterThanOrEqual(ov.latency.p50_ms)
    expect(ov.latency.llm_share).toBeGreaterThan(0)
    expect(ov.latency.tool_share).toBeGreaterThan(0)
    expect(ov.latency.llm_share + ov.latency.tool_share).toBeLessThanOrEqual(1)

    expect(ov.by_day).toHaveLength(14)
    expect(ov.by_day[13]?.day).toBe("2026-11-25")
    expect(ov.by_day[13]?.traces).toBe(3)
    expect(ov.by_day[12]?.day).toBe("2026-11-24")
    expect(ov.by_day[12]?.traces).toBe(1)
    expect(ov.by_day[12]?.cost_usd).toBeNull()

    expect(ov.by_model).toHaveLength(1)
    expect(ov.by_model[0]?.model).toBe(MOCK_LLM_MODEL)
    expect(ov.by_model[0]?.calls).toBeGreaterThanOrEqual(3)

    const onb = ov.by_name.find((x) => x.name === "onboarding.run")
    expect(onb?.traces).toBe(3)
    expect(onb?.p95_ms).toBeGreaterThan(0)
    expect(ov.by_name.find((x) => x.name === "replay.day")?.traces).toBe(1)

    expect(ov.outcomes.find((x) => x.outcome === "RED")?.count).toBe(1)
    expect(ov.top_users).toHaveLength(2)

    expect(ov.tokens_in + ov.tokens_out).toBe(ov.tokens)
    const agents = Object.fromEntries(ov.agents.map((a) => [a.prompt_id, a]))
    expect(agents["planner_system/v1"]?.calls).toBeGreaterThan(0)
    for (const a of ov.agents)
      expect(a.ok + a.fallback + a.blocked + a.error).toBe(a.calls)
    const ocr = ov.checks.find((c) => c.check === "ocr")
    expect(ocr && ocr.ok + ocr.flag + ocr.error).toBe(ocr?.runs)
    expect(ov.tools.find((t) => t.tool === "window")?.calls).toBe(1)
  })

  test("queryAiCalls lists every LLM call newest first, with facets", () => {
    const details = sampleDetails()
    const all = queryAiCalls(details, {})
    const llms = details.flatMap((d) => d.spans.filter((s) => s.kind === "llm"))
    expect(all.total).toBe(llms.length)
    const ats = all.items.map((c) => c.at)
    expect([...ats].sort().reverse()).toEqual(ats)
    const planner = queryAiCalls(details, { prompt_id: ["planner_system/v1"] })
    expect(
      planner.items.every((c) => c.prompt_id === "planner_system/v1"),
    ).toBe(true)
    // A facet ignores its own filter, so the other agents stay pickable.
    expect(planner.facets?.prompt_id?.length).toBe(
      all.facets?.prompt_id?.length,
    )
  })
})
