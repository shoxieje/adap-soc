// MOCK DATA: what the machine did on an onboarding run or a replayed AML day, as
// OpenTelemetry-style spans matching the backend's event names and kinds. Seeded by id so every
// read returns the same trace.

import type {
  AiCall,
  AiCallQuery,
  CheckResult,
  Facets,
  LiveSpan,
  Overview,
  Paged,
  Span,
  SpanKind,
  TraceDetail,
  TraceQuery,
  TraceRow,
  TraceUser,
} from "@/api/types"
import { unionMs } from "@/lib/spans"

export const MOCK_LLM_MODEL = "gemini-3.1-flash-lite"
/** USD per 1M tokens: input $0.10/M, output $0.40/M. */
export const PRICE_PER_M = { in: 0.1, out: 0.4 } as const

/** An LLM call's usage and attributes, as `ObservedLLM` notes them: the prompt that names the
 * agent, and its outcome. About one call in twenty falls back (the provider did not answer, the
 * deterministic path took over): no model, no tokens. */
function llmUsage(
  n: (a: number, b: number) => number,
  prompt_id: string,
  inRange: [number, number] = [600, 1600],
  outRange: [number, number] = [60, 220],
) {
  if (n(0, 99) < 5) {
    return {
      model: null,
      tokens_in: 0,
      tokens_out: 0,
      cost_usd: null,
      attrs: { prompt_id, outcome: "fallback" },
    }
  }
  const tokens_in = n(inRange[0], inRange[1])
  const tokens_out = n(outRange[0], outRange[1])
  const cost_usd =
    (tokens_in * PRICE_PER_M.in + tokens_out * PRICE_PER_M.out) / 1e6
  return {
    model: MOCK_LLM_MODEL,
    tokens_in,
    tokens_out,
    cost_usd,
    attrs: { prompt_id, outcome: "ok" },
  }
}

function seeded(seed: string) {
  let h = 2166136261
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619)
  return (a: number, b: number) => {
    h += 0x6d2b79f5
    let t = h
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    const r = ((t ^ (t >>> 14)) >>> 0) / 4294967296
    return Math.round(a + r * (b - a))
  }
}

const end = (s: Span | LiveSpan) => s.start_ms + s.dur_ms

function builder() {
  const spans: Span[] = []
  const add = (
    name: string,
    kind: SpanKind,
    parent: string | null,
    start_ms: number,
    dur_ms: number,
    attrs: Span["attrs"] = {},
    status: Span["status"] = "ok",
  ) => {
    const s: Span = {
      id: `s${spans.length + 1}`,
      parent,
      name,
      kind,
      start_ms,
      dur_ms,
      status,
      attrs,
    }
    spans.push(s)
    return s
  }
  return { spans, add }
}

const comma = (n: number) => n.toFixed(2).replace(".", ",")

function checkAttrs(name: string, r?: CheckResult): Span["attrs"] {
  const a: Span["attrs"] = { check: name }
  if (r && r.score !== null) a.điểm = comma(r.score)
  if (r && r.threshold !== null) a.ngưỡng = comma(r.threshold)
  return a
}

const checkStatus = (r: CheckResult): Span["status"] =>
  r.status === "pass" ? "ok" : r.status === "error" ? "error" : "flag"

/**
 * One onboarding (`onboarding.run`): for GREEN, deterministic checks + policy with no LLM call;
 * for AMBER/RED, a `planner.step` (-> `llm.call`) that plans every check, the checks in waves
 * (those that need nothing at once, then those that need #2's fields, then #10), a
 * `planner.step` that finishes, policy, and the explainer (`planner -> tool -> planner -> write`).
 */
