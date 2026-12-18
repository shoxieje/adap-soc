import { useState } from "react"

import type { DonutSegment } from "@/components/Common/Donut"
import { intlLocale, useLocale } from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** A share-of-total as one segmented bar with its legend underneath. Hovering a segment or a
 * legend item fades the others; the legend carries the words and the counts, so colour is never
 * the only signal. Every segment given is listed, a zero one muted; the bar shows only the
 * non-zero ones and stays an empty track when all are zero. */
export function ShareBar({
  segments,
  label,
  format,
  className,
}: {
  segments: DonutSegment[]
  /** What the bar shows, for a screen reader. */
  label: string
  format?: (n: number) => string
  className?: string
}) {
  const loc = intlLocale(useLocale())
  const fmt = format ?? ((n: number) => n.toLocaleString(loc))
  const [active, setActive] = useState<string | null>(null)
  const total = segments.reduce((a, s) => a + s.value, 0)
  const fade = (id: string) => (active && active !== id ? 0.3 : 1)
  return (
    <div className={cn("flex min-w-0 flex-col gap-3", className)}>
      <div
        role="img"
        aria-label={`${label}: ${segments.map((s) => `${s.name} ${fmt(s.value)}`).join(", ")}`}
        className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-muted"
      >
        {total > 0 &&
          segments
            .filter((s) => s.value > 0)
            .map((s, i) => (
              <span
                key={s.id}
                onPointerEnter={() => setActive(s.id)}
                onPointerLeave={() => setActive(null)}
                className="h-full origin-left animate-grow-x rounded-full transition-opacity duration-200"
                style={{
                  flexGrow: s.value,
                  flexBasis: 0,
                  minWidth: 4,
                  backgroundColor: s.color,
                  opacity: fade(s.id),
                  animationDelay: `${i * 60}ms`,
                }}
              />
            ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-[13px]">
        {segments.map((s) => (
          <li
            key={s.id}
            onPointerEnter={() => setActive(s.id)}
            onPointerLeave={() => setActive(null)}
            className={cn(
              "inline-flex min-w-0 items-center gap-1.5 transition-opacity duration-200",
              s.value === 0 && "text-muted-foreground",
            )}
            style={{ opacity: fade(s.id) }}
          >
            <span
              aria-hidden
              className="size-2 shrink-0 rounded-full"
              style={{
                backgroundColor: s.value > 0 ? s.color : "var(--border)",
              }}
            />
            <span className="truncate">{s.name}</span>
            <span className="tabular-nums text-muted-foreground">
              {fmt(s.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
