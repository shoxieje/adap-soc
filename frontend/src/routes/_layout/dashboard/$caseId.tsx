import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowRight, ChevronLeft, ChevronRight } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { decideCase, getCase, getQueue, getTrace } from "@/api/ekyc"

import type {
  CaseImage,
  CheckResult,
  ReviewAction,
  ReviewCase,
} from "@/api/types"
import { OutcomeBadge, StatusBadge } from "@/components/Dashboard/badges"
import {
  DecisionForm,
  type DecisionOption,
  DecisionRecord,
  withPresets,
} from "@/components/Staff/DecisionForm"
import {
  AI_LABEL,
  CHECK_LABEL,
  FLAG_LABEL,
  REASON_LABEL,
  REVIEW_ACTION,
} from "@/components/Staff/labels"
import { ScoreBar } from "@/components/Staff/ScoreBar"
import { AI_BLOCK, withoutAiLabel } from "@/components/Staff/Section"
import { AgentLoop, duration, Trace, traceEnd } from "@/components/Staff/Trace"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { dateTime, score } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/dashboard/$caseId")({
  component: CaseView,
  beforeLoad: requireApp("staff"),
  head: ({ params }) => ({
    meta: [{ title: `${params.caseId} · Agentic KYC/AML` }],
  }),
})

const OPTIONS: DecisionOption<ReviewAction>[] = [
  {
    action: "approve",
    label: "Duyệt",
    hint: "Mở tài khoản cho khách",
    presets: ["Ảnh và thông tin trên thẻ khớp nhau"],
  },
  {
    action: "request_documents",
    label: "Yêu cầu thêm giấy tờ",
    hint: "Khách chụp lại",
    needsReason: true,
    presets: [
      "Ảnh thẻ mờ hoặc loá, cần chụp lại",
      "Ảnh khuôn mặt chưa rõ, cần quay lại",
    ],
  },
  {
    action: "reject",
    label: "Từ chối",
    hint: "Khách không mở được tài khoản",
    destructive: {
      question: "Từ chối hồ sơ này?",
      consequence:
        "Khách không mở được tài khoản với hồ sơ này. Quyết định đã ghi thì không sửa được.",
    },
    presets: ["Giấy tờ không hợp lệ"],
  },
]