export function kycTrace(
  id: string,
  results: CheckResult[],
  outcome: "GREEN" | "AMBER" | "RED",
  rule: string | null,
): Span[] {
  const n = seeded(id)
  const { spans, add } = builder()
  const by = Object.fromEntries(results.map((r) => [r.check, r]))
  const root = add("onboarding.run", "step", null, 0, 0, { "hồ sơ": id })
  const check = (name: string, start: number, a: number, b: number) => {
    const r = by[name]
    return add(
      "check.run",
      "check",
      root.id,
      start,
      n(a, b),
      checkAttrs(name, r),
      r ? checkStatus(r) : "ok",
    )
  }
  const planStep = (parent: string, start: number) => {
    const p = add("planner.step", "step", parent, start, 0)
    const llm = Object.assign(
      add("llm.call", "llm", p.id, start + 4, n(260, 440)),
      llmUsage(n, "planner_system/v1", [450, 950], [45, 110]),
    )
    p.dur_ms = end(llm) - p.start_ms + 4
    return p
  }

  let t = 0
  if (outcome !== "GREEN") {
    t = end(planStep(root.id, t))
  }
  t = end(check("capture_quality", t, 25, 60))
  t = end(check("document_type", t, 30, 80))
  t = end(check("quality_gate", t, 120, 240))
  const wave1 = [
    check("ocr", t, 450, 750),
    check("forgery", t, 380, 650),
    check("face_match", t, 260, 440),
    check("liveness", t, 420, 680),
    check("deepfake", t, 680, 1050),
  ]
  t = Math.max(...wave1.map(end))
  const wave2 = [
    check("cccd_rules", t, 5, 15),
    check("blacklist", t, 50, 110),
    check("duplicate_face", t, 180, 340),
  ]
  t = Math.max(...wave2.map(end))
  t = end(check("attempt_pattern", t, 20, 60))
  if (outcome !== "GREEN") {
    planStep(root.id, t)
  }

  const checksDone = Math.max(...spans.map(end))
  const policy = add(
    "policy",
    "step",
    root.id,
    checksDone,
    n(3, 8),
    rule ? { "quy tắc": rule, "kết quả": outcome } : { "kết quả": outcome },
    outcome === "GREEN" ? "ok" : "flag",
  )

  if (outcome !== "GREEN") {
    const agent = add("agent.explainer", "step", root.id, end(policy), 0)
    const p1 = planStep(agent.id, end(policy) + 2)
    const read = add("tool.call", "tool", agent.id, end(p1) + 2, n(20, 50), {
      tool: "read_checks",
      "kiểm tra": results.length,
    })
    const p2 = planStep(agent.id, end(read) + 2)
    const wording = add(
      "investigator.wording",
      "step",
      agent.id,
      end(p2) + 2,
      0,
    )
    const llm = Object.assign(
      add("llm.call", "llm", wording.id, wording.start_ms + 4, n(950, 1650)),
      llmUsage(n, "reviewer_explanation/v1", [900, 1800], [100, 240]),
    )
    wording.dur_ms = end(llm) - wording.start_ms + 4
    const guard = add(
      "guard.note",
      "step",
      agent.id,
      end(wording) + 2,
      n(5, 15),
      {
        "kết quả": "giữ bản viết",
      },
    )
    agent.dur_ms = end(guard) - agent.start_ms
  }

  root.dur_ms = Math.max(...spans.map(end))
  return spans
}

export interface ReplayAlertInput {
  id: string
  score: number
  threshold: number
  rules: string[]
  txns: number
}

function appendInvestigator(
  add: ReturnType<typeof builder>["add"],
  parent: string | null,
  start: number,
  alert: ReplayAlertInput,
) {
  const n = seeded(alert.id)
  const inv = add("investigator.run", "step", parent, start, 0, {
    "cảnh báo": alert.id,
    điểm: comma(alert.score),
    ngưỡng: comma(alert.threshold),
  })
  const p1 = add("planner.step", "step", inv.id, start + 4, 0)
  const l1 = Object.assign(
    add("llm.call", "llm", p1.id, p1.start_ms + 4, n(280, 440)),
    llmUsage(n, "investigator_system/v1", [500, 1000], [50, 120]),
  )
  p1.dur_ms = end(l1) - p1.start_ms + 4

  let cur = end(p1) + 4
  const tools: [string, Span["attrs"], [number, number]][] = [
    ["window", { "giao dịch": alert.txns }, [25, 60]],
    ["account_summary", {}, [30, 70]],
    ["amount_totals", {}, [20, 50]],
    ["related_accounts", {}, [45, 110]],
    ["reasons", { chạm: alert.rules.length }, [15, 35]],
  ]
  for (const [tool, extra, [lo, hi]] of tools) {
    const s = add("tool.call", "tool", inv.id, cur, n(lo, hi), {
      tool,
      ...extra,
    })
    cur = end(s) + 3
  }

  const p2 = add("planner.step", "step", inv.id, cur, 0)
  const l2 = Object.assign(
    add("llm.call", "llm", p2.id, p2.start_ms + 4, n(260, 420)),
    llmUsage(n, "investigator_system/v1", [600, 1150], [50, 120]),
  )
  p2.dur_ms = end(l2) - p2.start_ms + 4

  const wording = add("investigator.wording", "step", inv.id, end(p2) + 4, 0)
  const l3 = Object.assign(
    add("llm.call", "llm", wording.id, wording.start_ms + 4, n(950, 1650)),
    llmUsage(n, "investigator_system/v1", [950, 1900], [110, 250]),
  )
  wording.dur_ms = end(l3) - wording.start_ms + 4

  inv.dur_ms = end(wording) - inv.start_ms + 4
  return inv
}

