import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import {
  ArrowLeft,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Lock,
  Sparkles,
} from "lucide-react"
import { toast } from "sonner"

import {
  decideAlert,
  getAlert,
  getNames,
  getNetwork,
  getTrace,
  investigateAlert,
} from "@/api/ekyc"
import type { AlertAction, AmlAlert } from "@/api/types"
import { alertReferences } from "@/components/References/alertReferences"
import { RefText, RuleRef } from "@/components/References/RefText"
import { buildRuleMap } from "@/components/References/references"
import {
  ALERT_OPTIONS,
  DecisionForm,
  DecisionRecord,
  withPresets,
} from "@/components/Staff/DecisionForm"
import { EgoGraph } from "@/components/Staff/EgoGraph"
import { InvestigationNotePanel } from "@/components/Staff/InvestigationNotePanel"
import { ALERT_ACTION, CHANNEL } from "@/components/Staff/labels"
import { MoneyTrail } from "@/components/Staff/MoneyTrail"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Section } from "@/components/Staff/Section"
import { AgentLoop, duration, Trace, traceEnd } from "@/components/Staff/Trace"
import { Button } from "@/components/ui/button"
import { LoadingButton } from "@/components/ui/loading-button"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { accountNumber, dateTime, money, score, time, vnd } from "@/lib/format"
import { useI18n } from "@/lib/i18n"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/network_/alerts/$alertId")({
  component: AlertView,
  beforeLoad: requireApp("staff"),
  head: ({ params }) => ({
    meta: [{ title: `${params.alertId} · Adap SOC` }],
  }),
})

