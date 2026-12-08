import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

const TONE = {
  default: "text-foreground",
  green: "text-outcome-green-fg",
  amber: "text-outcome-amber-fg",
  red: "text-outcome-red-fg",
} as const

/** Reusable KPI tile: 12px muted label, 28px semibold tabular figure, optional 12px sub-line,
 * and an optional small chart under them (a StatusStrip). */
export function StatTile({
  label,
  value,
  sub,
  tone = "default",
  chart,
  className,
}: {
  label: ReactNode
  value: ReactNode
  sub?: ReactNode
  tone?: keyof typeof TONE
  chart?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-1 rounded-lg border border-border bg-card px-5 py-4",
        className,
      )}
    >
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <span
        className={cn(
          "text-[28px] leading-tight font-semibold tracking-tight tabular-nums",
          TONE[tone],
        )}
      >
        {value}
      </span>
      {sub && (
        <span className="text-xs tabular-nums text-muted-foreground">
          {sub}
        </span>
      )}
      {chart && <div className="mt-2">{chart}</div>}
    </div>
  )
}