/** Standalone investigator spans for the alert detail page. */
export function investigatorTrace(
  id: string,
  score: number,
  threshold: number,
  rules: string[],
  txns: number,
): Span[] {
  const { spans, add } = builder()
  appendInvestigator(add, null, 0, { id, score, threshold, rules, txns })
  return spans
}

/** One replayed day (`replay.day`) containing its scoring window and each alert's investigator. */
export function replayDayTrace(
  day: string,
  alerts: ReplayAlertInput[],
): Span[] {
  const n = seeded(`day:${day}`)
  const { spans, add } = builder()
  const root = add("replay.day", "step", null, 0, 0, {
    ngày: day,
    alerts: alerts.length,
  })
  const win = add("replay.window", "step", root.id, 4, n(140, 280), {
    alerts: alerts.length,
  })
  let cur = end(win) + 6
  for (const a of alerts) {
    const inv = appendInvestigator(add, root.id, cur, a)
    cur = end(inv) + 10
  }
  root.dur_ms = Math.max(...spans.map(end))
  return spans
}

export const traceEnd = (spans: (Span | LiveSpan)[]) =>
  Math.max(0, ...spans.map(end))

function sumCost(values: (number | null | undefined)[]): number | null {
  let sum = 0
  let any = false
  for (const v of values) {
    if (v !== null && v !== undefined) {
      sum += v
      any = true
    }
  }
  return any ? sum : null
}

function percentile(values: number[], p: number): number {
  if (values.length === 0) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(
    sorted.length - 1,
    Math.max(0, Math.ceil(p * sorted.length) - 1),
  )
  return sorted[idx]
}

export function summarizeTrace(spans: Span[]) {
  let tokens_in = 0
  let tokens_out = 0
  for (const s of spans) {
    tokens_in += s.tokens_in ?? 0
    tokens_out += s.tokens_out ?? 0
  }
  const duration_ms = traceEnd(spans)
  const llm_ms = Math.min(
    duration_ms,
    unionMs(spans.filter((s) => s.kind === "llm" || s.name === "llm.call")),
  )
  const tool_ms = Math.min(
    Math.max(0, duration_ms - llm_ms),
    unionMs(
      spans.filter(
        (s) =>
          s.kind === "tool" ||
          s.kind === "check" ||
          s.name === "tool.call" ||
          s.name === "check.run",
      ),
    ),
  )
  return {
    duration_ms,
    llm_ms,
    tool_ms,
    spans: spans.length,
    tokens_in,
    tokens_out,
    cost_usd: sumCost(spans.map((s) => s.cost_usd)),
  }
}

function compareNullableCost(a: number | null, b: number | null, dir: 1 | -1) {
  if (a === null && b === null) return 0
  if (a === null) return 1
  if (b === null) return -1
  return (a - b) * dir
}

function countFacet<T>(rows: T[], pick: (r: T) => string | null) {
  const counts = new Map<string, number>()
  for (const r of rows) {
    const v = pick(r)
    if (v !== null) counts.set(v, (counts.get(v) ?? 0) + 1)
  }
  return [...counts]
    .sort((a, b) => b[1] - a[1])
    .map(([value, count]) => ({ value, count }))
}

