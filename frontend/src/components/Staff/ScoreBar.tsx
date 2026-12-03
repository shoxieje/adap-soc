import type { CheckResult } from "@/api/types"
import { cn } from "@/lib/utils"

/**
 * One check's score on a 0–1 track: the shaded band is the grey zone, the tick is the threshold,
 * the dot is the score coloured by verdict state.
 */
export function ScoreBar({
  r,
  className,
}: {
  r: CheckResult
  className?: string
}) {
  if (r.score === null) return <span className={cn("w-40", className)} />
  const pct = (n: number) => `${Math.min(100, Math.max(0, n * 100))}%`
  const dot =
    r.status === "pass"
      ? "bg-outcome-green"
      : r.status === "grey"
        ? "bg-outcome-amber"
        : "bg-outcome-red"
  return (
    <span aria-hidden className={cn("relative h-4 w-40 shrink-0", className)}>
      <span className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-border" />
      {r.grey_zone && (
        <span
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-outcome-amber/25"
          style={{
            left: pct(r.grey_zone[0]),
            width: pct(r.grey_zone[1] - r.grey_zone[0]),
          }}
        />
      )}
      {r.threshold !== null && (
        <span
          className="absolute top-0.5 bottom-0.5 w-px bg-foreground/60"
          style={{ left: pct(r.threshold) }}
        />
      )}
      <span
        className={cn(
          "absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card",
          dot,
        )}
        style={{ left: pct(r.score) }}
      />
    </span>
  )
}
