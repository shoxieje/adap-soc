import { ArrowRight, ChevronRight } from "lucide-react"
import { Fragment, useState } from "react"

import type { LiveSpan, Span, SpanKind } from "@/api/types"
import { unionMs } from "@/lib/spans"
import { cn } from "@/lib/utils"
import { attrLabel, attrValue, spanLabel } from "./labels"

type AnySpan = Span | LiveSpan

/** 1840 → "1,8 s", 42 → "42 ms" */
export const duration = (ms: number) =>
  ms < 1000
    ? `${Math.round(ms)} ms`
    : `${(ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} s`

export const traceEnd = (spans: AnySpan[]) =>
  Math.max(0, ...spans.map((s) => s.start_ms + s.dur_ms))

export function spanKind(s: AnySpan): SpanKind {
  if (s.kind) return s.kind
  if (s.name === "llm.call") return "llm"
  if (s.name === "tool.call") return "tool"
  if (s.name === "check.run") return "check"
  return "step"
}

/** An LLM call the model answered (`outcome: ok`), or one still running. A call that fell back
 * to the deterministic path or was blocked before sending is a step, not an AI call. */
export function isAiCall(s: AnySpan): boolean {
  return (
    spanKind(s) === "llm" &&
    (s.attrs.outcome === "ok" || s.status === "running")
  )
}

export function traceShares(durationMs: number, llmMs: number, toolMs: number) {
  const total = Math.max(1, durationMs)
  const llm = Math.min(100, Math.round((Math.max(0, llmMs) / total) * 100))
  const tool = Math.min(
    100 - llm,
    Math.round((Math.max(0, toolMs) / total) * 100),
  )
  const other = Math.max(0, 100 - llm - tool)
  return { llm, tool, other }
}

/** LLM and tool time as the wall time their spans cover (the checks of a wave overlap). */
export function sumSpanMsByKind(spans: AnySpan[]) {
  const llm = spans.filter(isAiCall)
  const tool = spans.filter((s) => {
    const k = spanKind(s)
    return !isAiCall(s) && (k === "tool" || k === "check")
  })
  return { llmMs: unionMs(llm), toolMs: unionMs(tool) }
}

export interface AgentLoopStep {
  id: string
  label: string
  dur_ms: number
  start_ms: number
  kind: SpanKind
}

export interface AgentLoopData {
  steps: AgentLoopStep[]
  llmCalls: number
  llmPct: number
}

const LLM_WRAPPER = new Set(["planner.step", "investigator.wording"])

/**
 * Extracts the step-by-step agent loop for traces containing LLM, planner, wording, or tool spans.
 * Wrapper steps (`planner.step`, `investigator.wording`) that own a child `llm.call` collapse into
 * one dark AI step box so the strip reads planner -> tool -> planner -> write.
 */
export function agentLoopSummary(
  spans: AnySpan[],
  durationMs: number,
  llmMsOverride?: number,
): AgentLoopData | null {
  const hasAgent = spans.some((s) => {
    const k = spanKind(s)
    return (
      k === "llm" ||
      k === "tool" ||
      s.name === "planner.step" ||
      s.name === "investigator.wording"
    )
  })
  if (!hasAgent) return null

  const byId = new Map(spans.map((s) => [s.id, s]))
  const llmParentIds = new Set<string>()
  let llmCalls = 0
  let llmSpanMs = 0
  for (const s of spans) {
    if (isAiCall(s)) {
      llmCalls += 1
      llmSpanMs += s.dur_ms
      if (s.parent) llmParentIds.add(s.parent)
    }
  }

  const steps: AgentLoopStep[] = []
  for (const s of spans) {
    const k = spanKind(s)
    const parent = s.parent ? byId.get(s.parent) : null
    // Child llm.call inside a planner/wording wrapper is represented by its wrapper box.
    if (k === "llm" && parent && LLM_WRAPPER.has(parent.name)) continue

    if (LLM_WRAPPER.has(s.name)) {
      steps.push({
        id: s.id,
        label: spanLabel(s.name, s.attrs),
        dur_ms: s.dur_ms,
        start_ms: s.start_ms,
        kind: llmParentIds.has(s.id) || isAiCall(s) ? "llm" : "step",
      })
    } else if (k === "llm" || k === "tool" || k === "check") {
      steps.push({
        id: s.id,
        label: spanLabel(s.name, s.attrs),
        dur_ms: s.dur_ms,
        start_ms: s.start_ms,
        kind: k === "llm" && !isAiCall(s) ? "step" : k,
      })
    }
  }
  steps.sort((a, b) => a.start_ms - b.start_ms)

  const llmMs = llmMsOverride ?? llmSpanMs
  const total = Math.max(1, durationMs || traceEnd(spans))
  const llmPct = Math.min(100, Math.round((llmMs / total) * 100))

  return { steps, llmCalls, llmPct }
}

