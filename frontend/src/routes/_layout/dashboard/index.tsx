import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { type ReactNode, useState } from "react"

import { getCase, getQueue } from "@/api/ekyc"
import type { Outcome, QueueItem } from "@/api/types"
import { Bars } from "@/components/Common/Bars"
import type { DonutSegment } from "@/components/Common/Donut"
import { PageHeader } from "@/components/Common/PageHeader"
import { ShareBar } from "@/components/Common/ShareBar"
import { TableToolbar } from "@/components/Common/TableToolbar"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useTableQuery } from "@/hooks/useTableQuery"
import { ago, dateTime } from "@/lib/format"
import { localizedRecord, t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Queue,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.onboarding")} · Adap SOC` }] }),
})

const ROW_GRID =
  "-mx-3 grid grid-cols-[minmax(0,1fr)_auto_7.5rem] items-center gap-x-6 rounded-md px-3 py-3 sm:grid-cols-[minmax(0,1fr)_5.5rem_4.5rem_7.5rem]"

const SKELETON_ROWS = [
  { id: "r1", title: "w-44", sub: "w-64" },
  { id: "r2", title: "w-36", sub: "w-52" },
  { id: "r3", title: "w-48", sub: "w-72" },
  { id: "r4", title: "w-40", sub: "w-60" },
  { id: "r5", title: "w-44", sub: "w-56" },
]

const OUTCOME_LABEL: Record<Outcome, string> = localizedRecord<Outcome>({
  RED: ["Red", "Đỏ"],
  AMBER: ["Amber", "Vàng"],
  GREEN: ["Green", "Xanh"],
})
const SEVERITY: Record<Outcome, number> = { GREEN: 0, AMBER: 1, RED: 2 }
const DECIDER = localizedRecord({
  policy: ["Automated", "Tự động"],
  reviewer: ["Staff review", "Người duyệt"],
})

