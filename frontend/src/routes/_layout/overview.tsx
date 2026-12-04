import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import type { ReactNode } from "react"
import { useMemo } from "react"

import { getNetwork, getOverview, getQueue } from "@/api/ekyc"
import type { Cluster, Outcome, QueueItem } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import { Panel } from "@/components/Common/Panel"
import { StatTile } from "@/components/Common/StatTile"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { aiHealth, count, percent } from "@/components/Observability/Metrics"
import { OUTCOME_LABEL } from "@/components/Staff/labels"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Skeleton } from "@/components/ui/skeleton"
import { moneyShort, score, usd } from "@/lib/format"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/overview")({
  component: Overview,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Tổng quan · Agentic KYC/AML" }] }),
})

const TOP = 5
const RANK: Record<Outcome, number> = { RED: 0, AMBER: 1, GREEN: 2 }

/** How long a case has waited since `since` (ms): "40 phút", "5 giờ", "3 ngày". */
function waited(since: number, now = Date.now()) {
  const m = Math.max(0, Math.round((now - since) / 60_000))
  if (m < 60) return `${m} phút`
  const h = Math.round(m / 60)
  return h < 24 ? `${h} giờ` : `${Math.round(h / 24)} ngày`
}

/** RED first, then AMBER, then the rest; within each, the longest wait first. */
const byUrgency = (a: QueueItem, b: QueueItem) =>
  (a.outcome ? RANK[a.outcome] : 3) - (b.outcome ? RANK[b.outcome] : 3) ||
  a.opened_at.localeCompare(b.opened_at)

const byScore = (a: Cluster, b: Cluster) => (b.score ?? -1) - (a.score ?? -1)

/** "$0,0853": three significant digits, the exact sum in the title. */
const usdShort = (n: number) =>
  `$${n.toLocaleString("vi-VN", { maximumSignificantDigits: 3 })}`

function Overview() {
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

  return (
    <div className="flex flex-col">
      <PageHeader title="Tổng quan" />
      <div className="flex flex-col gap-8">
        <div className="grid gap-4 lg:grid-cols-2">
          <Link
            to="/dashboard"
            className="group rounded-lg focus-visible:outline-2 focus-visible:outline-ring"
          >
            <StatTile
              className="h-full transition-colors group-hover:border-foreground/20"
              label="Hồ sơ mở tài khoản chờ duyệt"
              value={open ? count(open.length) : <FigureSkeleton />}
              sub={open ? kycSummary(open) : <SubSkeleton />}
            />
          </Link>
          <Link
            to="/network"
            className="group rounded-lg focus-visible:outline-2 focus-visible:outline-ring"
          >
            <StatTile
              className="h-full transition-colors group-hover:border-foreground/20"
              label="Cảnh báo rửa tiền đang mở"
              value={
                network.data ? count(network.data.alerts) : <FigureSkeleton />
              }
              sub={clusters ? amlSummary(clusters) : <SubSkeleton />}
            />
          </Link>
        </div>

        <section className="flex flex-col gap-3.5">
          <h2 className="text-base font-medium">Cần xử lý ngay</h2>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <WorkList
              title="Hồ sơ chờ duyệt"
              to="/dashboard"
              total={open?.length}
              failed={queue.isError}
              retry={() => void queue.refetch()}
              empty="Không có hồ sơ chờ"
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
                      chờ {waited(Date.parse(q.opened_at))}
                    </span>
                  </Link>
                </li>
              ))}
            </WorkList>
            <WorkList
              title="Cụm tài khoản rủi ro nhất"
              to="/network"
              total={clusters?.length}
              failed={network.isError}
              retry={() => void network.refetch()}
              empty="Không có cảnh báo đang mở"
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
                        {c.reasons[0]?.label ?? "Điểm mô hình cao"}
                      </span>
                    </span>
                    <span className="shrink-0 text-right text-[13px] tabular-nums text-muted-foreground">
                      {count(new Set(c.alerts.map((a) => a.account_id)).size)}{" "}
                      TK · {moneyShort(c.amount_usd, "USD")}
                    </span>
                  </Link>
                </li>
              ))}
            </WorkList>
          </div>
        </section>

        <AiHealth />
      </div>
    </div>
  )
}

