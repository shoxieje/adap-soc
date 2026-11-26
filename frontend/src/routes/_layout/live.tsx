import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import { getLive, watchLive } from "@/api/ekyc"
import type { LiveCheck, LiveSession, LiveStep } from "@/api/types"
import { OutcomeBadge, StatusBadge } from "@/components/Dashboard/badges"
import { CHECK_LABEL } from "@/components/Staff/labels"
import { ScoreBar } from "@/components/Staff/ScoreBar"
import { Section } from "@/components/Staff/Section"
import { duration, Trace, traceEnd } from "@/components/Staff/Trace"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ago, score } from "@/lib/format"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/live")({
  component: Live,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Trực tiếp · Agentic KYC/AML" }] }),
})

const STEPS: { step: LiveStep; label: string }[] = [
  { step: "card_front", label: "Chụp mặt trước" },
  { step: "card_back", label: "Chụp mặt sau" },
  { step: "face", label: "Quay khuôn mặt" },
  { step: "checking", label: "Đang kiểm tra" },
]
const stepIndex = (s: LiveStep) =>
  s === "done" ? STEPS.length : STEPS.findIndex((x) => x.step === s)

function Live() {
  // The real API pushes "a case changed" (SSE) and the page reads again; the mock is polled.
  const queryClient = useQueryClient()
  const live = useQuery({
    queryKey: ["live"],
    queryFn: getLive,
    refetchInterval: watchLive ? false : 500,
  })
  useEffect(
    () =>
      watchLive?.(() => queryClient.invalidateQueries({ queryKey: ["live"] })),
    [queryClient],
  )
  const [picked, setPicked] = useState<string | null>(null)

  if (live.isPending) return <Skeleton className="h-96" />
  const sessions = live.data ?? []
  if (sessions.length === 0) return <Empty />
  const current = sessions.find((s) => s.id === picked) ?? sessions[0]
  const active = sessions.filter((s) => s.step !== "done").length

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-baseline gap-3">
        <h1 className="text-lg font-semibold tracking-tight">Trực tiếp</h1>
        <span className="text-sm text-muted-foreground tabular-nums">
          {active > 0
            ? `${active} người đang mở tài khoản`
            : "Không ai đang làm"}
        </span>
      </div>
      <div className="grid gap-10 lg:grid-cols-[minmax(0,22rem)_1fr] xl:grid-cols-[minmax(0,26rem)_1fr]">
        <ul className="-mx-2 flex flex-col">
          {sessions.map((s) => (
            <li key={s.id}>
              <Row
                s={s}
                selected={s.id === current.id}
                onPick={() => setPicked(s.id)}
              />
            </li>
          ))}
        </ul>
        <Detail key={current.id} s={current} />
      </div>
    </div>
  )
}

function Empty() {
  return (
    <div className="flex flex-col items-center gap-3 py-24 text-center">
      <h1 className="text-lg font-medium">Chưa có ai đang mở tài khoản</h1>
      <p className="text-sm text-muted-foreground">
        Mở trang khách hàng ở thẻ khác để theo dõi từng bước kiểm tra trực tiếp.
      </p>
      {MOCK && (
        <Button variant="outline" asChild>
          <a href="/signup?app=applicant" target="_blank" rel="noreferrer">
            Mở trang khách hàng
          </a>
        </Button>
      )}
    </div>
  )
}

/** Where they are: the step, as words and as a four-part bar, and each check as a cell. */
function Row({
  s,
  selected,
  onPick,
}: {
  s: LiveSession
  selected: boolean
  onPick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onPick}
      className={cn(
        "flex w-full flex-col gap-2.5 rounded-md px-2 py-3 text-left transition-colors hover:bg-accent/60",
        selected && "bg-accent",
      )}
    >
      <span className="flex items-baseline gap-3">
        <span className="min-w-0 flex-1 truncate text-sm font-medium">
          {s.name}
        </span>
        <StepWord s={s} />
      </span>
      <StepBar step={s.step} />
      <span className="flex items-center justify-between gap-3">
        <Cells checks={s.checks} />
        <span className="text-xs text-muted-foreground">
          {ago(s.updated_at)}
        </span>
      </span>
    </button>
  )
}

