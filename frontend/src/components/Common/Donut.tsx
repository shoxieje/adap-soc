import { type ReactNode, useState } from "react"

import { intlLocale, useLocale } from "@/lib/i18n"
import { cn } from "@/lib/utils"

export interface DonutSegment {
  id: string
  name: string
  value: number
  /** Any CSS colour: a token, "var(--data-1)". */
  color: string
}

const SIZE = 200
const C = SIZE / 2
const R = 80
const THICK = 18
const GAP = 5 // degrees between neighbouring segments

const at = (deg: number) => {
  const r = (deg * Math.PI) / 180
  return `${C + R * Math.sin(r)} ${C - R * Math.cos(r)}`
}

/** Round-capped arcs clockwise from 12 o'clock, each shortened by the gap and its own caps so
 * neighbours keep an even gap. One segment is a whole ring. */
function place(segments: DonutSegment[]) {
  const shown = segments.filter((s) => s.value > 0)
  const total = shown.reduce((a, s) => a + s.value, 0)
  const cap = (THICK / 2 / R) * (180 / Math.PI)
  let cursor = 0
  return {
    total,
    placed: shown.map((s) => {
      const share = s.value / total
      const sweep = share * 360
      const inset = shown.length === 1 ? 0 : GAP / 2 + cap
      const start = cursor + inset
      const end = Math.max(start + 0.01, cursor + sweep - inset)
      cursor += sweep
      const path =
        shown.length === 1
          ? `M ${at(0)} A ${R} ${R} 0 1 1 ${at(180)} A ${R} ${R} 0 1 1 ${at(0)}`
          : `M ${at(start)} A ${R} ${R} 0 ${end - start > 180 ? 1 : 0} 1 ${at(end)}`
      return { ...s, share, path }
    }),
  }
}

const pct = (share: number, loc: string) =>
  `${(share * 100).toLocaleString(loc, { maximumFractionDigits: 1 })}%`

/** A share-of-total ring with its legend. Hovering or focusing a segment or a legend row brings
 * that segment forward and puts its figure + share in the centre; the legend carries the words
 * and the numbers, so colour is never the only signal. */
export function Donut({
  segments,
  totalLabel,
  format,
  label,
  empty,
  compact = false,
  selectedId,
  onSelect,
}: {
  segments: DonutSegment[]
  totalLabel: ReactNode
  format?: (n: number) => string
  /** What the ring shows, for a screen reader. */
  label: string
  /** Shown in place of the legend when every value is zero. */
  empty: ReactNode
  /** Tighter spacing for multi-column summary strips. */
  compact?: boolean
  /** Highlight a selected segment when interactive. */
  selectedId?: string | null
  /** Optional click handler on segment or legend row. */
  onSelect?: (segment: DonutSegment) => void
}) {
  const loc = intlLocale(useLocale())
  const fmt = format ?? ((n: number) => n.toLocaleString(loc))
  const [hovered, setHovered] = useState<string | null>(null)
  const { placed, total } = place(segments)
  const active = hovered ?? selectedId ?? null
  const focus = placed.find((s) => s.id === active)
  const interactive = Boolean(onSelect)

  return (
    <div
      className={cn(
        "grid items-center",
        compact
          ? "gap-4 sm:grid-cols-[8.25rem_1fr]"
          : "gap-5 sm:grid-cols-[9.5rem_1fr]",
      )}
    >
      <div
        className={cn(
          "relative mx-auto aspect-square w-full",
          compact ? "max-w-33" : "max-w-38",
        )}
      >
        <svg
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          role="img"
          aria-label={label}
          className="size-full overflow-visible"
        >
          <circle
            cx={C}
            cy={C}
            r={R}
            fill="none"
            strokeWidth={THICK}
            className="stroke-muted"
          />
          <g className="animate-ring-in">
            {placed.map((s) => {
              const isFocus = active === s.id
              return (
                <path
                  key={s.id}
                  d={s.path}
                  fill="none"
                  stroke={s.color}
                  strokeWidth={isFocus ? THICK + 2 : THICK}
                  strokeLinecap="round"
                  onPointerEnter={() => setHovered(s.id)}
                  onPointerLeave={() => setHovered(null)}
                  className="origin-center transition-[opacity,scale,stroke-width] duration-200 [transform-box:view-box]"
                  style={{
                    opacity: active && !isFocus ? 0.28 : 1,
                    scale: isFocus ? "1.04" : "1",
                  }}
                />
              )
            })}
          </g>
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-3 text-center">
          <span
            className={cn(
              "font-semibold tracking-tight tabular-nums transition-transform duration-150",
              compact ? "text-xl" : "text-2xl",
            )}
          >
            {fmt(focus?.value ?? total)}
          </span>
          <span className="max-w-[78%] truncate text-[11px] text-muted-foreground">
            {focus ? pct(focus.share, loc) : totalLabel}
          </span>
        </div>
      </div>
      {placed.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="flex min-w-0 flex-col">
          {placed.map((s, i) => {
            const isFocus = active === s.id
            const rowInner = (
              <>
                <span className="flex items-center gap-2 text-[13px]">
                  <span
                    aria-hidden
                    className="size-2 shrink-0 rounded-full transition-transform duration-150"
                    style={{
                      backgroundColor: s.color,
                      transform: isFocus ? "scale(1.25)" : undefined,
                    }}
                  />
                  <span className="min-w-0 flex-1 truncate text-left">
                    {s.name}
                  </span>
                  <span className="shrink-0 font-medium tabular-nums">
                    {fmt(s.value)}
                  </span>
                  <span className="w-11 shrink-0 text-right tabular-nums text-muted-foreground">
                    {pct(s.share, loc)}
                  </span>
                </span>
                <span
                  aria-hidden
                  className="mt-1 ml-4 block h-1 overflow-hidden rounded-full bg-muted"
                >
                  <span
                    className="block h-full origin-left animate-grow-x rounded-full transition-opacity duration-200"
                    style={{
                      width: `${s.share * 100}%`,
                      backgroundColor: s.color,
                      opacity: active && !isFocus ? 0.35 : 1,
                      animationDelay: `${160 + i * 50}ms`,
                    }}
                  />
                </span>
              </>
            )

            return (
              <li
                key={s.id}
                onPointerEnter={() => setHovered(s.id)}
                onPointerLeave={() => setHovered(null)}
                className={cn(
                  "-mx-2 rounded-md transition-colors",
                  isFocus && "bg-accent",
                )}
              >
                {interactive ? (
                  <button
                    type="button"
                    onClick={() => onSelect?.(s)}
                    onFocus={() => setHovered(s.id)}
                    onBlur={() => setHovered(null)}
                    aria-pressed={selectedId === s.id}
                    className={cn(
                      "block w-full cursor-pointer rounded-md px-2 focus-visible:outline-2 focus-visible:outline-ring",
                      compact ? "py-1" : "py-1.5",
                    )}
                  >
                    {rowInner}
                  </button>
                ) : (
                  <div className={cn("px-2", compact ? "py-1" : "py-1.5")}>
                    {rowInner}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
