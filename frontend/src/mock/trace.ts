// MOCK DATA: what the machine did on an onboarding run or a replayed AML day, as
// OpenTelemetry-style spans matching the backend's event names and kinds. Seeded by id so every
// read returns the same trace.

import type {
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

export const MOCK_LLM_MODEL = "gemini-3.1-flash-lite"
/** USD per 1M tokens: input $0.10/M, output $0.40/M. */
export const PRICE_PER_M = { in: 0.1, out: 0.4 } as const

function llmUsage(
  n: (a: number, b: number) => number,
  inRange: [number, number] = [600, 1600],
  outRange: [number, number] = [60, 220],
) {
  const tokens_in = n(inRange[0], inRange[1])
  const tokens_out = n(outRange[0], outRange[1])
  const cost_usd =
    (tokens_in * PRICE_PER_M.in + tokens_out * PRICE_PER_M.out) / 1e6
  return { model: MOCK_LLM_MODEL, tokens_in, tokens_out, cost_usd }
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
 * for AMBER/RED, `planner.step` (-> `llm.call`) alternating with `check.run`, policy, and the
 * explainer (`planner -> tool -> planner -> write`).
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
      llmUsage(n, [450, 950], [45, 110]),
    )
    p.dur_ms = end(llm) - p.start_ms + 4
    return p
  }

  let t = 0
  if (outcome !== "GREEN") {
    t = end(planStep(root.id, t))
  }
  const att = check("attempt_pattern", t, 20, 60)
  const quality = check("quality_gate", t, 120, 240)
  t = Math.max(end(att), end(quality))

  if (outcome !== "GREEN") {
    t = end(planStep(root.id, t))
  }
  const ocr = check("ocr", t, 450, 750)
  check("cccd_rules", end(ocr), 5, 15)
  check("blacklist", end(ocr), 50, 110)
  check("forgery", t, 380, 650)
  const face = check("face_match", t, 260, 440)
  check("duplicate_face", end(face), 180, 340)
  check("liveness", t, 420, 680)
  check("deepfake", t, 680, 1050)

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
      llmUsage(n, [900, 1800], [100, 240]),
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
    llmUsage(n, [500, 1000], [50, 120]),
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
    llmUsage(n, [600, 1150], [50, 120]),
  )
  p2.dur_ms = end(l2) - p2.start_ms + 4

  const wording = add("investigator.wording", "step", inv.id, end(p2) + 4, 0)
  const l3 = Object.assign(
    add("llm.call", "llm", wording.id, wording.start_ms + 4, n(950, 1650)),
    llmUsage(n, [950, 1900], [110, 250]),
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

/** The trace as it stood `elapsed` ms into the run: later spans left out, open ones running. */
export function traceAt(spans: Span[], elapsed: number): LiveSpan[] {
  return spans
    .filter((s) => s.start_ms <= elapsed)
    .map((s) =>
      end(s) <= elapsed
        ? s
        : {
            ...s,
            dur_ms: Math.max(0, elapsed - s.start_ms),
            status: "running",
            attrs: {},
          },
    )
}

export const traceEnd = (spans: (Span | LiveSpan)[]) =>
  Math.max(0, ...spans.map(end))
export const spanEnd = end

/** Union length of [start, end] intervals so overlapping parallel spans never exceed trace time. */
function unionMs(spans: Span[]): number {
  if (spans.length === 0) return 0
  const intervals = spans
    .map((s) => [s.start_ms, s.start_ms + s.dur_ms] as const)
    .sort((a, b) => a[0] - b[0])
  let total = 0
  let [curStart, curEnd] = intervals[0]
  for (let i = 1; i < intervals.length; i++) {
    const [s, e] = intervals[i]
    if (s <= curEnd) curEnd = Math.max(curEnd, e)
    else {
      total += curEnd - curStart
      curStart = s
      curEnd = e
    }
  }
  return total + (curEnd - curStart)
}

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
  const modelMap = new Map<
    string,
    { calls: number; tokens: number; costs: (number | null)[] }
  >()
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
      if (!sp.model) continue
      const m = modelMap.get(sp.model) ?? { calls: 0, tokens: 0, costs: [] }
      m.calls += 1
      m.tokens += (sp.tokens_in ?? 0) + (sp.tokens_out ?? 0)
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
        tokens: v.tokens,
        cost_usd: sumCost(v.costs),
      }))
      .sort((a, b) => compareNullableCost(a.cost_usd, b.cost_usd, -1)),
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