function Queue() {
  const { tx, t } = useI18n()
  const [open, setOpen] = useState(true)
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  // Account openings only: AML alerts are decided by cluster on AML (/network).
  const kyc = (queue.data ?? []).filter((q) => q.kind === "kyc")
  const items = kyc.filter((q) => (q.status === "open") === open)
  const waiting = kyc.filter((q) => q.status === "open").length

  const { rows, toolbar } = useTableQuery(items, {
    searchHint: tx(
      "Search by name, reason, or case ID",
      "Tìm theo tên, lý do hoặc mã hồ sơ",
    ),
    text: (q) => `${q.title} ${q.subtitle} ${q.id}`,
    facets: [
      {
        id: "outcome",
        label: tx("Outcome", "Kết quả"),
        value: (q) => q.outcome ?? "",
        labelOf: (v) => OUTCOME_LABEL[v as Outcome] ?? tx("Pending", "Chưa có"),
        order: ["RED", "AMBER", "GREEN"],
      },
      ...(open
        ? []
        : [
            {
              id: "decided_by",
              label: tx("Decision", "Quyết định"),
              value: (q: QueueItem) => q.decided_by ?? "",
              labelOf: (v: string) =>
                DECIDER[v as keyof typeof DECIDER] ?? tx("Pending", "Chưa có"),
              order: ["reviewer", "policy"],
            },
          ]),
    ],
    sort: [
      {
        id: "opened_at",
        label: tx("Submitted", "Thời gian nộp"),
        key: (q) => q.opened_at,
      },
      {
        id: "outcome",
        label: tx("Risk level", "Mức rủi ro"),
        key: (q) => (q.outcome ? SEVERITY[q.outcome] : -1),
      },
      {
        id: "checks",
        label: tx("Checks passed", "Kiểm tra đạt"),
        key: (q) => (q.checks?.total ? q.checks.passed / q.checks.total : -1),
      },
    ],
    initialSort: { id: "opened_at", desc: true },
  })

  if (queue.isSuccess && kyc.length === 0)
    return (
      <div className="flex min-h-[60svh] flex-col items-center justify-center gap-4 text-center">
        <h1 className="text-xl font-medium">
          {tx("No applications yet", "Chưa có hồ sơ nào")}
        </h1>
        <Button asChild>
          <Link to="/pipeline">
            {tx("Open Operations", "Mở trang Vận hành")}
          </Link>
        </Button>
      </div>
    )

  return (
    <div className="flex flex-col">
      <PageHeader title={t("nav.onboarding")} />
      <div className="flex gap-6 border-b text-[13px]">
        {[true, false].map((o) => (
          <button
            key={String(o)}
            type="button"
            onClick={() => setOpen(o)}
            className={cn(
              "-mb-px flex items-center gap-1.5 border-b-2 pb-2.5 transition-colors",
              open === o
                ? "border-primary font-medium text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {o ? t("common.open") : t("common.decided")}
            {queue.isPending ? (
              <Skeleton className="h-3.5 w-5 rounded-sm" />
            ) : (
              <span className="tabular-nums text-muted-foreground">
                {o ? waiting : kyc.length - waiting}
              </span>
            )}
          </button>
        ))}
      </div>
      {queue.isSuccess && items.length > 0 && (
        <Strip items={items} open={open} />
      )}
      <TableToolbar
        {...toolbar}
        count={queue.isPending ? null : rows.length}
        className="py-3"
      />
      <ul className="flex flex-col divide-y border-t">
        {queue.isPending &&
          SKELETON_ROWS.map((row) => (
            <li key={row.id}>
              <div className={ROW_GRID}>
                <div className="flex min-w-0 flex-col gap-0.5">
                  <Skeleton className={cn("my-0.5 h-4", row.title)} />
                  <Skeleton className={cn("my-[2.5px] h-3.5", row.sub)} />
                </div>
                <Skeleton className="hidden h-3.5 w-14 sm:block" />
                <Skeleton className="h-5 w-14 rounded-full" />
                <div className="flex flex-col items-end gap-0.5">
                  <Skeleton className="my-0.5 h-3.5 w-16" />
                  <Skeleton className="my-0.5 h-3 w-20" />
                </div>
              </div>
            </li>
          ))}
        {queue.isError && (
          <li className="py-12 text-center text-sm text-muted-foreground">
            <span>
              {tx("Could not load data.", "Không tải được dữ liệu.")}{" "}
            </span>
            <button
              type="button"
              onClick={() => queue.refetch()}
              className="text-primary underline underline-offset-4 hover:text-primary-hover"
            >
              {t("common.retry")}
            </button>
          </li>
        )}
        {queue.isSuccess && rows.length === 0 && (
          <li className="py-16 text-center text-sm text-muted-foreground">
            {items.length > 0
              ? tx("No matching applications", "Không có hồ sơ khớp")
              : open
                ? tx("No applications waiting", "Không có hồ sơ chờ")
                : tx("No decided applications yet", "Chưa xử lý hồ sơ nào")}
          </li>
        )}
        {rows.map((q) => (
          <li key={q.id}>
            <Row q={q} />
          </li>
        ))}
      </ul>
    </div>
  )
}

function Row({ q }: { q: QueueItem }) {
  const { tx } = useI18n()
  const queryClient = useQueryClient()
  const prefetch = () => {
    void queryClient.prefetchQuery({
      queryKey: ["case", q.id],
      queryFn: () => getCase(q.id),
      staleTime: 30_000,
      gcTime: 45_000,
    })
  }
  const failed = q.checks ? q.checks.total - q.checks.passed : 0
  return (
    <Link
      to="/dashboard/$caseId"
      params={{ caseId: q.id }}
      onMouseEnter={prefetch}
      onFocus={prefetch}
      className={cn(ROW_GRID, "transition-colors hover:bg-accent")}
    >
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="flex min-w-0 items-baseline gap-2">
          <span className="truncate text-sm font-medium">{q.title}</span>
          <span
            className="shrink-0 font-mono text-xs text-muted-foreground"
            title={q.id}
          >
            {q.id.length > 10 ? `…${q.id.slice(-6)}` : q.id}
          </span>
        </span>
        <span className="truncate text-[13px] text-muted-foreground">
          {q.subtitle}
          {q.reasons > 1 &&
            tx(` · +${q.reasons - 1} more`, ` · +${q.reasons - 1} lý do`)}
        </span>
      </span>
      <span
        className={cn(
          "hidden text-[13px] tabular-nums sm:block",
          failed > 0 ? "text-foreground" : "text-muted-foreground",
        )}
        title={tx("Checks passed / run", "Kiểm tra đạt / đã chạy")}
      >
        {q.checks
          ? tx(
              `${q.checks.passed}/${q.checks.total} passed`,
              `${q.checks.passed}/${q.checks.total} đạt`,
            )
          : "—"}
      </span>
      {q.outcome ? <OutcomeBadge outcome={q.outcome} /> : <span />}
      <span className="flex flex-col items-end gap-0.5 text-right tabular-nums">
        <span className="text-[13px]" title={dateTime(q.opened_at)}>
          {ago(q.opened_at)}
        </span>
        <span className="text-xs text-muted-foreground">
          {q.status === "open"
            ? dateTime(q.opened_at)
            : q.decided_by
              ? DECIDER[q.decided_by]
              : "—"}
        </span>
      </span>
    </Link>
  )
}

const OUTCOME_COLOR: Record<Outcome, string> = {
  RED: "var(--outcome-red)",
  AMBER: "var(--outcome-amber)",
  GREEN: "var(--outcome-green)",
}
const DATA = [
  "var(--data-1)",
  "var(--data-2)",
  "var(--data-3)",
  "var(--data-4)",
]

/** The tab's cases at a glance: by outcome, by reason, and how long the open ones have waited
 * (or who decided the closed ones). */
function Strip({ items, open }: { items: QueueItem[]; open: boolean }) {
  const { tx } = useI18n()
  /** Hours since opening, as the waiting-time buckets. */
  const waitBuckets = [
    { key: "1h", label: tx("< 1 hr", "< 1 giờ"), max: 1 },
    { key: "8h", label: tx("1–8 hr", "1–8 giờ"), max: 8 },
    { key: "24h", label: tx("8–24 hr", "8–24 giờ"), max: 24 },
    { key: "3d", label: tx("1–3 days", "1–3 ngày"), max: 72 },
    {
      key: "more",
      label: tx("> 3 days", "> 3 ngày"),
      max: Number.POSITIVE_INFINITY,
    },
  ]

  const outcomes: DonutSegment[] = [
    ...(["RED", "AMBER", "GREEN"] as const).map((o) => ({
      id: o,
      name: OUTCOME_LABEL[o],
      value: items.filter((q) => q.outcome === o).length,
      color: OUTCOME_COLOR[o],
    })),
    {
      id: "none",
      name: tx("Pending", "Chưa có"),
      value: items.filter((q) => !q.outcome).length,
      color: "var(--data-other)",
    },
  ].filter((s) => s.value > 0)

  const by = new Map<string, number>()
  for (const q of items) by.set(q.subtitle, (by.get(q.subtitle) ?? 0) + 1)
  const ranked = [...by].sort((a, b) => b[1] - a[1])
  const reasons: DonutSegment[] = ranked
    .slice(0, DATA.length)
    .map(([name, value], i) => ({ id: name, name, value, color: DATA[i] }))
  const rest = ranked.slice(DATA.length).reduce((a, [, n]) => a + n, 0)
  if (rest > 0)
    reasons.push({
      id: "other",
      name: tx("Other", "Khác"),
      value: rest,
      color: "var(--data-other)",
    })

  const now = Date.now()
  const hours = items.map((q) => (now - Date.parse(q.opened_at)) / 3600_000)
  const waits = waitBuckets.map((b, i) => {
    const n = hours.filter(
      (h) => h < b.max && (i === 0 || h >= waitBuckets[i - 1].max),
    ).length
    return {
      key: b.key,
      label: b.label,
      value: n,
      shown: tx(`${n} cases`, `${n} hồ sơ`),
    }
  })

  const deciders: DonutSegment[] = (["reviewer", "policy"] as const).map(
    (d, i) => ({
      id: d,
      name: DECIDER[d],
      value: items.filter((q) => q.decided_by === d).length,
      color: i === 0 ? "var(--data-1)" : "var(--data-other)",
    }),
  )

  return (
    <div className="mt-4 grid gap-6 rounded-lg border bg-card p-5 md:grid-cols-3 md:gap-0 md:divide-x">
      <StripCell title={tx("Outcome", "Kết quả")}>
        <ShareBar
          label={tx("Applications by outcome", "Hồ sơ theo kết quả")}
          segments={outcomes}
        />
      </StripCell>
      <StripCell title={tx("Reason", "Lý do")}>
        <ShareBar
          label={tx("Applications by reason", "Hồ sơ theo lý do")}
          segments={reasons}
        />
      </StripCell>
      {open ? (
        <StripCell title={tx("Waiting time", "Thời gian chờ")}>
          <Bars
            label={tx(
              "Applications by waiting time",
              "Hồ sơ theo thời gian chờ",
            )}
            bars={waits}
            className="h-16"
          />
        </StripCell>
      ) : (
        <StripCell title={tx("Decided by", "Quyết định")}>
          <ShareBar
            label={tx("Applications by decider", "Hồ sơ theo người quyết định")}
            segments={deciders}
          />
        </StripCell>
      )}
    </div>
  )
}

function StripCell({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <section className="flex min-w-0 flex-col gap-3 md:px-6 md:first:pl-0 md:last:pr-0">
      <h2 className="text-xs text-muted-foreground">{title}</h2>
      {children}
    </section>
  )
}
