import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowLeft } from "lucide-react"
import { useState } from "react"

import { CasesService, type DecisionIn } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { explanationView } from "@/lib/explanation"
import { FLAG_LABEL } from "@/lib/flags"
import { sendOnce } from "@/lib/idempotent"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/dashboard/$caseId")({
  component: CaseView,
  beforeLoad: requireApp("staff"),
  head: ({ params }) => ({
    meta: [{ title: `${params.caseId} · Agentic eKYC` }],
  }),
})

function CaseView() {
  const { caseId } = Route.useParams()
  // Keyed by case: the reason and any failed action must not follow the reviewer to the next case.
  return <CaseDetail key={caseId} caseId={caseId} />
}

function CaseDetail({ caseId }: { caseId: string }) {
  const queryClient = useQueryClient()
  const [reason, setReason] = useState("")
  const page = useQuery({
    queryKey: ["review-case", caseId],
    queryFn: async () =>
      (await CasesService.readCase({ path: { case_id: caseId } })).data,
  })
  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["review-case", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["review-queue"] }),
    ])
  }
  const claim = useMutation({
    mutationFn: () =>
      sendOnce((headers) =>
        CasesService.claim({ headers, path: { case_id: caseId } }),
      ),
    onSuccess: refresh,
  })
  const decide = useMutation({
    mutationFn: (action: DecisionIn["action"]) =>
      sendOnce((headers) =>
        CasesService.decide({
          headers,
          path: { case_id: caseId },
          body: { action, reason_code: reason.trim() },
        }),
      ),
    onSuccess: refresh,
  })

  if (page.isPending) return <p>Loading case…</p>
  if (page.isError)
    return <p className="text-destructive">Case could not be loaded.</p>
  const data = page.data
  const latest = data.decisions[data.decisions.length - 1]
  const evidence = explanationView(data.explanation)
  const pending = claim.isPending || decide.isPending

  return (
    <div className="flex flex-col gap-10">
      <Link
        to="/dashboard"
        className="flex w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" /> Review queue
      </Link>
      <PageHeader
        title={data.case.case_id}
        meta={latest && <OutcomeBadge outcome={latest.outcome} />}
        description={`${data.case.kind.replace("_", " ")} · ${data.case.status}`}
      />

      {data.alert && (
        <section className="grid gap-2 border-y py-4 text-sm sm:grid-cols-3">
          <span>Account {data.alert.account_id}</span>
          <span>Score {data.alert.score ?? "unavailable"}</span>
          <span>Threshold {data.alert.threshold ?? "unavailable"}</span>
        </section>
      )}

      <section className="flex flex-col gap-4">
        <h2 className="font-semibold">Evidence and explanation</h2>
        {evidence?.kind === "summary" && (
          <>
            <p className="text-xs text-muted-foreground">
              AI-written, not binding. Check it against the decision history.
            </p>
            <p className="whitespace-pre-wrap rounded-md bg-muted p-4 text-sm leading-relaxed">
              {evidence.text}
            </p>
          </>
        )}
        {evidence?.kind === "transactions" && (
          <div className="flex flex-col gap-4 text-sm">
            <p className="text-xs text-muted-foreground">
              Model {evidence.modelVersion}. Highest-scoring transactions first.
            </p>
            {evidence.items.map((tx) => (
              <div key={tx.transaction_id} className="flex flex-col gap-1">
                <p className="font-medium">
                  {tx.transaction_id} · score {tx.score.toFixed(2)}
                </p>
                <ul className="list-disc pl-5 font-mono text-xs text-muted-foreground">
                  {tx.contributions.map((term) => (
                    <li key={term.feature}>
                      {term.feature}
                      {term.value !== null && ` = ${term.value}`} (
                      {term.shap > 0 ? "+" : ""}
                      {term.shap.toFixed(2)})
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
        {evidence === null && (
          <p className="text-sm text-muted-foreground">
            No explanation is attached.
          </p>
        )}
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="font-semibold">Decision history</h2>
        {data.decisions.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No decision recorded yet.
          </p>
        ) : (
          <ol className="divide-y border-y">
            {data.decisions.map((decision, index) => (
              <li
                key={`${decision.decided_by}-${index}`}
                className="grid gap-2 py-4 text-sm"
              >
                <div className="flex flex-wrap items-center gap-3">
                  <OutcomeBadge outcome={decision.outcome} />
                  <span>{decision.decided_by}</span>
                  {decision.action && (
                    <span>{decision.action.replace("_", " ")}</span>
                  )}
                </div>
                <p>
                  Reason:{" "}
                  {decision.reason_code ??
                    (decision.flags?.map((f) => FLAG_LABEL[f]).join(", ") ||
                      "None")}
                </p>
                {decision.rule_trace.length > 0 && (
                  <ul className="list-disc pl-5 font-mono text-xs text-muted-foreground">
                    {decision.rule_trace.map((hit, hitIndex) => (
                      <li key={`${hit.rule}-${hitIndex}`}>
                        {hit.rule}: {JSON.stringify(hit.inputs)} → {hit.effect}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
        )}
      </section>

      {data.case.status !== "decided" && (
        <section className="flex flex-col gap-4 border-t pt-6">
          <h2 className="font-semibold">Reviewer action</h2>
          {data.case.status === "open" && (
            <Button
              className="w-fit"
              disabled={pending}
              onClick={() => claim.mutate()}
            >
              Claim case
            </Button>
          )}
          <label
            htmlFor="review-reason"
            className="grid max-w-xl gap-2 text-sm"
          >
            Reason code
            <Input
              id="review-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Required, e.g. DOCUMENT_MISMATCH"
              maxLength={64}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={pending || !reason.trim()}
              onClick={() => decide.mutate("approve")}
            >
              Approve
            </Button>
            <Button
              variant="outline"
              disabled={pending || !reason.trim()}
              onClick={() => decide.mutate("request_documents")}
            >
              Request documents
            </Button>
            <Button
              variant="outline"
              className="text-destructive"
              disabled={pending || !reason.trim()}
              onClick={() => decide.mutate("reject")}
            >
              Reject
            </Button>
          </div>
          {(claim.isError || decide.isError) && (
            <p className="text-sm text-destructive">
              The action failed. Refresh and try again.
            </p>
          )}
        </section>
      )}
    </div>
  )
}
