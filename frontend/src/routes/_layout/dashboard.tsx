import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, Outlet } from "@tanstack/react-router"
import { useState } from "react"

import { getQueue } from "@/api/ekyc"
import type { QueueItem } from "@/api/types"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { ScoreDot } from "@/components/Staff/ScoreDot"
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

type Kind = "all" | QueueItem["kind"]

function QueueLayout() {
  const [kind, setKind] = useState<Kind>("all")
  const [open, setOpen] = useState(true)
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })

  const items = (queue.data ?? []).filter(
    (q) =>
      (kind === "all" || q.kind === kind) && (q.status === "open") === open,
  )
  const count = (k: Kind) =>
    (queue.data ?? []).filter(
      (q) => q.status === "open" && (k === "all" || q.kind === k),
    ).length

  return (
    <div className="grid gap-8 md:grid-cols-[280px_1fr] xl:grid-cols-[320px_1fr]">
      <aside className="flex max-h-[42svh] flex-col gap-3 md:sticky md:top-6 md:max-h-[calc(100svh-4rem)]">
        <div className="flex gap-1 text-sm">
          {(
            [
              ["all", "Tất cả"],
              ["kyc", "Mở tài khoản"],
              ["aml", "Rửa tiền"],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setKind(k)}
              className={cn(
                "rounded-md px-2.5 py-1.5 transition-colors",
                kind === k
                  ? "bg-accent font-medium"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {label}{" "}
              <span className="tabular-nums text-muted-foreground">
                {count(k)}
              </span>
            </button>
          ))}
        </div>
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
              {open ? "Không còn hồ sơ nào chờ." : "Chưa xử lý hồ sơ nào."}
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

function QueueRow({ q }: { q: QueueItem }) {
  const inner = (
    <>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm font-medium">{q.title}</span>
        <span className="truncate text-xs text-muted-foreground">
          {q.subtitle} · {ago(q.opened_at)}
        </span>
      </span>
      {q.kind === "kyc" && q.outcome && <OutcomeBadge outcome={q.outcome} />}
      {q.kind === "aml" && q.score !== null && (
        <ScoreDot score={q.score} threshold={q.threshold ?? undefined} />
      )}
    </>
  )
  const cls =
    "flex items-center gap-3 rounded-md px-2 py-2.5 transition-colors hover:bg-accent/60"
  const active = { className: "bg-accent" }
  return q.kind === "kyc" ? (
    <Link
      to="/dashboard/$caseId"
      params={{ caseId: q.id }}
      className={cls}
      activeProps={active}
    >
      {inner}
    </Link>
  ) : (
    <Link
      to="/dashboard/alerts/$alertId"
      params={{ alertId: q.id }}
      className={cls}
      activeProps={active}
    >
      {inner}
    </Link>
  )
}
