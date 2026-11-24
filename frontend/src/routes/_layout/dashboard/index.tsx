import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ChevronRight } from "lucide-react"

import { type Case, CasesService, type QueueItem } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { FLAG_LABEL } from "@/lib/flags"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Dashboard,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Review queue · Agentic eKYC" }] }),
})

function Dashboard() {
  const queue = useQuery({
    queryKey: ["review-queue"],
    queryFn: async () => {
      // The queue is the work waiting for a person: open and claimed cases, not decided ones.
      const query = {
        status: ["open", "in_review"] as Case["status"][],
        limit: 500,
      }
      const [onboarding, alerts] = await Promise.all([
        CasesService.readQueue({ query: { ...query, kind: "onboarding" } }),
        CasesService.readQueue({
          query: { ...query, kind: "transaction_alert" },
        }),
      ])
      return [...onboarding.data, ...alerts.data]
    },
  })
  const items = queue.data ?? []
  const count = (outcome: "AMBER" | "RED") =>
    items.filter((item) => item.decision?.outcome === outcome).length

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Review queue"
        description="Cases the policy did not approve on its own. You make the decision."
      />

      <dl className="flex flex-wrap gap-x-10 gap-y-4">
        {[
          {
            term: "Open",
            value: items.filter((i) => i.case.status === "open").length,
          },
          {
            term: "In review",
            value: items.filter((i) => i.case.status === "in_review").length,
          },
          { term: "Amber", value: count("AMBER") },
          { term: "Red", value: count("RED") },
        ].map((s) => (
          <div key={s.term} className="flex flex-col gap-0.5">
            <dt className="text-xs text-muted-foreground">{s.term}</dt>
            <dd className="text-2xl font-semibold tabular-nums">{s.value}</dd>
          </div>
        ))}
      </dl>

      {queue.isPending ? (
        <p className="border-y py-12 text-center text-sm text-muted-foreground">
          Loading review cases…
        </p>
      ) : queue.isError ? (
        <p className="border-y py-12 text-center text-sm text-destructive">
          The review queue could not be loaded.
        </p>
      ) : items.length === 0 ? (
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
              <TableHead>Reasons</TableHead>
              <TableHead>Kind</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Opened</TableHead>
              <TableHead className="w-8" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((item: QueueItem) => {
              const c = item.case
              const decision = item.decision
              return (
                <TableRow key={c.case_id} className="group relative">
                  <TableCell className="font-medium">
                    <Link
                      to="/dashboard/$caseId"
                      params={{ caseId: c.case_id }}
                      className="after:absolute after:inset-0 focus-visible:underline focus-visible:outline-none"
                    >
                      {c.case_id}
                    </Link>
                  </TableCell>
                  <TableCell>
                    {decision ? (
                      <OutcomeBadge outcome={decision.outcome} />
                    ) : (
                      "Pending"
                    )}
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {item.alert
                      ? `Score ${item.alert.score ?? "unavailable"} · account ${item.alert.account_id}`
                      : decision?.flags?.map((f) => FLAG_LABEL[f]).join(", ") ||
                        "None"}
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {c.kind === "onboarding" ? "Applicant" : "Alert"}
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {c.status.replace("_", " ")}
                  </TableCell>
                  <TableCell className="text-right tabular-nums text-muted-foreground">
                    {new Date(c.opened_at).toLocaleTimeString([], {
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
