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
import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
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

const CLUSTER_FACET_PLACEHOLDERS = [
  { label: "Kiểu", rows: 4 },
  { label: "Cỡ", rows: 2 },
]

const MAP_SKELETON_DOTS = [
  { id: "m1", cls: "top-[28%] left-[22%] size-16 opacity-40" },
  { id: "m2", cls: "top-[32%] left-[25%] size-4" },
  { id: "m3", cls: "top-[37%] left-[21%] size-3" },
  { id: "m4", cls: "top-[42%] left-[47%] size-24 opacity-40" },
  { id: "m5", cls: "top-[47%] left-[51%] size-5" },
  { id: "m6", cls: "top-[52%] left-[46%] size-3.5" },
  { id: "m7", cls: "top-[44%] left-[55%] size-3" },
  { id: "m8", cls: "top-[26%] left-[70%] size-18 opacity-40" },
  { id: "m9", cls: "top-[31%] left-[74%] size-4" },
  { id: "m10", cls: "top-[36%] left-[71%] size-3" },
  { id: "m11", cls: "top-[64%] left-[31%] size-14 opacity-40" },
  { id: "m12", cls: "top-[68%] left-[34%] size-3.5" },
  { id: "m13", cls: "top-[62%] left-[68%] size-16 opacity-40" },
  { id: "m14", cls: "top-[67%] left-[71%] size-4" },
]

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
        <span className="inline-flex items-center gap-1.5 font-mono text-xs tabular-nums">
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

  const top = all.reduce<number | null>(
    (m, c) => (c.score !== null && (m === null || c.score > m) ? c.score : m),
    null,
  )
  const total = all.reduce((sum, c) => sum + c.amount_usd, 0)

  const showAside = Boolean(selected || (group && net.isPending))

  return (
    <div className="flex flex-col gap-6">
      <div>
        <PageHeader
          title="Rửa tiền"
          actions={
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
          }
        />

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile
            label="Cảnh báo"
            value={
              net.isPending ? (
                <Skeleton className="my-[3.5px] h-7 w-16" />
              ) : net.data ? (
                n(net.data.alerts)
              ) : (
                "–"
              )
            }
          />
          <StatTile
            label="Nhóm"
            value={
              net.isPending ? (
                <Skeleton className="my-[3.5px] h-7 w-14" />
              ) : net.data ? (
                n(all.length)
              ) : (
                "–"
              )
            }
          />
          <StatTile
            label="Tiền qua lại"
            value={
              net.isPending ? (
                <Skeleton className="my-[3.5px] h-7 w-24" />
              ) : net.data ? (
                moneyShort(total, "USD")
              ) : (
                "–"
              )
            }
          />
          <StatTile
            label="Điểm cao nhất"
            value={
              net.isPending ? (
                <Skeleton className="my-[3.5px] h-7 w-16" />
              ) : (
                <span className="font-mono">{top?.toFixed(3) ?? "–"}</span>
              )
            }
          />
        </div>
      </div>

      <div
        className={cn(
          "grid items-start gap-6",
          showAside && "xl:grid-cols-[minmax(0,1fr)_380px]",
        )}
      >
        <div className="min-w-0">
          {net.isPending ? (
            <div className="relative overflow-hidden rounded-lg border bg-card">
              <div
                className="relative w-full"
                style={{ aspectRatio: "1 / 0.45" }}
              >
                {MAP_SKELETON_DOTS.map((d) => (
                  <Skeleton
                    key={d.id}
                    className={cn("absolute rounded-full", d.cls)}
                  />
                ))}
              </div>
              <Legend />
            </div>
          ) : net.isError ? (
            <div className="flex flex-col items-center justify-center rounded-lg border bg-card py-24 text-center text-sm text-muted-foreground">
              <p>
                <span>Không tải được dữ liệu. </span>
                <button
                  type="button"
                  onClick={() => net.refetch()}
                  className="text-primary underline underline-offset-4 hover:text-primary-hover"
                >
                  Thử lại
                </button>
              </p>
            </div>
          ) : all.length === 0 ? (
            <p className="py-24 text-center text-lg font-medium">
              Không còn cảnh báo nào
            </p>
          ) : (
            <div className="relative overflow-hidden rounded-lg border bg-card">
              <NetworkMap
                clusters={all}
                selected={selected?.id ?? null}
                onSelect={select}
              />
              <Legend />
            </div>
          )}
        </div>
        {showAside && (
          <aside className="flex min-w-0 flex-col rounded-lg border bg-card p-5 xl:sticky xl:top-[4.75rem] xl:max-h-[calc(100svh-6.25rem)]">
            {selected ? (
              <ClusterPanel
                key={selected.id}
                cluster={selected}
                strength={rank(selected.score)}
                onClose={() => select(null)}
              />
            ) : (
              <ClusterPanelSkeleton onClose={() => select(null)} />
            )}
          </aside>
        )}
      </div>

      {!net.isError && (net.isPending || all.length > 0) && (
        <StaffTable
          id="aml-clusters"
          columns={columns}
          source={source}
          rowId={(c) => c.id}
          searchHint="Tìm chủ tài khoản hoặc số tài khoản"
          initialSort={{ id: "score", desc: true }}
          facetPlaceholders={CLUSTER_FACET_PLACEHOLDERS}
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
    <p className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-x-5 gap-y-1 rounded-md bg-card/90 px-2.5 py-1.5 text-xs text-muted-foreground">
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

function ClusterPanelSkeleton({ onClose }: { onClose: () => void }) {
  return (
    <div className="flex min-h-0 flex-col gap-5">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onClose}
          aria-label="Quay lại danh sách"
          className="-ml-1 rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <ArrowLeft className="size-4" />
        </button>
        <Skeleton className="h-5 w-40" />
      </div>
      <dl className="grid grid-cols-3 gap-3 border-y py-3">
        <Figure label="Điểm cao nhất">
          <Skeleton className="h-5 w-14" />
        </Figure>
        <Figure label="Cảnh báo">
          <Skeleton className="h-5 w-10" />
        </Figure>
        <Figure label="Tiền qua lại">
          <Skeleton className="h-5 w-16" />
        </Figure>
      </dl>
      <div className="flex flex-col gap-2">
        <h3 className="text-xs text-muted-foreground">Vì sao</h3>
        <div className="flex flex-wrap gap-1.5">
          <Skeleton className="h-6 w-28 rounded-md" />
          <Skeleton className="h-6 w-36 rounded-md" />
        </div>
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-xs text-muted-foreground">Tài khoản</h3>
        {["w-36", "w-44", "w-32"].map((w) => (
          <div key={w} className="flex items-center justify-between py-1.5">
            <Skeleton className={cn("h-4", w)} />
            <Skeleton className="h-4 w-12" />
          </div>
        ))}
      </div>
    </div>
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
                onMouseEnter={() => {
                  void queryClient.prefetchQuery({
                    queryKey: ["alert", a.case_id],
                    queryFn: () => getAlert(a.case_id),
                    staleTime: 30_000,
                  })
                }}
                onFocus={() => {
                  void queryClient.prefetchQuery({
                    queryKey: ["alert", a.case_id],
                    queryFn: () => getAlert(a.case_id),
                    staleTime: 30_000,
                  })
                }}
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
