import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { toast } from "sonner"

import { decideCase, getCase, getTrace } from "@/api/ekyc"
import type { CheckResult, ReviewAction, ReviewCase } from "@/api/types"
import { OutcomeBadge, StatusBadge } from "@/components/Dashboard/badges"
import {
  DecisionForm,
  type DecisionOption,
  DecisionRecord,
} from "@/components/Staff/DecisionForm"
import {
  CHECK_LABEL,
  FLAG_LABEL,
  REASON_LABEL,
  REVIEW_ACTION,
} from "@/components/Staff/labels"
import { ScoreBar } from "@/components/Staff/ScoreBar"
import { AiNote, Section } from "@/components/Staff/Section"
import { AgentLoop, duration, Trace, traceEnd } from "@/components/Staff/Trace"
import { Skeleton } from "@/components/ui/skeleton"
import { dateTime, score } from "@/lib/format"

export const Route = createFileRoute("/_layout/dashboard/$caseId")({
  component: CaseView,
  head: ({ params }) => ({
    meta: [{ title: `${params.caseId} · Agentic KYC/AML` }],
  }),
})

const OPTIONS: DecisionOption<ReviewAction>[] = [
  { action: "approve", label: "Duyệt", hint: "Mở tài khoản cho khách" },
  {
    action: "request_documents",
    label: "Yêu cầu thêm giấy tờ",
    hint: "Khách chụp lại",
    needsReason: true,
  },
  {
    action: "reject",
    label: "Từ chối",
    hint: "Khách không mở được tài khoản",
    destructive: true,
  },
]

function CaseView() {
  const { caseId } = Route.useParams()
  const queryClient = useQueryClient()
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

  if (query.isPending) return <Skeleton className="h-96" />
  if (query.isError)
    return (
      <p className="text-sm text-muted-foreground">Không tìm thấy hồ sơ.</p>
    )
  const c = query.data
  const spans = c.trace.length > 0 ? c.trace : (traceQuery.data?.spans ?? [])
  const traceDuration = traceQuery.data?.trace.duration_ms ?? traceEnd(spans)
  const flagged = c.results.filter((r) => r.status !== "pass")
  const passed = c.results.filter((r) => r.status === "pass")

  return (
    <div className="flex flex-col gap-10">
      <Header c={c} />

      {c.explanation && <AiNote text={c.explanation} />}

      <div className="grid grid-cols-3 gap-3">
        {c.images.map((img) => (
          <figure key={img.label} className="flex flex-col gap-1.5">
            <div className="flex aspect-[4/3] items-center justify-center overflow-hidden rounded-md bg-muted">
              {img.src ? (
                <img
                  src={img.src}
                  alt={img.label}
                  className="size-full object-cover"
                />
              ) : (
                <span className="text-xs text-muted-foreground">
                  Chưa có ảnh
                </span>
              )}
            </div>
            <figcaption className="text-xs text-muted-foreground">
              {img.label}
            </figcaption>
          </figure>
        ))}
      </div>

      <div className="grid gap-10 xl:grid-cols-[1fr_320px]">
        <Section title="Kiểm tra">
          <ul className="flex flex-col divide-y border-y">
            {flagged.map((r) => (
              <CheckRow key={r.check} r={r} />
            ))}
          </ul>
          {passed.length > 0 && (
            <details className="group">
              <summary className="cursor-pointer list-none text-sm text-muted-foreground hover:text-foreground">
                {flagged.length > 0
                  ? `${passed.length} kiểm tra khác đạt`
                  : `Cả ${passed.length} kiểm tra đạt`}
                <span className="ml-1 inline-block transition-transform group-open:rotate-90">
                  ›
                </span>
              </summary>
              <ul className="mt-2 flex flex-col divide-y border-y">
                {passed.map((r) => (
                  <CheckRow key={r.check} r={r} />
                ))}
              </ul>
            </details>
          )}
        </Section>

        <Section title="Thông tin trên thẻ">
          <dl className="flex flex-col divide-y border-y text-sm">
            {c.fields.map((f) => (
              <div key={f.key} className="flex flex-col gap-0.5 py-2">
                <dt className="text-xs text-muted-foreground">{f.label}</dt>
                <dd>
                  {f.value}
                  {f.value !== f.read && (
                    <span className="block text-xs text-muted-foreground">
                      Khách sửa, thẻ đọc:{" "}
                      <span className="line-through">{f.read}</span>
                    </span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </Section>
      </div>

      {spans.length > 0 && (
        <Section title="Các bước xử lý" note={duration(traceDuration)}>
          <AgentLoop
            spans={spans}
            durationMs={traceDuration}
            llmMs={traceQuery.data?.trace.llm_ms}
          />
          <Trace spans={spans} />
        </Section>
      )}

      <Section title="Quyết định">
        {c.reviewer_decision ? (
          <DecisionRecord
            label={REVIEW_ACTION[c.reviewer_decision.action]}
            reason={c.reviewer_decision.reason}
            by={c.reviewer_decision.by}
            at={c.reviewer_decision.at}
          />
        ) : (
          <DecisionForm
            key={c.id}
            options={OPTIONS}
            pending={decide.isPending}
            onSubmit={(action, reason) => decide.mutate({ action, reason })}
          />
        )}
      </Section>
    </div>
  )
}

/** A check: its name and, when it did not pass, why; its score on the bar; its status. */
function CheckRow({ r }: { r: CheckResult }) {
  const reason = r.reasons.map((x) => REASON_LABEL[x]).find(Boolean)
  return (
    <li className="flex items-center gap-4 py-2.5">
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">
          {CHECK_LABEL[r.check] ?? r.check}
        </span>
        {reason && (
          <span className="block text-xs text-muted-foreground">{reason}</span>
        )}
      </span>
      <ScoreBar r={r} />
      <span className="w-10 text-right text-sm tabular-nums">
        {score(r.score)}
      </span>
      <span className="w-20">
        <StatusBadge status={r.status} />
      </span>
    </li>
  )
}

function Header({ c }: { c: ReviewCase }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold tracking-tight">
          {c.applicant.full_name}
        </h1>
        <OutcomeBadge outcome={c.decision.outcome} />
        {c.decision.flags.map((f) => (
          <span
            key={f}
            className="rounded-md bg-muted px-1.5 py-0.5 text-xs font-medium"
          >
            {FLAG_LABEL[f]}
          </span>
        ))}
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <span>{c.id}</span>
        <span>{c.applicant.email}</span>
        <span>CCCD {c.applicant.masked_id}</span>
        <span>{dateTime(c.opened_at)}</span>
        {c.decision.trace_id && (
          <Link
            to="/log"
            search={{ trace: c.decision.trace_id }}
            className="hover:text-foreground hover:underline"
          >
            Xem lượt chạy
          </Link>
        )}
      </p>
    </div>
  )
}
