import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import {
  ArrowDownToLine,
  ArrowUpRight,
  Check,
  CircleCheck,
  Copy,
  Eye,
  EyeOff,
  Headset,
  House,
  Lock,
  Phone,
  ReceiptText,
} from "lucide-react"
import { type ReactNode, useEffect, useState } from "react"

import { getMyTransactions } from "@/api/ekyc"
import type { Account, MyTransaction } from "@/api/types"
import { AutoplayBar } from "@/components/Onboarding/AutoplayBar"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { accountNumber, vnd } from "@/lib/format"
import { cn } from "@/lib/utils"
import { AppHeader } from "./Screen"
import { Sheet } from "./Sheet"
import { ContactList, HOTLINE, HOTLINE_HREF } from "./Support"
import { TransactionList } from "./Transactions"
import { TransferFlow } from "./TransferFlow"

export type Tab = "home" | "history" | "support"

// An account opened this recently is greeted as new: the screen right after onboarding.
const NEW_ACCOUNT_MS = 60 * 60 * 1000
const RECENT = 5

type Layer = "transfer" | "receive"

/** The customer's bank: home (balance, actions, recent activity), history and support, one
 * tab bar under them. A layer (transfer, receive) leaves the screen under it inert. */
export function Bank({ account, tab }: { account: Account; tab: Tab }) {
  const txns = useQuery({
    queryKey: ["myTransactions"],
    queryFn: getMyTransactions,
    staleTime: 5000,
  })
  const [layer, setLayer] = useState<Layer | null>(null)
  const close = () => setLayer(null)
  return (
    <>
      <div
        inert={layer !== null}
        className="flex min-h-(--screen-h) flex-col bg-background pb-[calc(var(--safe-bottom)+4rem)]"
      >
        {tab === "home" && (
          <HomeTab
            acc={account}
            txns={txns.isError ? [] : txns.data}
            open={setLayer}
          />
        )}
        {tab === "history" && (
          <HistoryTab txns={txns.isError ? [] : txns.data} />
        )}
        {tab === "support" && (
          <>
            <AppHeader title="Hỗ trợ" />
            <main className="px-5 pt-2">
              <ContactList />
            </main>
          </>
        )}
        <TabBar tab={tab} />
      </div>
      {layer === "transfer" && account.balance !== undefined && (
        <TransferFlow
          balance={account.balance}
          from={account.number}
          onClose={close}
        />
      )}
      {layer === "receive" && <Receive acc={account} onClose={close} />}
      <AutoplayBar outcome />
    </>
  )
}

function HomeTab({
  acc,
  txns,
  open,
}: {
  acc: Account
  txns: MyTransaction[] | undefined
  open: (layer: Layer) => void
}) {
  const locked = acc.status === "locked"
  const isNew = Date.now() - Date.parse(acc.opened_at) < NEW_ACCOUNT_MS

  return (
    <>
      <AppHeader />
      <main className="flex flex-col gap-6 px-5 pt-2">
        {isNew && !locked && (
          <Notice
            tone="good"
            icon={<CircleCheck className="size-5" />}
            title="Chào mừng bạn đến với ngân hàng"
          >
            Đã xác minh danh tính. Tài khoản của bạn đã mở và dùng được ngay.
          </Notice>
        )}
        {locked && (
          <Notice
            tone="bad"
            icon={<Lock className="size-5" />}
            title="Tài khoản tạm thời bị hạn chế"
          >
            <span>
              Bạn chưa chuyển tiền được. Gọi cho chúng tôi để được hỗ trợ.
            </span>
            <Button variant="outline" size="sm" className="self-start" asChild>
              <a href={HOTLINE_HREF}>
                <Phone /> {HOTLINE}
              </a>
            </Button>
          </Notice>
        )}
        <AccountCard acc={acc} />
        <nav aria-label="Thao tác" className="grid grid-cols-2 gap-3">
          {acc.balance !== undefined && (
            <Button
              size="lg"
              disabled={locked}
              onClick={() => open("transfer")}
            >
              <ArrowUpRight /> Chuyển tiền
            </Button>
          )}
          <Button
            size="lg"
            variant="outline"
            className={cn(acc.balance === undefined && "col-span-2")}
            onClick={() => open("receive")}
          >
            <ArrowDownToLine /> Nhận tiền
          </Button>
        </nav>
        <section className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between">
            <h2 className="font-medium">Giao dịch gần đây</h2>
            {txns && txns.length > RECENT && (
              <Link
                to="/home"
                search={{ tab: "history" }}
                className="text-sm text-primary"
              >
                Xem tất cả
              </Link>
            )}
          </div>
          <TransactionList items={txns?.slice(0, RECENT)} />
        </section>
      </main>
    </>
  )
}

