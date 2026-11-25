import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { ArrowDown, ArrowUp, Lock, X } from "lucide-react"
import { useState } from "react"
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
import { EgoGraph } from "@/components/Staff/EgoGraph"
import { CHANNEL } from "@/components/Staff/labels"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { accountNumber, dateTime, money, vnd } from "@/lib/format"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/accounts")({
  component: Accounts,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ open: z.string().optional() }),
  head: () => ({ meta: [{ title: "Tài khoản · Agentic KYC/AML" }] }),
})

const STATUS: [NonNullable<AccountQuery["status"]>, string][] = [
  ["all", "Tất cả"],
  ["alert", "Có cảnh báo"],
  ["locked", "Hạn chế"],
  ["active", "Đang hoạt động"],
]

const PAGE = 50

type SortKey = "holder" | "balance" | "txn_count" | "max_score" | "opened_at"

function Accounts() {
  const { open } = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })
  const [q, setQ] = useState("")
  const [status, setStatus] =
    useState<NonNullable<AccountQuery["status"]>>("all")
  const [sort, setSort] = useState<SortKey>("max_score")
  const [dir, setDir] = useState<"asc" | "desc">("desc")
  const [offset, setOffset] = useState(0)
  const list = useQuery({
    queryKey: ["accounts", q, status, sort, dir, offset],
    queryFn: () => getAccounts({ q, status, sort, dir, offset, limit: PAGE }),
    placeholderData: keepPreviousData,
    refetchInterval: 5000, // a replayed day restricts accounts while the page is open
  })
  const total = list.data?.total ?? 0

  const sortBy = (k: SortKey) => {
    setOffset(0)
    if (sort === k) setDir(dir === "asc" ? "desc" : "asc")
    else {
      setSort(k)
      setDir(k === "holder" ? "asc" : "desc")
    }
  }
  const head = (k: SortKey, children: string, right = false) =>
    // The real API sorts by holder, score and opening date only.
    !MOCK && (k === "balance" || k === "txn_count") ? (
      <TableHead className={cn(right && "text-right")}>{children}</TableHead>
    ) : (
      <TableHead className={cn(right && "text-right")}>
        <button
          type="button"
          onClick={() => sortBy(k)}
          className={cn(
            "inline-flex items-center gap-1 hover:text-foreground",
            sort === k && "text-foreground",
          )}
        >
          {children}
          {sort === k &&
            (dir === "asc" ? (
              <ArrowUp className="size-3" />
            ) : (
              <ArrowDown className="size-3" />
            ))}
        </button>
      </TableHead>
    )

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold tracking-tight">
          Tài khoản
        </h1>
        <Input
          placeholder="Tên hoặc số tài khoản"
          value={q}
          onChange={(e) => {
            setQ(e.target.value)
            setOffset(0)
          }}
          className="w-64"
        />
      </div>
      <div className="flex flex-wrap gap-1 border-b pb-2 text-sm">
        {STATUS.map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => {
              setStatus(k)
              setOffset(0)
            }}
            className={cn(
              "rounded-md px-2.5 py-1",
              status === k
                ? "bg-accent font-medium"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
        <span className="ml-auto self-center text-xs text-muted-foreground tabular-nums">
          {list.data ? `${total.toLocaleString("vi-VN")} tài khoản` : ""}
        </span>
      </div>

      <div className={cn("grid gap-8", open && "xl:grid-cols-[1fr_480px]")}>
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {head("holder", "Chủ tài khoản")}
              <TableHead>Số tài khoản</TableHead>
              {MOCK && head("balance", "Số dư", true)}
              {head("txn_count", "Giao dịch", true)}
              {head("max_score", "Điểm cao nhất", true)}
              <TableHead>Trạng thái</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.data?.items.map((a) => (
              <TableRow
                key={a.id}
                className={cn("cursor-pointer", open === a.id && "bg-accent")}
                onClick={() => navigate({ search: { open: a.id } })}
              >
                <TableCell className="font-medium">{a.holder}</TableCell>
                <TableCell className="tabular-nums text-muted-foreground">
                  {accountNumber(a.number)}
                </TableCell>
                {MOCK && (
                  <TableCell className="text-right tabular-nums">
                    {vnd(a.balance ?? 0)}
                  </TableCell>
                )}
                <TableCell className="text-right tabular-nums text-muted-foreground">
                  {a.txn_count}
                </TableCell>
                <TableCell className="text-right">
                  {a.max_score !== null ? (
                    <ScoreDot score={a.max_score} />
                  ) : (
                    "–"
                  )}
                </TableCell>
                <TableCell>
                  <StatusText a={a} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
          {total > PAGE && (
            <TableCaption>
              <span className="inline-flex items-center gap-3">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - PAGE))}
                >
                  Trước
                </Button>
                <span className="tabular-nums">
                  {(offset + 1).toLocaleString("vi-VN")}–
                  {Math.min(offset + PAGE, total).toLocaleString("vi-VN")}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={offset + PAGE >= total}
                  onClick={() => setOffset(offset + PAGE)}
                >
                  Sau
                </Button>
              </span>
            </TableCaption>
          )}
        </Table>
        {open && (
          <AccountPanel id={open} onClose={() => navigate({ search: {} })} />
        )}
      </div>
    </div>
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

function AccountPanel({ id, onClose }: { id: string; onClose: () => void }) {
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

  return (
    <aside className="flex flex-col gap-6 xl:sticky xl:top-20 xl:max-h-[calc(100svh-6rem)] xl:overflow-y-auto">
      {!detail.data ? (
        <Skeleton className="h-80" />
      ) : (
        <>
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <h2 className="text-lg font-semibold">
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
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Đóng"
              onClick={onClose}
            >
              <X />
            </Button>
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
        </>
      )}
    </aside>
  )
}
