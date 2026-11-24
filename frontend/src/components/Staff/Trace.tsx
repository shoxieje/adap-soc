import { ChevronRight } from "lucide-react"
import { Fragment, useState } from "react"

import type { Span } from "@/api/types"
import { cn } from "@/lib/utils"
import { spanLabel } from "./labels"

/** 1840 → "1,8 s", 42 → "42 ms" */
export const duration = (ms: number) =>
  ms < 1000
    ? `${Math.round(ms)} ms`
    : `${(ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} s`

export const traceEnd = (spans: Span[]) =>
  Math.max(0, ...spans.map((s) => s.start_ms + s.dur_ms))

const BAR: Record<Span["status"], string> = {
  ok: "bg-foreground/70",
  flag: "bg-outcome-amber",
  error: "bg-outcome-red",
  running: "bg-foreground/25 animate-pulse",
}

/** A step bar's name: a rule span reads as the rule it ran. */
const name = (s: Span) =>
  s.name === "rule" && s.attrs["quy tắc"]
    ? String(s.attrs["quy tắc"])
    : spanLabel(s.name)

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
 * each bar placed on one time axis. Click a row for its numbers.
 */
export function Trace({ spans }: { spans: Span[] }) {
  const [closed, setClosed] = useState<Set<string>>(new Set())
  const [open, setOpen] = useState<string | null>(null)
  if (spans.length === 0) return null

  const total = Math.max(1, ...spans.map((s) => s.start_ms + s.dur_ms))
  const kids = new Map<string | null, Span[]>()
  for (const s of spans) {
    const list = kids.get(s.parent) ?? []
    list.push(s)
    kids.set(s.parent, list)
  }
  const rows: { s: Span; depth: number }[] = []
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
    <div className="grid grid-cols-[minmax(0,15rem)_1fr_4rem] text-sm">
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
                  {name(s)}
                </span>
              </span>
              <span className="relative h-5">
                <span
                  className={cn(
                    "absolute top-1/2 h-2.5 min-w-0.5 -translate-y-1/2 rounded-[2px] transition-[left,width] duration-300",
                    BAR[s.status],
                    depth === 0 && "h-1 bg-foreground/20",
                  )}
                  style={{ left: pct(s.start_ms), width: pct(s.dur_ms) }}
                />
              </span>
              <span className="text-right text-xs tabular-nums text-muted-foreground">
                {s.status === "running" ? "…" : duration(s.dur_ms)}
              </span>
            </button>
            {selected && attrs.length > 0 && (
              <p
                className="col-span-3 pb-2 text-xs text-muted-foreground"
                style={{ paddingLeft: `${depth + 1.25}rem` }}
              >
                {attrs.map(([k, v]) => `${k} ${v}`).join(" · ")}
              </p>
            )}
          </Fragment>
        )
      })}
    </div>
  )
}