/** What a payer needs: the holder's name and the number, with copy. */
function Receive({ acc, onClose }: { acc: Account; onClose: () => void }) {
  return (
    <Sheet
      variant="sheet"
      title="Nhận tiền"
      onBack={onClose}
      footer={
        <Button size="lg" onClick={onClose}>
          Xong
        </Button>
      }
    >
      <dl className="flex flex-col divide-y border-y">
        <div className="flex flex-col gap-0.5 py-3">
          <dt className="text-xs text-muted-foreground">Chủ tài khoản</dt>
          <dd className="font-medium">{acc.holder}</dd>
        </div>
        <div className="flex items-center justify-between gap-3 py-3">
          <div className="flex flex-col gap-0.5">
            <dt className="text-xs text-muted-foreground">Số tài khoản</dt>
            <dd className="text-lg font-medium tabular-nums">
              {accountNumber(acc.number)}
            </dd>
          </div>
          <CopyNumber number={acc.number} labelled />
        </div>
      </dl>
    </Sheet>
  )
}

/** The account: name, balance (hidden on request), number with copy. */
function AccountCard({ acc }: { acc: Account }) {
  const [hidden, setHidden] = useState(false)
  const locked = acc.status === "locked"
  return (
    <section
      aria-label="Tài khoản thanh toán"
      className="flex flex-col gap-5 rounded-lg bg-linear-to-br from-crimson-600 to-crimson-800 p-5 text-primary-foreground"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm text-white/80">Tài khoản thanh toán</span>
        {locked && (
          <span className="flex items-center gap-1 rounded-full bg-white/15 px-2 py-0.5 text-xs">
            <Lock className="size-3" /> Tạm khoá
          </span>
        )}
      </div>
      {acc.balance !== undefined && (
        <div className="flex items-center gap-2">
          <span className="text-3xl font-semibold tabular-nums">
            {hidden ? "••••••• ₫" : vnd(acc.balance)}
          </span>
          <button
            type="button"
            aria-label={hidden ? "Hiện số dư" : "Ẩn số dư"}
            title={hidden ? "Hiện số dư" : "Ẩn số dư"}
            onClick={() => setHidden(!hidden)}
            className="flex size-8 items-center justify-center rounded-full text-white/80 hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white"
          >
            {hidden ? (
              <Eye className="size-5" />
            ) : (
              <EyeOff className="size-5" />
            )}
          </button>
        </div>
      )}
      <div className="flex items-end justify-between gap-3">
        <div className="flex items-center gap-1">
          <span
            className={cn(
              "tabular-nums",
              acc.balance === undefined ? "text-2xl font-semibold" : "text-sm",
            )}
          >
            {accountNumber(acc.number)}
          </span>
          <CopyNumber number={acc.number} />
        </div>
        <span className="truncate text-xs text-white/80 uppercase">
          {acc.holder}
        </span>
      </div>
    </section>
  )
}

