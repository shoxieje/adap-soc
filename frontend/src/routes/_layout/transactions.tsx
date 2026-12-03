import { createFileRoute, Link } from "@tanstack/react-router"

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
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/transactions")({
  component: Transactions,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Giao dịch · Agentic KYC/AML" }] }),
})

type TxnRow = Transaction & {
  alert: string | null
  from_name: string
  to_name: string
}

const txnSource = localSource<TxnRow>(
  async () => {
    const [page, names] = await Promise.all([
      getTransactions({ limit: 5000 }),
      getNames(),
    ])
    const who = (id: string | null) =>
      id ? (names[id]?.holder ?? id) : "Ngân hàng khác"
    return page.items.map((t) => ({
      ...t,
      from_name: who(t.from),
      to_name: who(t.to),
    }))
  },
  {
    text: (t) => `${t.id} ${t.from_name} ${t.to_name} ${t.note}`,
    facets: [
      {
        id: "channel",
        label: "Kênh",
        value: (t) => t.channel,
        labelOf: (v) => CHANNEL[v as Transaction["channel"]] ?? v,
      },
      {
        id: "flagged",
        label: "Có cảnh báo",
        value: (t) => (t.alert ? "yes" : "no"),
        labelOf: (v) => (v === "yes" ? "Có cảnh báo" : "Bình thường"),
      },
    ],
    sort: {
      at: (t) => t.at,
      amount: (t) => t.amount,
    },
  },
)

const stop = (e: React.MouseEvent) => e.stopPropagation()

const COLUMNS: Column<TxnRow>[] = [
  {
    id: "at",
    label: "Thời gian",
    sortable: true,
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (t) => dateTime(t.at),
  },
  {
    id: "from",
    label: "Từ",
    cell: (t) =>
      t.from ? (
        <Link
          to="/accounts"
          search={{ open: t.from }}
          onClick={stop}
          className="hover:underline"
        >
          {t.from_name}
        </Link>
      ) : (
        t.from_name
      ),
  },
  {
    id: "to",
    label: "Đến",
    cell: (t) =>
      t.to ? (
        <Link
          to="/accounts"
          search={{ open: t.to }}
          onClick={stop}
          className="hover:underline"
        >
          {t.to_name}
        </Link>
      ) : (
        t.to_name
      ),
  },
  {
    id: "channel",
    label: "Kênh",
    className: "text-muted-foreground whitespace-nowrap",
    cell: (t) => CHANNEL[t.channel],
  },
  {
    id: "note",
    label: "Nội dung",
    className: "max-w-48 truncate text-muted-foreground",
    cell: (t) => t.note || "—",
  },
  {
    id: "amount",
    label: "Số tiền",
    sortable: true,
    align: "right",
    cell: (t) => money(t.amount, t.currency),
  },
  {
    id: "alert",
    label: "Cảnh báo",
    cell: (t) =>
      t.alert ? (
        <Link
          to="/network/alerts/$alertId"
          params={{ alertId: t.alert }}
          onClick={stop}
          className="inline-flex items-center gap-1.5 font-mono text-xs hover:underline"
        >
          <span className="size-2 rounded-full bg-outcome-red" />
          {t.alert}
        </Link>
      ) : (
        <span className="text-muted-foreground">—</span>
      ),
  },
]

function TransactionPanel({ txn }: { txn: TxnRow }) {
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

      <Section title="Chi tiết giao dịch" variant="plain">
        <dl className="grid grid-cols-[7.5rem_1fr] gap-x-6 gap-y-2.5 border-y py-3 text-sm">
          <dt className="text-muted-foreground">Từ</dt>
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
          <dt className="text-muted-foreground">Đến</dt>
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
          <dt className="text-muted-foreground">Kênh</dt>
          <dd>{CHANNEL[txn.channel]}</dd>
          <dt className="text-muted-foreground">Nội dung</dt>
          <dd>{txn.note || "—"}</dd>
        </dl>
      </Section>

      {txn.alert && (
        <Section title="Cảnh báo liên quan" variant="plain">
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
                Mở cảnh báo
              </Link>
            </Button>
          </div>
        </Section>
      )}
    </div>
  )
}

const FACET_PLACEHOLDERS = [
  { label: "Kênh", rows: 4 },
  { label: "Có cảnh báo", rows: 2 },
]

function Transactions() {
  return (
    <StaffTable
      id="transactions"
      title="Giao dịch"
      columns={COLUMNS}
      source={txnSource}
      rowId={(t) => t.id}
      initialSort={{ id: "at", desc: true }}
      searchHint="Tìm theo tên, nội dung hoặc mã giao dịch"
      facetPlaceholders={FACET_PLACEHOLDERS}
      detail={(row) => <TransactionPanel key={row.id} txn={row} />}
    />
  )
}