const STEP_BOX: Record<SpanKind, string> = {
  llm: "border-blue-600 bg-blue-600 text-white dark:border-blue-500 dark:bg-blue-500",
  tool: "border-sky-300 bg-sky-50 text-sky-950 dark:border-sky-800 dark:bg-sky-950/60 dark:text-sky-100",
  check:
    "border-blue-200 bg-blue-50/50 text-foreground dark:border-blue-900 dark:bg-blue-950/30",
  step: "border-blue-100 bg-blue-50/30 text-muted-foreground dark:border-blue-950 dark:bg-blue-950/20",
}

export function AgentLoop({
  spans,
  durationMs,
  llmMs,
}: {
  spans: AnySpan[]
  durationMs: number
  llmMs?: number
}) {
  const loop = agentLoopSummary(spans, durationMs, llmMs)
  if (!loop || loop.steps.length === 0) return null

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {loop.steps.map((step, i) => (
          <Fragment key={step.id}>
            {i > 0 && (
              <ArrowRight
                aria-hidden
                className="size-3.5 shrink-0 text-muted-foreground"
              />
            )}
            <div
              className={cn(
                "flex shrink-0 flex-col gap-0.5 rounded-md border px-2.5 py-1.5 text-xs",
                STEP_BOX[step.kind],
              )}
            >
              <span className="max-w-44 truncate font-medium">
                {step.label}
              </span>
              <span
                className={cn(
                  "tabular-nums text-[11px]",
                  step.kind === "llm"
                    ? "text-white/80"
                    : "text-muted-foreground",
                )}
              >
                {duration(step.dur_ms)}
              </span>
            </div>
          </Fragment>
        ))}
      </div>
      {loop.llmCalls > 0 && (
        <p className="text-xs text-muted-foreground tabular-nums">
          {loop.llmCalls} lượt gọi AI chiếm {loop.llmPct}% thời gian chạy
        </p>
      )}
    </div>
  )
}

const KIND_BAR: Record<SpanKind, string> = {
  llm: "h-2.5 bg-blue-600 dark:bg-blue-500",
  tool: "h-2.5 bg-sky-400",
  check: "h-2.5 bg-blue-300 dark:bg-blue-400/70",
  step: "h-1 bg-blue-200 dark:bg-blue-900",
}

function barClass(s: AnySpan, depth: number) {
  if (s.status === "error") return "h-2.5 bg-outcome-red"
  if (s.status === "flag") return "h-2.5 bg-outcome-amber"
  if (s.status === "running") return "h-2.5 bg-blue-400/50 animate-pulse"
  if (depth === 0) return "h-1 bg-blue-200 dark:bg-blue-900"
  const k = spanKind(s)
  return KIND_BAR[k === "llm" && !isAiCall(s) ? "step" : k]
}

/** The ticks along the time axis: about four, on a round step. */
function ticks(total: number) {
  const raw = total / 4
  const pow = 10 ** Math.floor(Math.log10(Math.max(raw, 1)))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((m) => m >= raw)
  const out: number[] = []
  for (let t = 0; t <= total; t += step ?? raw) out.push(t)
  return out
}

/**
 * What the machine did, as a waterfall: one row per step, nested under the step that ran it,
 * each bar placed on one time axis and coloured by span kind. Click a row for its numbers.
 */
