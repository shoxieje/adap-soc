import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, Outlet } from "@tanstack/react-router"
import { useState } from "react"

import { getQueue } from "@/api/ekyc"
import type { QueueItem } from "@/api/types"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ago } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// Staff layout (brand.md): the queue on the left, the open case on the right.
export const Route = createFileRoute("/_layout/dashboard")({
  component: QueueLayout,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Hàng chờ · Agentic KYC/AML" }] }),
})

function QueueLayout() {
  const [open, setOpen] = useState(true)
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })

  // Account openings only: AML alerts are decided by cluster on Rửa tiền (/network).
  const kyc = (queue.data ?? []).filter((q) => q.kind === "kyc")
  const items = kyc.filter((q) => (q.status === "open") === open)
  const count = kyc.filter((q) => q.status === "open").length

  // Nothing has ever reached the queue: one empty state instead of an empty list and pane.
  if (queue.isSuccess && kyc.length === 0) return <EmptyQueue />

  return (
    <div className="grid gap-8 md:grid-cols-[280px_1fr] xl:grid-cols-[320px_1fr]">
      <aside className="flex max-h-[42svh] flex-col gap-3 md:sticky md:top-6 md:max-h-[calc(100svh-4rem)]">
        <h1 className="text-sm font-semibold">
          Mở tài khoản{" "}
          <span className="font-normal tabular-nums text-muted-foreground">
            {count}
          </span>
        </h1>
        <div className="flex gap-3 border-b pb-2 text-xs">
          {[true, false].map((o) => (
            <button
              key={String(o)}
              type="button"
              onClick={() => setOpen(o)}
              className={cn(
                open === o
                  ? "font-medium text-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {o ? "Đang chờ" : "Đã xử lý"}
            </button>
          ))}
        </div>
        <ul className="-mx-2 flex flex-col overflow-y-auto">
          {queue.isPending &&
            [0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="mx-2 my-1 h-14" />
            ))}
          {queue.isSuccess && items.length === 0 && (
            <li className="px-2 py-10 text-center text-sm text-muted-foreground">
              {open ? "Không có hồ sơ chờ" : "Chưa xử lý hồ sơ nào"}
            </li>
          )}
          {items.map((q) => (
            <li key={q.id}>
              <QueueRow q={q} />
            </li>
          ))}
        </ul>
      </aside>
      <section className="min-w-0">
        <Outlet />
      </section>
    </div>
  )
}

function EmptyQueue() {
  return (
    <div className="flex min-h-[60svh] flex-col items-start justify-center gap-4 md:items-center md:text-center">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-xl font-medium">Chưa có hồ sơ nào</h1>
        <p className="max-w-[46ch] text-balance text-sm text-muted-foreground">
          Hồ sơ mở tài khoản cần thẩm định và cảnh báo rửa tiền sẽ hiện ở đây.
        </p>
      </div>
      <Button asChild>
        <Link to="/pipeline">Mở trang Vận hành</Link>
      </Button>
    </div>
  )
}

function QueueRow({ q }: { q: QueueItem }) {
  const inner = (
    <>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm font-medium">{q.title}</span>
        <span className="truncate text-xs text-muted-foreground">
          {q.subtitle} · {ago(q.opened_at)}
        </span>
      </span>
      {q.outcome && <OutcomeBadge outcome={q.outcome} />}
    </>
  )
  const cls =
    "flex items-center gap-3 rounded-md px-2 py-2.5 transition-colors hover:bg-accent/60"
  const active = { className: "bg-accent" }
  return (
    <Link
      to="/dashboard/$caseId"
      params={{ caseId: q.id }}
      className={cls}
      activeProps={active}
    >
      {inner}
    </Link>
  )
}