function CaseView() {
  const { caseId } = Route.useParams()
  const queryClient = useQueryClient()
  const { next } = useNeighbours(caseId)
  const query = useQuery({
    queryKey: ["case", caseId],
    queryFn: () => getCase(caseId),
    staleTime: 0,
    gcTime: 45_000,
  })
  const traceId = query.data?.decision.trace_id ?? null
  const traceQuery = useQuery({
    queryKey: ["trace", traceId],
    queryFn: () => getTrace(traceId as string),
    enabled: Boolean(traceId) && (query.data?.trace.length ?? 0) === 0,
  })
  const decide = useMutation({
    mutationFn: (b: { action: ReviewAction; reason: string | null }) =>
      decideCase(caseId, b),
    onSuccess: (c, b) => {
      queryClient.setQueryData(["case", caseId], c)
      queryClient.invalidateQueries({ queryKey: ["queue"] })
      toast.success(`Đã ghi: ${REVIEW_ACTION[b.action]}`)
    },
  })

  if (query.isError)
    return (
      <div className="flex flex-col gap-6">
        <Header caseId={caseId} hideTitle />
        <p className="py-12 text-center text-sm text-muted-foreground">
          <span>Không tải được dữ liệu. </span>
          <button
            type="button"
            onClick={() => query.refetch()}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            Thử lại
          </button>
        </p>
      </div>
    )
  if (query.isPending) return <CaseSkeleton caseId={caseId} />
  const c = query.data
  const spans = c.trace.length > 0 ? c.trace : (traceQuery.data?.spans ?? [])
  const traceDuration = traceQuery.data?.trace.duration_ms ?? traceEnd(spans)
  const flagged = c.results.filter((r) => r.status !== "pass")
  const passed = c.results.filter((r) => r.status === "pass")

  const [front, back, face] = c.images
  // The case's own reasons first: its flags for a refusal, an edited field for a retake.
  const options = withPresets(OPTIONS, {
    reject: c.decision.flags.map((f) => FLAG_LABEL[f]),
    request_documents: c.fields.some((f) => f.value !== f.read)
      ? ["Thông tin khách sửa khác với thẻ"]
      : [],
  })
  const faceMatch = c.results.find((r) => r.check === "face_match")

  return (
    <div className="flex flex-col gap-6">
      <Header caseId={caseId} c={c} />
      <Summary c={c} />

      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex min-w-0 flex-col gap-8">
          <section className="flex flex-col gap-3">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-medium">Ảnh</h2>
              {faceMatch && (
                <span className="flex items-center gap-3 text-xs text-muted-foreground">
                  {CHECK_LABEL.face_match}
                  <span className="font-mono text-foreground tabular-nums">
                    {score(faceMatch.score)}
                  </span>
                  <StatusBadge status={faceMatch.status} />
                </span>
              )}
            </div>
            <Photos face={face} front={front} back={back} />
          </section>

          <section className="flex flex-col gap-3">
            <h2 className="text-base font-medium">Thông tin trên thẻ</h2>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-t pt-4 lg:grid-cols-3">
              {c.fields.map((f) => (
                <div
                  key={f.key}
                  className={cn(
                    "flex min-w-0 flex-col gap-0.5",
                    (f.key === "home" || f.key === "address") && "col-span-2",
                  )}
                >
                  <dt className="text-xs text-muted-foreground">{f.label}</dt>
                  <dd className="text-sm break-words">
                    {f.value}
                    {f.value !== f.read && (
                      <span className="mt-0.5 block text-xs text-outcome-amber-fg">
                        Khách sửa · thẻ đọc{" "}
                        <span className="line-through">{f.read}</span>
                      </span>
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          </section>

          {spans.length > 0 && (
            <details className="group border-t pt-4">
              <summary className="flex cursor-pointer list-none items-baseline gap-2 text-base font-medium">
                Các bước xử lý
                <span className="text-xs font-normal tabular-nums text-muted-foreground">
                  {duration(traceDuration)}
                </span>
                <ChevronRight className="size-4 self-center text-muted-foreground transition-transform group-open:rotate-90" />
              </summary>
              <div className="mt-4 flex flex-col gap-4">
                <AgentLoop
                  spans={spans}
                  durationMs={traceDuration}
                  llmMs={traceQuery.data?.trace.llm_ms}
                />
                <Trace spans={spans} />
              </div>
            </details>
          )}
        </div>

        {/* The whole column stays in view below the top bar and scrolls on its own when taller
         * than the screen, so nothing on the page passes behind the decision. */}
        <aside className="flex flex-col gap-6 xl:sticky xl:top-19 xl:max-h-[calc(100dvh-5.5rem)] xl:overflow-y-auto xl:overscroll-contain">
          <div>
            <div
              data-tour="case-decision"
              className="rounded-lg border bg-card p-5"
            >
              <h2 className="pb-4 text-base font-medium">Quyết định</h2>
              {c.reviewer_decision ? (
                <div className="flex flex-col gap-3">
                  <DecisionRecord
                    label={REVIEW_ACTION[c.reviewer_decision.action]}
                    reason={c.reviewer_decision.reason}
                    by={c.reviewer_decision.by}
                    at={c.reviewer_decision.at}
                  />
                  {next ? (
                    <Button asChild className="w-full">
                      <Link
                        to="/dashboard/$caseId"
                        params={{ caseId: next.id }}
                      >
                        Hồ sơ tiếp
                        <ArrowRight />
                      </Link>
                    </Button>
                  ) : (
                    <p className="text-center text-xs text-muted-foreground">
                      Không còn hồ sơ chờ
                    </p>
                  )}
                </div>
              ) : (
                <DecisionForm
                  key={c.id}
                  options={options}
                  pending={decide.isPending}
                  onSubmit={(action, reason) =>
                    decide.mutate({ action, reason })
                  }
                />
              )}
            </div>
          </div>

          <section className="flex flex-col gap-2">
            <h2 className="flex items-baseline gap-2 text-base font-medium">
              Kiểm tra
              <span className="text-xs font-normal tabular-nums text-muted-foreground">
                {passed.length}/{c.results.length} đạt
              </span>
            </h2>
            <ul className="flex flex-col divide-y border-y">
              {flagged.map((r) => (
                <CheckRow key={r.check} r={r} />
              ))}
              {passed.map((r) => (
                <CheckRow key={r.check} r={r} />
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </div>
  )
}

/** The three photos, whole (a card's edges carry the forgery clues), on a neutral ground; a
 * click opens one large, ← → steps through them, and the face is shown beside the card front. */
function Photos({
  face,
  front,
  back,
}: {
  face?: CaseImage
  front?: CaseImage
  back?: CaseImage
}) {
  const images = [face, front, back].filter((x): x is CaseImage => !!x)
  const zoomable = images.filter((x) => Boolean(x.src))
  const [at, setAt] = useState<number | null>(null)
  const shown = at === null ? undefined : zoomable[at]
  const compare = shown && shown === face && front?.src ? front : undefined
  const step = (d: number) =>
    setAt((i) =>
      i === null || zoomable.length === 0
        ? i
        : (i + d + zoomable.length) % zoomable.length,
    )
  return (
    <>
      <div className="grid grid-cols-3 gap-3">
        {images.map((img) => {
          const idx = zoomable.indexOf(img)
          return (
            <figure key={img.label} className="flex flex-col gap-1.5">
              {img.src ? (
                <button
                  type="button"
                  onClick={() => setAt(idx)}
                  aria-label={`Phóng to ${img.label}`}
                  className="flex aspect-[4/3] cursor-zoom-in items-center justify-center overflow-hidden rounded-lg border bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  <img
                    src={img.src}
                    alt={img.label}
                    className="size-full object-contain"
                  />
                </button>
              ) : (
                <div className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-muted">
                  <span className="text-xs text-muted-foreground">
                    Chưa có ảnh
                  </span>
                </div>
              )}
              <figcaption className="text-xs text-muted-foreground">
                {img.label}
              </figcaption>
            </figure>
          )
        })}
      </div>
      <Dialog
        open={!!shown}
        onOpenChange={(open) => {
          if (!open) setAt(null)
        }}
      >
        {shown && (
          <DialogContent
            aria-describedby={undefined}
            className="sm:max-w-5xl"
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") step(1)
              if (e.key === "ArrowLeft") step(-1)
            }}
          >
            <DialogHeader>
              <DialogTitle>
                {compare ? `${shown.label} và ${compare.label}` : shown.label}
              </DialogTitle>
            </DialogHeader>
            <div className={cn("grid gap-3", compare && "grid-cols-2")}>
              {[shown, compare].map(
                (img) =>
                  img?.src && (
                    <div
                      key={img.label}
                      className="flex h-[70svh] items-center justify-center rounded-lg bg-muted"
                    >
                      <img
                        src={img.src}
                        alt={img.label}
                        className="max-h-full max-w-full object-contain"
                      />
                    </div>
                  ),
              )}
            </div>
            {zoomable.length > 1 && (
              <DialogFooter className="items-center sm:justify-between">
                <span className="text-xs tabular-nums text-muted-foreground">
                  {(at ?? 0) + 1} / {zoomable.length} · ← → để chuyển ảnh
                </span>
                <span className="flex gap-2">
                  <Button
                    variant="outline"
                    size="icon-sm"
                    aria-label="Ảnh trước"
                    onClick={() => step(-1)}
                  >
                    <ChevronLeft />
                  </Button>
                  <Button
                    variant="outline"
                    size="icon-sm"
                    aria-label="Ảnh sau"
                    onClick={() => step(1)}
                  >
                    <ChevronRight />
                  </Button>
                </span>
              </DialogFooter>
            )}
          </DialogContent>
        )}
      </Dialog>
    </>
  )
}

/** The case at a glance: the AI's reading, and the checks counted in words, the ones that did
 * not pass named. */
function Summary({ c }: { c: ReviewCase }) {
  const counts = STATUS_ORDER.flatMap((status) => {
    const n = c.results.filter((r) => r.status === status).length
    return n > 0 ? [{ status, n }] : []
  })
  const flagged = c.results
    .filter((r) => r.status !== "pass")
    .sort(
      (x, y) => STATUS_ORDER.indexOf(y.status) - STATUS_ORDER.indexOf(x.status),
    )
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      {c.explanation ? (
        <div className={cn("flex min-w-0 flex-col gap-1 px-4 py-3", AI_BLOCK)}>
          <p className="text-xs font-medium text-muted-foreground">
            {AI_LABEL}
          </p>
          <p className="max-w-[80ch] text-sm leading-relaxed whitespace-pre-line">
            {withoutAiLabel(c.explanation)}
          </p>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{c.decision.label}</p>
      )}
      <div className="flex flex-col gap-2 text-[13px]">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
          {counts.map(({ status, n }) => (
            <span key={status} className="inline-flex items-center gap-1.5">
              <span
                aria-hidden
                className={cn("size-2 rounded-full", STATUS_DOT[status])}
              />
              <span className="tabular-nums">
                {n} {STATUS_WORD[status]}
              </span>
            </span>
          ))}
        </p>
        {flagged.length > 0 && (
          <ul className="flex flex-col gap-0.5 text-muted-foreground">
            {flagged.map((r) => (
              <li key={r.check}>
                {CHECK_LABEL[r.check] ?? r.check}: {STATUS_WORD[r.status]}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

/** Worst last: the summary counts in this order and names the worst first. */
const STATUS_ORDER: CheckResult["status"][] = [
  "pass",
  "grey",
  "error",
  "fail",
  "hard_fail",
]

const STATUS_DOT: Record<CheckResult["status"], string> = {
  pass: "bg-outcome-green",
  grey: "bg-outcome-amber",
  fail: "bg-outcome-red",
  hard_fail: "bg-outcome-red",
  error: "bg-foreground/40",
}
const STATUS_WORD: Record<CheckResult["status"], string> = {
  pass: "đạt",
  grey: "vùng xám",
  fail: "không đạt",
  hard_fail: "chặn",
  error: "không chạy được",
}

/** A check in the side column: passed ones are one quiet line; the rest say why, with the
 * score against its threshold. */
function CheckRow({ r }: { r: CheckResult }) {
  const name = CHECK_LABEL[r.check] ?? r.check
  if (r.status === "pass")
    return (
      <li className="flex items-center gap-2.5 py-2 text-[13px]">
        <span className={cn("size-1.5 rounded-full", STATUS_DOT.pass)} />
        <span className="flex-1 text-muted-foreground">{name}</span>
        <span className="font-mono text-xs tabular-nums text-muted-foreground">
          {score(r.score)}
        </span>
      </li>
    )
  const reason = r.reasons.map((x) => REASON_LABEL[x]).find(Boolean)
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex items-center gap-2.5">
        <span className="min-w-0 flex-1 text-sm font-medium">{name}</span>
        <StatusBadge status={r.status} />
      </div>
      {reason && <p className="text-xs text-muted-foreground">{reason}</p>}
      {r.score !== null && (
        <div className="flex items-center gap-3">
          <ScoreBar r={r} className="flex-1" />
          <span className="font-mono text-xs tabular-nums">
            {score(r.score)}
          </span>
        </div>
      )}
    </li>
  )
}

function CaseSkeleton({ caseId }: { caseId: string }) {
  return (
    <div className="flex flex-col gap-6">
      <Header caseId={caseId} />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div
          className={cn("flex min-w-0 flex-col gap-1.5 px-4 py-3", AI_BLOCK)}
        >
          <p className="text-xs font-medium text-muted-foreground">
            {AI_LABEL}
          </p>
          <Skeleton className="h-4 w-4/5 max-w-[60ch]" />
          <Skeleton className="h-4 w-3/5 max-w-[44ch]" />
        </div>
        <div className="flex flex-col gap-2">
          <Skeleton className="h-3.5 w-40" />
          <Skeleton className="h-3.5 w-32" />
        </div>
      </div>

      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex min-w-0 flex-col gap-8">
          <section className="flex flex-col gap-3">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-medium">Ảnh</h2>
              <Skeleton className="h-5 w-36 rounded-full" />
            </div>
            <div className="grid grid-cols-3 gap-3">
              {["p1", "p2", "p3"].map((k) => (
                <figure key={k} className="flex flex-col gap-1.5">
                  <div className="aspect-[4/3] overflow-hidden rounded-lg border bg-muted">
                    <Skeleton className="size-full rounded-none" />
                  </div>
                  <Skeleton className="h-3.5 w-20" />
                </figure>
              ))}
            </div>
          </section>

          <section className="flex flex-col gap-3">
            <h2 className="text-base font-medium">Thông tin trên thẻ</h2>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-t pt-4 lg:grid-cols-3">
              {[
                { id: "f1", l: "w-16", v: "w-36" },
                { id: "f2", l: "w-20", v: "w-28" },
                { id: "f3", l: "w-14", v: "w-24" },
                { id: "f4", l: "w-24", v: "w-44", wide: true },
                { id: "f5", l: "w-20", v: "w-32" },
                { id: "f6", l: "w-16", v: "w-28" },
              ].map((f) => (
                <div
                  key={f.id}
                  className={cn(
                    "flex min-w-0 flex-col gap-1.5",
                    f.wide && "col-span-2",
                  )}
                >
                  <Skeleton className={cn("h-3", f.l)} />
                  <Skeleton className={cn("h-4", f.v)} />
                </div>
              ))}
            </dl>
          </section>
        </div>

        <aside className="flex flex-col gap-6">
          <div className="rounded-lg border p-5">
            <h2 className="pb-4 text-base font-medium">Quyết định</h2>
            <div className="flex flex-col gap-3.5">
              <div className="flex flex-col gap-1.5">
                {["o1", "o2", "o3"].map((k) => (
                  <div
                    key={k}
                    className="flex items-center gap-3 rounded-md border px-3 py-2"
                  >
                    <Skeleton className="size-4 shrink-0 rounded-full" />
                    <div className="flex flex-col gap-1">
                      <Skeleton className="h-4 w-24" />
                      <Skeleton className="h-3 w-36" />
                    </div>
                  </div>
                ))}
              </div>
              <div className="grid gap-1.5">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-[74px] w-full rounded-md" />
              </div>
              <Skeleton className="h-9 w-full rounded-md" />
            </div>
          </div>

          <section className="flex flex-col gap-2">
            <h2 className="flex items-baseline gap-2 text-base font-medium">
              Kiểm tra
              <Skeleton className="h-3.5 w-14" />
            </h2>
            <ul className="flex flex-col divide-y border-y">
              {[
                { id: "c1", w: "w-32" },
                { id: "c2", w: "w-40" },
                { id: "c3", w: "w-28" },
                { id: "c4", w: "w-36" },
                { id: "c5", w: "w-32" },
              ].map((row) => (
                <li key={row.id} className="flex items-center gap-2.5 py-2">
                  <Skeleton className="size-1.5 rounded-full" />
                  <Skeleton className={cn("h-4", row.w)} />
                  <Skeleton className="ml-auto h-3.5 w-10" />
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </div>
  )
}

function Header({
  caseId,
  c,
  hideTitle = false,
}: {
  caseId: string
  c?: ReviewCase
  hideTitle?: boolean
}) {
  const { open, at, prev, next } = useNeighbours(caseId)
  const queryClient = useQueryClient()
  const prefetch = (targetId: string) => {
    void queryClient.prefetchQuery({
      queryKey: ["case", targetId],
      queryFn: () => getCase(targetId),
      staleTime: 30_000,
      gcTime: 45_000,
    })
  }
  return (
    <header className="flex flex-col gap-4">
      <nav className="flex items-center justify-between gap-4 text-[13px]">
        <Link
          to="/dashboard"
          className="flex items-center gap-1 text-muted-foreground hover:text-foreground"
        >
          <ChevronLeft className="size-4" />
          Mở tài khoản
        </Link>
        <span className="flex items-center gap-2">
          {at >= 0 && (
            <span className="tabular-nums text-muted-foreground">
              {at + 1} / {open.length} đang chờ
            </span>
          )}
          <Button
            variant="outline"
            size="icon-sm"
            asChild={!!prev}
            disabled={!prev}
            aria-label={!prev ? "Hồ sơ trước" : undefined}
          >
            {prev ? (
              <Link
                to="/dashboard/$caseId"
                params={{ caseId: prev.id }}
                aria-label="Hồ sơ trước"
                onMouseEnter={() => prefetch(prev.id)}
                onFocus={() => prefetch(prev.id)}
              >
                <ChevronLeft aria-hidden />
              </Link>
            ) : (
              <ChevronLeft aria-hidden />
            )}
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            asChild={!!next}
            disabled={!next}
            aria-label={!next ? "Hồ sơ tiếp" : undefined}
          >
            {next ? (
              <Link
                to="/dashboard/$caseId"
                params={{ caseId: next.id }}
                aria-label="Hồ sơ tiếp"
                onMouseEnter={() => prefetch(next.id)}
                onFocus={() => prefetch(next.id)}
              >
                <ChevronRight aria-hidden />
              </Link>
            ) : (
              <ChevronRight aria-hidden />
            )}
          </Button>
        </span>
      </nav>
      {!hideTitle &&
        (c ? (
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 flex-col gap-1.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-xl font-semibold tracking-tight">
                  {c.applicant.full_name}
                </h1>
                <OutcomeBadge outcome={c.decision.outcome} />
                {c.decision.flags.map((f) => (
                  <span
                    key={f}
                    className="rounded-full border px-2.5 py-0.5 text-xs font-medium"
                  >
                    {FLAG_LABEL[f]}
                  </span>
                ))}
              </div>
              <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
                <span className="font-mono text-xs">{c.id}</span>
                <span className="font-mono text-xs">
                  CCCD {c.applicant.masked_id}
                </span>
                <span>{c.applicant.email}</span>
                <span className="tabular-nums">{dateTime(c.opened_at)}</span>
              </p>
            </div>
            {c.decision.trace_id && (
              <Button variant="outline" size="sm" asChild>
                <Link to="/log" search={{ trace: c.decision.trace_id }}>
                  Xem lượt chạy
                </Link>
              </Button>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 flex-col gap-1.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <Skeleton className="h-7 w-48" />
                <Skeleton className="h-5 w-20 rounded-full" />
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
                <span className="font-mono text-xs">{caseId}</span>
                <Skeleton className="h-3.5 w-28" />
                <Skeleton className="h-3.5 w-40" />
                <Skeleton className="h-3.5 w-28" />
              </div>
            </div>
          </div>
        ))}
    </header>
  )
}

/** Previous / next among the waiting cases, from the queue the list page already loaded. A
 * decided case has left the queue: its next is the first one still waiting. */
function useNeighbours(caseId: string) {
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  const open = (queue.data ?? []).filter(
    (q) => q.kind === "kyc" && q.status === "open",
  )
  const at = open.findIndex((q) => q.id === caseId)
  const prev = at > 0 ? open[at - 1] : undefined
  const next =
    (at >= 0 ? open[at + 1] : undefined) ?? open.find((q) => q.id !== caseId)
  return { open, at, prev, next }
}
