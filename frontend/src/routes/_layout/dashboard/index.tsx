import { createFileRoute, Link } from "@tanstack/react-router"

import {
  MockDataBadge,
  OutcomeBadge,
  StatusBadge,
} from "@/components/Dashboard/badges"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { requireRole } from "@/lib/role"
import { CHECKS, MOCK_CASES } from "@/mocks/ekyc"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Dashboard,
  beforeLoad: requireRole("reviewer", "admin"),
  head: () => ({ meta: [{ title: "Review queue - Agentic eKYC" }] }),
})

function label(check: string) {
  return CHECKS.find((c) => c.name === check)?.label ?? check
}

function Dashboard() {
  const count = (o: string) =>
    MOCK_CASES.filter((c) => c.decision.outcome === o).length
  const stats = [
    { title: "Open cases", value: MOCK_CASES.length },
    { title: "AMBER", value: count("AMBER") },
    { title: "RED", value: count("RED") },
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Review queue</h1>
        <MockDataBadge />
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {stats.map((s) => (
          <Card key={s.title}>
            <CardHeader>
              <CardTitle className="text-sm font-medium text-muted-foreground">
                {s.title}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-3xl font-semibold tabular-nums">
              {s.value}
            </CardContent>
          </Card>
        ))}
      </div>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Case</TableHead>
            <TableHead>ID number</TableHead>
            <TableHead>Outcome</TableHead>
            <TableHead>Flagged checks</TableHead>
            <TableHead>Opened</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {MOCK_CASES.map((c) => (
            <TableRow key={c.case.case_id}>
              <TableCell>
                <Link
                  to="/dashboard/$caseId"
                  params={{ caseId: c.case.case_id }}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {c.case.case_id}
                </Link>
              </TableCell>
              <TableCell className="font-mono">{c.maskedId}</TableCell>
              <TableCell>
                <OutcomeBadge outcome={c.decision.outcome} />
              </TableCell>
              <TableCell>
                <div className="flex flex-wrap gap-1">
                  {c.results
                    .filter((r) => r.status !== "pass")
                    .map((r) => (
                      <span key={r.check} className="flex items-center gap-1">
                        <span className="text-sm">{label(r.check)}</span>
                        <StatusBadge status={r.status} />
                      </span>
                    ))}
                </div>
              </TableCell>
              <TableCell className="text-muted-foreground">
                {new Date(c.case.opened_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
