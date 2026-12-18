import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  createFileRoute,
  Link,
  Navigate,
  useNavigate,
} from "@tanstack/react-router"
import { Check, CircleAlert, CircleCheck, Clock, IdCard } from "lucide-react"
import { z } from "zod"

import { getMyAccount, getMyApplication, restartApplication } from "@/api/ekyc"
import type { MyApplication } from "@/api/types"
import { Bank, BankSkeleton } from "@/components/Home/Bank"
import { Screen, StateHead } from "@/components/Home/Screen"
import { ContactList } from "@/components/Home/Support"
import { AutoplayBar } from "@/components/Onboarding/AutoplayBar"
import { SamplePicker } from "@/components/Onboarding/SamplePicker"
import { Button } from "@/components/ui/button"
import { LoadingButton } from "@/components/ui/loading-button"
import { dateTime } from "@/lib/format"
import { tx, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/home")({
  component: Home,
  beforeLoad: requireApp("applicant"),
  validateSearch: z.object({
    tab: z.enum(["history", "support"]).optional().catch(undefined),
  }),
  head: () => ({
    meta: [{ title: tx("Account · Adap SOC", "Tài khoản · Adap SOC") }],
  }),
})

const REVIEW_POLL_MS = 3000

function Home() {
  const { tx: tr } = useI18n()
  const { tab } = Route.useSearch()
  const app = useQuery({
    queryKey: ["myApplication"],
    queryFn: getMyApplication,
  })
  // A customer with an account (approved here, or a bank customer from before) sees it.
  // Poll until the account loads after a decision, including after a failed prefetch.
  const account = useQuery({
    queryKey: ["myAccount"],
    queryFn: getMyAccount,
    staleTime: 5000,
    refetchInterval: (q) =>
      !q.state.data &&
      (app.data?.status === "in_review" || app.data?.status === "verified")
        ? REVIEW_POLL_MS
        : false,
  })

  if (account.data) return <Bank account={account.data} tab={tab ?? "home"} />
  if (app.isPending || account.isPending) return <BankSkeleton />

  const a = app.data
  // Sent and still being checked: the onboarding page waits for the outcome.
  if (a?.status === "checking") return <Navigate to="/onboarding" replace />
  if (!a || a.status === "collecting")
    return <NotStarted resume={!!a?.captured.front} message={a?.message} />
  if (a.status === "in_review") return <InReview a={a} />
  if (a.status === "rejected") return <Rejected message={a.message} />
  // Verified, and the account not there yet.
  return (
    <Screen>
      <StateHead
        tone="good"
        icon={<CircleCheck className="size-7" strokeWidth={1.75} />}
        title={tr("Identity verified", "Đã xác minh danh tính")}
        lede={tr(
          "Your account is being set up.",
          "Tài khoản của bạn đang được mở.",
        )}
      />
      <AutoplayBar outcome />
    </Screen>
  )
}

function NotStarted({
  resume,
  message,
}: {
  resume: boolean
  message?: string | null
}) {
  const { t, tx: tr } = useI18n()
  const steps = [
    tr("Take a photo of the front of your ID card", "Chụp mặt trước căn cước"),
    tr("Take a photo of the back of your ID card", "Chụp mặt sau căn cước"),
    tr("Complete a quick live video check", "Quay video khuôn mặt"),
  ]
  return (
    <Screen
      actions={
        <>
          <Button size="lg" asChild>
            <Link to="/onboarding">
              {resume ? t("common.continue") : tr("Get started", "Bắt đầu")}
            </Link>
          </Button>
          <SamplePicker />
        </>
      }
    >
      <StateHead
        tone="start"
        icon={<IdCard className="size-7" strokeWidth={1.75} />}
        title={tr("Verify your identity", "Xác minh danh tính")}
        lede={
          message ??
          tr(
            "Take photos of both sides of your ID card and complete a short live check to get started.",
            "Chụp hai mặt căn cước và quay khuôn mặt để bắt đầu xác minh.",
          )
        }
      />
      <ol className="flex flex-col">
        {steps.map((step, i) => (
          <li key={step} className="flex items-center gap-3 py-2.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full border text-sm tabular-nums">
              {i + 1}
            </span>
            <span>{step}</span>
          </li>
        ))}
      </ol>
    </Screen>
  )
}

/** Where the application stands: sent, with a reviewer, then the account. */
function InReview({ a }: { a: MyApplication }) {
  const { tx: tr } = useI18n()
  const steps: {
    label: string
    detail?: string
    state: "done" | "now" | "next"
  }[] = [
    {
      label: tr("Application submitted", "Đã gửi hồ sơ"),
      detail: a.submitted_at ? dateTime(a.submitted_at) : undefined,
      state: "done",
    },
    {
      label: tr("Under manual review", "Nhân viên đang xem xét"),
      detail: tr(
        "Usually within one business day",
        "Thường trong một ngày làm việc",
      ),
      state: "now",
    },
    { label: tr("Account opened", "Mở tài khoản"), state: "next" },
  ]
  return (
    <Screen>
      <StateHead
        tone="wait"
        icon={<Clock className="size-7" strokeWidth={1.75} />}
        title={tr("Application under review", "Hồ sơ đang được xem xét")}
        lede={tr(
          "We'll show the result here and send you an email.",
          "Kết quả sẽ hiện ở đây và gửi qua email.",
        )}
      />
      <ol className="flex flex-col">
        {steps.map((s, i) => (
          <li key={s.label} className="relative flex gap-3 pb-5 last:pb-0">
            {i < steps.length - 1 && (
              <span
                aria-hidden
                className="absolute top-6 bottom-0 left-[11px] w-px bg-border"
              />
            )}
            <span
              className={cn(
                "relative mt-0.5 flex size-[23px] shrink-0 items-center justify-center rounded-full border",
                s.state === "done" &&
                  "border-foreground bg-foreground text-background",
                s.state === "now" && "border-primary",
              )}
            >
              {s.state === "done" && (
                <Check className="size-3.5" strokeWidth={3} />
              )}
              {s.state === "now" && (
                <span className="size-2 rounded-full bg-primary" />
              )}
            </span>
            <span className="flex flex-col">
              <span
                className={cn(
                  "font-medium",
                  s.state === "next" && "text-muted-foreground",
                )}
              >
                {s.label}
              </span>
              {s.detail && (
                <span className="text-sm text-muted-foreground">
                  {s.detail}
                </span>
              )}
            </span>
          </li>
        ))}
      </ol>
      <AutoplayBar outcome />
    </Screen>
  )
}

// Generic on purpose: never which check failed (FR-6, anti-probing).
function Rejected({ message }: { message: string | null }) {
  const { tx: tr } = useI18n()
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
    <Screen
      actions={
        <LoadingButton
          variant="outline"
          size="lg"
          onClick={() => restart.mutate()}
          loading={restart.isPending}
        >
          {tr("Start a new application", "Làm lại hồ sơ")}
        </LoadingButton>
      }
    >
      <StateHead
        tone="bad"
        icon={<CircleAlert className="size-7" strokeWidth={1.75} />}
        title={tr("Unable to verify identity", "Chưa xác minh được")}
        lede={
          message ??
          tr(
            "We couldn't verify your identity. Please contact our support team for help.",
            "Chúng tôi chưa xác minh được danh tính của bạn. Liên hệ để được hỗ trợ.",
          )
        }
      />
      <ContactList />
      <AutoplayBar outcome />
    </Screen>
  )
}
