import { useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useEffect, useMemo, useRef } from "react"

import { getNames, getTransactions } from "@/api/ekyc"
import type { Transaction } from "@/api/types"
import {
  type Column,
  localSource,
  StaffTable,
} from "@/components/Data/StaffTable"
import { CHANNEL } from "@/components/Staff/labels"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { dateTime, money } from "@/lib/format"
import { t, tx as txStatic, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/transactions")({
  component: Transactions,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.transactions")} · Adap SOC` }] }),
})

type TxnRow = Transaction & {
  alert: string | null
  from_name: string
  to_name: string
}

const stop = (e: React.MouseEvent) => e.stopPropagation()

function TransactionPanel({ txn }: { txn: TxnRow }) {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold tabular-nums">
          {money(txn.amount, txn.currency)}
        </h2>
        <p className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-muted-foreground">
          <span className="font-mono text-xs">{txn.id}</span>
          <span>{dateTime(txn.at)}</span>
          <span>{CHANNEL[txn.channel]}</span>
        </p>
      </div>

      <Section
        title={tx("Transaction details", "Chi tiết giao dịch")}
        variant="plain"
      >
        <dl className="grid grid-cols-[7.5rem_1fr] gap-x-6 gap-y-2.5 border-y py-3 text-sm">
          <dt className="text-muted-foreground">{tx("From", "Từ")}</dt>
          <dd>
            {txn.from ? (
              <Link
                to="/accounts"
                search={{ open: txn.from }}
                className="font-medium hover:underline"
              >
                {txn.from_name}
              </Link>
            ) : (
              txn.from_name
            )}
          </dd>
          <dt className="text-muted-foreground">{tx("To", "Đến")}</dt>
          <dd>
            {txn.to ? (
              <Link
                to="/accounts"
                search={{ open: txn.to }}
                className="font-medium hover:underline"
              >
                {txn.to_name}
              </Link>
            ) : (
              txn.to_name
            )}
          </dd>
          <dt className="text-muted-foreground">{tx("Channel", "Kênh")}</dt>
          <dd>{CHANNEL[txn.channel]}</dd>
          <dt className="text-muted-foreground">{tx("Memo", "Nội dung")}</dt>
          <dd>{txn.note || "—"}</dd>
        </dl>
      </Section>

      {txn.alert && (
        <Section
          title={tx("Related alert", "Cảnh báo liên quan")}
          variant="plain"
        >
          <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2.5 text-sm">
            <span className="inline-flex items-center gap-2 font-medium tabular-nums">
              <span className="size-2 rounded-full bg-outcome-red" />
              {txn.alert}
            </span>
            <Button size="sm" variant="outline" asChild>
              <Link
                to="/network/alerts/$alertId"
                params={{ alertId: txn.alert }}
              >
                {tx("Open alert", "Mở cảnh báo")}
              </Link>
            </Button>
          </div>
        </Section>
      )}
    </div>
  )
}

function Transactions() {
  const { tx, t, locale } = useI18n()
  const queryClient = useQueryClient()
  const prevLocale = useRef(locale)
  useEffect(() => {
    if (prevLocale.current !== locale) {
      prevLocale.current = locale
      void queryClient.invalidateQueries({ queryKey: ["view", "transactions"] })
    }
  }, [locale, queryClient])

  const txnSource = useMemo(
    () =>
      localSource<TxnRow>(
        async () => {
          const [page, names] = await Promise.all([
            getTransactions({ limit: 5000 }),
            getNames(),
          ])
          const who = (id: string | null) =>
            id
              ? (names[id]?.holder ?? id)
              : txStatic("External bank", "Ngân hàng khác", locale)
          return page.items.map((txn) => ({
            ...txn,
            from_name: who(txn.from),
            to_name: who(txn.to),
          }))
        },
        {
          text: (txn) =>
            `${txn.id} ${txn.from_name} ${txn.to_name} ${txn.note}`,
          facets: [
            {
              id: "channel",
              label: txStatic("Channel", "Kênh", locale),
              value: (txn) => txn.channel,
              labelOf: (v) => CHANNEL[v as Transaction["channel"]] ?? v,
            },
            {
              id: "flagged",
              label: txStatic("Flagged", "Có cảnh báo", locale),
              value: (txn) => (txn.alert ? "yes" : "no"),
              labelOf: (v) =>
                v === "yes"
                  ? txStatic("Has alert", "Có cảnh báo", locale)
                  : txStatic("Normal", "Bình thường", locale),
            },
          ],
          sort: {
            at: (txn) => txn.at,
            amount: (txn) => txn.amount,
          },
        },
      ),
    [locale],
  )

  const columns: Column<TxnRow>[] = [
    {
      id: "at",
      label: tx("Time", "Thời gian"),
      sortable: true,
      className: "whitespace-nowrap tabular-nums text-muted-foreground",
      cell: (txn) => dateTime(txn.at),
    },
    {
      id: "from",
      label: tx("From", "Từ"),
      cell: (txn) =>
        txn.from ? (
          <Link
            to="/accounts"
            search={{ open: txn.from }}
            onClick={stop}
            className="hover:underline"
          >
            {txn.from_name}
          </Link>
        ) : (
          txn.from_name
        ),
    },
    {
      id: "to",
      label: tx("To", "Đến"),
      cell: (txn) =>
        txn.to ? (
          <Link
            to="/accounts"
            search={{ open: txn.to }}
            onClick={stop}
            className="hover:underline"
          >
            {txn.to_name}
          </Link>
        ) : (
          txn.to_name
        ),
    },
    {
      id: "channel",
      label: tx("Channel", "Kênh"),
      className: "text-muted-foreground whitespace-nowrap",
      cell: (txn) => CHANNEL[txn.channel],
    },
    {
      id: "note",
      label: tx("Memo", "Nội dung"),
      className: "max-w-48 truncate text-muted-foreground",
      cell: (txn) => txn.note || "—",
    },
    {
      id: "amount",
      label: tx("Amount", "Số tiền"),
      sortable: true,
      align: "right",
      cell: (txn) => money(txn.amount, txn.currency),
    },
    {
      id: "alert",
      label: tx("Alert", "Cảnh báo"),
      cell: (txn) =>
        txn.alert ? (
          <Link
            to="/network/alerts/$alertId"
            params={{ alertId: txn.alert }}
            onClick={stop}
            className="inline-flex items-center gap-1.5 font-mono text-xs hover:underline"
          >
            <span className="size-2 rounded-full bg-outcome-red" />
            {txn.alert}
          </Link>
        ) : (
          <span className="text-muted-foreground">—</span>
        ),
    },
  ]

  const filters = [tx("Channel", "Kênh"), tx("Flagged", "Có cảnh báo")]

  return (
    <StaffTable
      id="transactions"
      title={t("nav.transactions")}
      columns={columns}
      source={txnSource}
      rowId={(txn) => txn.id}
      initialSort={{ id: "at", desc: true }}
      searchHint={tx(
        "Search by name, memo, or transaction ID",
        "Tìm theo tên, nội dung hoặc mã giao dịch",
      )}
      filterLabels={filters}
      detail={(row) => <TransactionPanel key={row.id} txn={row} />}
    />
  )
}
