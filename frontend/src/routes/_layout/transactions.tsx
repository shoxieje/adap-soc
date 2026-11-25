import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowDown, ArrowUp } from "lucide-react"
import { useState } from "react"

import { getNames, getTransactions, type TransactionQuery } from "@/api/ekyc"
import type { Transaction } from "@/api/types"
import { CHANNEL } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { dateTime, vnd } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/transactions")({
  component: Transactions,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Giao dịch · Agentic KYC/AML" }] }),
})

const PAGE = 100
const MINIMUMS: [number, string][] = [
  [0, "Mọi số tiền"],
  [10_000_000, "Từ 10 triệu"],
  [50_000_000, "Từ 50 triệu"],
  [200_000_000, "Từ 200 triệu"],
]

function Transactions() {
  const [q, setQ] = useState("")
  const [flagged, setFlagged] = useState(false)
  const [channel, setChannel] = useState<Transaction["channel"] | "">("")
  const [min, setMin] = useState(0)
  const [sort, setSort] = useState<"at" | "amount">("at")
  const [dir, setDir] = useState<"asc" | "desc">("desc")
  const [limit, setLimit] = useState(PAGE)
  const query: TransactionQuery = {
    q,
    flagged: flagged || undefined,
    channel,
    min: min || undefined,
    sort,
    dir,
    limit,
  }
  const list = useQuery({
    queryKey: ["transactions", query],
    queryFn: () => getTransactions(query),
    placeholderData: keepPreviousData,
  })
  const names = useQuery({ queryKey: ["names"], queryFn: getNames })
  const who = (id: string | null) =>
    id ? (names.data?.[id]?.holder ?? id) : "Ngân hàng khác"

  const sortBy = (k: "at" | "amount") => {
    if (sort === k) setDir(dir === "asc" ? "desc" : "asc")
    else {
      setSort(k)
      setDir("desc")
    }
  }
  const arrow = (k: "at" | "amount") =>
    sort === k ? (
      dir === "asc" ? (
        <ArrowUp className="size-3" />
      ) : (
        <ArrowDown className="size-3" />
      )
    ) : null
  const chip = (active: boolean) =>
    cn(
      "rounded-md px-2.5 py-1",
      active
        ? "bg-accent font-medium"
        : "text-muted-foreground hover:text-foreground",
    )

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold tracking-tight">
          Giao dịch
        </h1>
        <Input
          placeholder="Tên, nội dung hoặc mã"
          value={q}
          onChange={(e) => {
            setQ(e.target.value)
            setLimit(PAGE)
          }}
          className="w-64"
        />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b pb-2 text-sm">
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            className={chip(channel === "")}
            onClick={() => setChannel("")}
          >
            Mọi kênh
          </button>
          {(Object.keys(CHANNEL) as Transaction["channel"][]).map((c) => (
            <button
              key={c}
              type="button"
              className={chip(channel === c)}
              onClick={() => setChannel(c)}
            >
              {CHANNEL[c]}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1">
          {MINIMUMS.map(([v, label]) => (
            <button
              key={v}
              type="button"
              className={chip(min === v)}
              onClick={() => setMin(v)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <Checkbox
            id="flagged"
            checked={flagged}
            onCheckedChange={(v) => setFlagged(v === true)}
          />
          <Label htmlFor="flagged" className="font-normal">
            Chỉ giao dịch trong cảnh báo
          </Label>
        </div>
        <span className="ml-auto text-xs text-muted-foreground tabular-nums">
          {list.data
            ? `${list.data.total.toLocaleString("vi-VN")} giao dịch`
            : ""}
        </span>
      </div>

      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead>
              <button
                type="button"
                onClick={() => sortBy("at")}
                className="inline-flex items-center gap-1 hover:text-foreground"
              >
                Thời gian {arrow("at")}
              </button>
            </TableHead>
            <TableHead>Từ</TableHead>
            <TableHead>Đến</TableHead>
            <TableHead>Kênh</TableHead>
            <TableHead>Nội dung</TableHead>
            <TableHead className="text-right">
              <button
                type="button"
                onClick={() => sortBy("amount")}
                className="inline-flex items-center gap-1 hover:text-foreground"
              >
                Số tiền {arrow("amount")}
              </button>
            </TableHead>
            <TableHead>Cảnh báo</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {list.data?.items.map((t) => (
            <TableRow key={t.id} className="hover:bg-transparent">
              <TableCell className="tabular-nums text-muted-foreground">
                {dateTime(t.at)}
              </TableCell>
              <TableCell>
                {t.from ? (
                  <Link
                    to="/accounts"
                    search={{ open: t.from }}
                    className="hover:underline"
                  >
                    {who(t.from)}
                  </Link>
                ) : (
                  who(null)
                )}
              </TableCell>
              <TableCell>
                {t.to ? (
                  <Link
                    to="/accounts"
                    search={{ open: t.to }}
                    className="hover:underline"
                  >
                    {who(t.to)}
                  </Link>
                ) : (
                  who(null)
                )}
              </TableCell>
              <TableCell className="text-muted-foreground">
                {CHANNEL[t.channel]}
              </TableCell>
              <TableCell className="max-w-48 truncate text-muted-foreground">
                {t.note}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {vnd(t.amount)}
              </TableCell>
              <TableCell>
                {t.alert && (
                  <Link
                    to="/dashboard/alerts/$alertId"
                    params={{ alertId: t.alert }}
                    className="inline-flex items-center gap-1.5 tabular-nums text-xs hover:underline"
                  >
                    <span className="size-2 rounded-full bg-outcome-red" />
                    {t.alert}
                  </Link>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {list.data && list.data.total > list.data.items.length && (
        <Button
          variant="outline"
          className="self-center"
          onClick={() => setLimit(limit + PAGE)}
        >
          Xem thêm
        </Button>
      )}
    </div>
  )
}
