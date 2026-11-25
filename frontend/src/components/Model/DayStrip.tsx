import { cn } from "@/lib/utils"

import aml from "./aml-r04.json"

export type DayRole =
  | "fit"
  | "check"
  | "window"
  | "target"
  | "val"
  | "sealed"
  | "idle"

const ROLE: Record<DayRole, string> = {
  fit: "bg-foreground text-background",
  target:
    "bg-foreground text-background ring-2 ring-foreground ring-offset-2 ring-offset-background",
  window: "bg-foreground/25",
  check: "bg-outcome-amber/80",
  val: "bg-outcome-green/70",
  sealed:
    "bg-muted text-muted-foreground bg-[repeating-linear-gradient(135deg,transparent_0_4px,var(--color-border)_4px_5px)]",
  idle: "bg-muted/60 text-muted-foreground",
}

export const DAYS = aml.days.map((d) => ({ ...d, n: Number(d.day.slice(8)) }))

/** One row of the ten data days (1–10 Sep 2022), each cell coloured by the role it plays. */
export function DayStrip({
  role,
  label,
  onPick,
  picked,
}: {
  role: (n: number) => DayRole
  label?: string
  onPick?: (n: number) => void
  picked?: number
}) {
  return (
    <div className="flex items-center gap-3">
      {label !== undefined && (
        <span className="w-24 shrink-0 text-xs text-muted-foreground sm:w-28">
          {label}
        </span>
      )}
      <div className="grid flex-1 grid-cols-10 gap-1">
        {DAYS.map((d) => {
          const cls = cn(
            "flex h-8 items-center justify-center rounded text-xs tabular-nums transition-colors",
            ROLE[role(d.n)],
          )
          return onPick ? (
            <button
              key={d.n}
              type="button"
              onClick={() => onPick(d.n)}
              aria-pressed={picked === d.n}
              className={cn(cls, "hover:opacity-80")}
            >
              {d.n}
            </button>
          ) : (
            <span key={d.n} className={cls}>
              {d.n}
            </span>
          )
        })}
      </div>
    </div>
  )
}

/** The legend under a strip: a swatch and a word for each role shown. */
export function Legend({ items }: { items: [DayRole, string][] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map(([r, text]) => (
        <span key={r} className="flex items-center gap-1.5">
          <span className={cn("size-3 rounded-sm", ROLE[r])} />
          {text}
        </span>
      ))}
    </div>
  )
}
