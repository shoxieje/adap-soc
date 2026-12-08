import { score as format } from "@/lib/format"
import { cn } from "@/lib/utils"

/** An AML score: red dot above the alert threshold, amber near it, the mono number beside.
 * The default is the served model's C1 threshold (aml-1/r04, D-052); an alert passes its own.
 * A list that knows whether the account has an open alert passes `alerted` instead: red then
 * means an alert to work, never only a score over a threshold the page cannot see. */
export function ScoreDot({
  score,
  threshold = 0.0529,
  alerted,
}: {
  score: number
  threshold?: number
  alerted?: boolean
}) {
  const high = alerted ?? score >= threshold
  const near = alerted === undefined && !high && score >= threshold * 0.75
  const dot = high
    ? "bg-outcome-red"
    : near
      ? "bg-outcome-amber"
      : "bg-muted-foreground/50"
  const pill = high
    ? "bg-outcome-red-bg text-outcome-red-fg"
    : near
      ? "bg-outcome-amber-bg text-outcome-amber-fg"
      : "bg-muted text-muted-foreground"
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-mono text-xs font-medium tabular-nums",
        pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", dot)} />
      {format(score, 3)}
    </span>
  )
}
