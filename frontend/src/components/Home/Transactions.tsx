import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight } from "lucide-react"

import type { MyTransaction } from "@/api/types"
import { Skeleton } from "@/components/ui/skeleton"
import { day, money, time } from "@/lib/format"
import { tx, useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** "Today", "Yesterday", else locale weekday + date. */
function dayLabel(iso: string, now = new Date()) {
  const d = new Date(iso)
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (d.toDateString() === now.toDateString()) return tx("Today", "Hôm nay")
  if (d.toDateString() === yesterday.toDateString())
    return tx("Yesterday", "Hôm qua")
  return day(iso)
}

const ROW_SKELETONS = ["w-32", "w-40", "w-28", "w-36"]

/** The account's transactions, newest first, under a heading per day. */
export function TransactionList({
  items,
}: {
  items: MyTransaction[] | undefined
}) {
  const { tx: tr } = useI18n()
  if (!items)
    return (
      <ul
        aria-busy="true"
        aria-label={tr("Loading transactions", "Đang tải giao dịch")}
        className="flex flex-col"
      >
        {ROW_SKELETONS.map((w) => (
          <li key={w} className="flex items-center gap-3 py-2.5">
            <Skeleton className="size-10 shrink-0 rounded-full" />
            <span className="flex flex-1 flex-col gap-1.5">
              <Skeleton className={cn("h-4", w)} />
              <Skeleton className="h-3 w-20" />
            </span>
            <Skeleton className="h-4 w-20" />
          </li>
        ))}
      </ul>
    )
  if (items.length === 0)
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        {tr("No transactions yet.", "Chưa có giao dịch.")}
      </p>
    )

  const groups: { day: string; items: MyTransaction[] }[] = []
  for (const t of items) {
    const d = dayLabel(t.at)
    let last = groups[groups.length - 1]
    if (last?.day !== d) {
      last = { day: d, items: [] }
      groups.push(last)
    }
    last.items.push(t)
  }

  return (
    <div className="flex flex-col gap-4">
      {groups.map((g) => (
        <section key={g.day} className="flex flex-col">
          <h3 className="pb-1 text-xs text-muted-foreground first-letter:uppercase">
            {g.day}
          </h3>
          <ul className="flex flex-col">
            {g.items.map((t) => (
              <TransactionRow key={t.id} t={t} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

function TransactionRow({ t }: { t: MyTransaction }) {
  const { tx: tr } = useI18n()
  return (
    <li className="flex items-center gap-3 py-2.5">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-secondary">
        {t.direction === "self" ? (
          <ArrowLeftRight className="size-4" />
        ) : t.direction === "in" ? (
          <ArrowDownLeft className="size-4" />
        ) : (
          <ArrowUpRight className="size-4" />
        )}
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm font-medium">
          {t.direction === "self"
            ? tr("Own account transfer", "Tự chuyển")
            : t.counterparty}
        </span>
        <span className="truncate text-xs text-muted-foreground">
          {time(t.at)}
          {t.note && ` · ${t.note}`}
        </span>
      </span>
      <span
        className={cn(
          "shrink-0 text-sm font-medium tabular-nums",
          t.direction === "in" && "text-outcome-green",
        )}
      >
        {t.direction === "in" ? "+" : t.direction === "out" ? "−" : ""}
        {money(t.amount, t.currency)}
      </span>
    </li>
  )
}
