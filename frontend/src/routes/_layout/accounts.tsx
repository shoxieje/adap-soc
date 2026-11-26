import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { Lock } from "lucide-react"
import { toast } from "sonner"
import { z } from "zod"

import {
  type AccountQuery,
  getAccount,
  getAccounts,
  getNames,
  unlockAccount,
} from "@/api/ekyc"
import type { AccountSummary } from "@/api/types"
import {
  type Column,
  type Source,
  StaffTable,
} from "@/components/Data/StaffTable"
import { EgoGraph } from "@/components/Staff/EgoGraph"
import { CHANNEL } from "@/components/Staff/labels"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { accountNumber, dateTime, money, vnd } from "@/lib/format"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/accounts")({
  component: Accounts,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ open: z.string().optional() }),
  head: () => ({ meta: [{ title: "Tài khoản · Agentic KYC/AML" }] }),
})

const STATUS_VALUES = [
  { value: "alert", label: "Có cảnh báo", count: null },
  { value: "locked", label: "Hạn chế", count: null },
  { value: "active", label: "Đang hoạt động", count: null },
]

const accountSource: Source<AccountSummary> = async (s) => {
  const picked = s.filters.status?.[0] as AccountQuery["status"] | undefined
  const page = await getAccounts({
    q: s.q || undefined,
    status: picked ?? "all",
    sort: s.sort?.id as AccountQuery["sort"],
    dir: s.sort ? (s.sort.desc ? "desc" : "asc") : undefined,
    offset: s.page * s.size,
    limit: s.size,
  })
  return {
    rows: page.items,
    total: page.total,
    facets: [
      {
        id: "status",
        label: "Trạng thái",
        single: true,
        values: STATUS_VALUES,
      },
    ],
  }
}

const COLUMNS: Column<AccountSummary>[] = [
  {
    id: "holder",
    label: "Chủ tài khoản",
    sortable: true,
    cell: (a) => <span className="font-medium">{a.holder}</span>,
  },
  {
    id: "number",
    label: "Số tài khoản",
    className: "tabular-nums text-muted-foreground whitespace-nowrap",
    cell: (a) => accountNumber(a.number),
  },
  {
    id: "balance",
    label: "Số dư",
    sortable: MOCK,
    align: "right",
    hidden: !MOCK,
    cell: (a) => (a.balance !== undefined ? vnd(a.balance) : "—"),
  },
  {
    id: "txn_count",
    label: "Giao dịch",
    sortable: MOCK,
    align: "right",
    className: "text-muted-foreground",
    cell: (a) => a.txn_count.toLocaleString("vi-VN"),
  },
  {
    id: "max_score",
    label: "Điểm cao nhất",
    sortable: true,
    align: "right",
    cell: (a) =>
      a.max_score !== null ? <ScoreDot score={a.max_score} /> : "—",
  },
  {
    id: "status",
    label: "Trạng thái",
    cell: (a) => <StatusText a={a} />,
  },
  {
    id: "opened_at",
    label: "Mở ngày",
    sortable: true,
    hidden: true,
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (a) => (a.opened_at ? dateTime(a.opened_at) : "—"),
  },
]

function Accounts() {
  const { open } = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })

  return (
    <StaffTable
      id="accounts"
      title="Tài khoản"
      columns={COLUMNS}
      source={accountSource}
      rowId={(a) => a.id}
      initialSort={{ id: "max_score", desc: true }}
      searchHint="Tìm theo tên hoặc số tài khoản"
      refetchInterval={5000}
      openId={open ?? null}
      onOpenChange={(id) => navigate({ search: id ? { open: id } : {} })}
      detailById={(id) => <AccountPanel key={id} id={id} />}
    />
  )
}

