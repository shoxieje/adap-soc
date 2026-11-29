import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  createFileRoute,
  Link,
  Navigate,
  useNavigate,
} from "@tanstack/react-router"
import {
  ArrowDownLeft,
  ArrowLeftRight,
  ArrowUpRight,
  CircleCheck,
  Clock,
  Lock,
  PartyPopper,
  Phone,
} from "lucide-react"
import type { ReactNode } from "react"

import {
  getMyAccount,
  getMyApplication,
  getMyTransactions,
  restartApplication,
} from "@/api/ekyc"
import type { Account, MyTransaction } from "@/api/types"
import { TransferDialog } from "@/components/Home/TransferDialog"
import { AutoplayBar } from "@/components/Onboarding/AutoplayBar"
import { SamplePicker } from "@/components/Onboarding/SamplePicker"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { accountNumber, day, money, time, vnd } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/home")({
  component: Home,
  beforeLoad: requireApp("applicant"),
  head: () => ({ meta: [{ title: "Tài khoản · Agentic KYC/AML" }] }),
})

// An account opened this recently is greeted as new: the screen right after onboarding.
const NEW_ACCOUNT_MS = 60 * 60 * 1000

// Placeholder contact details until the bank's own are known.
const HOTLINE = "1900 1234"
const SUPPORT_EMAIL = "hotro@example.com"

function Home() {
  const app = useQuery({
    queryKey: ["myApplication"],
    queryFn: getMyApplication,
  })
  // A customer with an account (approved here, or a bank customer from before) sees it.
  const account = useQuery({ queryKey: ["myAccount"], queryFn: getMyAccount })

  if (account.data) return <Verified />
  if (app.isPending || account.isPending)
    return (
      <Column>
        <Skeleton className="h-40" />
      </Column>
    )

  const a = app.data
  // Sent and still being checked: the onboarding page waits for the outcome.
  if (a?.status === "checking") return <Navigate to="/onboarding" replace />
  if (!a || a.status === "collecting")
    return <NotStarted resume={!!a?.captured.front} />
  if (a.status === "in_review")
    return (
      <Column>
        <State
          icon={
            <Clock className="size-8 text-muted-foreground" strokeWidth={1.5} />
          }
          title="Hồ sơ đang được xem xét"
          lede="Nhân viên của chúng tôi sẽ kiểm tra, thường trong một ngày làm việc. Kết quả sẽ hiện ở đây và gửi qua email."
        />
        <AutoplayBar outcome />
      </Column>
    )
  if (a.status === "rejected") return <Rejected message={a.message} />
  return <Verified />
}

function Column({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-8 py-6">
      {children}
    </div>
  )
}

function State({
  icon,
  title,
  lede,
}: {
  icon: ReactNode
  title: string
  lede: string
}) {
  return (
    <div className="flex flex-col gap-4">
      {icon}
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="text-pretty text-muted-foreground">{lede}</p>
    </div>
  )
}

function NotStarted({ resume }: { resume: boolean }) {
  return (
    <Column>
      <State
        icon={null}
        title="Xác minh danh tính"
        lede="Chụp hai mặt căn cước và quay khuôn mặt. Khoảng hai phút, xong là mở được tài khoản."
      />
      <Button size="lg" asChild>
        <Link to="/onboarding">{resume ? "Tiếp tục" : "Bắt đầu"}</Link>
      </Button>
      <SamplePicker />
    </Column>
  )
}

function Contact() {
  return (
    <div className="flex flex-col gap-1 rounded-md border px-4 py-3 text-sm">
      <a
        href={`tel:${HOTLINE.replace(/\s/g, "")}`}
        className="flex items-center gap-2 font-medium"
      >
        <Phone className="size-4" /> {HOTLINE}
      </a>
      <a
        href={`mailto:${SUPPORT_EMAIL}`}
        className="text-muted-foreground hover:text-foreground"
      >
        {SUPPORT_EMAIL}
      </a>
    </div>
  )
}

// Generic on purpose: never which check failed (FR-6, anti-probing).
function Rejected({ message }: { message: string | null }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const restart = useMutation({
    mutationFn: restartApplication,
    onSuccess: (a) => {
      queryClient.setQueryData(["myApplication"], a)
      navigate({ to: "/onboarding" })
    },
  })
  return (
    <Column>
      <State
        icon={null}
        title="Chưa xác minh được"
        lede={
          message ??
          "Chúng tôi chưa xác minh được danh tính của bạn. Liên hệ để được hỗ trợ."
        }
      />
      <Contact />
      <Button
        variant="outline"
        className="self-start"
        onClick={() => restart.mutate()}
        disabled={restart.isPending}
      >
        Làm lại hồ sơ
      </Button>
      <AutoplayBar outcome />
    </Column>
  )
}

