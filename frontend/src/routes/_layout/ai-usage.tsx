import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useMemo, useState } from "react"

import { getOverview } from "@/api/ekyc"
import type { Outcome, Overview as OverviewData } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import { Panel } from "@/components/Common/Panel"
import { StatTile } from "@/components/Common/StatTile"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import {
  AgentTable,
  aiHealth,
  CheckTable,
  count,
  isOnboardingOutcome,
  MetricTable,
  ModelTable,
  percent,
  ToolTable,
} from "@/components/Observability/Metrics"
import { OUTCOME_LABEL, spanLabel } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ms, tokens, usd } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/ai-usage")({
  component: AiUsage,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Hoạt động AI · Agentic KYC/AML" }] }),
})

type RangeKey = "24h" | "7d" | "30d"
const RANGES: { key: RangeKey; label: string; hours: number }[] = [
  { key: "24h", label: "24 giờ", hours: 24 },
  { key: "7d", label: "7 ngày", hours: 24 * 7 },
  { key: "30d", label: "30 ngày", hours: 24 * 30 },
]

const shortDay = (isoDay: string) =>
  `${isoDay.slice(8, 10)}/${isoDay.slice(5, 7)}`

function Empty() {
  return (
    <p className="py-10 text-center text-sm text-muted-foreground">
      Chưa có dữ liệu
    </p>
  )
}

function RangeControl({
  value,
  onChange,
}: {
  value: RangeKey
  onChange: (r: RangeKey) => void
}) {
  return (
    <fieldset
      className="inline-flex rounded-lg bg-muted p-0.5 text-xs"
      aria-label="Khoảng thời gian"
    >
      {RANGES.map((r) => (
        <button
          key={r.key}
          type="button"
          onClick={() => onChange(r.key)}
          className={cn(
            "rounded-md px-3 py-1 font-medium transition-colors",
            value === r.key
              ? "bg-background text-foreground"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {r.label}
        </button>
      ))}
    </fieldset>
  )
}

const DAY_MS = 86_400_000

/** Every calendar day from the first to the last, a day with no run as zero runs and $0. */
function fillDays(data: OverviewData["by_day"]): OverviewData["by_day"] {
  if (data.length === 0) return data
  const byDay = new Map(data.map((d) => [d.day, d]))
  const first = Date.parse(`${data[0].day}T00:00:00Z`)
  const last = Date.parse(`${data[data.length - 1].day}T00:00:00Z`)
  const days: OverviewData["by_day"] = []
  for (let t = first; t <= last; t += DAY_MS) {
    const day = new Date(t).toISOString().slice(0, 10)
    days.push(byDay.get(day) ?? { day, traces: 0, cost_usd: 0 })
  }
  return days
}

/** The smallest 1, 2, 2.5 or 5 × 10ⁿ at or above v, so the axis ticks are round. */
function niceCeil(v: number) {
  const exp = 10 ** Math.floor(Math.log10(v))
  return ([1, 2, 2.5, 5, 10].find((m) => m * exp >= v) ?? 10) * exp
}

/** An axis tick: two significant digits, "$0,05", "$0,025", "$12". */
const usdTick = (n: number) =>
  `$${n.toLocaleString("vi-VN", { maximumSignificantDigits: 2 })}`

/** Runs per day as quiet bars, cost per day as the one crimson line. */
function DailyChart({ data: raw }: { data: OverviewData["by_day"] }) {
  if (raw.length === 0) return <Empty />
  const data = fillDays(raw)
  const W = 900
  const H = 220
  const pad = { top: 16, right: 44, bottom: 28, left: 80 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const maxCost = niceCeil(Math.max(...data.map((d) => d.cost_usd ?? 0), 1e-6))
  const maxRuns = Math.max(...data.map((d) => d.traces), 1)
  const slot = cw / data.length
  const x = (i: number) => pad.left + slot * i + slot / 2
  const y = (v: number) => pad.top + ch - (v / maxCost) * ch
  const yRuns = (v: number) => (v / maxRuns) * ch
  // An unpriced day (cost null) is a gap in the line, never a fall to $0.
  const segments: string[][] = [[]]
  for (const [i, d] of data.entries()) {
    if (d.cost_usd === null) segments.push([])
    else segments[segments.length - 1].push(`${x(i)},${y(d.cost_usd)}`)
  }
  const tickEvery = Math.max(1, Math.ceil(data.length / 7))

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width="100%"
      className="block h-auto w-full text-foreground"
      role="img"
    >
      <title>Chi phí và lượt chạy theo ngày</title>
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
              strokeOpacity="0.08"
            />
            <text
              x={pad.left - 8}
              y={py + 3}
              textAnchor="end"
              className="fill-muted-foreground text-[11px] tabular-nums"
            >
              {usdTick(maxCost * t)}
            </text>
            {t !== 0.5 && (
              <text
                x={W - pad.right + 8}
                y={py + 3}
                className="fill-muted-foreground text-[11px] tabular-nums"
              >
                {count(maxRuns * t)}
              </text>
            )}
          </g>
        )
      })}
      {data.map((d, i) => {
        const h = yRuns(d.traces)
        const bw = Math.min(28, slot * 0.55)
        return (
          <rect
            key={`b-${d.day}`}
            x={x(i) - bw / 2}
            y={pad.top + ch - h}
            width={bw}
            height={h}
            rx="2"
            className="fill-chart-3"
          >
            <title>{`${shortDay(d.day)}: ${count(d.traces)} lượt chạy`}</title>
          </rect>
        )
      })}
      {segments
        .filter((s) => s.length > 0)
        .map((s) => (
          <polyline
            key={s[0]}
            fill="none"
            className="stroke-chart-4"
            strokeWidth="2"
            strokeLinejoin="round"
            points={s.join(" ")}
          />
        ))}
      {data.map((d, i) =>
        d.cost_usd === null ? null : (
          <circle
            key={`c-${d.day}`}
            cx={x(i)}
            cy={y(d.cost_usd)}
            r="3"
            className="fill-background stroke-chart-4"
            strokeWidth="2"
          >
            <title>{`${shortDay(d.day)}: ${usd(d.cost_usd)}`}</title>
          </circle>
        ),
      )}
      {data.map((d, i) =>
        i % tickEvery === 0 || i === data.length - 1 ? (
          <text
            key={`t-${d.day}`}
            x={x(i)}
            y={H - 6}
            textAnchor="middle"
            className="fill-muted-foreground text-[11px] tabular-nums"
          >
            {shortDay(d.day)}
          </text>
        ) : null,
      )}
    </svg>
  )
}