const ROW =
  "-mx-2 flex items-center gap-4 rounded-md px-2 py-2.5 transition-colors hover:bg-accent"

/** "2 Đỏ · 1 Vàng · chờ lâu nhất 3 ngày" */
function kycSummary(open: QueueItem[]) {
  if (open.length === 0) return "Không có hồ sơ chờ"
  const parts = (["RED", "AMBER", "GREEN"] as const).flatMap((o) => {
    const n = open.filter((q) => q.outcome === o).length
    return n > 0 ? [`${count(n)} ${OUTCOME_LABEL[o]}`] : []
  })
  const oldest = Math.min(...open.map((q) => Date.parse(q.opened_at)))
  return [...parts, `chờ lâu nhất ${waited(oldest)}`].join(" · ")
}

/** "1.037 cụm tài khoản · điểm cao nhất 0,998" */
function amlSummary(clusters: Cluster[]) {
  const top = clusters[0]?.score
  return [
    `${count(clusters.length)} cụm tài khoản`,
    ...(top != null ? [`điểm cao nhất ${score(top, 3)}`] : []),
  ].join(" · ")
}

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
            Xem tất cả {count(total)}
          </Link>
        )
      }
      className="gap-2"
    >
      {failed ? (
        <p className="py-6 text-center text-sm text-muted-foreground">
          Không tải được dữ liệu.{" "}
          <button
            type="button"
            onClick={retry}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            Thử lại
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

/** The last 7 days of AI in four figures; the detail is on Hoạt động AI. */
function AiHealth() {
  const from = useMemo(
    () => new Date(Date.now() - 7 * 24 * 3600_000).toISOString(),
    [],
  )
  const query = useQuery({
    queryKey: ["overview", "7d", from],
    queryFn: () => getOverview({ from }),
  })
  const d = query.data
  const h = d && aiHealth(d)
  const figures: { label: string; value?: string; title?: string }[] = [
    { label: "Lượt chạy", value: d && count(d.traces) },
    {
      label: "Lượt gọi AI có trả lời",
      value: h && percent(h.answered, h.calls),
      title: h && `${count(h.answered)} / ${count(h.calls)} lượt gọi`,
    },
    {
      label: "Lượt chạy dùng bản soạn sẵn",
      value: h && percent(h.fallback, h.runs),
      title: h && `${count(h.fallback)} / ${count(h.runs)} lượt chạy tác tử AI`,
    },
    {
      label: "Chi phí",
      value: d && (d.cost_usd === null ? "—" : usdShort(d.cost_usd)),
      title: d ? usd(d.cost_usd) : undefined,
    },
  ]
  return (
    <section className="flex flex-wrap items-center gap-x-10 gap-y-3 rounded-lg border border-border-subtle bg-card px-5 py-4">
      <h2 className="flex flex-col text-sm font-medium">
        Hoạt động AI
        <span className="text-xs font-normal text-muted-foreground">
          7 ngày qua
        </span>
      </h2>
      {query.isError ? (
        <p className="text-sm text-muted-foreground">
          Không tải được số liệu AI.{" "}
          <button
            type="button"
            onClick={() => void query.refetch()}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            Thử lại
          </button>
        </p>
      ) : (
        figures.map((f) => (
          <div key={f.label} className="flex flex-col" title={f.title}>
            <span className="text-xs text-muted-foreground">{f.label}</span>
            {f.value === undefined ? (
              <Skeleton className="my-0.5 h-5 w-14" />
            ) : (
              <span className="text-base font-medium tabular-nums">
                {f.value}
              </span>
            )}
          </div>
        ))
      )}
      <Link
        to="/ai-usage"
        className="ml-auto text-[13px] text-muted-foreground transition-colors hover:text-foreground"
      >
        Xem chi tiết →
      </Link>
    </section>
  )
}

function FigureSkeleton() {
  return (
    <span className="flex h-[35px] items-center">
      <Skeleton className="h-7 w-12" />
    </span>
  )
}

function SubSkeleton() {
  return (
    <span className="flex h-4 items-center">
      <Skeleton className="h-3.5 w-40" />
    </span>
  )
}
