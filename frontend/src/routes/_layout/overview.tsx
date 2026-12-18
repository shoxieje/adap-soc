import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import type { ReactNode } from "react"
import { useMemo, useState } from "react"

import { getNetwork, getOverview, getQueue } from "@/api/ekyc"
import type {
  Cluster,
  Outcome,
  Overview as OverviewData,
  QueueItem,
} from "@/api/types"
import { Donut, type DonutSegment } from "@/components/Common/Donut"
import { PageHeader } from "@/components/Common/PageHeader"
import { Panel } from "@/components/Common/Panel"
import { SparkArea } from "@/components/Common/SparkArea"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import {
  aiHealth,
  count,
  percent,
  StackBar,
} from "@/components/Observability/Metrics"
import { CHECK_LABEL, OUTCOME_LABEL } from "@/components/Staff/labels"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Button } from "@/components/ui/button"
import { ButtonGroup } from "@/components/ui/button-group"
import { Skeleton } from "@/components/ui/skeleton"
import { moneyShort, usd } from "@/lib/format"
import { intlLocale, t, tx, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/overview")({
  component: Overview,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.overview")} · Adap SOC` }] }),
})

const TOP = 5
const RANK: Record<Outcome, number> = { RED: 0, AMBER: 1, GREEN: 2 }

/** How long a case has waited since `since` (ms): "40 min", "5 hr", "3 days". */
function waited(since: number, now = Date.now()) {
  const m = Math.max(0, Math.round((now - since) / 60_000))
  if (m < 60) return tx(`${m} min`, `${m} phút`)
  const h = Math.round(m / 60)
  if (h < 24) return tx(`${h} hr`, `${h} giờ`)
  const d = Math.round(h / 24)
  return tx(d === 1 ? "1 day" : `${d} days`, `${d} ngày`)
}

/** RED first, then AMBER, then the rest; within each, the longest wait first. */
const byUrgency = (a: QueueItem, b: QueueItem) =>
  (a.outcome ? RANK[a.outcome] : 3) - (b.outcome ? RANK[b.outcome] : 3) ||
  a.opened_at.localeCompare(b.opened_at)

const byScore = (a: Cluster, b: Cluster) => (b.score ?? -1) - (a.score ?? -1)

/** "$0.0853": three significant digits, the exact sum in the title. */
const usdShort = (n: number) =>
  `$${n.toLocaleString(intlLocale(), { maximumSignificantDigits: 3 })}`