export function queryTraces(
  details: TraceDetail[],
  q: TraceQuery,
): Paged<TraceRow> {
  const needle = (q.q ?? "").trim().toLowerCase()
  const base = details
    .map((d) => d.trace)
    .filter(
      (t) =>
        (!q.user_id || t.user_id === q.user_id) &&
        (!needle ||
          (t.subject_id ?? "").toLowerCase().includes(needle) ||
          (t.user_name ?? "").toLowerCase().includes(needle)),
    )
  const names = q.name ?? []
  const outcomes = q.outcome ?? []
  const byName = (t: TraceRow) => names.length === 0 || names.includes(t.name)
  const byOutcome = (t: TraceRow) =>
    outcomes.length === 0 ||
    (t.outcome !== null && outcomes.includes(t.outcome))

  const rows = base.filter((t) => byName(t) && byOutcome(t))
  const sort = q.sort ?? "started_at"
  const dir = q.dir === "asc" ? 1 : -1
  rows.sort((a, b) => {
    if (sort === "cost_usd")
      return compareNullableCost(a.cost_usd, b.cost_usd, dir)
    const cmp =
      sort === "duration_ms"
        ? a.duration_ms - b.duration_ms
        : sort === "tokens"
          ? a.tokens_in + a.tokens_out - (b.tokens_in + b.tokens_out)
          : a.started_at.localeCompare(b.started_at)
    return cmp * dir
  })

  const facets: Facets = {
    name: countFacet(base.filter(byOutcome), (t) => t.name),
    outcome: countFacet(base.filter(byName), (t) => t.outcome),
  }
  const offset = q.offset ?? 0
  const limit = q.limit ?? 50
  return {
    items: rows.slice(offset, offset + limit),
    total: rows.length,
    facets,
  }
}

export function queryTraceUsers(
  details: TraceDetail[],
  q: {
    q?: string
    sort?: "cost_usd" | "traces" | "last_at"
    dir?: "asc" | "desc"
    offset?: number
    limit?: number
  },
): Paged<TraceUser> {
  const map = new Map<
    string,
    Omit<TraceUser, "cost_usd"> & { costs: (number | null)[] }
  >()
  for (const { trace: t } of details) {
    if (!t.user_id) continue
    const cur = map.get(t.user_id)
    const tokens = t.tokens_in + t.tokens_out
    if (!cur) {
      map.set(t.user_id, {
        user_id: t.user_id,
        user_name: t.user_name,
        first_at: t.started_at,
        last_at: t.started_at,
        traces: 1,
        tokens,
        costs: [t.cost_usd],
      })
    } else {
      cur.traces += 1
      cur.tokens += tokens
      cur.costs.push(t.cost_usd)
      if (t.started_at < cur.first_at) cur.first_at = t.started_at
      if (t.started_at > cur.last_at) cur.last_at = t.started_at
    }
  }
  const needle = (q.q ?? "").trim().toLowerCase()
  const rows: TraceUser[] = [...map.values()]
    .map(({ costs, ...u }) => ({ ...u, cost_usd: sumCost(costs) }))
    .filter(
      (u) =>
        !needle ||
        (u.user_name ?? "").toLowerCase().includes(needle) ||
        u.user_id.toLowerCase().includes(needle),
    )
  const sort = q.sort ?? "cost_usd"
  const dir = q.dir === "asc" ? 1 : -1
  rows.sort((a, b) => {
    if (sort === "cost_usd")
      return compareNullableCost(a.cost_usd, b.cost_usd, dir)
    const cmp =
      sort === "traces"
        ? a.traces - b.traces
        : a.last_at.localeCompare(b.last_at)
    return cmp * dir
  })
  const offset = q.offset ?? 0
  const limit = q.limit ?? 50
  return { items: rows.slice(offset, offset + limit), total: rows.length }
}