const CHART_SKELETON_BARS = [38, 62, 48, 78, 54, 70, 44]

function DailyChartSkeleton() {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Đang tải biểu đồ"
      className="relative aspect-[900/220] w-full"
    >
      <div className="absolute right-[4.9%] left-[8.9%] top-[7.3%] bottom-[12.7%] flex flex-col justify-between">
        <div className="h-px bg-border-subtle" />
        <div className="h-px bg-border-subtle" />
        <div className="h-px bg-border-subtle" />
      </div>
      <div className="absolute inset-y-[7.3%] left-0 flex w-[7.5%] flex-col items-end justify-between">
        <Skeleton className="h-3 w-11" />
        <Skeleton className="h-3 w-10" />
        <Skeleton className="h-3 w-9" />
      </div>
      <div className="absolute right-[5.5%] left-[10%] top-[12%] bottom-[12.7%] flex items-end justify-around gap-3">
        {CHART_SKELETON_BARS.map((pct, i) => (
          <Skeleton
            key={i}
            className="w-6 max-w-7 rounded-t-[2px] rounded-b-none"
            style={{ height: `${pct}%` }}
          />
        ))}
      </div>
      <div className="absolute right-[5.5%] left-[10%] bottom-0 flex justify-around">
        {[0, 1, 2, 3, 4].map((i) => (
          <Skeleton key={i} className="h-2.5 w-8" />
        ))}
      </div>
    </div>
  )
}

