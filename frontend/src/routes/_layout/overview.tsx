import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { type ReactNode, useMemo, useState } from "react"

import { getOverview } from "@/api/ekyc"
import type { Overview as OverviewData } from "@/api/types"
import { OUTCOME_LABEL, spanLabel } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ms, usd } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/overview")({
  component: Overview,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Tổng quan · Agentic KYC/AML" }] }),
})

const OUTCOME_META: Record<string, { label: string; color: string }> = {
  GREEN: { label: "Xanh", color: "var(--outcome-green)" },
  AMBER: { label: "Vàng", color: "var(--outcome-amber)" },
  RED: { label: "Đỏ", color: "var(--outcome-red)" },
  retake: { label: "Chụp lại thẻ", color: "var(--outcome-amber)" },
  error: { label: "Lỗi", color: "var(--outcome-red)" },
}

type RangeKey = "24h" | "7d" | "30d"
const RANGES: { key: RangeKey; label: string; hours: number }[] = [
  { key: "24h", label: "24 giờ", hours: 24 },
  { key: "7d", label: "7 ngày", hours: 24 * 7 },
  { key: "30d", label: "30 ngày", hours: 24 * 30 },
]

const shortDay = (isoDay: string) =>
  `${isoDay.slice(8, 10)}/${isoDay.slice(5, 7)}`
const trim = (s: string, n = 22) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)

function Card({
  title,
  note,
  className,
  children,
}: {
  title: string
  note?: string
  className?: string
  children: ReactNode
}) {
  return (
    <section
      className={cn(
        "flex flex-col gap-4 rounded-lg border bg-card p-5",
        className,
      )}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium">{title}</h2>
        {note && (
          <span className="text-xs tabular-nums text-muted-foreground">
            {note}
          </span>
        )}
      </div>
      {children}
    </section>
  )
}

function Empty() {
  return (
    <p className="py-10 text-center text-sm text-muted-foreground">
      Chưa có dữ liệu
    </p>
  )
}

function DailyCostLine({ data }: { data: OverviewData["by_day"] }) {
  if (data.length === 0) return <Empty />
  const W = 900
  const H = 200
  const pad = { top: 16, right: 20, bottom: 28, left: 60 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const max = Math.max(...data.map((d) => d.cost_usd ?? 0), 1e-6)
  const x = (i: number) =>
    pad.left + (data.length === 1 ? cw / 2 : (i / (data.length - 1)) * cw)
  const y = (v: number) => pad.top + ch - (v / max) * ch
  // An unpriced day (cost null) is a gap in the line, never a fall to $0.
  const pts = data
    .map((d, i) => (d.cost_usd === null ? null : `${x(i)},${y(d.cost_usd)}`))
    .filter(Boolean)
    .join(" ")
  const tickIdx =
    data.length <= 4
      ? data.map((_, i) => i)
      : [
          0,
          Math.floor((data.length - 1) / 3),
          Math.floor(((data.length - 1) * 2) / 3),
          data.length - 1,
        ]

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width="100%"
      className="block h-auto w-full text-foreground"
      role="img"
    >
      <title>Chi phí theo ngày</title>
      {[0, 0.5, 1].map((t) => {
        const py = pad.top + ch * (1 - t)
        return (
          <g key={t}>
            <line
              x1={pad.left}
              x2={W - pad.right}
              y1={py}
              y2={py}
              stroke="currentColor"
              strokeOpacity="0.1"
            />
            <text
              x={pad.left - 8}
              y={py + 3}
              textAnchor="end"
              className="fill-muted-foreground text-[11px] tabular-nums"
            >
              {usd(max * t)}
            </text>
          </g>
        )
      })}
      {data.length === 1 && data[0].cost_usd !== null && (
        <>
          <line
            x1={pad.left}
            x2={W - pad.right}
            y1={y(data[0].cost_usd)}
            y2={y(data[0].cost_usd)}
            stroke="currentColor"
            strokeOpacity="0.25"
            strokeDasharray="4 4"
          />
          <text
            x={x(0)}
            y={Math.max(pad.top + 10, y(data[0].cost_usd) - 10)}
            textAnchor="middle"
            className="fill-foreground text-[11px] font-medium tabular-nums"
          >
            {usd(data[0].cost_usd)}
          </text>
        </>
      )}
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        points={pts}
      />
      {data.map((d, i) =>
        d.cost_usd === null ? null : (
          <circle
            key={d.day}
            cx={x(i)}
            cy={y(d.cost_usd)}
            r="3"
            fill="currentColor"
          >
            <title>{`${shortDay(d.day)}: ${usd(d.cost_usd)}`}</title>
          </circle>
        ),
      )}
      {tickIdx.map((i) => (
        <text
          key={data[i].day}
          x={x(i)}
          y={H - 6}
          textAnchor="middle"
          className="fill-muted-foreground text-[11px] tabular-nums"
        >
          {shortDay(data[i].day)}
        </text>
      ))}
    </svg>
  )
}