function StepWord({ s }: { s: LiveSession }) {
  if (s.step === "done" && s.outcome)
    return <OutcomeBadge outcome={s.outcome} />
  const label = STEPS.find((x) => x.step === s.step)?.label
  return <span className="shrink-0 text-xs text-muted-foreground">{label}</span>
}

function StepBar({ step }: { step: LiveStep }) {
  const at = stepIndex(step)
  return (
    <span aria-hidden className="grid grid-cols-4 gap-1">
      {STEPS.map((x, i) => (
        <span
          key={x.step}
          className={cn(
            "h-1 rounded-full transition-colors duration-300",
            i < at
              ? "bg-foreground"
              : i === at
                ? "animate-pulse bg-foreground/40"
                : "bg-muted",
          )}
        />
      ))}
    </span>
  )
}

const CELL = (c: LiveCheck) =>
  c.state === "waiting"
    ? "bg-muted"
    : c.state === "running"
      ? "animate-pulse bg-foreground/30"
      : c.result?.status === "pass"
        ? "bg-foreground"
        : c.result?.status === "grey"
          ? "bg-outcome-amber"
          : "bg-outcome-red"

/** One cell per check, in pipeline order: grey waiting, pulsing running, filled done. */
function Cells({ checks }: { checks: LiveCheck[] }) {
  return (
    <span className="flex gap-1">
      {checks.map((c) => (
        <span
          key={c.check}
          title={`${CHECK_LABEL[c.check] ?? c.check}${c.result ? ` ${score(c.result.score)}` : ""}`}
          className={cn(
            "size-2.5 rounded-[3px] transition-colors duration-300",
            CELL(c),
          )}
        />
      ))}
    </span>
  )
}

function Detail({ s }: { s: LiveSession }) {
  const done = s.checks.filter((c) => c.state === "done").length
  return (
    <div className="flex min-w-0 flex-col gap-8">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-xl font-semibold tracking-tight">{s.name}</h2>
        <StepWord s={s} />
        <span className="text-sm text-muted-foreground">{s.id}</span>
        {s.status === "in_review" ? (
          <Button size="sm" variant="outline" className="ml-auto" asChild>
            <Link to="/dashboard/$caseId" params={{ caseId: s.id }}>
              Mở hồ sơ
            </Link>
          </Button>
        ) : (
          s.step === "done" && (
            <Button size="sm" variant="outline" className="ml-auto" asChild>
              <Link to="/log">Xem nhật ký</Link>
            </Button>
          )
        )}
      </div>

      {s.images.length > 0 && (
        <div className="grid grid-cols-3 gap-3">
          {s.images.map((img) => (
            <figure key={img.label} className="flex flex-col gap-1.5">
              <div className="flex aspect-[4/3] items-center justify-center overflow-hidden rounded-md bg-muted">
                {img.src && (
                  <img
                    src={img.src}
                    alt={img.label}
                    className="size-full object-cover animate-in fade-in duration-300"
                  />
                )}
              </div>
              <figcaption
                className={cn(
                  "text-xs",
                  img.src ? "text-foreground" : "text-muted-foreground",
                )}
              >
                {img.label}
              </figcaption>
            </figure>
          ))}
        </div>
      )}

      {(s.step === "checking" || s.step === "done") && (
        <Section title="Kiểm tra" note={`${done}/${s.checks.length}`}>
          <ul className="flex flex-col divide-y border-y">
            {s.checks.map((c) => (
              <li key={c.check} className="flex items-center gap-4 py-2">
                <span
                  className={cn(
                    "min-w-0 flex-1 truncate text-sm",
                    c.state === "waiting" && "text-muted-foreground",
                  )}
                >
                  {CHECK_LABEL[c.check] ?? c.check}
                </span>
                {c.result ? (
                  <>
                    <ScoreBar r={c.result} />
                    <span className="w-10 text-right text-sm tabular-nums">
                      {score(c.result.score)}
                    </span>
                    <span className="w-20">
                      <StatusBadge status={c.result.status} />
                    </span>
                  </>
                ) : (
                  <span className="w-[19.5rem] text-right text-xs text-muted-foreground">
                    {c.state === "running" ? "Đang chạy" : "Chờ"}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {s.trace.length > 0 && (
        <Section title="Các bước xử lý" note={duration(traceEnd(s.trace))}>
          <Trace spans={s.trace} />
        </Section>
      )}
    </div>
  )
}
