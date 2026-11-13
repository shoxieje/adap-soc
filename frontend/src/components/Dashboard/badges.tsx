import { cn } from "@/lib/utils"
import type { CheckStatus, Outcome } from "@/mocks/ekyc"

const OUTCOME: Record<Outcome, { label: string; dot: string }> = {
  GREEN: { label: "Green", dot: "bg-outcome-green" },
  AMBER: { label: "Amber", dot: "bg-outcome-amber" },
  RED: { label: "Red", dot: "bg-outcome-red" },
}

/** The policy outcome: the only coloured thing in the interface, as a dot beside the word. */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const o = OUTCOME[outcome]
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      <span aria-hidden className={cn("size-2 rounded-full", o.dot)} />
      {o.label}
    </span>
  )
}

const STATUS: Record<CheckStatus, { label: string; className: string }> = {
  pass: { label: "Pass", className: "text-muted-foreground" },
  grey: { label: "Grey zone", className: "border border-dashed" },
  fail: { label: "Fail", className: "border border-foreground" },
  hard_fail: {
    label: "Hard fail",
    className: "bg-foreground text-background",
  },
  error: { label: "Error", className: "text-muted-foreground line-through" },
}

/** A check's status in black and white: the heavier the mark, the worse the result. */
export function StatusBadge({ status }: { status: CheckStatus }) {
  const s = STATUS[status]
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap",
        s.className,
      )}
    >
      {s.label}
    </span>
  )
}

export function MockDataBadge() {
  return (
    <span className="rounded-md border border-dashed px-1.5 py-0.5 text-xs text-muted-foreground">
      Sample data
    </span>
  )
}
