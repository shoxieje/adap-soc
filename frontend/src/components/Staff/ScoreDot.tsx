import { amlScore } from "@/lib/format"
import { cn } from "@/lib/utils"

/** An AML score: red dot above the alert threshold, amber near it, the number beside.
 * The default is the served model's C1 threshold (aml-1/r04, D-052); an alert passes its own. */
export function ScoreDot({
  score,
  threshold = 0.0529,
}: {
  score: number
  threshold?: number
}) {
  const dot =
    score >= threshold
      ? "bg-outcome-red"
      : score >= threshold * 0.75
        ? "bg-outcome-amber"
        : "bg-border"
  return (
    <span className="inline-flex items-center gap-1.5 text-sm tabular-nums">
      <span aria-hidden className={cn("size-2 rounded-full", dot)} />
      {amlScore(score)}
    </span>
  )
}
