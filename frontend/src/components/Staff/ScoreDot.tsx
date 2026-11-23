import { cn } from "@/lib/utils"

/** An AML score: red dot above the alert threshold, amber near it, the number beside. */
export function ScoreDot({
  score,
  threshold = 0.583,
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
    <span className="inline-flex items-center gap-1.5 font-mono text-sm tabular-nums">
      <span aria-hidden className={cn("size-2 rounded-full", dot)} />
      {score.toFixed(2)}
    </span>
  )
}
