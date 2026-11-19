import { createFileRoute, Link, notFound } from "@tanstack/react-router"
import { ArrowLeft } from "lucide-react"
import type { ReactNode } from "react"

import { PageHeader } from "@/components/Common/PageHeader"
import {
  MockDataBadge,
  OutcomeBadge,
  StatusBadge,
} from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { requireApp } from "@/lib/role"
import {
  CHECKS,
  type CheckResult,
  FLAG_LABEL,
  findMockCase,
} from "@/mocks/ekyc"

export const Route = createFileRoute("/_layout/dashboard/$caseId")({
  component: CaseView,
  beforeLoad: requireApp("staff"),
  loader: ({ params }) => {
    const found = findMockCase(params.caseId)
    if (!found) throw notFound()
    return found
  },
  head: ({ params }) => ({
    meta: [{ title: `${params.caseId} · Agentic eKYC` }],
  }),
})

function fmt(n: number | null) {
  return n === null ? "n/a" : n.toFixed(2)
}

/** "≥ 0.60" when a higher score is safer, "< 0.50" when a higher score is riskier. */
function passWhen(r: CheckResult) {
  if (r.threshold === null) return "n/a"
  return `${r.direction === "higher_is_safer" ? "≥" : "<"} ${fmt(r.threshold)}`
}

function Section({
  title,
  note,
  children,
}: {
  title: string
  note?: string
  children: ReactNode
}) {
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold">{title}</h2>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>
      {children}
    </section>
  )
}

function CaseView() {
  const {
    case: c,
    maskedId,
    results,
    decision,
    explanation,
  } = Route.useLoaderData()

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <Link
          to="/dashboard"
          className="flex w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" /> Review queue
        </Link>
        <PageHeader
          title={c.case_id}
          meta={
            <>
              <OutcomeBadge outcome={decision.outcome} />
              <MockDataBadge />
            </>
          }
          description={
            <span className="flex flex-wrap gap-x-4 gap-y-1">
              <span>
                ID ending <span className="font-mono">{maskedId}</span>
              </span>
              {decision.flags.length > 0 && (
                <span>
                  {decision.flags.map((f) => FLAG_LABEL[f]).join(", ")}
                </span>
              )}
              <span>Policy {decision.policy_version}</span>
            </span>
          }
        />
      </div>

      <Section
        title="Checks"
        note="Scores come from deterministic checks. The grey zone is the uncertain band."
      >
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-10">#</TableHead>
              <TableHead>Check</TableHead>
              <TableHead className="text-right">Score</TableHead>
              <TableHead>Pass when</TableHead>
              <TableHead>Grey zone</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Reasons</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {CHECKS.map(({ name, number, label }) => {
              const r = results.find((x) => x.check === name)
              if (!r) return null
              return (
                <TableRow key={name} className="hover:bg-transparent">
                  <TableCell className="tabular-nums text-muted-foreground">
                    {number}
                  </TableCell>
                  <TableCell className="font-medium">{label}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {fmt(r.score)}
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {passWhen(r)}
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {r.grey_zone
                      ? `${fmt(r.grey_zone[0])} to ${fmt(r.grey_zone[1])}`
                      : "n/a"}
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={r.status} />
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {r.reasons.join(", ")}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </Section>

      <div className="grid gap-10 lg:grid-cols-2">
        <Section title="Rule trace" note="Why the policy chose this outcome.">
          <ol className="flex flex-col divide-y border-y">
            {decision.rule_trace.map((hit) => (
              <li
                key={hit.rule}
                className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-3 font-mono text-sm"
              >
                <span className="font-semibold">{hit.rule}</span>
                <span className="text-muted-foreground">
                  {Object.entries(hit.inputs)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(", ")}
                </span>
                <span className="ml-auto">→ {hit.effect}</span>
              </li>
            ))}
          </ol>
        </Section>

        <Section
          title="Note from the assistant"
          note="AI-written, not binding."
        >
          <p className="rounded-md bg-muted px-4 py-3 text-sm leading-relaxed">
            {explanation}
          </p>
          <p className="text-xs text-muted-foreground">
            Check every number against the scores above before you rely on it.
          </p>
        </Section>
      </div>

      <Section
        title="Decision"
        note="Not connected yet: decisions need the review API."
      >
        <div className="flex flex-wrap gap-2 border-t pt-4">
          <Button disabled>Approve</Button>
          <Button variant="outline" disabled>
            Request documents
          </Button>
          <Button variant="outline" disabled className="text-destructive">
            Reject
          </Button>
        </div>
      </Section>
    </div>
  )
}