export function Trace({
  spans,
  selectedId,
  onSelect,
}: {
  spans: AnySpan[]
  selectedId?: string | null
  onSelect?: (id: string | null) => void
}) {
  const [closed, setClosed] = useState<Set<string>>(new Set())
  const [internalOpen, setInternalOpen] = useState<string | null>(null)
  const controlled = selectedId !== undefined
  const open = controlled ? selectedId : internalOpen
  const setOpen = (id: string | null) => {
    if (controlled) onSelect?.(id)
    else setInternalOpen(id)
  }
  if (spans.length === 0) return null

  const total = Math.max(1, ...spans.map((s) => s.start_ms + s.dur_ms))
  const kids = new Map<string | null, AnySpan[]>()
  for (const s of spans) {
    const list = kids.get(s.parent) ?? []
    list.push(s)
    kids.set(s.parent, list)
  }
  const rows: { s: AnySpan; depth: number }[] = []
  const walk = (parent: string | null, depth: number) => {
    const list = [...(kids.get(parent) ?? [])].sort(
      (a, b) => a.start_ms - b.start_ms,
    )
    for (const s of list) {
      rows.push({ s, depth })
      if (!closed.has(s.id)) walk(s.id, depth + 1)
    }
  }
  walk(null, 0)
  const pct = (ms: number) => `${(ms / total) * 100}%`
  const toggle = (id: string) =>
    setClosed((c) => {
      const n = new Set(c)
      n.has(id) ? n.delete(id) : n.add(id)
      return n
    })

  return (
    <div className="grid grid-cols-[minmax(0,15rem)_1fr_6.5rem] text-xs">
      <div />
      <div className="relative h-6 text-xs text-muted-foreground">
        {ticks(total).map((t) => (
          <span
            key={t}
            className="absolute top-0 -translate-x-1/2 tabular-nums first:translate-x-0"
            style={{ left: pct(t) }}
          >
            {t === 0 ? "0" : duration(t)}
          </span>
        ))}
      </div>
      <div />
      {rows.map(({ s, depth }) => {
        const hasKids = kids.has(s.id)
        const attrs = Object.entries(s.attrs)
        const selected = open === s.id
        const share = Math.round((s.dur_ms / total) * 100)
        return (
          <Fragment key={s.id}>
            <button
              type="button"
              onClick={() => setOpen(selected ? null : s.id)}
              className={cn(
                "col-span-3 grid grid-cols-subgrid items-center rounded-sm py-1 text-left transition-colors hover:bg-accent/60",
                selected && "bg-accent/60",
              )}
            >
              <span
                className="flex min-w-0 items-center gap-1 pr-3"
                style={{ paddingLeft: `${depth * 1}rem` }}
              >
                {hasKids ? (
                  <ChevronRight
                    aria-label={closed.has(s.id) ? "Mở" : "Thu gọn"}
                    onClick={(e) => {
                      e.stopPropagation()
                      toggle(s.id)
                    }}
                    className={cn(
                      "size-3.5 shrink-0 text-muted-foreground transition-transform",
                      !closed.has(s.id) && "rotate-90",
                    )}
                  />
                ) : (
                  <span className="w-3.5 shrink-0" />
                )}
                <span
                  className={cn(
                    "truncate",
                    depth === 0 && "font-medium",
                    s.status === "running" && "text-muted-foreground",
                  )}
                >
                  {spanLabel(s.name, s.attrs)}
                </span>
              </span>
              <span className="relative h-5">
                <span
                  className={cn(
                    "absolute top-1/2 min-w-0.5 -translate-y-1/2 rounded-[2px] transition-[left,width] duration-300",
                    barClass(s, depth),
                  )}
                  style={{ left: pct(s.start_ms), width: pct(s.dur_ms) }}
                />
              </span>
              <span className="flex items-baseline justify-end gap-1.5 text-xs tabular-nums text-muted-foreground">
                {s.status === "running" ? (
                  "…"
                ) : (
                  <>
                    <span>{duration(s.dur_ms)}</span>
                    <span className="w-8 text-right text-[11px] opacity-70">
                      {share}%
                    </span>
                  </>
                )}
              </span>
            </button>
            {!controlled && selected && attrs.length > 0 && (
              <p
                className="col-span-3 pb-2 text-xs text-muted-foreground"
                style={{ paddingLeft: `${depth + 1.25}rem` }}
              >
                {attrs
                  .map(([k, v]) => `${attrLabel(k)} ${attrValue(k, v)}`)
                  .join(" · ")}
              </p>
            )}
          </Fragment>
        )
      })}
    </div>
  )
}
