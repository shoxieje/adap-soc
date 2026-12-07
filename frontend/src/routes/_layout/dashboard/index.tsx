import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useState } from "react"

import { getCase, getQueue } from "@/api/ekyc"
import type { Outcome, QueueItem } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import { TableToolbar } from "@/components/Common/TableToolbar"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useTableQuery } from "@/hooks/useTableQuery"
import { ago, dateTime } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Queue,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Mở tài khoản · Agentic KYC/AML" }] }),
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

const OUTCOME_LABEL: Record<Outcome, string> = {
  RED: "Đỏ",
  AMBER: "Vàng",
  GREEN: "Xanh",
}
const SEVERITY: Record<Outcome, number> = { GREEN: 0, AMBER: 1, RED: 2 }
const DECIDER = { policy: "Tự động", reviewer: "Người duyệt" } as const

function Queue() {
  const [open, setOpen] = useState(true)
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  // Account openings only: AML alerts are decided by cluster on Rửa tiền (/network).
  const kyc = (queue.data ?? []).filter((q) => q.kind === "kyc")
  const items = kyc.filter((q) => (q.status === "open") === open)
  const waiting = kyc.filter((q) => q.status === "open").length

  const { rows, toolbar } = useTableQuery(items, {
    searchHint: "Tìm theo tên, lý do hoặc mã hồ sơ",
    text: (q) => `${q.title} ${q.subtitle} ${q.id}`,
    facets: [
      {
        id: "outcome",
        label: "Kết quả",
        value: (q) => q.outcome ?? "",
        labelOf: (v) => OUTCOME_LABEL[v as Outcome] ?? "Chưa có",
        order: ["RED", "AMBER", "GREEN"],
      },
      ...(open
        ? []
        : [
            {
              id: "decided_by",
              label: "Quyết định",
              value: (q: QueueItem) => q.decided_by ?? "",
              labelOf: (v: string) =>
                DECIDER[v as keyof typeof DECIDER] ?? "Chưa có",
              order: ["reviewer", "policy"],
            },
          ]),
    ],
    sort: [
      { id: "opened_at", label: "Thời gian nộp", key: (q) => q.opened_at },
      {
        id: "outcome",
        label: "Mức rủi ro",
        key: (q) => (q.outcome ? SEVERITY[q.outcome] : -1),
      },
      {
        id: "checks",
        label: "Kiểm tra đạt",
        key: (q) => (q.checks?.total ? q.checks.passed / q.checks.total : -1),
      },
    ],
    initialSort: { id: "opened_at", desc: true },
  })

  if (queue.isSuccess && kyc.length === 0)
    return (
      <div
        data-tour="kyc-queue"
        className="flex min-h-[60svh] flex-col items-center justify-center gap-4 text-center"
      >
        <h1 className="text-xl font-medium">Chưa có hồ sơ nào</h1>
        <Button asChild>
          <Link to="/pipeline">Mở trang Vận hành</Link>
        </Button>
      </div>
    )

  return (
    <div className="flex flex-col">
      <PageHeader title="Mở tài khoản" />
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
            {o ? "Đang chờ" : "Đã xử lý"}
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
      <TableToolbar
        {...toolbar}
        count={queue.isPending ? null : rows.length}
        className="py-3"
      />
      <ul data-tour="kyc-queue" className="flex flex-col divide-y border-t">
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
            <span>Không tải được dữ liệu. </span>
            <button
              type="button"
              onClick={() => queue.refetch()}
              className="text-primary underline underline-offset-4 hover:text-primary-hover"
            >
              Thử lại
            </button>
          </li>
        )}
        {queue.isSuccess && rows.length === 0 && (
          <li className="py-16 text-center text-sm text-muted-foreground">
            {items.length > 0
              ? "Không có hồ sơ khớp"
              : open
                ? "Không có hồ sơ chờ"
                : "Chưa xử lý hồ sơ nào"}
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
            …{q.id.slice(-6)}
          </span>
        </span>
        <span className="truncate text-[13px] text-muted-foreground">
          {q.subtitle}
          {q.reasons > 1 && ` · +${q.reasons - 1} lý do`}
        </span>
      </span>
      <span
        className={cn(
          "hidden text-[13px] tabular-nums sm:block",
          failed > 0 ? "text-foreground" : "text-muted-foreground",
        )}
        title="Kiểm tra đạt / đã chạy"
      >
        {q.checks ? `${q.checks.passed}/${q.checks.total} đạt` : "—"}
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
