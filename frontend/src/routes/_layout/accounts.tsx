import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { Lock } from "lucide-react"
import { useEffect, useRef } from "react"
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
import { PageHeader } from "@/components/Common/PageHeader"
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
import { t, tx, useI18n } from "@/lib/i18n"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/accounts")({
  component: Accounts,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ open: z.string().optional() }),
  head: () => ({ meta: [{ title: `${t("nav.accounts")} · Adap SOC` }] }),
})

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
        label: tx("Status", "Trạng thái"),
        single: true,
        values: [
          {
            value: "alert",
            label: tx("Has alerts", "Có cảnh báo"),
            count: null,
          },
          { value: "locked", label: tx("Restricted", "Hạn chế"), count: null },
          {
            value: "active",
            label: tx("Active", "Đang hoạt động"),
            count: null,
          },
        ],
      },
    ],
  }
}

function Accounts() {
  const { tx, t, locale, intlLocale: localeTag } = useI18n()
  const { open } = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })
  const queryClient = useQueryClient()
  const prevLocale = useRef(locale)
  useEffect(() => {
    if (prevLocale.current !== locale) {
      prevLocale.current = locale
      void queryClient.invalidateQueries({ queryKey: ["view", "accounts"] })
    }
  }, [locale, queryClient])

  const columns: Column<AccountSummary>[] = [
    {
      id: "holder",
      label: tx("Account holder", "Chủ tài khoản"),
      sortable: true,
      cell: (a) => <span className="font-medium">{a.holder}</span>,
    },
    {
      id: "number",
      label: tx("Account number", "Số tài khoản"),
      className: "font-mono text-xs text-muted-foreground whitespace-nowrap",
      cell: (a) => accountNumber(a.number),
    },
    {
      id: "balance",
      label: tx("Balance", "Số dư"),
      sortable: MOCK,
      align: "right",
      hidden: !MOCK,
      cell: (a) => (a.balance !== undefined ? vnd(a.balance) : "—"),
    },
    {
      id: "txn_count",
      label: tx("Transactions", "Giao dịch"),
      sortable: MOCK,
      align: "right",
      className: "text-muted-foreground",
      cell: (a) => a.txn_count.toLocaleString(localeTag),
    },
    {
      id: "max_score",
      label: tx("Top score", "Điểm cao nhất"),
      sortable: true,
      align: "right",
      cell: (a) =>
        a.max_score !== null ? (
          <ScoreDot score={a.max_score} alerted={a.open_alerts > 0} />
        ) : (
          "—"
        ),
    },
    {
      id: "status",
      label: tx("Status", "Trạng thái"),
      cell: (a) => <StatusText a={a} />,
    },
    {
      id: "opened_at",
      label: tx("Opened", "Mở ngày"),
      sortable: true,
      hidden: true,
      className: "whitespace-nowrap tabular-nums text-muted-foreground",
      cell: (a) => (a.opened_at ? dateTime(a.opened_at) : "—"),
    },
  ]
  const filters = [tx("Status", "Trạng thái")]

  return (
    <div className="flex flex-col">
      <PageHeader title={t("nav.accounts")} meta={<Counts />} />
      <StaffTable
        id="accounts"
        columns={columns}
        source={accountSource}
        rowId={(a) => a.id}
        initialSort={{ id: "max_score", desc: true }}
        searchHint={tx(
          "Search by name or account number",
          "Tìm theo tên hoặc số tài khoản",
        )}
        refetchInterval={5000}
        filterLabels={filters}
        onRowPrefetch={(a) => {
          void queryClient.prefetchQuery({
            queryKey: ["account", a.id],
            queryFn: () => getAccount(a.id),
            staleTime: 30_000,
          })
        }}
        openId={open ?? null}
        onOpenChange={(id) => navigate({ search: id ? { open: id } : {} })}
        detailById={(id) => <AccountPanel key={id} id={id} />}
      />
    </div>
  )
}

/** How many accounts there are, how many carry an open alert, how many are restricted. */
function Counts() {
  const { tx, intlLocale: localeTag } = useI18n()
  const counted = [
    { status: "all", label: tx("accounts", "tài khoản") },
    { status: "alert", label: tx("with alerts", "có cảnh báo") },
    { status: "locked", label: tx("restricted", "hạn chế") },
  ] as const
  const counts = useQueries({
    queries: counted.map((c) => ({
      queryKey: ["accounts", "count", c.status],
      queryFn: async () =>
        (await getAccounts({ status: c.status, limit: 1 })).total,
    })),
  })
  if (counts.some((q) => q.isPending)) return <Skeleton className="h-4 w-56" />
  if (counts.some((q) => q.isError)) return null
  return (
    <span className="text-[13px] tabular-nums text-muted-foreground">
      {counted
        .map(
          (c, i) =>
            `${(counts[i].data ?? 0).toLocaleString(localeTag)} ${c.label}`,
        )
        .join(" · ")}
    </span>
  )
}

function StatusText({ a }: { a: AccountSummary }) {
  const { tx } = useI18n()
  if (a.status === "locked")
    return (
      <span className="inline-flex items-center gap-1 font-medium">
        <Lock className="size-3" /> {tx("Restricted", "Hạn chế")}
      </span>
    )
  if (a.open_alerts > 0)
    return (
      <span>
        {tx(
          `${a.open_alerts} ${a.open_alerts === 1 ? "alert" : "alerts"}`,
          `${a.open_alerts} cảnh báo`,
        )}
      </span>
    )
  return (
    <span className="text-muted-foreground">{tx("Normal", "Bình thường")}</span>
  )
}