export function buildOverview(
  details: TraceDetail[],
  range: { from?: string; to?: string },
  now = Date.now(),
): Overview {
  const list = details.filter(
    ({ trace: t }) =>
      (!range.from || t.started_at >= range.from) &&
      (!range.to || t.started_at <= range.to),
  )
  let spansTotal = 0
  let tokensTotal = 0
  let durTotal = 0
  let llmTotal = 0
  let toolTotal = 0
  const allCosts: (number | null)[] = []
  const durations: number[] = []
  let maxMs = now
  const dayMap = new Map<string, { traces: number; costs: (number | null)[] }>()
  let tokensIn = 0
  let tokensOut = 0
  const modelMap = new Map<
    string,
    { calls: number; tin: number; tout: number; costs: (number | null)[] }
  >()
  const agentMap = new Map<string, { spans: Span[] }>()
  const checkMap = new Map<string, { spans: Span[] }>()
  const toolMap = new Map<string, { spans: Span[] }>()
  const group = (m: Map<string, { spans: Span[] }>, k: unknown, sp: Span) => {
    if (typeof k !== "string") return
    const g = m.get(k) ?? { spans: [] }
    g.spans.push(sp)
    m.set(k, g)
  }
  const nameMap = new Map<
    string,
    { traces: number; durations: number[]; costs: (number | null)[] }
  >()
  const outcomeMap = new Map<string, number>()
  const userMap = new Map<
    string,
    { user_id: string; user_name: string | null; costs: (number | null)[] }
  >()

  for (const { trace: t, spans } of list) {
    spansTotal += t.spans
    tokensTotal += t.tokens_in + t.tokens_out
    tokensIn += t.tokens_in
    tokensOut += t.tokens_out
    allCosts.push(t.cost_usd)
    durations.push(t.duration_ms)
    durTotal += t.duration_ms
    llmTotal += t.llm_ms ?? 0
    toolTotal += t.tool_ms ?? 0

    const ts = Date.parse(t.started_at)
    if (ts > maxMs) maxMs = ts
    const day = t.started_at.slice(0, 10)
    const d = dayMap.get(day) ?? { traces: 0, costs: [] }
    d.traces += 1
    d.costs.push(t.cost_usd)
    dayMap.set(day, d)

    const nm = nameMap.get(t.name) ?? { traces: 0, durations: [], costs: [] }
    nm.traces += 1
    nm.durations.push(t.duration_ms)
    nm.costs.push(t.cost_usd)
    nameMap.set(t.name, nm)

    if (t.outcome)
      outcomeMap.set(t.outcome, (outcomeMap.get(t.outcome) ?? 0) + 1)

    if (t.user_id) {
      const u = userMap.get(t.user_id) ?? {
        user_id: t.user_id,
        user_name: t.user_name,
        costs: [],
      }
      u.costs.push(t.cost_usd)
      userMap.set(t.user_id, u)
    }

    for (const sp of spans) {
      if (sp.kind === "llm") group(agentMap, sp.attrs.prompt_id, sp)
      if (sp.kind === "check") group(checkMap, sp.attrs.check, sp)
      if (sp.kind === "tool") group(toolMap, sp.attrs.tool, sp)
      if (!sp.model) continue
      const m = modelMap.get(sp.model) ?? {
        calls: 0,
        tin: 0,
        tout: 0,
        costs: [],
      }
      m.calls += 1
      m.tin += sp.tokens_in ?? 0
      m.tout += sp.tokens_out ?? 0
      m.costs.push(sp.cost_usd ?? null)
      modelMap.set(sp.model, m)
    }
  }

  const by_day: Overview["by_day"] = []
  for (let i = 13; i >= 0; i--) {
    const day = new Date(maxMs - i * 86_400_000).toISOString().slice(0, 10)
    const v = dayMap.get(day)
    by_day.push({
      day,
      traces: v?.traces ?? 0,
      cost_usd: v ? sumCost(v.costs) : null,
    })
  }

  const llm_share = durTotal > 0 ? Math.min(1, llmTotal / durTotal) : 0
  const tool_share =
    durTotal > 0 ? Math.min(1 - llm_share, toolTotal / durTotal) : 0

  return {
    traces: list.length,
    spans: spansTotal,
    tokens: tokensTotal,
    tokens_in: tokensIn,
    tokens_out: tokensOut,
    cost_usd: sumCost(allCosts),
    latency: {
      p50_ms: percentile(durations, 0.5),
      p95_ms: percentile(durations, 0.95),
      llm_share,
      tool_share,
    },
    by_day,
    by_model: [...modelMap]
      .map(([model, v]) => ({
        model,
        calls: v.calls,
        tokens: v.tin + v.tout,
        tokens_in: v.tin,
        tokens_out: v.tout,
        cost_usd: sumCost(v.costs),
      }))
      .sort((a, b) => compareNullableCost(a.cost_usd, b.cost_usd, -1)),
    agents: byCount(agentMap).map(([prompt_id, sp]) => {
      const out = (o: string) =>
        sp.filter((x) => x.status !== "error" && x.attrs.outcome === o).length
      const used = sp.filter((x) => (x.tokens_in ?? 0) + (x.tokens_out ?? 0))
      return {
        prompt_id,
        calls: sp.length,
        ok: out("ok"),
        fallback: out("fallback"),
        blocked: out("blocked"),
        error: sp.filter((x) => x.status === "error").length,
        tokens_in: sp.reduce((a, x) => a + (x.tokens_in ?? 0), 0),
        tokens_out: sp.reduce((a, x) => a + (x.tokens_out ?? 0), 0),
        cost_usd: used.some((x) => x.cost_usd == null)
          ? null
          : sumCost(used.map((x) => x.cost_usd ?? null)),
        p50_ms: percentile(
          sp.map((x) => x.dur_ms),
          0.5,
        ),
        p95_ms: percentile(
          sp.map((x) => x.dur_ms),
          0.95,
        ),
      }
    }),
    checks: byCount(checkMap).map(([check, sp]) => ({
      check,
      runs: sp.length,
      ok: sp.filter((x) => x.status === "ok").length,
      flag: sp.filter((x) => x.status === "flag").length,
      error: sp.filter((x) => x.status === "error").length,
      p50_ms: percentile(
        sp.map((x) => x.dur_ms),
        0.5,
      ),
      p95_ms: percentile(
        sp.map((x) => x.dur_ms),
        0.95,
      ),
    })),
    tools: byCount(toolMap).map(([tool, sp]) => ({
      tool,
      calls: sp.length,
      error: sp.filter((x) => x.status === "error").length,
      p95_ms: percentile(
        sp.map((x) => x.dur_ms),
        0.95,
      ),
    })),
    by_name: [...nameMap]
      .map(([name, v]) => ({
        name,
        traces: v.traces,
        p95_ms: percentile(v.durations, 0.95),
        cost_usd: sumCost(v.costs),
      }))
      .sort((a, b) => b.traces - a.traces),
    outcomes: [...outcomeMap]
      .map(([outcome, count]) => ({ outcome, count }))
      .sort((a, b) => b.count - a.count),
    top_users: [...userMap.values()]
      .map(({ costs, ...u }) => ({ ...u, cost_usd: sumCost(costs) }))
      .sort((a, b) => compareNullableCost(a.cost_usd, b.cost_usd, -1))
      .slice(0, 8),
  }
}