function Overview() {
  const { tx, t } = useI18n()
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  const network = useQuery({ queryKey: ["network"], queryFn: getNetwork })
  const open = useMemo(
    () =>
      queue.data
        ?.filter((q) => q.kind === "kyc" && q.status === "open")
        .sort(byUrgency),
    [queue.data],
  )
  const clusters = useMemo(
    () => network.data && [...network.data.clusters].sort(byScore),
    [network.data],
  )

  const [windowDays, setWindowDays] = useState<7 | 30>(30)
  const windowLabel =
    windowDays === 7
      ? tx("Last 7 days", "7 ngày qua")
      : tx("Last 30 days", "30 ngày qua")

  // Runs over the selected window: onboarding outcomes, AI activity, automated checks.
  const from = useMemo(
    () => new Date(Date.now() - windowDays * 24 * 3600_000).toISOString(),
    [windowDays],
  )
  const week = useQuery({
    queryKey: ["overview", `${windowDays}d`, from],
    queryFn: () => getOverview({ from }),
  })

  return (
    <div className="flex flex-col">
      <PageHeader
        title={t("nav.overview")}
        actions={
          <ButtonGroup aria-label={tx("Time range", "Khoảng thời gian")}>
            {([7, 30] as const).map((days) => (
              <Button
                key={days}
                variant="outline"
                size="sm"
                aria-pressed={windowDays === days}
                onClick={() => setWindowDays(days)}
                className={cn(
                  windowDays === days && "bg-accent hover:bg-accent",
                )}
              >
                {tx(`${days} days`, `${days} ngày`)}
              </Button>
            ))}
          </ButtonGroup>
        }
      />
      <div className="flex flex-col gap-8">
        <div className="grid gap-4 lg:grid-cols-3">
          <ChartPanel
            title={t("nav.onboarding")}
            note={windowLabel}
            to="/dashboard"
            failed={week.isError}
            retry={() => void week.refetch()}
          >
            {week.data && (
              <Donut
                compact
                label={tx(
                  `Onboarding outcomes in ${windowLabel}`,
                  `Kết quả mở tài khoản trong ${windowLabel}`,
                )}
                segments={outcomeSegments(week.data)}
                totalLabel={tx("applications", "lượt mở")}
                empty={tx(
                  "No onboarding runs yet",
                  "Chưa có lượt mở tài khoản",
                )}
              />
            )}
          </ChartPanel>
          <ChartPanel
            title={tx("AML Alerts", "Cảnh báo rửa tiền")}
            note={tx("by pattern", "theo kiểu rửa tiền")}
            to="/network"
            failed={network.isError}
            retry={() => void network.refetch()}
          >
            {clusters && network.data && (
              <Donut
                compact
                label={tx(
                  "Open AML alerts by pattern",
                  "Cảnh báo rửa tiền đang mở theo kiểu rửa tiền",
                )}
                segments={typologySegments(clusters)}
                totalLabel={tx("open alerts", "cảnh báo mở")}
                empty={tx("No open alerts", "Không có cảnh báo đang mở")}
              />
            )}
          </ChartPanel>
          <ChartPanel
            title={t("nav.ai_activity")}
            note={windowLabel}
            to="/ai-usage"
            failed={week.isError}
            retry={() => void week.refetch()}
          >
            {week.data && <AiWeek d={week.data} />}
          </ChartPanel>
        </div>

        <section className="flex flex-col gap-3.5">
          <h2 className="text-base font-medium">
            {tx("Needs attention now", "Cần xử lý ngay")}
          </h2>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <WorkList
              title={tx("Applications awaiting review", "Hồ sơ chờ duyệt")}
              to="/dashboard"
              total={open?.length}
              failed={queue.isError}
              retry={() => void queue.refetch()}
              empty={tx("No applications waiting", "Không có hồ sơ chờ")}
            >
              {open?.slice(0, TOP).map((q) => (
                <li key={q.id}>
                  <Link
                    to="/dashboard/$caseId"
                    params={{ caseId: q.id }}
                    className={ROW}
                  >
                    <span className="w-16 shrink-0">
                      {q.outcome && <OutcomeBadge outcome={q.outcome} />}
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-sm font-medium">
                        {q.title}
                      </span>
                      <span className="truncate text-[13px] text-muted-foreground">
                        {q.subtitle}
                      </span>
                    </span>
                    <span className="shrink-0 text-[13px] tabular-nums text-muted-foreground">
                      {tx("waiting", "chờ")} {waited(Date.parse(q.opened_at))}
                    </span>
                  </Link>
                </li>
              ))}
            </WorkList>
            <WorkList
              title={tx(
                "Highest-risk account groups",
                "Cụm tài khoản rủi ro nhất",
              )}
              to="/network"
              total={clusters?.length}
              failed={network.isError}
              retry={() => void network.refetch()}
              empty={tx("No open alerts", "Không có cảnh báo đang mở")}
            >
              {clusters?.slice(0, TOP).map((c) => (
                <li key={c.id}>
                  <Link to="/network" search={{ group: c.id }} className={ROW}>
                    <span className="w-16 shrink-0">
                      {c.score !== null && (
                        <ScoreDot
                          score={c.score}
                          threshold={c.alerts[0]?.threshold ?? undefined}
                        />
                      )}
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-sm font-medium">
                        {lead(c)}
                      </span>
                      <span className="truncate text-[13px] text-muted-foreground">
                        {c.reasons[0]?.label ??
                          tx("High model score", "Điểm mô hình cao")}
                      </span>
                    </span>
                    <span className="shrink-0 text-right text-[13px] tabular-nums text-muted-foreground">
                      {count(new Set(c.alerts.map((a) => a.account_id)).size)}{" "}
                      {tx("accounts", "tài khoản")} ·{" "}
                      {moneyShort(c.amount_usd, c.currency ?? "USD")}
                    </span>
                  </Link>
                </li>
              ))}
            </WorkList>
          </div>
        </section>

        <ChecksPanel
          checks={week.data?.checks}
          windowLabel={windowLabel}
          failed={week.isError}
          retry={() => void week.refetch()}
        />
      </div>
    </div>
  )
}

const ROW =
  "-mx-2 flex items-center gap-4 rounded-md px-2 py-2.5 transition-colors hover:bg-accent"

