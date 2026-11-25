import type { CheckResult } from "@/api/types"
import { cn } from "@/lib/utils"

/**
 * One check's score on a 0–1 track: the shaded band is the grey zone, the tick is the threshold,
 * the dot is the score. The dot is coloured only when the check did not pass.
 */
export function ScoreBar({ r }: { r: CheckResult }) {
  if (r.score === null) return <span className="w-40" />
  const pct = (n: number) => `${Math.min(100, Math.max(0, n * 100))}%`
  const dot =
    r.status === "pass"
      ? "bg-foreground"
      : r.status === "grey"
        ? "bg-outcome-amber"
        : "bg-outcome-red"
  return (
    <span aria-hidden className="relative h-4 w-40 shrink-0">
      <span className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-foreground/20" />
      {r.grey_zone && (
        <span
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-muted-foreground/20"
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
          "absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-background",
          dot,
        )}
        style={{ left: pct(r.score) }}
      />
    </span>
  )
}