function StatusText({ a }: { a: AccountSummary }) {
  if (a.status === "locked")
    return (
      <span className="inline-flex items-center gap-1 text-sm font-medium">
        <Lock className="size-3" /> Hạn chế
      </span>
    )
  if (a.open_alerts > 0)
    return <span className="text-sm">{a.open_alerts} cảnh báo</span>
  return <span className="text-sm text-muted-foreground">Bình thường</span>
}

function AccountPanel({ id }: { id: string }) {
  const queryClient = useQueryClient()
  const detail = useQuery({
    queryKey: ["account", id],
    queryFn: () => getAccount(id),
    refetchInterval: 5000,
  })
  const names = useQuery({ queryKey: ["names"], queryFn: getNames })
  const navigate = useNavigate({ from: Route.fullPath })
  const unlock = useMutation({
    mutationFn: () => unlockAccount(id),
    onSuccess: () => {
      toast.success("Đã mở khoá tài khoản")
      queryClient.invalidateQueries()
    },
  })

  if (!detail.data) return <Skeleton className="h-80" />

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold tracking-tight">
          {detail.data.account.holder}
        </h2>
        <p className="tabular-nums text-sm text-muted-foreground">
          {accountNumber(detail.data.account.number)}
        </p>
        {detail.data.account.email && (
          <p className="text-sm text-muted-foreground">
            {detail.data.account.email}
          </p>
        )}
        {detail.data.account.balance !== undefined && (
          <p className="text-sm text-muted-foreground">
            {vnd(detail.data.account.balance)} · mở{" "}
            {dateTime(detail.data.account.opened_at)}
          </p>
        )}
      </div>

      {detail.data.account.status === "locked" && (
        <div className="flex items-center justify-between gap-3 rounded-md border border-foreground px-3 py-2 text-sm">
          <span className="flex items-center gap-1.5 font-medium">
            <Lock className="size-4" /> Đang hạn chế
          </span>
          {MOCK && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => unlock.mutate()}
              disabled={unlock.isPending}
            >
              Mở khoá
            </Button>
          )}
        </div>
      )}

      {detail.data.alerts.length > 0 && (
        <Section title="Cảnh báo">
          <div className="flex flex-wrap gap-2">
            {detail.data.alerts.map((alertId, i) => (
              <Link
                key={alertId}
                to="/dashboard/alerts/$alertId"
                params={{ alertId }}
                className="rounded-md border px-2 py-1 tabular-nums text-xs hover:bg-accent"
              >
                {MOCK ? alertId : `Cảnh báo ${i + 1}`}
              </Link>
            ))}
          </div>
        </Section>
      )}

      <Section title="Dòng tiền gần đây">
        <div className="rounded-md border p-1">
          <EgoGraph
            center={id}
            transactions={detail.data.transactions}
            names={detail.data.names ?? names.data ?? {}}
            onPick={(other) => navigate({ search: { open: other } })}
          />
        </div>
      </Section>

      <Section title="Giao dịch gần đây">
        <ul className="flex flex-col divide-y border-y text-sm">
          {detail.data.transactions.slice(0, 20).map((t) => {
            const inbound = t.to === id
            const other = inbound ? t.from : t.to
            return (
              <li key={t.id} className="flex items-center gap-3 py-2">
                <span className="w-24 shrink-0 text-xs tabular-nums text-muted-foreground">
                  {dateTime(t.at)}
                </span>
                <span className="min-w-0 flex-1 truncate">
                  {inbound ? "từ " : "cho "}
                  {other
                    ? ((detail.data.names ?? names.data)?.[other]?.holder ??
                      other)
                    : "ngân hàng khác"}
                  <span className="text-xs text-muted-foreground">
                    {" "}
                    · {CHANNEL[t.channel]}
                  </span>
                </span>
                <span
                  className={cn(
                    "tabular-nums",
                    !inbound && "text-muted-foreground",
                  )}
                >
                  {inbound ? "+" : "−"}
                  {money(t.amount, t.currency)}
                </span>
              </li>
            )
          })}
        </ul>
      </Section>
    </div>
  )
}
