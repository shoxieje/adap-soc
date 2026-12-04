import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useState } from "react"

import { getCase, getQueue } from "@/api/ekyc"
import type { QueueItem } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ago } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Queue,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Mở tài khoản · Agentic KYC/AML" }] }),
})

const SKELETON_ROWS = [
  { id: "r1", title: "w-44", sub: "w-64" },
  { id: "r2", title: "w-36", sub: "w-52" },
  { id: "r3", title: "w-48", sub: "w-72" },
  { id: "r4", title: "w-40", sub: "w-60" },
  { id: "r5", title: "w-44", sub: "w-56" },
]

function Queue() {
  const [open, setOpen] = useState(true)
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  // Account openings only: AML alerts are decided by cluster on Rửa tiền (/network).
  const kyc = (queue.data ?? []).filter((q) => q.kind === "kyc")
  const items = kyc.filter((q) => (q.status === "open") === open)
  const waiting = kyc.filter((q) => q.status === "open").length

  if (queue.isSuccess && kyc.length === 0)
    return (
      <div className="flex min-h-[60svh] flex-col items-center justify-center gap-4 text-center">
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
      <ul className="flex flex-col divide-y">
        {queue.isPending &&
          SKELETON_ROWS.map((row) => (
            <li key={row.id}>
              <div className="-mx-3 grid grid-cols-[6rem_minmax(0,1fr)_auto_7rem] items-center gap-6 rounded-md px-3 py-3.5">
                <Skeleton className="h-3.5 w-16" />
                <div className="flex min-w-0 flex-col gap-0.5">
                  <Skeleton className={cn("my-0.5 h-4", row.title)} />
                  <Skeleton className={cn("my-[2.5px] h-3.5", row.sub)} />
                </div>
                <Skeleton className="h-5 w-16 rounded-full" />
                <Skeleton className="ml-auto h-3.5 w-14" />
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
        {queue.isSuccess && items.length === 0 && (
          <li className="py-16 text-center text-sm text-muted-foreground">
            {open ? "Không có hồ sơ chờ" : "Chưa xử lý hồ sơ nào"}
          </li>
        )}
        {items.map((q) => (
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
  return (
    <Link
      to="/dashboard/$caseId"
      params={{ caseId: q.id }}
      onMouseEnter={prefetch}
      onFocus={prefetch}
      className="-mx-3 grid grid-cols-[6rem_minmax(0,1fr)_auto_7rem] items-center gap-6 rounded-md px-3 py-3.5 transition-colors hover:bg-accent"
    >
      <span className="font-mono text-xs text-muted-foreground" title={q.id}>
        …{q.id.slice(-6)}
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="truncate text-sm font-medium">{q.title}</span>
        <span className="truncate text-[13px] text-muted-foreground">
          {q.subtitle}
        </span>
      </span>
      {q.outcome ? <OutcomeBadge outcome={q.outcome} /> : <span />}
      <span className="text-right text-[13px] tabular-nums text-muted-foreground">
        {ago(q.opened_at)}
      </span>
    </Link>
  )
}
