import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { toast } from "sonner"

import { decideCase, getCase } from "@/api/ekyc"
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
  REVIEW_ACTION,
} from "@/components/Staff/labels"
import { AiNote, Section } from "@/components/Staff/Section"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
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

/** "≥ 0,60" when a higher score is safer, "< 0,50" when it is riskier. */
function passWhen(r: CheckResult) {
  if (r.threshold === null) return "–"
  return `${r.direction === "higher_is_safer" ? "≥" : "<"} ${score(r.threshold)}`
}

function CaseView() {
  const { caseId } = Route.useParams()
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ["case", caseId],
    queryFn: () => getCase(caseId),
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

  return (
    <div className="flex flex-col gap-8">
      <Header c={c} />

      <div className="grid grid-cols-3 gap-3">
        {c.images.map((img) => (
          <figure key={img.label} className="flex flex-col gap-1.5">
            <div className="flex aspect-[4/3] items-center justify-center overflow-hidden rounded-md border bg-muted">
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

      <div className="grid gap-8 xl:grid-cols-[1fr_320px]">
        <Section
          title="Kiểm tra"
          note="Vùng xám là khoảng điểm chưa chắc chắn."
        >
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Kiểm tra</TableHead>
                <TableHead className="text-right">Điểm</TableHead>
                <TableHead>Đạt khi</TableHead>
                <TableHead>Kết quả</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {c.results.map((r) => (
                <TableRow key={r.check} className="hover:bg-transparent">
                  <TableCell className="font-medium">
                    {CHECK_LABEL[r.check] ?? r.check}
                    {r.reasons.length > 0 && (
                      <span className="block text-xs font-normal text-muted-foreground">
                        {r.reasons.join(", ")}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {score(r.score)}
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {passWhen(r)}
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={r.status} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>

        <div className="flex flex-col gap-8">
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
          {c.decision.rule_trace.length > 0 && (
            <Section title="Vì sao cần người duyệt">
              <ul className="flex flex-col gap-1 font-mono text-xs">
                {c.decision.rule_trace.map((h) => (
                  <li key={h.rule} className="flex justify-between gap-2">
                    <span>
                      {h.rule}{" "}
                      <span className="text-muted-foreground">
                        {Object.entries(h.inputs)
                          .filter(([k]) => k !== "status")
                          .map(([k, v]) => `${CHECK_LABEL[k] ?? k} ${v}`)
                          .join(", ")}
                      </span>
                    </span>
                    <span>→ {h.effect}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      </div>

      <Section title="Ghi chú">
        <AiNote text={c.explanation} />
      </Section>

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

function Header({ c }: { c: ReviewCase }) {
  return (
    <div className="flex flex-col gap-2 border-b pb-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">
          {c.applicant.full_name}
        </h1>
        <OutcomeBadge outcome={c.decision.outcome} />
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <span className="font-mono">{c.id}</span>
        <span>{c.applicant.email}</span>
        <span>
          CCCD <span className="font-mono">{c.applicant.masked_id}</span>
        </span>
        <span>{dateTime(c.opened_at)}</span>
      </p>
      {c.decision.flags.length > 0 && (
        <p className="flex flex-wrap gap-1.5 pt-1">
          {c.decision.flags.map((f) => (
            <span key={f} className="rounded-md border px-1.5 py-0.5 text-xs">
              {FLAG_LABEL[f]}
            </span>
          ))}
        </p>
      )}
    </div>
  )
}
