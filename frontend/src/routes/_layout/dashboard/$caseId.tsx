import { createFileRoute, Link, notFound } from "@tanstack/react-router"
import { ArrowLeft, Sparkles } from "lucide-react"

import {
  MockDataBadge,
  OutcomeBadge,
  StatusBadge,
} from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { requireRole } from "@/lib/role"
import { CHECKS, type CheckResult, findMockCase } from "@/mocks/ekyc"

export const Route = createFileRoute("/_layout/dashboard/$caseId")({
  component: CaseView,
  beforeLoad: requireRole("reviewer", "admin"),
  loader: ({ params }) => {
    const found = findMockCase(params.caseId)
    if (!found) throw notFound()
    return found
  },
  head: ({ params }) => ({
    meta: [{ title: `${params.caseId} - Agentic eKYC` }],
  }),
})

function fmt(n: number | null) {
  return n === null ? "—" : n.toFixed(2)
}

/** "≥ 0.60" when a higher score is safer, "< 0.50" when a higher score is riskier. */
function passWhen(r: CheckResult) {
  if (r.threshold === null) return "—"
  return `${r.direction === "higher_is_safer" ? "≥" : "<"} ${fmt(r.threshold)}`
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
    <div className="flex flex-col gap-6">
      <Link
        to="/dashboard"
        className="flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" /> Review queue
      </Link>

      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{c.case_id}</h1>
        <OutcomeBadge outcome={decision.outcome} />
        <MockDataBadge />
        <span className="font-mono text-sm text-muted-foreground">
          ID {maskedId}
        </span>
        <span className="text-sm text-muted-foreground">
          policy {decision.policy_version}
        </span>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Checks</CardTitle>
          <CardDescription>
            Scores come from deterministic checks. The grey zone is the
            confidence-warning band.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead>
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
                  <TableRow key={name}>
                    <TableCell className="text-muted-foreground">
                      {number}
                    </TableCell>
                    <TableCell>{label}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {fmt(r.score)}
                    </TableCell>
                    <TableCell className="font-mono">{passWhen(r)}</TableCell>
                    <TableCell className="font-mono text-muted-foreground">
                      {r.grey_zone
                        ? `${fmt(r.grey_zone[0])}–${fmt(r.grey_zone[1])}`
                        : "—"}
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={r.status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {r.reasons.join(", ")}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Rule trace</CardTitle>
            <CardDescription>
              Why the policy chose this outcome.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {decision.rule_trace.map((hit) => (
              <div
                key={hit.rule}
                className="flex flex-wrap items-center gap-2 font-mono text-sm"
              >
                <span className="font-semibold">{hit.rule}</span>
                <span className="text-muted-foreground">
                  {Object.entries(hit.inputs)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(", ")}
                </span>
                <span>→ {hit.effect}</span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="border-dashed">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="size-4" /> Agent explanation
            </CardTitle>
            <CardDescription>
              AI-written and non-binding. Check it against the scores above.
            </CardDescription>
          </CardHeader>
          <CardContent className="text-sm leading-relaxed">
            {explanation}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Decision</CardTitle>
          <CardDescription>
            Not connected yet: decisions need the HITL API.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Button disabled>Approve</Button>
          <Button variant="destructive" disabled>
            Reject
          </Button>
          <Button variant="outline" disabled>
            Request more documents
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
