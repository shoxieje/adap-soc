import { useState } from "react"

import { cn } from "@/lib/utils"

export interface Bar {
  key: string
  /** Under the bar: "8/12", "0,1". */
  label: string
  value: number
  /** The figure shown in the hover tooltip. */
  shown: string
  /** Optional secondary line in the hover tooltip. */
  sub?: string
}

/** Vertical bars in one data colour, growing in on first paint. Hovering or focusing a bar
 * fades the others and reveals a crisp popover readout. Bars cap their width so sparse series
 * (2–4 points) stay balanced instead of stretching into wide blocks. */
export function Bars({
  bars,
  label,
  color = "bg-data-1",
  maxBarWidth = 36,
  grid = true,
  selectedKey,
  onSelect,
  className,
}: {
  bars: Bar[]
  /** What the bars show, for a screen reader. */
  label: string
  /** A background class: "bg-data-1", "bg-outcome-red". */
  color?: string
  /** Cap each bar's width in px so 2-3 bars never stretch into giant slabs. */
  maxBarWidth?: number
  /** Subtle 50% / 100% horizontal guides behind the bars. */
  grid?: boolean
  /** Highlight a pinned/filtered bar when interactive. */
  selectedKey?: string | null
  /** Optional click handler to filter by bar. */
  onSelect?: (bar: Bar) => void
  className?: string
}) {
  const [hovered, setHovered] = useState<string | null>(null)
  const active = hovered ?? selectedKey ?? null
  const top = Math.max(1, ...bars.map((b) => b.value))
  const interactive = Boolean(onSelect)

  return (
    <div className={cn("relative flex h-28 flex-col", className)}>
      {grid && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 bottom-5 flex flex-col justify-between"
        >
          <span className="border-t border-dashed border-border-subtle" />
          <span className="border-t border-dashed border-border-subtle" />
          <span className="border-t border-border-subtle" />
        </div>
      )}
      <ul
        aria-label={label}
        className="relative z-10 flex min-h-0 flex-1 items-end gap-1.5"
      >
        {bars.map((b, i) => {
          const isHot = hovered === b.key
          const isSelected = selectedKey === b.key
          const faded = active !== null && active !== b.key
          const heightPct = b.value > 0 ? Math.max(6, (b.value / top) * 100) : 2
          const content = (
            <>
              {isHot && (
                <span
                  role="tooltip"
                  className={cn(
                    "pointer-events-none absolute -top-2 left-1/2 z-20 -translate-x-1/2 -translate-y-full rounded-md border bg-popover px-2 py-1 text-center shadow-sm",
                    "animate-in fade-in zoom-in-95 duration-150",
                  )}
                >
                  <span className="block text-[11px] font-medium whitespace-nowrap text-popover-foreground tabular-nums">
                    {b.shown}
                  </span>
                  {b.sub && (
                    <span className="block text-[10px] whitespace-nowrap text-muted-foreground tabular-nums">
                      {b.sub}
                    </span>
                  )}
                </span>
              )}
              <span className="flex min-h-0 w-full flex-1 items-end justify-center">
                <span
                  className={cn(
                    "w-full origin-bottom animate-grow-y rounded-t-[4px] rounded-b-[2px] transition-[opacity,transform,filter] duration-200",
                    b.value > 0 ? color : "bg-border",
                    faded && "opacity-30",
                    isHot && b.value > 0 && "brightness-110",
                    isSelected && "ring-2 ring-foreground/40 ring-offset-1",
                  )}
                  style={{
                    maxWidth: maxBarWidth,
                    height: `${heightPct}%`,
                    animationDelay: `${i * 35}ms`,
                  }}
                />
              </span>
              <span
                className={cn(
                  "max-w-full truncate text-[11px] tabular-nums transition-colors",
                  isHot || isSelected
                    ? "font-medium text-foreground"
                    : "text-muted-foreground",
                )}
              >
                {b.label}
              </span>
            </>
          )

          return (
            <li
              key={b.key}
              aria-label={`${b.label}: ${b.shown}`}
              onPointerEnter={() => setHovered(b.key)}
              onPointerLeave={() => setHovered(null)}
              className="relative flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1.5"
            >
              {interactive ? (
                <button
                  type="button"
                  onClick={() => onSelect?.(b)}
                  onFocus={() => setHovered(b.key)}
                  onBlur={() => setHovered(null)}
                  aria-pressed={isSelected}
                  className="flex h-full w-full cursor-pointer flex-col items-center justify-end gap-1.5 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {content}
                </button>
              ) : (
                content
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