/** The holder of the cluster's strongest account. */
function lead(c: Cluster) {
  const id = c.alerts[0]?.account_id
  return c.nodes.find((x) => x.id === id)?.holder ?? id ?? c.id
}

function WorkList({
  title,
  to,
  total,
  failed,
  retry,
  empty,
  children,
}: {
  title: string
  to: "/dashboard" | "/network"
  total?: number
  failed: boolean
  retry: () => void
  empty: string
  children: ReactNode
}) {
  const { tx, t } = useI18n()
  return (
    <Panel
      title={title}
      actions={
        total !== undefined &&
        total > TOP && (
          <Link
            to={to}
            className="text-[13px] text-muted-foreground transition-colors hover:text-foreground"
          >
            {tx(`View all ${count(total)}`, `Xem tất cả ${count(total)}`)}
          </Link>
        )
      }
      className="gap-2"
    >
      {failed ? (
        <p className="py-6 text-center text-sm text-muted-foreground">
          {tx("Could not load data.", "Không tải được dữ liệu.")}{" "}
          <button
            type="button"
            onClick={retry}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            {t("common.retry")}
          </button>
        </p>
      ) : total === undefined ? (
        <ul className="flex flex-col">
          {Array.from({ length: TOP }, (_, i) => (
            <li key={i} className="flex items-center gap-4 py-2.5">
              <Skeleton className="h-5 w-16 rounded-full" />
              <span className="flex flex-1 flex-col gap-1.5">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-3.5 w-56" />
              </span>
              <Skeleton className="h-3.5 w-16" />
            </li>
          ))}
        </ul>
      ) : total === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">
          {empty}
        </p>
      ) : (
        <ul className="flex flex-col">{children}</ul>
      )}
    </Panel>
  )
}

/** A chart's card: its title, the page it summarises, and the chart or the error in place. */
function ChartPanel({
  title,
  note,
  to,
  failed,
  retry,
  children,
}: {
  title: string
  note: string
  to: "/dashboard" | "/network" | "/ai-usage"
  failed: boolean
  retry: () => void
  children: ReactNode
}) {
  const { tx } = useI18n()
  return (
    <Panel
      title={title}
      note={note}
      actions={
        <Link
          to={to}
          className="text-[13px] text-muted-foreground transition-colors hover:text-foreground"
        >
          {tx("View →", "Xem →")}
        </Link>
      }
    >
      {failed ? (
        <Failed retry={retry} />
      ) : (
        (children ?? <Skeleton className="h-38 w-full" />)
      )}
    </Panel>
  )
}

function Failed({ retry }: { retry: () => void }) {
  const { tx, t } = useI18n()
  return (
    <p className="py-6 text-center text-sm text-muted-foreground">
      {tx("Could not load data.", "Không tải được dữ liệu.")}{" "}
      <button
        type="button"
        onClick={retry}
        className="text-primary underline underline-offset-4 hover:text-primary-hover"
      >
        {t("common.retry")}
      </button>
    </p>
  )
}

const OUTCOME_COLOR: Record<string, string> = {
  GREEN: "var(--outcome-green)",
  AMBER: "var(--outcome-amber)",
  RED: "var(--outcome-red)",
  retake: "var(--data-other)",
}

/** Every onboarding run's end: approved, held for a reviewer, rejected, or asked to retake. */
function outcomeSegments(d: OverviewData): DonutSegment[] {
  return (["GREEN", "AMBER", "RED", "retake"] as const).map((o) => ({
    id: o,
    name: OUTCOME_LABEL[o],
    value: d.outcomes.find((x) => x.outcome === o)?.count ?? 0,
    color: OUTCOME_COLOR[o],
  }))
}

const DATA = [
  "var(--data-1)",
  "var(--data-2)",
  "var(--data-3)",
  "var(--data-4)",
]

/** Open alerts by their cluster's main typology, each alert once, so the ring adds up to the
 * open alerts; the four largest and the rest as "Khác". */
function typologySegments(clusters: Cluster[]): DonutSegment[] {
  const by = new Map<string, number>()
  for (const c of clusters) {
    const label =
      c.reasons[0]?.label ?? tx("High model score", "Điểm mô hình cao")
    by.set(label, (by.get(label) ?? 0) + c.alerts.length)
  }
  const ranked = [...by].sort((a, b) => b[1] - a[1])
  const top = ranked.slice(0, DATA.length).map(([name, value], i) => ({
    id: name,
    name,
    value,
    color: DATA[i],
  }))
  const rest = ranked.slice(DATA.length).reduce((a, [, n]) => a + n, 0)
  return rest > 0
    ? [
        ...top,
        {
          id: "other",
          name: tx("Other", "Khác"),
          value: rest,
          color: "var(--data-other)",
        },
      ]
    : top
}

