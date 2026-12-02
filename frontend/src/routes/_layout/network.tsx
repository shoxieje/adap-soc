import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import {
  ArrowDownLeft,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  ChevronRight,
  Sparkles,
} from "lucide-react"
import { useMemo, useState } from "react"
import { toast } from "sonner"
import { z } from "zod"

import { decideAlert, getAlert, getNetwork, investigateAlert } from "@/api/ekyc"
import type { AlertAction, Cluster } from "@/api/types"
import {
  type Column,
  localSource,
  StaffTable,
} from "@/components/Data/StaffTable"
import { alertReferences } from "@/components/References/alertReferences"
import { RuleRef } from "@/components/References/RefText"
import { buildRuleMap } from "@/components/References/references"
import { ALERT_OPTIONS, DecisionForm } from "@/components/Staff/DecisionForm"
import { ALERT_ACTION } from "@/components/Staff/labels"
import { NetworkMap, ranker, tone } from "@/components/Staff/NetworkMap"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { AiNote } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ago, day, moneyShort } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/network")({
  component: Network,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ group: z.string().optional() }),
  head: () => ({ meta: [{ title: "Rửa tiền · Agentic KYC/AML" }] }),
})

const n = (x: number) => x.toLocaleString("vi-VN")

/** The holder of the cluster's strongest account. */
function lead(c: Cluster) {
  const id = c.alerts[0]?.account_id
  return c.nodes.find((x) => x.id === id)?.holder ?? id ?? c.id
}
/** Every account in the cluster by holder, strongest first: three names, then how many more. */
function holders(c: Cluster) {
  const names = c.alerts.map(
    (a) => c.nodes.find((x) => x.id === a.account_id)?.holder ?? a.account_id,
  )
  const more = names.length - 3
  return (
    names.slice(0, 3).join(", ") + (more > 0 ? ` và ${more} người khác` : "")
  )
}
const kind = (c: Cluster) => c.reasons[0]?.label ?? "Điểm mô hình cao"
const size = (c: Cluster) =>
  c.alerts.length > 1 ? "Từ 2 tài khoản" : "1 tài khoản"
/** When the cluster's oldest open alert came in: how long it has waited. */
const oldest = (c: Cluster) => c.alerts.map((x) => x.opened_at).sort()[0] ?? ""