function AlertView() {
  const { tx, t } = useI18n()
  const { alertId } = Route.useParams()
  const queryClient = useQueryClient()
  const { next } = useNeighbours(alertId)
  const query = useQuery({
    queryKey: ["alert", alertId],
    queryFn: () => getAlert(alertId),
  })
  const traceId = query.data?.trace_id ?? null
  // a replayed day's trace holds every alert's investigation: ask for this alert's only
  const traceRoot = query.data?.trace_root ?? null
  const traceQuery = useQuery({
    queryKey: ["trace", traceId, traceRoot],
    queryFn: () => getTrace(traceId as string, traceRoot),
    enabled: Boolean(traceId) && (query.data?.trace.length ?? 0) === 0,
  })
  const names = useQuery({ queryKey: ["names"], queryFn: getNames })
  const decide = useMutation({
    mutationFn: (b: { action: AlertAction; note: string | null }) =>
      decideAlert(alertId, b),
    onSuccess: (a, b) => {
      queryClient.setQueryData(["alert", alertId], a)
      queryClient.invalidateQueries({ queryKey: ["queue"] })
      queryClient.invalidateQueries({ queryKey: ["network"] })
      queryClient.invalidateQueries({ queryKey: ["view", "aml-clusters"] })
      toast.success(
        tx(
          `Recorded: ${ALERT_ACTION[b.action]}`,
          `Đã ghi: ${ALERT_ACTION[b.action]}`,
        ),
      )
    },
  })
  const runAgent = useMutation({
    mutationFn: () => investigateAlert(alertId),
    onSuccess: () => {
      toast.success(
        tx(
          "Alert sent to the AI Assistant for investigation.",
          "Đã gửi cảnh báo cho Trợ lý AI điều tra.",
        ),
      )
      for (const delay of [1500, 3500, 6500]) {
        setTimeout(() => {
          queryClient.invalidateQueries({ queryKey: ["alert", alertId] })
          queryClient.invalidateQueries({ queryKey: ["trace"] })
        }, delay)
      }
    },
  })

  if (query.isError)
    return (
      <div className="flex flex-col gap-6">
        <AlertNav alertId={alertId} />
        <p className="py-12 text-center text-sm text-muted-foreground">
          <span>{tx("Could not load data.", "Không tải được dữ liệu.")} </span>
          <button
            type="button"
            onClick={() => query.refetch()}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            {t("common.retry")}
          </button>
        </p>
      </div>
    )
  if (query.isPending) return <AlertSkeleton alertId={alertId} />
  const a = query.data
  const refs = alertReferences(a.rules)
  const spans = a.trace.length > 0 ? a.trace : (traceQuery.data?.spans ?? [])
  const traceDuration = traceQuery.data?.trace.duration_ms ?? traceEnd(spans)
  const who = (id: string | null) =>
    id
      ? (names.data?.[id]?.holder ?? id)
      : tx("External bank", "Ngân hàng khác")

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <AlertNav alertId={alertId} />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <Header a={a} />
          <LoadingButton
            size="sm"
            variant="outline"
            loading={runAgent.isPending}
            onClick={() => runAgent.mutate()}
          >
            <Sparkles className="size-3.5" />
            {tx("Run AI investigation", "Chạy Trợ lý AI điều tra")}
          </LoadingButton>
        </div>
      </div>

      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-6">
          {a.note && <InvestigationNotePanel note={a.note} refs={refs} />}
          <Section
            title={tx("Money flow", "Dòng tiền")}
            note={`${dateTime(a.window.from)} – ${time(a.window.to)}`}
          >
            <div>
              <EgoGraph
                center={a.account.id}
                transactions={a.transactions}
                names={names.data ?? {}}
              />
            </div>
          </Section>
          {a.onward.length > 0 && (
            <Section
              title={tx(
                "Where recipients forwarded funds",
                "Người nhận chuyển tiếp cho ai",
              )}
              note={tx("within 6 hours", "trong 6 giờ sau")}
            >
              <MoneyTrail
                center={a.account.id}
                transactions={a.transactions}
                onward={a.onward}
                names={names.data ?? {}}
              />
            </Section>
          )}
          <Section
            title={tx("Transactions in alert", "Giao dịch trong cảnh báo")}
            note={tx(
              `${a.transactions.length} transactions`,
              `${a.transactions.length} giao dịch`,
            )}
          >
            <div className="max-h-80 overflow-y-auto">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>{tx("Time", "Giờ")}</TableHead>
                    <TableHead>{tx("From", "Từ")}</TableHead>
                    <TableHead>{tx("To", "Đến")}</TableHead>
                    <TableHead>{tx("Channel", "Kênh")}</TableHead>
                    <TableHead className="text-right">
                      {tx("Amount", "Số tiền")}
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {a.transactions.map((txn) => (
                    <TableRow key={txn.id} className="hover:bg-transparent">
                      <TableCell className="tabular-nums text-muted-foreground">
                        {time(txn.at)}
                      </TableCell>
                      <TableCell
                        className={cn(
                          txn.from === a.account.id && "font-medium",
                        )}
                      >
                        {who(txn.from)}
                      </TableCell>
                      <TableCell
                        className={cn(txn.to === a.account.id && "font-medium")}
                      >
                        {who(txn.to)}
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {CHANNEL[txn.channel]}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {money(txn.amount, txn.currency)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Section>
          {spans.length > 0 && (
            <details className="group border-t pt-4">
              <summary className="flex cursor-pointer list-none items-baseline gap-2 text-base font-medium">
                {tx("Processing steps", "Các bước xử lý")}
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

        <aside className="flex flex-col gap-6 xl:self-stretch">
          {/* Only the decision stays in view; the evidence under it scrolls with the page. */}
          <div className="z-10 bg-background xl:sticky xl:top-13 xl:-mt-5 xl:pt-5">
            <Section title={tx("Decision", "Quyết định")}>
              {a.decision ? (
                <div className="flex flex-col gap-3">
                  <DecisionRecord
                    label={ALERT_ACTION[a.decision.action]}
                    reason={a.decision.note}
                    by={a.decision.by}
                    at={a.decision.at}
                  />
                  {next ? (
                    <Button asChild className="w-full">
                      <Link
                        to="/network/alerts/$alertId"
                        params={{ alertId: next }}
                      >
                        {tx("Next alert", "Cảnh báo tiếp")}
                        <ArrowRight />
                      </Link>
                    </Button>
                  ) : (
                    <p className="text-center text-xs text-muted-foreground">
                      {tx("No more alerts waiting", "Không còn cảnh báo chờ")}
                    </p>
                  )}
                </div>
              ) : (
                <DecisionForm
                  key={a.id}
                  // the rules the alert hit, as reasons to watch or lock
                  options={withPresets(ALERT_OPTIONS, {
                    watch: a.rules.map((r) => r.label),
                    lock: a.rules.map((r) => r.label),
                  })}
                  pending={decide.isPending}
                  onSubmit={(action, note) => decide.mutate({ action, note })}
                />
              )}
            </Section>
          </div>
          <Section
            title={tx("Triggered rules", "Quy tắc bị chạm")}
            variant="plain"
          >
            {a.rules.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {tx(
                  "No rules triggered — flagged by the risk model only.",
                  "Không quy tắc nào. Chỉ mô hình báo.",
                )}
              </p>
            ) : (
              <ul className="flex flex-col divide-y border-y">
                {a.rules.map((r) => {
                  const rule = refs.citedRules.get(r.code)
                  return (
                    <li key={r.code} className="flex flex-col gap-0.5 py-2">
                      <span className="text-sm font-medium">
                        {rule ? (
                          <RuleRef rule={rule} label={r.label} />
                        ) : (
                          r.label
                        )}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        <RefText text={r.detail} refs={refs} />
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}
          </Section>
          <Section
            title={tx("Risk factors", "Mô hình dựa vào")}
            variant="plain"
          >
            <Shap items={a.shap} />
          </Section>
        </aside>
      </div>
    </div>
  )
}

function AlertSkeleton({ alertId }: { alertId: string }) {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <AlertNav alertId={alertId} />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <Skeleton className="h-7 w-44" />
              <Skeleton className="h-5 w-14 rounded-full" />
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
              <span className="font-mono text-xs">{alertId}</span>
              <Skeleton className="h-3.5 w-28" />
              <Skeleton className="h-3.5 w-32" />
              <Skeleton className="h-3.5 w-28" />
            </div>
          </div>
          <LoadingButton size="sm" variant="outline" disabled>
            <Sparkles className="size-3.5" />
            {tx("Run AI investigation", "Chạy Trợ lý AI điều tra")}
          </LoadingButton>
        </div>
      </div>

      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-6">
          <div className="flex flex-col gap-2">
            <Skeleton className="h-4 w-4/5 max-w-2xl" />
            <Skeleton className="h-4 w-3/5 max-w-xl" />
          </div>
          <Section
            title={tx("Money flow", "Dòng tiền")}
            note={<Skeleton className="h-3.5 w-36" />}
          >
            <div className="grid aspect-[720/220] grid-cols-[1fr_auto_1fr] items-center gap-8 px-10 py-6">
              <div className="flex flex-col items-end gap-4">
                <Skeleton className="h-3.5 w-28" />
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 w-32" />
              </div>
              <div className="flex flex-col items-center gap-2">
                <Skeleton className="size-5 rounded-full" />
                <Skeleton className="h-3.5 w-24" />
              </div>
              <div className="flex flex-col items-start gap-4">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 w-32" />
                <Skeleton className="h-3.5 w-20" />
              </div>
            </div>
          </Section>

          <Section
            title={tx("Transactions in alert", "Giao dịch trong cảnh báo")}
            note={<Skeleton className="h-3.5 w-20" />}
          >
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>{tx("Time", "Giờ")}</TableHead>
                  <TableHead>{tx("From", "Từ")}</TableHead>
                  <TableHead>{tx("To", "Đến")}</TableHead>
                  <TableHead>{tx("Channel", "Kênh")}</TableHead>
                  <TableHead className="text-right">
                    {tx("Amount", "Số tiền")}
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {[
                  { id: "t1", from: "w-28", to: "w-32", amt: "w-16" },
                  { id: "t2", from: "w-36", to: "w-24", amt: "w-20" },
                  { id: "t3", from: "w-24", to: "w-36", amt: "w-14" },
                  { id: "t4", from: "w-32", to: "w-28", amt: "w-16" },
                  { id: "t5", from: "w-28", to: "w-32", amt: "w-20" },
                ].map((r) => (
                  <TableRow key={r.id} className="hover:bg-transparent">
                    <TableCell>
                      <Skeleton className="h-4 w-12" />
                    </TableCell>
                    <TableCell>
                      <Skeleton className={cn("h-4", r.from)} />
                    </TableCell>
                    <TableCell>
                      <Skeleton className={cn("h-4", r.to)} />
                    </TableCell>
                    <TableCell>
                      <Skeleton className="h-4 w-20" />
                    </TableCell>
                    <TableCell className="text-right">
                      <Skeleton className={cn("ml-auto h-4", r.amt)} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        </div>

        <aside className="flex flex-col gap-6">
          <Section title={tx("Decision", "Quyết định")}>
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
          </Section>

          <Section
            title={tx("Triggered rules", "Quy tắc bị chạm")}
            variant="plain"
          >
            <ul className="flex flex-col divide-y border-y">
              {[
                { id: "r1", t: "w-40", d: "w-56" },
                { id: "r2", t: "w-32", d: "w-48" },
                { id: "r3", t: "w-44", d: "w-52" },
              ].map((r) => (
                <li key={r.id} className="flex flex-col gap-1.5 py-2.5">
                  <Skeleton className={cn("h-4", r.t)} />
                  <Skeleton className={cn("h-3", r.d)} />
                </li>
              ))}
            </ul>
          </Section>

          <Section
            title={tx("Risk factors", "Mô hình dựa vào")}
            variant="plain"
          >
            <ul className="flex flex-col divide-y border-y">
              {[
                { id: "s1", l: "w-36", b: "w-4/5" },
                { id: "s2", l: "w-28", b: "w-3/5" },
                { id: "s3", l: "w-40", b: "w-1/2" },
                { id: "s4", l: "w-32", b: "w-1/3" },
              ].map((s) => (
                <li key={s.id} className="flex flex-col gap-1.5 py-2">
                  <div className="flex items-baseline justify-between gap-3">
                    <Skeleton className={cn("h-4", s.l)} />
                    <Skeleton className="h-3 w-14" />
                  </div>
                  <div className="h-1 rounded-full bg-muted">
                    <Skeleton className={cn("h-full rounded-full", s.b)} />
                  </div>
                </li>
              ))}
            </ul>
          </Section>
        </aside>
      </div>
    </div>
  )
}

/** Back to the list, and previous / next in the order of the list on AML: clusters by
 * risk, each cluster's alerts in turn. */
function AlertNav({ alertId }: { alertId: string }) {
  const { tx, t, intlLocale: localeTag } = useI18n()
  const queryClient = useQueryClient()
  const { open, at, prev, next } = useNeighbours(alertId)
  const prefetch = (id: string) => {
    void queryClient.prefetchQuery({
      queryKey: ["alert", id],
      queryFn: () => getAlert(id),
      staleTime: 30_000,
    })
  }
  const step = (id: string | undefined, label: string, back: boolean) => {
    const Icon = back ? ChevronLeft : ChevronRight
    return (
      <Button
        variant="outline"
        size="icon-sm"
        asChild={!!id}
        disabled={!id}
        aria-label={!id ? label : undefined}
      >
        {id ? (
          <Link
            to="/network/alerts/$alertId"
            params={{ alertId: id }}
            aria-label={label}
            onMouseEnter={() => prefetch(id)}
            onFocus={() => prefetch(id)}
          >
            <Icon aria-hidden />
          </Link>
        ) : (
          <Icon aria-hidden />
        )}
      </Button>
    )
  }
  return (
    <nav className="flex items-center justify-between gap-4 text-[13px]">
      <Link
        to="/network"
        className="inline-flex w-fit items-center gap-1.5 text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" /> {t("nav.aml")}
      </Link>
      <span className="flex items-center gap-2">
        {at >= 0 && (
          <span className="tabular-nums text-muted-foreground">
            {(at + 1).toLocaleString(localeTag)} /{" "}
            {open.length.toLocaleString(localeTag)} {tx("waiting", "đang chờ")}
          </span>
        )}
        {step(prev, tx("Previous alert", "Cảnh báo trước"), true)}
        {step(next, tx("Next alert", "Cảnh báo tiếp"), false)}
      </span>
    </nav>
  )
}

function Header({ a }: { a: AmlAlert }) {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2.5">
        <h1 className="text-xl font-semibold tracking-tight">
          {a.account.holder}
        </h1>
        <ScoreDot score={a.score} threshold={a.threshold} />
        {a.account.status === "locked" && (
          <span className="inline-flex items-center gap-1 rounded-full border border-foreground px-2.5 py-0.5 text-xs font-medium">
            <Lock className="size-3" /> {tx("Locked", "Đã khoá")}
          </span>
        )}
      </div>
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
        <span className="font-mono text-xs">{a.id}</span>
        <Link
          to="/accounts"
          search={{ open: a.account.id }}
          className="font-mono text-xs hover:text-foreground"
        >
          {accountNumber(a.account.number)}
        </Link>
        {MOCK && (
          <span>
            {tx("Balance", "Số dư")} {vnd(a.account.balance ?? 0)}
          </span>
        )}
        <span className="tabular-nums">{dateTime(a.opened_at)}</span>
        <span>
          {tx("Alert threshold", "Ngưỡng cảnh báo")}{" "}
          <span className="font-mono text-xs">{score(a.threshold, 3)}</span>
        </span>
        {a.trace_id && (
          <Link
            to="/log"
            search={{ trace: a.trace_id }}
            className="text-foreground underline-offset-4 hover:text-primary hover:underline"
          >
            {tx("View run", "Xem lượt chạy")}
          </Link>
        )}
      </p>
    </div>
  )
}

function Shap({ items }: { items: AmlAlert["shap"] }) {
  const { tx } = useI18n()
  const max = Math.max(0.01, ...items.map((s) => Math.abs(s.value)))
  const rules = buildRuleMap(
    items.flatMap((item) =>
      item.code ? [{ ruleId: item.code, nameVi: item.label }] : [],
    ),
  )
  return (
    <ul className="flex flex-col divide-y border-y">
      {items.map((s) => {
        const rule = s.code ? rules.get(s.code) : undefined
        return (
          <li key={s.feature} className="flex flex-col gap-1.5 py-2">
            <span className="flex items-baseline justify-between gap-3 text-sm">
              <span>
                {rule ? <RuleRef rule={rule} label={s.label} /> : s.label}
              </span>
              <span className="shrink-0 text-xs text-muted-foreground">
                {s.value >= 0
                  ? tx("increases risk", "tăng điểm")
                  : tx("lowers risk", "giảm điểm")}
              </span>
            </span>
            <span className="h-1 rounded-full bg-muted">
              <span
                className={cn(
                  "block h-full rounded-full",
                  s.value >= 0 ? "bg-foreground" : "bg-muted-foreground/40",
                )}
                style={{ width: `${(Math.abs(s.value) / max) * 100}%` }}
              />
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** Previous / next among the open alerts. A decided alert has left the list: its next is the
 * first one still open. */
function useNeighbours(alertId: string) {
  const net = useQuery({ queryKey: ["network"], queryFn: getNetwork })
  const open = [...(net.data?.clusters ?? [])]
    .sort((x, y) => (y.score ?? 0) - (x.score ?? 0))
    .flatMap((c) => c.alerts.map((x) => x.case_id))
  const at = open.indexOf(alertId)
  const prev = at > 0 ? open[at - 1] : undefined
  const next =
    (at >= 0 ? open[at + 1] : undefined) ?? open.find((id) => id !== alertId)
  return { open, at, prev, next }
}