/** "8/12" */
const dayMonth = (day: string) => {
  const [, m, d] = day.split("-").map(Number)
  return `${d}/${m}`
}

/** Runs per day as bars, and the four figures that say whether the AI is healthy. */
function AiWeek({ d }: { d: OverviewData }) {
  const { tx } = useI18n()
  const h = aiHealth(d)
  const figures = [
    { label: tx("Runs", "Lượt chạy"), value: count(d.traces) },
    {
      label: tx("Answered", "Có trả lời"),
      value: percent(h.answered, h.calls),
      title: tx(
        `${count(h.answered)} / ${count(h.calls)} AI calls`,
        `${count(h.answered)} / ${count(h.calls)} lượt gọi AI`,
      ),
    },
    {
      label: tx("Templates", "Bản soạn sẵn"),
      value: percent(h.fallback, h.runs),
      title: tx(
        `${count(h.fallback)} / ${count(h.runs)} AI runs used a standard template`,
        `${count(h.fallback)} / ${count(h.runs)} lượt chạy tác tử AI dùng bản soạn sẵn`,
      ),
    },
    {
      label: tx("Cost", "Chi phí"),
      value: d.cost_usd === null ? "—" : usdShort(d.cost_usd),
      title: usd(d.cost_usd),
    },
  ]
  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-4 gap-2">
        {figures.map((f) => (
          <div key={f.label} className="flex min-w-0 flex-col" title={f.title}>
            <span className="truncate text-xs text-muted-foreground">
              {f.label}
            </span>
            <span className="text-base font-medium tabular-nums">
              {f.value}
            </span>
          </div>
        ))}
      </div>
      <SparkArea
        label={tx("Daily AI runs", "Lượt chạy AI theo ngày")}
        points={d.by_day.slice(-14).map((x) => ({
          key: x.day,
          label: dayMonth(x.day),
          value: x.traces,
          shown: tx(`${count(x.traces)} runs`, `${count(x.traces)} lượt`),
          sub: x.cost_usd !== null ? usdShort(x.cost_usd) : undefined,
        }))}
      />
    </div>
  )
}

/** Each onboarding check over the week: passed, flagged, could not run. */
function ChecksPanel({
  checks,
  windowLabel,
  failed,
  retry,
}: {
  checks?: OverviewData["checks"]
  windowLabel: string
  failed: boolean
  retry: () => void
}) {
  const { tx } = useI18n()
  return (
    <Panel
      title={tx("Automated checks", "Kiểm tra tự động")}
      note={tx(
        `${windowLabel} · passed, flagged, error`,
        `${windowLabel} · đạt, cảnh báo, lỗi`,
      )}
      actions={
        <Link
          to="/ai-usage"
          className="text-[13px] text-muted-foreground transition-colors hover:text-foreground"
        >
          {tx("View →", "Xem →")}
        </Link>
      }
    >
      {failed ? (
        <Failed retry={retry} />
      ) : !checks ? (
        <Skeleton className="h-32 w-full" />
      ) : checks.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">
          {tx("No checks yet", "Chưa có lượt kiểm tra")}
        </p>
      ) : (
        <ul className="grid grid-cols-1 gap-x-10 gap-y-2.5 md:grid-cols-2">
          {checks.map((c) => (
            <li key={c.check} className="flex items-center gap-4 text-[13px]">
              <span className="min-w-0 flex-1 truncate">
                {CHECK_LABEL[c.check] ?? c.check}
              </span>
              <span className="hidden w-16 text-right tabular-nums text-muted-foreground sm:block">
                {tx(`${count(c.runs)} runs`, `${count(c.runs)} lượt`)}
              </span>
              <StackBar
                total={c.runs}
                parts={[
                  {
                    value: c.ok,
                    cls: "bg-outcome-green",
                    label: tx("Passed", "Đạt"),
                  },
                  {
                    value: c.flag,
                    cls: "bg-outcome-amber",
                    label: tx("Flagged", "Cảnh báo"),
                  },
                  {
                    value: c.error,
                    cls: "bg-outcome-red",
                    label: tx("Error", "Lỗi"),
                  },
                ]}
              />
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}
