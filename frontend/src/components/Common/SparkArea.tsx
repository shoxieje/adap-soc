import { useId, useState } from "react"

import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

export interface AreaPoint {
  key: string
  label: string
  value: number
  shown: string
  sub?: string
}

/** Smooth SVG area sparkline with interactive hover crosshair and tooltip readout.
 * Designed for compact trend cards where a smooth curve + shaded fill reads cleaner than
 * wide bars when data points are sparse or continuous. */
export function SparkArea({
  points,
  label,
  stroke = "var(--data-1)",
  className,
}: {
  points: AreaPoint[]
  label: string
  stroke?: string
  className?: string
}) {
  const { tx } = useI18n()
  const gradId = useId()
  const [hovered, setHovered] = useState<number | null>(null)

  if (points.length === 0) {
    return (
      <div
        className={cn(
          "flex h-24 items-center justify-center text-xs text-muted-foreground",
          className,
        )}
      >
        {tx("No data yet", "Chưa có dữ liệu")}
      </div>
    )
  }

  const W = 320
  const H = 84
  const PAD_X = 12
  const PAD_TOP = 10
  const PAD_BOTTOM = 6
  const plotW = W - PAD_X * 2
  const plotH = H - PAD_TOP - PAD_BOTTOM
  const max = Math.max(1, ...points.map((p) => p.value))

  const coords = points.map((p, i) => {
    const x =
      points.length === 1 ? W / 2 : PAD_X + (i / (points.length - 1)) * plotW
    const y = PAD_TOP + plotH - (p.value / max) * plotH
    return { x, y, p }
  })

  // Smooth cubic bezier path through points
  let linePath = `M ${coords[0].x} ${coords[0].y}`
  for (let i = 1; i < coords.length; i++) {
    const prev = coords[i - 1]
    const curr = coords[i]
    const cx = (prev.x + curr.x) / 2
    linePath += ` C ${cx} ${prev.y}, ${cx} ${curr.y}, ${curr.x} ${curr.y}`
  }

  const baseline = PAD_TOP + plotH
  const areaPath =
    coords.length === 1
      ? ""
      : `${linePath} L ${coords[coords.length - 1].x} ${baseline} L ${coords[0].x} ${baseline} Z`

  const active = hovered !== null ? coords[hovered] : null

  return (
    <div className={cn("relative flex flex-col gap-1.5", className)}>
      <div className="relative h-24 w-full">
        {active && (
          <div
            role="tooltip"
            className="pointer-events-none absolute top-0 z-20 -translate-x-1/2 -translate-y-1/2 rounded-md border bg-popover px-2 py-1 text-center shadow-sm"
            style={{
              left: `${Math.min(86, Math.max(14, (active.x / W) * 100))}%`,
            }}
          >
            <span className="block text-[11px] font-medium whitespace-nowrap text-popover-foreground tabular-nums">
              {active.p.shown}
            </span>
            {active.p.sub && (
              <span className="block text-[10px] whitespace-nowrap text-muted-foreground tabular-nums">
                {active.p.sub}
              </span>
            )}
          </div>
        )}
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={label}
          className="size-full overflow-visible"
          onPointerLeave={() => setHovered(null)}
        >
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={stroke} stopOpacity="0.22" />
              <stop offset="100%" stopColor={stroke} stopOpacity="0.01" />
            </linearGradient>
          </defs>
          {/* Subtle horizontal guide lines */}
          <line
            x1={PAD_X}
            y1={PAD_TOP}
            x2={W - PAD_X}
            y2={PAD_TOP}
            className="stroke-border-subtle"
            strokeDasharray="3 3"
          />
          <line
            x1={PAD_X}
            y1={PAD_TOP + plotH / 2}
            x2={W - PAD_X}
            y2={PAD_TOP + plotH / 2}
            className="stroke-border-subtle"
            strokeDasharray="3 3"
          />
          <line
            x1={PAD_X}
            y1={baseline}
            x2={W - PAD_X}
            y2={baseline}
            className="stroke-border"
          />
          {areaPath && <path d={areaPath} fill={`url(#${gradId})`} />}
          {coords.length > 1 && (
            <path
              d={linePath}
              fill="none"
              stroke={stroke}
              strokeWidth="2"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          )}
          {active && (
            <line
              x1={active.x}
              y1={PAD_TOP}
              x2={active.x}
              y2={baseline}
              stroke={stroke}
              strokeOpacity="0.35"
              strokeDasharray="2 2"
              vectorEffect="non-scaling-stroke"
            />
          )}
          {coords.map((c, i) => {
            const isHot = hovered === i
            const sliceW = plotW / Math.max(1, coords.length)
            return (
              <g key={c.p.key}>
                <circle
                  cx={c.x}
                  cy={c.y}
                  r={isHot ? 4.5 : 3}
                  fill="var(--card)"
                  stroke={stroke}
                  strokeWidth={isHot ? 2.5 : 2}
                  className="transition-[r,stroke-width] duration-150"
                />
                <rect
                  x={c.x - sliceW / 2}
                  y={0}
                  width={sliceW}
                  height={H}
                  fill="transparent"
                  className="cursor-crosshair"
                  onPointerEnter={() => setHovered(i)}
                />
              </g>
            )
          })}
        </svg>
      </div>
      <div className="flex items-center justify-between px-1 text-[11px] tabular-nums text-muted-foreground">
        {points.map((p, i) => (
          <span
            key={p.key}
            className={cn(
              "truncate transition-colors",
              hovered === i && "font-medium text-foreground",
            )}
          >
            {p.label}
          </span>
        ))}
      </div>
    </div>
  )
}