function Network() {
  const { group } = Route.useSearch()
  const navigate = Route.useNavigate()
  const queryClient = useQueryClient()
  const net = useQuery({ queryKey: ["network"], queryFn: getNetwork })

  const all = net.data?.clusters ?? []
  const rank = useMemo(() => ranker(all.map((c) => c.score)), [all])
  const selected = all.find((c) => c.id === group) ?? null
  const select = (id: string | null) =>
    navigate({ search: id ? { group: id } : {}, replace: true })

  // The work queue: the same clusters as the map, as a table sorted by risk.
  const source = useMemo(
    () =>
      localSource<Cluster>(
        async () =>
          (
            await queryClient.fetchQuery({
              queryKey: ["network"],
              queryFn: getNetwork,
            })
          ).clusters,
        {
          text: (c) => c.nodes.map((x) => `${x.holder} ${x.id}`).join(" "),
          facets: [
            { id: "kind", label: "Kiểu", value: kind },
            { id: "size", label: "Cỡ", value: size },
          ],
          sort: {
            score: (c) => c.score ?? 0,
            accounts: (c) => c.alerts.length,
            amount: (c) => c.amount_usd,
            waited: (c) => -new Date(oldest(c)).getTime(),
          },
        },
      ),
    [queryClient],
  )
  const columns: Column<Cluster>[] = [
    {
      id: "score",
      label: "Rủi ro",
      sortable: true,
      cell: (c) => (
        <span className="inline-flex items-center gap-1.5 tabular-nums">
          <span
            aria-hidden
            className="size-2 rounded-full"
            style={{ background: tone(rank(c.score)) }}
          />
          {c.score?.toFixed(3) ?? "–"}
        </span>
      ),
    },
    {
      id: "lead",
      label: "Tài khoản",
      cell: (c) => (
        <span
          className="block max-w-[28rem] truncate font-medium"
          title={holders(c)}
        >
          {holders(c)}
        </span>
      ),
    },
    {
      id: "accounts",
      label: "Số TK",
      sortable: true,
      align: "right",
      cell: (c) => n(c.alerts.length),
    },
    {
      id: "kind",
      label: "Kiểu",
      cell: (c) => {
        const reason = c.reasons[0]
        const rule = reason
          ? buildRuleMap([{ ruleId: reason.code, nameVi: reason.label }]).get(
              reason.code,
            )
          : undefined
        return rule ? <RuleRef rule={rule} label={reason.label} /> : kind(c)
      },
    },
    {
      id: "amount",
      label: "Số tiền",
      sortable: true,
      align: "right",
      cell: (c) => moneyShort(c.amount_usd, "USD"),
    },
    {
      id: "waited",
      label: "Chờ",
      sortable: true,
      align: "right",
      cell: (c) => ago(oldest(c)),
    },
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="text-lg font-semibold">Rửa tiền</h1>
        {net.data && (
          <span className="text-sm tabular-nums text-muted-foreground">
            {n(net.data.alerts)} cảnh báo · {n(all.length)} nhóm
          </span>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link
              to="/copilot"
              search={{
                q: "Kiểm tra độ trôi mô hình (PSI > 0.2) và các cụm mạng lưới đang mở",
              }}
            >
              Hỏi Trợ lý AML
            </Link>
          </Button>
        </div>
      </div>

      <div
        className={cn(
          "grid gap-6",
          selected && "xl:grid-cols-[minmax(0,1fr)_380px]",
        )}
      >
        <div className="flex min-w-0 flex-col gap-3">
          {net.isPending ? (
            <Skeleton className="aspect-[2/1] w-full" />
          ) : all.length === 0 ? (
            <p className="py-24 text-center text-lg font-medium">
              Không còn cảnh báo nào
            </p>
          ) : (
            <div className="overflow-hidden rounded-lg border">
              <NetworkMap
                clusters={all}
                selected={selected?.id ?? null}
                onSelect={select}
              />
            </div>
          )}
          <Legend />
        </div>
        {selected && (
          <aside className="flex min-w-0 flex-col xl:sticky xl:top-6 xl:max-h-[calc(100svh-4rem)]">
            <ClusterPanel
              key={selected.id}
              cluster={selected}
              strength={rank(selected.score)}
              onClose={() => select(null)}
            />
          </aside>
        )}
      </div>

      {all.length > 0 && (
        <StaffTable
          id="aml-clusters"
          columns={columns}
          source={source}
          rowId={(c) => c.id}
          searchHint="Tìm chủ tài khoản hoặc số tài khoản"
          initialSort={{ id: "score", desc: true }}
          openId={group ?? null}
          onOpenChange={(id) => {
            select(id)
            if (id) window.scrollTo({ top: 0, behavior: "smooth" })
          }}
          // The cluster opens beside the map above, not in the table's drawer.
          detailById={() => null}
        />
      )}
    </div>
  )
}

function Legend() {
  return (
    <p className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted-foreground">
      <span className="inline-flex items-center gap-1.5">
        Điểm thấp
        <span
          className="h-2 w-16 rounded-full"
          style={{
            background: `linear-gradient(to right, ${tone(0)}, ${tone(1)})`,
          }}
        />
        cao
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="size-2 rounded-full border border-muted-foreground" />
        Tài khoản giao dịch cùng
      </span>
    </p>
  )
}

function ClusterPanel({
  cluster: c,
  strength,
  onClose,
}: {
  cluster: Cluster
  strength: number
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const holder = (id: string) => c.nodes.find((x) => x.id === id)?.holder ?? id
  const single = c.alerts.length === 1
  const only = c.alerts[0]
  const traces = [
    ...new Map(
      c.alerts
        .filter((a) => a.trace_id)
        .map((a) => [a.trace_id as string, a.opened_at]),
    ),
  ]
  const decide = useMutation({
    mutationFn: async (b: { action: AlertAction; note: string | null }) => {
      for (const a of c.alerts) await decideAlert(a.case_id, b)
    },
    onSuccess: (_, b) => {
      toast.success(
        `Đã ghi: ${ALERT_ACTION[b.action]} · ${n(c.alerts.length)} cảnh báo`,
      )
      onClose()
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["network"] })
      queryClient.invalidateQueries({ queryKey: ["view", "aml-clusters"] })
      queryClient.invalidateQueries({ queryKey: ["queue"] })
    },
  })

  const reasonRefs = buildRuleMap(
    c.reasons.map(({ code, label }) => ({ ruleId: code, nameVi: label })),
  )
  return (
    <div className="flex min-h-0 flex-col gap-5 overflow-y-auto">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onClose}
          aria-label="Quay lại danh sách"
          className="-ml-1 rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <ArrowLeft className="size-4" />
        </button>
        {single ? (
          <div className="flex min-w-0 flex-col">
            <h2 className="truncate text-base font-semibold">{lead(c)}</h2>
            <span className="truncate text-xs text-muted-foreground">
              {only.account_id}
            </span>
          </div>
        ) : (
          <h2 className="truncate text-base font-semibold">
            Nhóm {n(c.alerts.length)} tài khoản
          </h2>
        )}
      </div>

      <dl className="grid grid-cols-3 gap-3 border-y py-3">
        <Figure label={single ? "Điểm" : "Điểm cao nhất"}>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className="size-2 rounded-full"
              style={{ background: tone(strength) }}
            />
            {c.score?.toFixed(3) ?? "–"}
          </span>
        </Figure>
        {single ? (
          <Figure label="Đối tác">{n(c.nodes.length - 1)}</Figure>
        ) : (
          <Figure label="Cảnh báo">{n(c.alerts.length)}</Figure>
        )}
        <Figure label="Tiền qua lại">{moneyShort(c.amount_usd, "USD")}</Figure>
      </dl>

      {c.reasons.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs text-muted-foreground">Vì sao</h3>
          <ul className="flex flex-wrap gap-1.5">
            {c.reasons.slice(0, 6).map((r) => {
              const rule = reasonRefs.get(r.code)
              return (
                <li
                  key={r.code}
                  className="rounded-md bg-accent px-2 py-1 text-xs"
                >
                  {rule ? <RuleRef rule={rule} label={r.label} /> : r.label}
                  {c.alerts.length > 1 && (
                    <span className="text-muted-foreground tabular-nums">
                      {" "}
                      · {r.count}
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}

      <AgentSummary
        alerts={c.alerts.slice(0, 3)}
        holder={holder}
        named={!single}
      />

      <Flows cluster={c} holder={holder} single={single} />

      <section className="flex flex-col gap-1">
        <h3 className="text-xs text-muted-foreground">
          {single ? "Cảnh báo" : "Tài khoản"}
        </h3>
        <ul className="-mx-2 flex flex-col">
          {c.alerts.map((a) => (
            <li key={a.case_id}>
              <Link
                to="/network/alerts/$alertId"
                params={{ alertId: a.case_id }}
                className="flex items-center gap-3 rounded-md px-2 py-1.5 transition-colors hover:bg-accent/60"
              >
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-sm">
                    {single ? "Mở cảnh báo đầy đủ" : holder(a.account_id)}
                  </span>
                  {!single && holder(a.account_id) !== a.account_id && (
                    <span className="truncate text-xs text-muted-foreground">
                      {a.account_id}
                    </span>
                  )}
                </span>
                {a.score !== null && (
                  <ScoreDot
                    score={a.score}
                    threshold={a.threshold ?? undefined}
                  />
                )}
                <ChevronRight className="size-4 text-muted-foreground" />
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {traces.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="text-xs text-muted-foreground">Nhật ký</h3>
          <ul className="-mx-2 flex flex-col">
            {traces.map(([id, at]) => (
              <li key={id}>
                <Link
                  to="/log"
                  search={{ trace: id }}
                  className="flex items-center gap-3 rounded-md px-2 py-1.5 text-sm transition-colors hover:bg-accent/60"
                >
                  <span className="flex-1">Lượt kiểm tra {day(at)}</span>
                  <ChevronRight className="size-4 text-muted-foreground" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="flex flex-col gap-2 border-t pt-4">
        <h3 className="text-xs text-muted-foreground">
          {c.alerts.length > 1
            ? `Quyết định cho cả ${n(c.alerts.length)} cảnh báo`
            : "Quyết định"}
        </h3>
        <DecisionForm
          options={ALERT_OPTIONS}
          pending={decide.isPending}
          onSubmit={(action, note) => decide.mutate({ action, note })}
        />
      </section>
    </div>
  )
}

function Figure({
  label,
  children,
}: {
  label: string
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium tabular-nums">{children}</dd>
    </div>
  )
}

/**
 * The investigator agent's note on each account, on request: a note the day's run already
 * wrote shows at once; an account without one is sent to the agent and its note shows when it
 * is written. The agent only words the facts the tools computed; the reviewer decides.
 */
function AgentSummary({
  alerts,
  holder,
  named,
}: {
  alerts: Cluster["alerts"]
  holder: (id: string) => string
  named: boolean
}) {
  const [asked, setAsked] = useState(false)
  const notes = useQueries({
    queries: alerts.map((a) => ({
      queryKey: ["alert-note", a.case_id],
      enabled: asked,
      staleTime: Infinity, // a note, once written, does not change
      retry: false,
      // Polls until the note is written; stops when the panel closes (`signal`). No note yet
      // is an error, not an answer: reopening the cluster asks again.
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        let alert = await getAlert(a.case_id)
        if (!alert.note) {
          if (signal.aborted) throw new Error("closed") // closed before asking for a note
          await investigateAlert(a.case_id).catch(() => {}) // already running: wait for it
          for (let i = 0; i < 20 && !alert.note; i++) {
            await new Promise((r) => setTimeout(r, 1500))
            if (signal.aborted) throw new Error("closed")
            alert = await getAlert(a.case_id)
          }
          if (!alert.note) throw new Error("no note yet")
        }
        return { text: alert.note, rules: alert.rules }
      },
    })),
  })
  const pending = notes.some((q) => q.isFetching)

  if (!asked)
    return (
      <Button
        variant="outline"
        size="sm"
        className="self-start"
        onClick={() => setAsked(true)}
      >
        <Sparkles className="size-3.5" />
        Trợ lý AI tóm tắt
      </Button>
    )
  return (
    <section className="flex flex-col gap-3">
      {alerts.map((a, i) => {
        const q = notes[i]
        const subject = named ? holder(a.account_id) : undefined
        return q.data ? (
          <AiNote
            key={a.case_id}
            subject={subject}
            text={q.data.text}
            refs={alertReferences(q.data.rules)}
          />
        ) : (
          <div key={a.case_id}>
            {subject && <p className="text-xs font-medium">{subject}</p>}
            <p className="text-sm leading-relaxed" role="status">
              {q.isFetching
                ? "Trợ lý AI đang đọc giao dịch…"
                : "Trợ lý AI chưa viết được ghi chú. Thử lại sau."}
            </p>
          </div>
        )
      })}
      {!pending && notes.some((q) => !q.data) && (
        <Button
          variant="ghost"
          size="sm"
          className="self-start"
          onClick={() => {
            for (const q of notes) if (!q.data) q.refetch()
          }}
        >
          Thử lại
        </Button>
      )}
    </section>
  )
}

/** Where the cluster's money went, largest first: for one account, each counterparty with the
 * direction; for a group, each payer and payee. */
function Flows({
  cluster: c,
  holder,
  single,
}: {
  cluster: Cluster
  holder: (id: string) => string
  single: boolean
}) {
  const flows = [...c.edges]
    .sort((a, b) => b.amount_usd - a.amount_usd)
    .slice(0, 6)
  if (flows.length === 0) return null
  const me = c.alerts[0]?.account_id
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-xs text-muted-foreground">Dòng tiền</h3>
      <ul className="flex flex-col">
        {flows.map((e) => {
          const sent = e.source === me
          const other = sent ? e.target : e.source
          return (
            <li
              key={`${e.source}|${e.target}`}
              className="flex items-center gap-3 py-1.5"
            >
              {single ? (
                <>
                  {sent ? (
                    <ArrowUpRight
                      aria-label="Gửi"
                      className="size-4 shrink-0 text-muted-foreground"
                    />
                  ) : (
                    <ArrowDownLeft
                      aria-label="Nhận"
                      className="size-4 shrink-0 text-muted-foreground"
                    />
                  )}
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-sm">{holder(other)}</span>
                    <span className="truncate text-xs text-muted-foreground">
                      {sent ? "Gửi" : "Nhận"} · {n(e.count)} giao dịch
                    </span>
                  </span>
                </>
              ) : (
                <span className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
                  <span className="truncate">{holder(e.source)}</span>
                  <ArrowRight
                    aria-label="chuyển cho"
                    className="size-3.5 shrink-0 text-muted-foreground"
                  />
                  <span className="truncate">{holder(e.target)}</span>
                </span>
              )}
              <span className="shrink-0 text-sm tabular-nums">
                {moneyShort(e.amount_usd, "USD")}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