/** Copies the account number; the icon turns to a tick for a moment. */
function CopyNumber({
  number,
  labelled = false,
}: {
  number: string
  labelled?: boolean
}) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(timer)
  }, [copied])
  const copy = () =>
    navigator.clipboard.writeText(number).then(() => setCopied(true))
  const icon = copied ? (
    <Check className="size-4" />
  ) : (
    <Copy className="size-4" />
  )

  if (labelled)
    return (
      <Button variant="outline" size="sm" onClick={copy}>
        {icon} {copied ? "Đã sao chép" : "Sao chép"}
      </Button>
    )
  return (
    <button
      type="button"
      aria-label="Sao chép số tài khoản"
      title={copied ? "Đã sao chép" : "Sao chép số tài khoản"}
      onClick={copy}
      className="flex size-7 items-center justify-center rounded-full text-white/80 hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white"
    >
      {icon}
    </button>
  )
}

function Notice({
  tone,
  icon,
  title,
  children,
}: {
  tone: "good" | "bad"
  icon: ReactNode
  title: string
  children: ReactNode
}) {
  return (
    <div
      className={cn(
        "flex gap-3 rounded-lg px-4 py-3",
        tone === "good" ? "bg-outcome-green-bg" : "bg-outcome-red-bg",
      )}
    >
      <span
        className={cn(
          "mt-0.5 shrink-0",
          tone === "good" ? "text-outcome-green" : "text-outcome-red",
        )}
      >
        {icon}
      </span>
      <div className="flex min-w-0 flex-col gap-2 text-sm">
        <p className="font-medium">{title}</p>
        <div className="flex flex-col gap-3 text-muted-foreground">
          {children}
        </div>
      </div>
    </div>
  )
}

function HistoryTab({ txns }: { txns: MyTransaction[] | undefined }) {
  const [show, setShow] = useState<"all" | "in" | "out">("all")
  const items = txns?.filter((t) => show === "all" || t.direction === show)
  return (
    <>
      <AppHeader title="Lịch sử giao dịch" />
      <main className="flex flex-col gap-4 px-5 pt-1">
        <fieldset aria-label="Lọc" className="flex gap-2">
          {(
            [
              ["all", "Tất cả"],
              ["in", "Tiền vào"],
              ["out", "Tiền ra"],
            ] as const
          ).map(([v, label]) => (
            <button
              key={v}
              type="button"
              aria-pressed={show === v}
              onClick={() => setShow(v)}
              className={cn(
                "h-8 rounded-full border px-3 text-sm transition-colors",
                show === v
                  ? "border-foreground bg-foreground text-background"
                  : "hover:bg-muted",
              )}
            >
              {label}
            </button>
          ))}
        </fieldset>
        <TransactionList items={items} />
      </main>
    </>
  )
}

const TABS: { tab: Tab; label: string; icon: ReactNode }[] = [
  { tab: "home", label: "Trang chủ", icon: <House /> },
  { tab: "history", label: "Lịch sử", icon: <ReceiptText /> },
  { tab: "support", label: "Hỗ trợ", icon: <Headset /> },
]

function TabBar({ tab }: { tab: Tab }) {
  return (
    <nav
      aria-label="Điều hướng"
      className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/95 pb-(--safe-bottom) backdrop-blur"
    >
      <div className="grid h-16 grid-cols-3">
        {TABS.map((t) => (
          <Link
            key={t.tab}
            to="/home"
            search={t.tab === "home" ? {} : { tab: t.tab }}
            aria-current={t.tab === tab ? "page" : undefined}
            className={cn(
              "flex flex-col items-center justify-center gap-1 text-xs [&_svg]:size-5",
              t.tab === tab
                ? "text-primary"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {t.icon}
            {t.label}
          </Link>
        ))}
      </div>
    </nav>
  )
}

/** While the account is asked for: the shapes of the home tab. */
export function BankSkeleton() {
  return (
    <div className="flex flex-col gap-6 px-5 pt-[calc(var(--safe-top)+5rem)]">
      <Skeleton className="h-40" />
      <Skeleton className="h-16" />
      <Skeleton className="h-60" />
    </div>
  )
}