function Verified() {
  const account = useQuery({ queryKey: ["myAccount"], queryFn: getMyAccount })
  const txns = useQuery({
    queryKey: ["myTransactions"],
    queryFn: getMyTransactions,
  })

  if (account.isPending)
    return (
      <Column>
        <Skeleton className="h-40" />
      </Column>
    )
  if (!account.data)
    return (
      <Column>
        <State
          icon={
            <CircleCheck
              className="size-8 text-muted-foreground"
              strokeWidth={1.5}
            />
          }
          title="Đã xác minh danh tính"
          lede="Tài khoản của bạn đang được mở."
        />
        <AutoplayBar outcome />
      </Column>
    )
  const acc = account.data
  const locked = acc.status === "locked"
  const opened = Date.parse(acc.opened_at)
  const isNew = Date.now() - opened < NEW_ACCOUNT_MS

  return (
    <Column>
      {isNew && !locked && (
        <div className="flex flex-col gap-1 rounded-md bg-muted px-4 py-4">
          <p className="flex items-center gap-2 font-medium">
            <PartyPopper className="size-4" /> Chào mừng bạn đến với ngân hàng
          </p>
          <p className="text-sm text-muted-foreground">
            Đã xác minh danh tính. Tài khoản thanh toán của bạn đã mở và dùng
            được ngay.
          </p>
        </div>
      )}
      {locked && (
        <div className="flex flex-col gap-3 rounded-md border border-foreground px-4 py-4">
          <p className="flex items-center gap-2 font-medium">
            <Lock className="size-4" /> Tài khoản tạm thời bị hạn chế
          </p>
          <p className="text-sm text-muted-foreground">
            Bạn chưa chuyển tiền được. Gọi cho chúng tôi để được hỗ trợ.
          </p>
          <Contact />
        </div>
      )}
      <AccountCard acc={acc} />
      <TransactionList items={txns.data} />
      <AutoplayBar outcome />
    </Column>
  )
}

function AccountCard({ acc }: { acc: Account }) {
  const locked = acc.status === "locked"
  return (
    <section className="flex flex-col gap-6 rounded-md border p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-0.5">
          <span className="text-sm text-muted-foreground">
            Tài khoản thanh toán
          </span>
          <span className="text-sm tabular-nums">
            {accountNumber(acc.number)}
          </span>
        </div>
        <span className="text-sm text-muted-foreground">{acc.holder}</span>
      </div>
      {acc.balance !== undefined && (
        <>
          <div className="flex flex-col gap-0.5">
            <span className="text-sm text-muted-foreground">Số dư</span>
            <span
              className={cn(
                "text-3xl font-semibold tabular-nums",
                locked && "text-muted-foreground",
              )}
            >
              {vnd(acc.balance)}
            </span>
          </div>
          <TransferDialog balance={acc.balance} disabled={locked} />
        </>
      )}
    </section>
  )
}

function TransactionList({ items }: { items: MyTransaction[] | undefined }) {
  if (!items) return <Skeleton className="h-60" />
  if (items.length === 0)
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        Chưa có giao dịch.
      </p>
    )

  const groups: { day: string; items: MyTransaction[] }[] = []
  for (const t of items) {
    const d = day(t.at)
    let last = groups[groups.length - 1]
    if (last?.day !== d) {
      last = { day: d, items: [] }
      groups.push(last)
    }
    last.items.push(t)
  }

  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-base font-semibold">Giao dịch</h2>
      {groups.map((g) => (
        <div key={g.day} className="flex flex-col">
          <p className="pb-1 text-xs text-muted-foreground first-letter:uppercase">
            {g.day}
          </p>
          <ul className="divide-y border-y">
            {g.items.map((t) => (
              <li key={t.id} className="flex items-center gap-3 py-3">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-full border">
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
                    {t.direction === "self" ? "Tự chuyển" : t.counterparty}
                  </span>
                  <span className="truncate text-xs text-muted-foreground">
                    {time(t.at)}
                    {t.note && ` · ${t.note}`}
                  </span>
                </span>
                <span
                  className={cn(
                    "text-sm font-medium tabular-nums",
                    t.direction !== "in" && "text-muted-foreground",
                  )}
                >
                  {t.direction === "in"
                    ? "+"
                    : t.direction === "out"
                      ? "−"
                      : ""}
                  {money(t.amount, t.currency)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  )
}
