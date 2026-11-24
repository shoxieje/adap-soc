// MOCK DATA: what the machine did on one onboarding or one alert, as OpenTelemetry-style spans.
// The order of the steps follows the real pipeline (quality gate first, card checks after OCR,
// face checks in parallel, the policy once every check is in, then the agent); the durations
// are illustrative. Seeded by the case id, so a case shows the same trace on every read.

import type { CheckResult, Span } from "@/api/types"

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

const end = (s: Span) => s.start_ms + s.dur_ms

function builder() {
  const spans: Span[] = []
  const add = (
    name: string,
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

function checkAttrs(r: CheckResult): Span["attrs"] {
  const a: Span["attrs"] = {}
  if (r.score !== null) a["điểm"] = comma(r.score)
  if (r.threshold !== null) a["ngưỡng"] = comma(r.threshold)
  return a
}

const checkStatus = (r: CheckResult): Span["status"] =>
  r.status === "pass" ? "ok" : r.status === "error" ? "error" : "flag"

/**
 * One onboarding: the checks worker runs the ten checks, the policy decides, and for AMBER or RED
 * the explainer writes the reviewer's note.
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
  const root = add("onboarding", null, 0, 0, { "hồ sơ": id })
  const check = (name: string, start: number, a: number, b: number) => {
    const r = by[name]
    return add(
      `check.${name}`,
      root.id,
      start,
      n(a, b),
      r ? checkAttrs(r) : {},
      r ? checkStatus(r) : "ok",
    )
  }
  check("attempt_pattern", 0, 20, 60)
  const quality = check("quality_gate", 0, 120, 260)
  const q = end(quality)
  const ocr = check("ocr", q, 700, 1100)
  check("cccd_rules", end(ocr), 5, 15)
  check("blacklist", end(ocr), 60, 140)
  check("forgery", q, 500, 900)
  const face = check("face_match", q, 300, 520)
  check("duplicate_face", end(face), 200, 420)
  check("liveness", q, 600, 900)
  check("deepfake", q, 1200, 1800)
  const checksDone = Math.max(...spans.map(end))
  const policy = add(
    "policy",
    root.id,
    checksDone,
    n(3, 8),
    rule ? { "quy tắc": rule, "kết quả": outcome } : { "kết quả": outcome },
    outcome === "GREEN" ? "ok" : "flag",
  )
  if (outcome !== "GREEN") {
    const agent = add("agent.explainer", root.id, end(policy), 0)
    const read = add("tool.read_checks", agent.id, end(policy) + 2, n(15, 40), {
      "kiểm tra": results.length,
    })
    const llm = add("llm.generate", agent.id, end(read), n(1200, 2200), {
      "mô hình": "gemini-3.1-flash-lite",
      "token vào": n(900, 1400),
      "token ra": n(90, 180),
    })
    const guard = add("guard.note", agent.id, end(llm), n(5, 15), {
      "kết quả": "giữ bản viết",
    })
    agent.dur_ms = end(guard) - agent.start_ms
  }
  root.dur_ms = Math.max(...spans.map(end))
  return spans
}

/** One alert: the model scores the hour, the rules run, the alert opens, the investigator writes. */
export function amlTrace(
  id: string,
  score: number,
  threshold: number,
  rules: string[],
  txns: number,
): Span[] {
  const n = seeded(id)
  const { spans, add } = builder()
  const root = add("aml.alert", null, 0, 0, { "cảnh báo": id })
  const feats = add("features", root.id, 0, n(40, 90), { "giao dịch": txns })
  const model = add(
    "model.score",
    root.id,
    end(feats),
    n(20, 60),
    { "mô hình": "AML-1 r02", điểm: comma(score), ngưỡng: comma(threshold) },
    score >= threshold ? "flag" : "ok",
  )
  const ruleRun = add("rules", root.id, end(feats), n(4, 10), {
    chạm: rules.length,
  })
  for (const r of rules)
    add(
      `rule`,
      ruleRun.id,
      ruleRun.start_ms + 1,
      n(1, 3),
      { "quy tắc": r },
      "flag",
    )
  const open = add(
    "alert.open",
    root.id,
    Math.max(end(model), end(ruleRun)),
    n(5, 12),
  )
  const agent = add("agent.investigator", root.id, end(open), 0)
  const t1 = add("tool.transactions", agent.id, end(open) + 2, n(30, 80), {
    "giao dịch": txns,
  })
  const t2 = add("tool.counterparties", agent.id, end(open) + 2, n(40, 120))
  const t3 = add(
    "tool.graph",
    agent.id,
    Math.max(end(t1), end(t2)),
    n(80, 200),
    {
      bước: 2,
    },
  )
  const draft = add("note.template", agent.id, end(t3), n(3, 8))
  const llm = add("llm.generate", agent.id, end(draft), n(1100, 2000), {
    "mô hình": "gemini-3.1-flash-lite",
    "token vào": n(1200, 2000),
    "token ra": n(120, 220),
  })
  const guard = add("guard.note", agent.id, end(llm), n(5, 15), {
    "kết quả": "giữ bản viết",
  })
  agent.dur_ms = end(guard) - agent.start_ms
  root.dur_ms = Math.max(...spans.map(end))
  return spans
}

/** The trace as it stood `elapsed` ms into the run: later spans left out, open ones running. */
export function traceAt(spans: Span[], elapsed: number): Span[] {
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

export const traceEnd = (spans: Span[]) => Math.max(0, ...spans.map(end))
export const spanEnd = end