function VerticalBars({
  title,
  items,
}: {
  title: string
  items: { label: string; value: number; text: string; sub?: string }[]
}) {
  if (items.length === 0) return <Empty />
  const W = 480
  const H = 200
  const pad = { top: 24, right: 16, bottom: 42, left: 16 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const max = Math.max(...items.map((x) => x.value), 1e-6)
  const slot = cw / items.length
  const bw = Math.min(56, slot * 0.5)

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width="100%"
      className="block h-auto w-full text-foreground"
      role="img"
    >
      <title>{title}</title>
      <line
        x1={pad.left}
        x2={W - pad.right}
        y1={pad.top + ch}
        y2={pad.top + ch}
        stroke="currentColor"
        strokeOpacity="0.12"
      />
      {items.map((it, i) => {
        const bh = Math.max(2, (it.value / max) * ch)
        const cx = pad.left + slot * i + slot / 2
        const by = pad.top + ch - bh
        return (
          <g key={it.label}>
            <rect
              x={cx - bw / 2}
              y={by}
              width={bw}
              height={bh}
              rx="2"
              fill="currentColor"
              fillOpacity="0.75"
            >
              <title>{`${it.label}: ${it.text}${it.sub ? ` (${it.sub})` : ""}`}</title>
            </rect>
            <text
              x={cx}
              y={by - 6}
              textAnchor="middle"
              className="fill-muted-foreground text-[11px] tabular-nums"
            >
              {it.text}
            </text>
            <text
              x={cx}
              y={H - 22}
              textAnchor="middle"
              className="fill-foreground text-[11px]"
            >
              {trim(it.label, 24)}
            </text>
            {it.sub && (
              <text
                x={cx}
                y={H - 7}
                textAnchor="middle"
                className="fill-muted-foreground text-[10px] tabular-nums"
              >
                {it.sub}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

function LatencyShareBar({ latency }: { latency: OverviewData["latency"] }) {
  const llm = Math.min(100, Math.round(latency.llm_share * 100))
  const tool = Math.min(100 - llm, Math.round(latency.tool_share * 100))
  const other = Math.max(0, 100 - llm - tool)
  const parts = [
    { label: "AI", pct: llm, cls: "bg-blue-600 dark:bg-blue-500" },
    { label: "Công cụ", pct: tool, cls: "bg-sky-400 dark:bg-sky-400" },
    { label: "Khác", pct: other, cls: "bg-blue-200 dark:bg-blue-950" },
  ]
  return (
    <div className="flex flex-col gap-4">
      <div className="flex h-5 w-full overflow-hidden rounded-sm bg-muted">
        {parts.map((p) =>
          p.pct > 0 ? (
            <div
              key={p.label}
              className={cn("h-full", p.cls)}
              style={{ width: `${p.pct}%` }}
              title={`${p.label}: ${p.pct}%`}
            />
          ) : null,
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <ul className="flex flex-wrap gap-x-5 gap-y-1.5">
          {parts.map((p) => (
            <li key={p.label} className="flex items-center gap-2">
              <span className={cn("size-2.5 rounded-[2px]", p.cls)} />
              <span>{p.label}</span>
              <span className="tabular-nums text-muted-foreground">
                {p.pct}%
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

function OutcomeDonut({ data }: { data: OverviewData["outcomes"] }) {
  const total = data.reduce((a, x) => a + x.count, 0)
  if (total === 0) return <Empty />
  const r = 52
  const c = 2 * Math.PI * r
  let offset = 0

  return (
    <div className="flex flex-wrap items-center justify-around gap-6 py-2">
      <svg
        viewBox="0 0 140 140"
        width="100%"
        className="block size-36 max-w-36 shrink-0"
        role="img"
      >
        <title>Kết quả</title>
        <g transform="rotate(-90 70 70)">
          {data.map((d) => {
            const len = (d.count / total) * c
            const seg = (
              <circle
                key={d.outcome}
                cx="70"
                cy="70"
                r={r}
                fill="none"
                strokeWidth="16"
                stroke={OUTCOME_META[d.outcome]?.color ?? "currentColor"}
                strokeOpacity={OUTCOME_META[d.outcome] ? 1 : 0.3}
                strokeDasharray={`${len} ${c - len}`}
                strokeDashoffset={-offset}
              >
                <title>
                  {`${OUTCOME_META[d.outcome]?.label ?? OUTCOME_LABEL[d.outcome] ?? d.outcome}: ${d.count}`}
                </title>
              </circle>
            )
            offset += len
            return seg
          })}
        </g>
        <text
          x="70"
          y="75"
          textAnchor="middle"
          className="fill-foreground text-xl font-semibold tabular-nums"
        >
          {total.toLocaleString("vi-VN")}
        </text>
      </svg>

      <ul className="flex flex-col gap-2 text-sm">
        {data.map((d) => (
          <li key={d.outcome} className="flex items-center gap-2">
            <span
              className="size-2.5 rounded-full"
              style={{
                backgroundColor:
                  OUTCOME_META[d.outcome]?.color ?? "currentColor",
                opacity: OUTCOME_META[d.outcome] ? 1 : 0.3,
              }}
            />
            <span>
              {OUTCOME_META[d.outcome]?.label ??
                OUTCOME_LABEL[d.outcome] ??
                d.outcome}
            </span>
            <span className="ml-2 tabular-nums text-muted-foreground">
              {d.count.toLocaleString("vi-VN")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function HorizontalBars({ data }: { data: OverviewData["top_users"] }) {
  if (data.length === 0) return <Empty />
  const max = Math.max(...data.map((x) => x.cost_usd ?? 0), 1e-6)

  return (
    <ul className="flex flex-col gap-1">
      {data.map((u) => {
        const v = u.cost_usd ?? 0
        const pct = v > 0 ? Math.max(2, (v / max) * 100) : 0
        const name = u.user_name ?? u.user_id
        return (
          <li key={u.user_id}>
            <Link
              to="/users"
              className="grid grid-cols-[minmax(0,9.5rem)_1fr_auto] items-center gap-3 rounded-sm px-1 py-1 text-xs transition-colors hover:bg-muted/60"
            >
              <span className="truncate">{name}</span>
              <span className="h-3 overflow-hidden rounded-[2px] bg-muted/50">
                {pct > 0 && (
                  <span
                    className="block h-full rounded-[2px] bg-foreground/75"
                    style={{ width: `${pct}%` }}
                  />
                )}
              </span>
              <span className="min-w-16 text-right tabular-nums text-muted-foreground">
                {usd(u.cost_usd)}
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

function Overview() {
  const [range, setRange] = useState<RangeKey>("7d")
  const from = useMemo(() => {
    const hours = RANGES.find((r) => r.key === range)?.hours ?? 24 * 7
    return new Date(Date.now() - hours * 3600_000).toISOString()
  }, [range])
  const query = useQuery({
    queryKey: ["overview", range, from],
    queryFn: () => getOverview({ from }),
  })
  const d = query.data

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-base font-semibold">Tổng quan</h1>
        <fieldset
          className="inline-flex rounded-md border bg-background p-0.5 text-xs"
          aria-label="Khoảng thời gian"
        >
          {RANGES.map((r) => (
            <button
              key={r.key}
              type="button"
              onClick={() => setRange(r.key)}
              className={cn(
                "rounded-sm px-2.5 py-1 transition-colors",
                range === r.key
                  ? "bg-muted font-medium text-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {r.label}
            </button>
          ))}
        </fieldset>
      </div>

      {query.isError ? (
        <div className="flex flex-col items-center gap-3 rounded-lg border bg-card py-14 text-sm text-muted-foreground">
          <p>Không tải được số liệu tổng quan.</p>
          <Button variant="outline" size="sm" onClick={() => query.refetch()}>
            Thử lại
          </Button>
        </div>
      ) : query.isPending || !d ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {(
              [
                ["Lượt chạy", d.traces.toLocaleString("vi-VN"), null],
                ["Bước", d.spans.toLocaleString("vi-VN"), null],
                ["Token", d.tokens.toLocaleString("vi-VN"), null],
                [
                  "Chi phí",
                  usd(d.cost_usd),
                  d.unpriced ? `${d.unpriced} lượt chưa có giá` : null,
                ],
                [
                  "Thời gian chạy p95",
                  ms(d.latency.p95_ms),
                  `p50 ${ms(d.latency.p50_ms)}`,
                ],
              ] as const
            ).map(([label, value, sub]) => (
              <div
                key={label}
                className="flex flex-col gap-1 rounded-lg border bg-card p-5"
              >
                <span className="text-xs text-muted-foreground">{label}</span>
                <span className="text-3xl font-semibold tabular-nums">
                  {value}
                </span>
                {sub && (
                  <span className="text-xs tabular-nums text-muted-foreground">
                    {sub}
                  </span>
                )}
              </div>
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Chi phí theo ngày" className="lg:col-span-2">
              <DailyCostLine data={d.by_day} />
            </Card>
            <Card
              title="AI / Công cụ / Khác"
              note={`p50 ${ms(d.latency.p50_ms)} · p95 ${ms(d.latency.p95_ms)}`}
              className="lg:col-span-2"
            >
              <LatencyShareBar latency={d.latency} />
            </Card>
            <Card title="Chi phí theo mô hình">
              <VerticalBars
                title="Chi phí theo mô hình"
                items={d.by_model.map((m) => ({
                  label: m.model,
                  value: m.cost_usd ?? 0,
                  text: usd(m.cost_usd),
                  sub: `${m.calls.toLocaleString("vi-VN")} lượt gọi`,
                }))}
              />
            </Card>
            <Card title="Lượt chạy theo tên">
              <VerticalBars
                title="Lượt chạy theo tên"
                items={d.by_name.map((n) => ({
                  label: spanLabel(n.name),
                  value: n.traces,
                  text: n.traces.toLocaleString("vi-VN"),
                  sub: `p95 ${ms(n.p95_ms)}`,
                }))}
              />
            </Card>
            <Card title="Kết quả">
              <OutcomeDonut data={d.outcomes} />
            </Card>
            <Card title="Top người dùng theo chi phí">
              <HorizontalBars data={d.top_users} />
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
