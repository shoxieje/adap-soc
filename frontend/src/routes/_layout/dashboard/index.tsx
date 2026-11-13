import { createFileRoute, Link } from "@tanstack/react-router"
import { ChevronRight } from "lucide-react"

import { PageHeader } from "@/components/Common/PageHeader"
import { MockDataBadge, OutcomeBadge } from "@/components/Dashboard/badges"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { requireApp } from "@/lib/role"
import { CHECKS, MOCK_CASES, type Outcome } from "@/mocks/ekyc"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Dashboard,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Review queue · Agentic eKYC" }] }),
})

function label(check: string) {
  return CHECKS.find((c) => c.name === check)?.label ?? check
}

function Dashboard() {
  const count = (o: Outcome) =>
    MOCK_CASES.filter((c) => c.decision.outcome === o).length

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Review queue"
        meta={<MockDataBadge />}
        description="Cases the policy did not approve on its own. You make the decision."
      />

      <dl className="flex flex-wrap gap-x-10 gap-y-4">
        {[
          { term: "Open", value: MOCK_CASES.length },
          { term: "Amber", value: count("AMBER") },
          { term: "Red", value: count("RED") },
        ].map((s) => (
          <div key={s.term} className="flex flex-col gap-0.5">
            <dt className="text-xs text-muted-foreground">{s.term}</dt>
            <dd className="text-2xl font-semibold tabular-nums">{s.value}</dd>
          </div>
        ))}
      </dl>

      {MOCK_CASES.length === 0 ? (
        <p className="border-y py-12 text-center text-sm text-muted-foreground">
          Nothing to review. New cases appear here as soon as the policy routes
          them to a person.
        </p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Case</TableHead>
              <TableHead>Outcome</TableHead>
              <TableHead>Flagged checks</TableHead>
              <TableHead>ID</TableHead>
              <TableHead className="text-right">Opened</TableHead>
              <TableHead className="w-8" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {MOCK_CASES.map((c) => {
              const flagged = c.results.filter((r) => r.status !== "pass")
              return (
                <TableRow key={c.case.case_id} className="group relative">
                  <TableCell className="font-medium">
                    <Link
                      to="/dashboard/$caseId"
                      params={{ caseId: c.case.case_id }}
                      className="after:absolute after:inset-0 focus-visible:underline focus-visible:outline-none"
                    >
                      {c.case.case_id}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <OutcomeBadge outcome={c.decision.outcome} />
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {flagged.map((r) => label(r.check)).join(", ") || "None"}
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {c.maskedId}
                  </TableCell>
                  <TableCell className="text-right tabular-nums text-muted-foreground">
                    {new Date(c.case.opened_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </TableCell>
                  <TableCell>
                    <ChevronRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      )}
    </div>
  )
}