function Legend({ items }: { items: { label: string; cls: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span className={cn("size-2 rounded-[2px]", i.cls)} />
          {i.label}
        </li>
      ))}
    </ul>
  )
}

function LatencySplit({
  latency,
  loading,
}: {
  latency?: OverviewData["latency"]
  loading?: boolean
}) {
  const llm = latency ? Math.min(100, Math.round(latency.llm_share * 100)) : 0
  const tool = latency
    ? Math.min(100 - llm, Math.round(latency.tool_share * 100))
    : 0
  const other = Math.max(0, 100 - llm - tool)
  const parts = [
    { label: "AI", pct: llm, cls: "bg-chart-1" },
    { label: "Công cụ", pct: tool, cls: "bg-chart-2" },
    { label: "Khác", pct: other, cls: "bg-chart-3" },
  ]
  return (
    <div className="flex flex-col gap-3">
      {loading ? (
        <Skeleton className="h-2 w-full rounded-full" />
      ) : (
        <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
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
      )}
      <ul className="flex flex-col gap-1.5 text-[13px]">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-2">
            <span className={cn("size-2 rounded-[2px]", p.cls)} />
            <span className="flex-1">{p.label}</span>
            {loading ? (
              <Skeleton className="h-4 w-8" />
            ) : (
              <span className="tabular-nums text-muted-foreground">
                {p.pct}%
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

const isVerdict = (v: string): v is Outcome =>
  v === "GREEN" || v === "AMBER" || v === "RED"

const OUTCOME_SKELETON_W = ["w-20", "w-24", "w-16"]

function OutcomeGroup({
  title,
  data,
}: {
  title: string
  data: OverviewData["outcomes"]
}) {
  const total = data.reduce((a, x) => a + x.count, 0)
  return (
    <div className="flex flex-col gap-2">
      <h3 className="flex items-baseline justify-between text-xs font-medium text-muted-foreground">
        {title}
        <span className="tabular-nums">{count(total)}</span>
      </h3>
      <ul className="flex flex-col gap-2">
        {data.map((d) => (
          <li key={d.outcome} className="flex items-center gap-3 text-[13px]">
            <span className="flex-1">
              {isVerdict(d.outcome) ? (
                <OutcomeBadge outcome={d.outcome} />
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
                  <span className="size-1.5 rounded-full bg-muted-foreground" />
                  {OUTCOME_LABEL[d.outcome] ?? d.outcome}
                </span>
              )}
            </span>
            <span className="tabular-nums">{count(d.count)}</span>
            <span className="w-12 text-right tabular-nums text-muted-foreground">
              {percent(d.count, total)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Onboarding verdicts and AI run statuses, each its own share: they count different runs. */
function Outcomes({
  data,
  loading,
}: {
  data: OverviewData["outcomes"]
  loading?: boolean
}) {
  if (loading) {
    return (
      <ul className="flex flex-col gap-2">
        {OUTCOME_SKELETON_W.map((w, i) => (
          <li key={i} className="flex items-center gap-3 text-[13px]">
            <span className="flex-1">
              <Skeleton className={cn("h-5 rounded-full", w)} />
            </span>
            <Skeleton className="h-4 w-8" />
            <Skeleton className="h-4 w-10" />
          </li>
        ))}
      </ul>
    )
  }
  const kyc = data.filter((d) => isOnboardingOutcome(d.outcome))
  const ai = data.filter((d) => !isOnboardingOutcome(d.outcome))
  if (kyc.length === 0 && ai.length === 0) return <Empty />
  return (
    <div className="flex flex-col gap-4">
      {kyc.length > 0 && <OutcomeGroup title="Hồ sơ mở tài khoản" data={kyc} />}
      {ai.length > 0 && <OutcomeGroup title="Lượt chạy tác tử AI" data={ai} />}
    </div>
  )
}

const TOP_USER_SKELETONS = [
  { name: "w-28", bar: "82%" },
  { name: "w-32", bar: "64%" },
  { name: "w-24", bar: "48%" },
  { name: "w-36", bar: "34%" },
  { name: "w-28", bar: "22%" },
]

function TopUsers({
  data,
  loading,
}: {
  data: OverviewData["top_users"]
  loading?: boolean
}) {
  if (loading) {
    return (
      <ul className="-mx-2 flex flex-col">
        {TOP_USER_SKELETONS.map((row, i) => (
          <li
            key={i}
            className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 px-2 py-1.5 text-[13px]"
          >
            <Skeleton className={cn("h-4", row.name)} />
            <span className="h-1.5 overflow-hidden rounded-full bg-muted">
              <Skeleton
                className="h-full rounded-full"
                style={{ width: row.bar }}
              />
            </span>
            <Skeleton className="ml-auto h-4 w-14" />
          </li>
        ))}
      </ul>
    )
  }
  if (data.length === 0) return <Empty />
  const max = Math.max(...data.map((x) => x.cost_usd ?? 0), 1e-6)
  return (
    <ul className="-mx-2 flex flex-col">
      {data.map((u) => {
        const v = u.cost_usd ?? 0
        const pct = v > 0 ? Math.max(2, (v / max) * 100) : 0
        return (
          <li key={u.user_id}>
            <Link
              to="/users"
              className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 rounded-md px-2 py-1.5 text-[13px] transition-colors hover:bg-accent"
            >
              <span className="truncate">{u.user_name ?? u.user_id}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-muted">
                {pct > 0 && (
                  <span
                    className="block h-full rounded-full bg-chart-2"
                    style={{ width: `${pct}%` }}
                  />
                )}
              </span>
              <span className="min-w-20 text-right tabular-nums text-muted-foreground">
                {usd(u.cost_usd)}
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

function TileFigureSkeleton({ width = "w-20" }: { width?: string }) {
  return (
    <span className="flex h-[35px] items-center">
      <Skeleton className={cn("h-7", width)} />
    </span>
  )
}

function TileSubSkeleton({ width = "w-24" }: { width?: string }) {
  return (
    <span className="flex h-4 items-center">
      <Skeleton className={cn("h-3.5", width)} />
    </span>
  )
}

function AiUsage() {
  const [range, setRange] = useState<RangeKey>("7d")
  const from = useMemo(() => {
    const hours = RANGES.find((r) => r.key === range)?.hours ?? 24 * 7
    return new Date(Date.now() - hours * 3600_000).toISOString()
  }, [range])
  const query = useQuery({
    queryKey: ["overview", range, from],
    queryFn: () => getOverview({ from }),
    placeholderData: keepPreviousData,
  })
  const d = query.data
  const loading = query.isPending && !d

  return (
    <div className="flex flex-col">
      <PageHeader
        title="Hoạt động AI"
        actions={<RangeControl value={range} onChange={setRange} />}
      />

      {query.isError ? (
        <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
          <span>Không tải được số liệu hoạt động AI.</span>
          <Button variant="outline" size="sm" onClick={() => query.refetch()}>
            Thử lại
          </Button>
        </div>
      ) : (
        <Body d={d} loading={loading} refetching={query.isPlaceholderData} />
      )}
    </div>
  )
}

function Body({
  d,
  loading,
  refetching,
}: {
  d?: OverviewData
  loading: boolean
  refetching: boolean
}) {
  const h = d && aiHealth(d)
  return (
    <div
      className={cn(
        "flex flex-col gap-8 transition-opacity",
        refetching && "opacity-60",
      )}
    >
      <div className="grid gap-3 sm:grid-cols-3 2xl:grid-cols-6">
        <StatTile
          label="Lượt chạy"
          value={
            loading || !d ? (
              <TileFigureSkeleton width="w-16" />
            ) : (
              count(d.traces)
            )
          }
          sub={
            loading || !d ? (
              <TileSubSkeleton width="w-20" />
            ) : (
              `${count(d.spans)} bước`
            )
          }
        />
        <StatTile
          label="Lượt gọi AI"
          value={
            loading || !h ? <TileFigureSkeleton width="w-16" /> : count(h.calls)
          }
          sub={
            loading || !d ? (
              <TileSubSkeleton width="w-28" />
            ) : (
              `${d.agents.length} tác tử · ${d.by_model.length} mô hình`
            )
          }
        />
        <StatTile
          label="Token vào / ra"
          value={
            loading || !d ? (
              <TileFigureSkeleton width="w-28" />
            ) : (
              <span className="whitespace-nowrap">
                {tokens(d.tokens_in)}
                <span className="text-lg font-medium text-muted-foreground">
                  {" "}
                  / {tokens(d.tokens_out)}
                </span>
              </span>
            )
          }
          sub={
            loading || !d ? (
              <TileSubSkeleton width="w-20" />
            ) : (
              `${tokens(d.tokens)} tổng`
            )
          }
        />
        <StatTile
          label="Chi phí"
          value={
            loading || !d ? (
              <TileFigureSkeleton width="w-20" />
            ) : (
              usd(d.cost_usd)
            )
          }
          sub={
            loading || !d ? (
              <TileSubSkeleton width="w-24" />
            ) : d.unpriced ? (
              `${d.unpriced} lượt chưa có giá`
            ) : undefined
          }
        />
        <StatTile
          label="Thời gian p95"
          value={
            loading || !d ? (
              <TileFigureSkeleton width="w-16" />
            ) : (
              ms(d.latency.p95_ms)
            )
          }
          sub={
            loading || !d ? (
              <TileSubSkeleton width="w-20" />
            ) : (
              `p50 ${ms(d.latency.p50_ms)}`
            )
          }
        />
        <StatTile
          label="Lượt gọi AI có trả lời"
          value={
            loading || !h ? (
              <TileFigureSkeleton width="w-20" />
            ) : (
              percent(h.answered, h.calls)
            )
          }
          sub={
            loading || !h ? (
              <TileSubSkeleton width="w-28" />
            ) : h.runs > 0 ? (
              `${percent(h.fallback, h.runs)} lượt chạy dùng bản soạn sẵn`
            ) : undefined
          }
        />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-3">
        <Panel
          title="Chi phí theo ngày"
          actions={
            <Legend
              items={[
                { label: "Chi phí", cls: "bg-chart-4" },
                { label: "Lượt chạy", cls: "bg-chart-3" },
              ]}
            />
          }
          className="lg:col-span-2"
        >
          {loading || !d ? (
            <DailyChartSkeleton />
          ) : (
            <DailyChart data={d.by_day} />
          )}
        </Panel>
        <div className="flex flex-col gap-4">
          <Panel title="Kết quả">
            <Outcomes data={d?.outcomes ?? []} loading={loading} />
          </Panel>
          <Panel
            title="Thời gian chạy"
            note={
              loading || !d ? (
                <Skeleton className="h-3.5 w-28" />
              ) : (
                `p50 ${ms(d.latency.p50_ms)} · p95 ${ms(d.latency.p95_ms)}`
              )
            }
          >
            <LatencySplit latency={d?.latency} loading={loading} />
          </Panel>
        </div>
      </div>

      <AgentTable agents={d?.agents ?? []} loading={loading} />

      <CheckTable checks={d?.checks ?? []} loading={loading} />

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <ModelTable models={d?.by_model ?? []} loading={loading} />
        <ToolTable tools={d?.tools ?? []} loading={loading} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <MetricTable
          title="Lượt chạy theo loại"
          columns={[
            { label: "Loại", cell: (n) => spanLabel(n.name) },
            {
              label: "Lượt chạy",
              align: "right",
              cell: (n) => count(n.traces),
            },
            { label: "p95", align: "right", cell: (n) => ms(n.p95_ms) },
            {
              label: "Chi phí",
              align: "right",
              cell: (n) => usd(n.cost_usd),
            },
          ]}
          rows={d?.by_name ?? []}
          rowKey={(n) => n.name}
          loading={loading}
          skeletonRows={4}
        />
        <Panel title="Người dùng tốn chi phí nhất">
          <TopUsers data={d?.top_users ?? []} loading={loading} />
        </Panel>
      </div>
    </div>
  )
}