function AccountPanel({ id }: { id: string }) {
  const { tx, t } = useI18n()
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
      toast.success(tx("Account unlocked", "Đã mở khoá tài khoản"))
      queryClient.invalidateQueries()
    },
  })

  if (detail.isError) {
    return (
      <div className="py-12 text-center text-sm text-muted-foreground">
        <span>{tx("Could not load data.", "Không tải được dữ liệu.")} </span>
        <button
          type="button"
          onClick={() => detail.refetch()}
          className="text-primary underline underline-offset-4 hover:text-primary-hover"
        >
          {t("common.retry")}
        </button>
      </div>
    )
  }

  if (detail.isPending) {
    return (
      <div className="flex flex-col gap-6">
        <div className="flex flex-col gap-1.5">
          <Skeleton className="h-7 w-48" />
          <Skeleton className="h-4 w-36" />
          <Skeleton className="h-4 w-56" />
        </div>

        <Section
          title={tx("Recent money flow", "Dòng tiền gần đây")}
          variant="plain"
        >
          <div className="rounded-lg border p-1">
            <div className="grid aspect-[720/220] grid-cols-[1fr_auto_1fr] items-center gap-8 px-8 py-6">
              <div className="flex flex-col items-end gap-4">
                <Skeleton className="h-3.5 w-28" />
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 w-32" />
              </div>
              <div className="flex flex-col items-center gap-2">
                <Skeleton className="size-5 rounded-full" />
                <Skeleton className="h-3.5 w-24" />
              </div>
              <div className="flex flex-col items-start gap-4">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 w-32" />
                <Skeleton className="h-3.5 w-20" />
              </div>
            </div>
          </div>
        </Section>

        <Section
          title={tx("Recent transactions", "Giao dịch gần đây")}
          variant="plain"
        >
          <ul className="flex flex-col divide-y border-y text-sm">
            {["w-44", "w-36", "w-52", "w-40", "w-48"].map((w) => (
              <li key={w} className="flex items-center gap-3 py-2">
                <Skeleton className="h-3.5 w-20 shrink-0" />
                <Skeleton className={cn("h-4", w)} />
                <Skeleton className="ml-auto h-4 w-20 shrink-0" />
              </li>
            ))}
          </ul>
        </Section>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold tracking-tight">
          {detail.data.account.holder}
        </h2>
        <p className="font-mono text-xs text-muted-foreground">
          {accountNumber(detail.data.account.number)}
        </p>
        {detail.data.account.email && (
          <p className="text-sm text-muted-foreground">
            {detail.data.account.email}
          </p>
        )}
        {detail.data.account.balance !== undefined && (
          <p className="text-sm text-muted-foreground">
            {vnd(detail.data.account.balance)} · {tx("opened", "mở")}{" "}
            {dateTime(detail.data.account.opened_at)}
          </p>
        )}
      </div>

      {detail.data.account.status === "locked" && (
        <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">
          <span className="flex items-center gap-1.5 font-medium">
            <Lock className="size-4" /> {tx("Restricted", "Đang hạn chế")}
          </span>
          {MOCK && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => unlock.mutate()}
              disabled={unlock.isPending}
            >
              {tx("Unlock", "Mở khoá")}
            </Button>
          )}
        </div>
      )}

      {detail.data.alerts.length > 0 && (
        <Section title={tx("Alerts", "Cảnh báo")} variant="plain">
          <div className="flex flex-wrap gap-2">
            {detail.data.alerts.map((alertId, i) => (
              <Link
                key={alertId}
                to="/network/alerts/$alertId"
                params={{ alertId }}
                className="rounded-full border px-2.5 py-0.5 font-mono text-xs hover:bg-accent"
              >
                {MOCK ? alertId : tx(`Alert ${i + 1}`, `Cảnh báo ${i + 1}`)}
              </Link>
            ))}
          </div>
        </Section>
      )}

      <Section
        title={tx("Recent money flow", "Dòng tiền gần đây")}
        variant="plain"
      >
        <div className="rounded-lg border p-1">
          <EgoGraph
            center={id}
            transactions={detail.data.transactions}
            names={detail.data.names ?? names.data ?? {}}
            onPick={(other) => navigate({ search: { open: other } })}
          />
        </div>
      </Section>

      <Section
        title={tx("Recent transactions", "Giao dịch gần đây")}
        variant="plain"
      >
        <ul className="flex flex-col divide-y border-y text-sm">
          {detail.data.transactions.slice(0, 20).map((txn) => {
            const inbound = txn.to === id
            const other = inbound ? txn.from : txn.to
            return (
              <li key={txn.id} className="flex items-center gap-3 py-2">
                <span className="w-24 shrink-0 text-xs tabular-nums text-muted-foreground">
                  {dateTime(txn.at)}
                </span>
                <span className="min-w-0 flex-1 truncate">
                  {inbound ? tx("from ", "từ ") : tx("to ", "cho ")}
                  {other
                    ? ((detail.data.names ?? names.data)?.[other]?.holder ??
                      other)
                    : tx("external bank", "ngân hàng khác")}
                  <span className="text-xs text-muted-foreground">
                    {" "}
                    · {CHANNEL[txn.channel]}
                  </span>
                </span>
                <span
                  className={cn(
                    "tabular-nums",
                    !inbound && "text-muted-foreground",
                  )}
                >
                  {inbound ? "+" : "−"}
                  {money(txn.amount, txn.currency)}
                </span>
              </li>
            )
          })}
        </ul>
      </Section>
    </div>
  )
}