/** A group's spans, most first, then by key: the API's order. */
function byCount(m: Map<string, { spans: Span[] }>): [string, Span[]][] {
  return [...m]
    .map(([k, v]): [string, Span[]] => [k, v.spans])
    .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
}

/** GET /ai-calls: every LLM call, newest first, filtered and faceted like the API. */
export function queryAiCalls(
  list: TraceDetail[],
  query: AiCallQuery,
): Paged<AiCall> {
  const needle = (query.q ?? "").trim().toLowerCase()
  const all: AiCall[] = []
  for (const { trace: t, spans } of list) {
    if (needle && !(t.subject_id ?? "").toLowerCase().includes(needle)) continue
    for (const sp of spans) {
      if (sp.kind !== "llm") continue
      all.push({
        span_id: sp.id,
        trace_id: t.trace_id,
        where: t.name,
        subject_id: t.subject_id,
        user_name: t.user_name,
        at: new Date(Date.parse(t.started_at) + sp.start_ms).toISOString(),
        prompt_id:
          typeof sp.attrs.prompt_id === "string" ? sp.attrs.prompt_id : null,
        model: sp.model ?? null,
        outcome:
          sp.status === "error"
            ? "error"
            : ((sp.attrs.outcome as AiCall["outcome"] | undefined) ?? "ok"),
        tokens_in: sp.tokens_in ?? 0,
        tokens_out: sp.tokens_out ?? 0,
        cost_usd: sp.cost_usd ?? null,
        dur_ms: sp.dur_ms,
      })
    }
  }
  all.sort((a, b) => b.at.localeCompare(a.at))
  const keys = ["prompt_id", "outcome", "model"] as const
  const pass = (c: AiCall, skip?: (typeof keys)[number]) =>
    keys.every((k) => {
      const want = query[k]
      return k === skip || !want?.length || want.includes(String(c[k]))
    })
  const hits = all.filter((c) => pass(c))
  const facets: Facets = {}
  for (const k of keys) {
    const counts = new Map<string, number>()
    for (const c of all) {
      const v = c[k]
      if (v == null || !pass(c, k)) continue
      counts.set(v, (counts.get(v) ?? 0) + 1)
    }
    facets[k] = [...counts]
      .map(([value, count]) => ({ value, count }))
      .sort((a, b) => b.count - a.count)
  }
  const offset = query.offset ?? 0
  return {
    items: hits.slice(offset, offset + (query.limit ?? 50)),
    total: hits.length,
    facets,
  }
}
