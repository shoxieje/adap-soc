import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import {
  ArrowDownLeft,
  ArrowRight,
  ArrowUpRight,
  ChevronRight,
  ChevronUp,
  Sparkles,
} from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { z } from "zod"

import {
  decideAlert,
  getAlert,
  getNetwork,
  getReplayClock,
  investigateAlert,
} from "@/api/ekyc"
import type { AlertAction, Cluster } from "@/api/types"
import { type Bar, Bars } from "@/components/Common/Bars"
import { Donut, type DonutSegment } from "@/components/Common/Donut"
import { PageHeader } from "@/components/Common/PageHeader"
import { Panel } from "@/components/Common/Panel"
import {
  type Column,
  localSource,
  StaffTable,
} from "@/components/Data/StaffTable"
import { alertReferences } from "@/components/References/alertReferences"
import { RuleRef } from "@/components/References/RefText"
import { buildRuleMap } from "@/components/References/references"
import {
  ALERT_OPTIONS,
  DecisionForm,
  type DecisionOption,
  DecisionRecord,
  withPresets,
} from "@/components/Staff/DecisionForm"
import { InvestigationNotePanel } from "@/components/Staff/InvestigationNotePanel"
import { ALERT_ACTION } from "@/components/Staff/labels"
import { NetworkMap, ranker, tone } from "@/components/Staff/NetworkMap"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Button } from "@/components/ui/button"
import { ButtonGroup } from "@/components/ui/button-group"
import { Skeleton } from "@/components/ui/skeleton"
import { ago, day, formatIsoDay, moneyShort, score } from "@/lib/format"
import {
  intlLocale,
  localizedRecord,
  t,
  tx as txStatic,
  useI18n,
} from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/network")({
  component: Network,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ group: z.string().optional() }),
  head: () => ({ meta: [{ title: `${t("nav.aml")} · Adap SOC` }] }),
})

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

const n = (x: number) => x.toLocaleString(intlLocale())

/** The cluster's accounts, strongest first, each once (an account can carry several alerts). */
const accountsOf = (c: Cluster) => [
  ...new Set(c.alerts.map((a) => a.account_id)),
]
const holderOf = (c: Cluster, id: string) =>
  c.nodes.find((x) => x.id === id)?.holder ?? id

/** The holder of the cluster's strongest account. */
function lead(c: Cluster) {
  const id = c.alerts[0]?.account_id
  return id ? holderOf(c, id) : c.id
}
/** Every holder in the cluster once, strongest first, with how many of their accounts it holds:
 * three names, then how many more. */
function holders(c: Cluster) {
  const count = new Map<string, number>()
  for (const id of accountsOf(c)) {
    const h = holderOf(c, id)
    count.set(h, (count.get(h) ?? 0) + 1)
  }
  const names = [...count].map(([h, k]) =>
    k > 1 ? `${h} (${k} ${txStatic("accts", "TK")})` : h,
  )
  const more = names.length - 3
  return (
    names.slice(0, 3).join(", ") +
    (more > 0 ? txStatic(` and ${more} more`, ` và ${more} người khác`) : "")
  )
}
/** The panel's title: the holder of a one-account cluster, else the group's size. */
const title = (c: Cluster) =>
  accountsOf(c).length === 1
    ? lead(c)
    : txStatic(
        `Group of ${n(accountsOf(c).length)} accounts`,
        `Nhóm ${n(accountsOf(c).length)} tài khoản`,
      )

/** A reason's name, short enough to tell the kinds apart in a table cell and a filter. The
 * full label (with the side and the window) stays in the cell's title. */
const SHORT: Record<string, string> = localizedRecord({
  AMOUNT_THIS_TXN: ["Transaction amount", "Số tiền giao dịch"],
  TXN_COUNT: ["Outgoing count", "Số giao dịch gửi"],
  TXN_COUNT_DAYS: ["Outgoing count", "Số giao dịch gửi"],
  FAN_OUT_COUNTERPARTIES: ["Sent to many accounts", "Chuyển đến nhiều TK"],
  FAN_OUT_DAYS: ["Sent to many accounts", "Chuyển đến nhiều TK"],
  FAN_IN_COUNTERPARTIES: ["Received from many accounts", "Nhận từ nhiều TK"],
  FAN_IN_DAYS: ["Received from many accounts", "Nhận từ nhiều TK"],
  MANY_COUNTERPARTIES: ["Many counterparties", "Nhiều đối tác"],
  COUNTERPARTIES_DAYS: ["Many counterparties", "Nhiều đối tác"],
  MULTI_CURRENCY: ["Multiple currencies", "Nhiều loại tiền"],
  CROSS_CURRENCY: ["Currency conversion", "Đổi tiền tệ"],
  MULTI_PAYMENT_FORMAT: ["Multiple payment methods", "Nhiều hình thức TT"],
  AMOUNT_SENT: ["Total sent", "Số tiền đã gửi"],
  AMOUNT_SENT_DAYS: ["Total sent", "Số tiền đã gửi"],
  AMOUNT_RECEIVED: ["Total received", "Số tiền đã nhận"],
  AMOUNT_RECEIVED_DAYS: ["Total received", "Số tiền đã nhận"],
  REACH_IN_TWO_STEPS: [
    "Inflows via one middle account",
    "Tiền vào qua một tài khoản trung gian",
  ],
  REACH_OUT_TWO_STEPS: [
    "Outflows via one middle account",
    "Tiền ra qua một tài khoản trung gian",
  ],
  MANY_PATHS_IN: ["Intermediary, inbound", "Trung gian, chiều vào"],
  MANY_PATHS_OUT: ["Intermediary, outbound", "Trung gian, chiều ra"],
  ACTIVE_DAYS: ["Active days", "Số ngày giao dịch"],
  PASS_THROUGH_DAYS: ["Pass-through funds", "Tiền vào rồi ra"],
  SENT_TODAY_SHARE: ["Heavy same-day outflow", "Gửi dồn trong ngày"],
  SHORT_CYCLE: ["Circular transfer", "Vòng chuyển tiền"],
})
const DAYS: Record<string, number> = { ba: 3, năm: 5 }
function shortReason(r: Cluster["reasons"][number]) {
  if (r.code === "PAYMENT_FORMAT") {
    // "Hình thức thanh toán: chuyển khoản ngân hàng (wire)" → "wire payment" / "Thanh toán wire"
    const format = r.label.split(": ")[1] ?? r.label
    const m = format.match(/^(.*) \((.*)\)$/)
    const name = m ? (m[2].length < m[1].length ? m[2] : m[1]) : format
    return txStatic(`Payment: ${name}`, `Thanh toán ${name}`)
  }
  const base = SHORT[r.code]
  if (!base) return r.label.replace(/ \(tài khoản (gửi|nhận)\)$/, "")
  const span = r.label.match(/trong (\S+) ngày/)?.[1]
  return span
    ? txStatic(
        `${base}, ${DAYS[span] ?? span}d`,
        `${base}, ${DAYS[span] ?? span} ngày`,
      )
    : base
}
const kind = (c: Cluster) =>
  c.reasons[0]
    ? shortReason(c.reasons[0])
    : txStatic("High model score", "Điểm mô hình cao")
const size = (c: Cluster) =>
  accountsOf(c).length > 1
    ? txStatic("2+ accounts", "Từ 2 tài khoản")
    : txStatic("1 account", "1 tài khoản")
/** When the cluster's oldest open alert came in: how long it has waited. */
const oldest = (c: Cluster) => c.alerts.map((x) => x.opened_at).sort()[0] ?? ""

const DAY_MS = 86_400_000
type Clock = { day: string; business_date: string } | null
/** Whole days an alert has waited: against the last data day the replay played, else today. */
const waitDays = (openedAt: string, clock: Clock) =>
  Math.max(
    0,
    Math.round(
      ((clock ? Date.parse(clock.day) : Date.now()) -
        Date.parse(clock ? openedAt.slice(0, 10) : openedAt)) /
        DAY_MS,
    ),
  )
/** An alert's age in replay days. Its time is the data file's (2022): it is set against the last
 * data day the replay played, not against today, and shown with that day's business date. */
function replayAge(openedAt: string, clock: Clock) {
  if (!openedAt) return { label: "–", title: undefined }
  if (!clock) return { label: ago(openedAt), title: undefined }
  const days = waitDays(openedAt, clock)
  const business = new Date(
    Date.parse(clock.business_date) - days * DAY_MS,
  ).toISOString()
  return {
    label:
      days === 0
        ? txStatic("Same day", "Trong ngày")
        : txStatic(`${days}d`, `${days} ngày`),
    title: txStatic(
      `Opened ${formatIsoDay(business.slice(0, 10))} (business date)`,
      `Mở ngày ${formatIsoDay(business.slice(0, 10))} (ngày nghiệp vụ)`,
    ),
  }
}

/** A cluster just decided: its alerts have left the list; its panel stays to offer the next. */
interface Decided {
  cluster: Cluster
  action: AlertAction
  note: string | null
  at: string
}

function Network() {
  const { tx, t, locale } = useI18n()
  const { group } = Route.useSearch()
  const navigate = Route.useNavigate()
  const queryClient = useQueryClient()
  const prevLocale = useRef(locale)
  useEffect(() => {
    if (prevLocale.current !== locale) {
      prevLocale.current = locale
      void queryClient.invalidateQueries({ queryKey: ["view", "aml-clusters"] })
    }
  }, [locale, queryClient])
  const net = useQuery({ queryKey: ["network"], queryFn: getNetwork })
  const replay = useQuery({
    queryKey: ["replay-clock"],
    queryFn: getReplayClock,
  })
  const days = replay.data?.days ?? []
  const played = days[days.length - 1] ?? null
  const [view, setView] = useState<"queue" | "map">("queue")
  const [decided, setDecided] = useState<Decided | null>(null)

  const all = net.data?.clusters ?? []
  const rank = useMemo(() => ranker(all.map((c) => c.score)), [all])
  // The work queue by risk: the page opens on the riskiest cluster.
  const ranked = useMemo(
    () => [...all].sort((x, y) => (y.score ?? 0) - (x.score ?? 0)),
    [all],
  )
  const done = decided && decided.cluster.id === group ? decided : null
  const selected = done
    ? null
    : (all.find((c) => c.id === group) ?? ranked[0] ?? null)
  const next = ranked.find((c) => c.id !== decided?.cluster.id) ?? null
  // The table stays where the reader scrolled it: picking a row only changes the panel.
  const select = (id: string) =>
    navigate({ search: { group: id }, replace: true, resetScroll: false })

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
            {
              id: "kind",
              label: txStatic("Pattern", "Kiểu", locale),
              value: kind,
            },
            {
              id: "size",
              label: txStatic("Size", "Cỡ", locale),
              value: size,
            },
          ],
          sort: {
            score: (c) => c.score ?? 0,
            accounts: (c) => accountsOf(c).length,
            amount: (c) => c.amount_usd,
            waited: (c) => -new Date(oldest(c)).getTime(),
          },
        },
      ),
    [queryClient, locale],
  )
  const clusterFilters = [tx("Pattern", "Kiểu"), tx("Size", "Cỡ")]
  const columns: Column<Cluster>[] = [
    {
      id: "score",
      label: tx("Risk", "Rủi ro"),
      sortable: true,
      cell: (c) => (
        <span className="inline-flex items-center gap-1.5 font-mono text-xs tabular-nums">
          <span
            aria-hidden
            className="size-2 rounded-full"
            style={{ background: tone(rank(c.score)) }}
          />
          {score(c.score, 3)}
        </span>
      ),
    },
    {
      id: "lead",
      label: tx("Account", "Tài khoản"),
      cell: (c) => (
        <span
          className="block max-w-[11rem] truncate font-medium"
          title={holders(c)}
        >
          {holders(c)}
        </span>
      ),
    },
    {
      id: "accounts",
      label: tx("Accounts", "Số TK"),
      sortable: true,
      align: "right",
      hidden: true, // the panel names the group's size; the table fits beside it at 1280

      cell: (c) => n(accountsOf(c).length),
    },
    {
      id: "kind",
      label: tx("Pattern", "Kiểu"),
      // plain text: a click on the row opens the cluster; the rule's link is in the panel
      cell: (c) => (
        <span
          className="block max-w-[11rem] truncate"
          title={c.reasons[0]?.label ?? kind(c)}
        >
          {kind(c)}
        </span>
      ),
    },
    {
      id: "amount",
      label: tx("Amount", "Số tiền"),
      sortable: true,
      align: "right",
      cell: (c) => moneyShort(c.amount_usd, c.currency ?? "USD"),
    },
    {
      id: "waited",
      label: tx("Wait", "Chờ"),
      sortable: true,
      align: "right",
      cell: (c) => {
        const age = replayAge(oldest(c), played)
        return <span title={age.title}>{age.label}</span>
      },
    },
  ]

  const total = all.reduce((sum, c) => sum + c.amount_usd, 0)

  return (
    <div className="flex flex-col">
      <PageHeader
        title={t("nav.aml")}
        meta={
          net.isPending ? (
            <Skeleton className="h-4 w-64" />
          ) : net.data ? (
            <span className="text-[13px] tabular-nums text-muted-foreground">
              {tx(
                `${n(net.data.alerts)} alerts · ${n(all.length)} groups · ${moneyShort(total, all[0]?.currency ?? "USD")} volume`,
                `${n(net.data.alerts)} cảnh báo · ${n(all.length)} nhóm · ${moneyShort(total, all[0]?.currency ?? "USD")} qua lại`,
              )}
            </span>
          ) : null
        }
        actions={
          <>
            <ButtonGroup aria-label={tx("View mode", "Cách xem")}>
              {(
                [
                  ["queue", tx("Queue", "Hàng đợi")],
                  ["map", tx("Full network", "Toàn mạng lưới")],
                ] as const
              ).map(([v, label]) => (
                <Button
                  key={v}
                  variant="outline"
                  size="sm"
                  aria-pressed={view === v}
                  onClick={() => setView(v)}
                  className={cn(view === v && "bg-accent hover:bg-accent")}
                >
                  {label}
                </Button>
              ))}
            </ButtonGroup>
            <Button variant="outline" size="sm" asChild>
              <Link
                to="/assistant"
                search={{
                  q: tx(
                    "Check score shift and open alert groups",
                    "Kiểm tra độ lệch điểm (trên 0,2) và các nhóm cảnh báo đang mở",
                  ),
                }}
              >
                {tx("Ask AML Assistant", "Hỏi Trợ lý AML")}
              </Link>
            </Button>
          </>
        }
      />

      {net.isError ? (
        <div className="flex flex-col items-center justify-center rounded-lg border bg-card py-24 text-center text-sm text-muted-foreground">
          <p>
            <span>
              {tx("Could not load data.", "Không tải được dữ liệu.")}{" "}
            </span>
            <button
              type="button"
              onClick={() => net.refetch()}
              className="text-primary underline underline-offset-4 hover:text-primary-hover"
            >
              {t("common.retry")}
            </button>
          </p>
        </div>
      ) : net.isSuccess && all.length === 0 && !done ? (
        <p className="py-24 text-center text-lg font-medium">
          {tx("No alerts remaining", "Không còn cảnh báo nào")}
        </p>
      ) : (
        <div className="flex flex-col gap-5">
          <QueueSummary clusters={net.data?.clusters} clock={played} />
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="flex min-w-0 flex-col gap-5">
              {view === "map" && (
                <div className="relative overflow-hidden rounded-lg border bg-card">
                  {net.isPending ? (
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
                  ) : (
                    <NetworkMap
                      clusters={all}
                      selected={selected?.id ?? null}
                      onSelect={(id) => id && select(id)}
                    />
                  )}
                  <Legend />
                </div>
              )}
              <div className={cn(view === "map" && "hidden")}>
                <StaffTable
                  id="aml-clusters"
                  columns={columns}
                  source={source}
                  rowId={(c) => c.id}
                  searchHint={tx(
                    "Search account holder or account number",
                    "Tìm chủ tài khoản hoặc số tài khoản",
                  )}
                  initialSort={{ id: "score", desc: true }}
                  filterLabels={clusterFilters}
                  openId={done ? done.cluster.id : (selected?.id ?? null)}
                  onOpenChange={(id) => id && select(id)}
                  // The cluster opens in the panel beside the table, not in the table's drawer.
                  detailById={() => null}
                />
              </div>
            </div>
            <aside className="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card lg:sticky lg:top-[4.75rem] lg:h-[calc(100svh-6rem)] lg:min-h-[30rem]">
              {net.isPending ? (
                <ClusterPanelSkeleton />
              ) : done ? (
                <DecidedPanel
                  decided={done}
                  hasNext={next !== null}
                  onNext={() => {
                    setDecided(null)
                    if (next) select(next.id)
                  }}
                />
              ) : selected ? (
                <ClusterPanel
                  key={selected.id}
                  cluster={selected}
                  strength={rank(selected.score)}
                  onDecided={(d) => {
                    setDecided({ ...d, cluster: selected })
                    select(selected.id)
                  }}
                />
              ) : null}
            </aside>
          </div>
        </div>
      )}
    </div>
  )
}

const DATA = [
  "var(--data-1)",
  "var(--data-2)",
  "var(--data-3)",
  "var(--data-4)",
]

/** Open alerts by their cluster's kind, each alert once: the four largest and the rest. */
function kindSegments(clusters: Cluster[]): DonutSegment[] {
  const by = new Map<string, number>()
  for (const c of clusters)
    by.set(kind(c), (by.get(kind(c)) ?? 0) + c.alerts.length)
  const ranked = [...by].sort((a, b) => b[1] - a[1])
  const top = ranked.slice(0, DATA.length).map(([name, value], i) => ({
    id: name,
    name,
    value,
    color: DATA[i],
  }))
  const rest = ranked.slice(DATA.length).reduce((a, [, k]) => a + k, 0)
  return rest > 0
    ? [
        ...top,
        {
          id: "other",
          name: txStatic("Other", "Khác"),
          value: rest,
          color: "var(--data-other)",
        },
      ]
    : top
}

/** Alerts per tenth of the score scale. */
function scoreBars(clusters: Cluster[]): Bar[] {
  const bins = Array.from({ length: 10 }, () => 0)
  for (const c of clusters)
    for (const a of c.alerts)
      if (a.score !== null) bins[Math.min(9, Math.floor(a.score * 10))]++
  return bins.map((k, i) => ({
    key: String(i),
    label: score(i / 10, 1),
    value: k,
    shown: txStatic(
      `${n(k)} alerts · ${score(i / 10, 1)}–${score((i + 1) / 10, 1)}`,
      `${n(k)} cảnh báo · ${score(i / 10, 1)}–${score((i + 1) / 10, 1)}`,
    ),
  }))
}

const WAIT = [
  { label: "<1", max: 0 },
  { label: "1", max: 1 },
  { label: "2", max: 2 },
  { label: "3", max: 3 },
  { label: "4–6", max: 6 },
  { label: "7+", max: Infinity },
]
/** Clusters by how many days their oldest alert has waited. */
function waitBars(clusters: Cluster[], clock: Clock): Bar[] {
  const bins = WAIT.map(() => 0)
  for (const c of clusters) {
    const at = oldest(c)
    if (at) bins[WAIT.findIndex((w) => waitDays(at, clock) <= w.max)]++
  }
  return WAIT.map((w, i) => ({
    key: w.label,
    label: w.label,
    value: bins[i],
    shown: txStatic(`${n(bins[i])} groups`, `${n(bins[i])} nhóm`),
  }))
}

/** The open queue at a glance: what kinds, how strong, how long waiting. */
function QueueSummary({
  clusters,
  clock,
}: {
  clusters?: Cluster[]
  clock: Clock
}) {
  const { tx } = useI18n()
  const highRisk = clusters
    ? clusters.reduce(
        (sum, c) =>
          sum +
          c.alerts.filter((a) => a.score !== null && a.score >= 0.9).length,
        0,
      )
    : null
  const multiAccount = clusters
    ? clusters.filter((c) => accountsOf(c).length > 1).length
    : null

  return (
    <Panel className="p-4 sm:p-5">
      <div className="grid gap-y-6 md:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)_minmax(0,0.9fr)] md:divide-x md:divide-border-subtle">
        <SummaryPart
          title={tx("Alert patterns", "Kiểu cảnh báo")}
          meta={
            multiAccount !== null
              ? tx(
                  `${n(multiAccount)} multi-account groups`,
                  `${n(multiAccount)} cụm nhiều TK`,
                )
              : undefined
          }
          className="md:pr-6"
        >
          {clusters ? (
            <Donut
              compact
              label={tx("Open alerts by pattern", "Cảnh báo đang mở theo kiểu")}
              segments={kindSegments(clusters)}
              totalLabel={tx("alerts", "cảnh báo")}
              empty={tx("No open alerts", "Không có cảnh báo đang mở")}
            />
          ) : (
            <Skeleton className="h-32 w-full" />
          )}
        </SummaryPart>
        <SummaryPart
          title={tx("Risk score distribution", "Phân bố điểm rủi ro")}
          meta={
            highRisk !== null ? `≥ ${score(0.9, 1)}: ${n(highRisk)}` : undefined
          }
          className="md:px-6"
        >
          {clusters ? (
            <Bars
              label={tx("Alerts by risk score", "Cảnh báo theo điểm rủi ro")}
              bars={scoreBars(clusters)}
              maxBarWidth={26}
              className="h-32"
            />
          ) : (
            <Skeleton className="h-32 w-full" />
          )}
        </SummaryPart>
        <SummaryPart
          title={tx("Waiting time · days", "Thời gian chờ · ngày")}
          meta={clock ? formatIsoDay(clock.business_date) : undefined}
          className="md:pl-6"
        >
          {clusters ? (
            <Bars
              label={tx("Groups by days waiting", "Nhóm theo số ngày chờ")}
              bars={waitBars(clusters, clock)}
              maxBarWidth={30}
              className="h-32"
            />
          ) : (
            <Skeleton className="h-32 w-full" />
          )}
        </SummaryPart>
      </div>
    </Panel>
  )
}

function SummaryPart({
  title,
  meta,
  className,
  children,
}: {
  title: string
  meta?: string
  className?: string
  children: React.ReactNode
}) {
  return (
    <section
      className={cn("flex min-w-0 flex-col justify-between gap-3", className)}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-xs font-medium text-muted-foreground">{title}</h2>
        {meta && (
          <span className="truncate text-[11px] tabular-nums text-muted-foreground">
            {meta}
          </span>
        )}
      </div>
      {children}
    </section>
  )
}

function Legend() {
  const { tx } = useI18n()
  return (
    <p className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-x-5 gap-y-1 rounded-md bg-card/90 px-2.5 py-1.5 text-xs text-muted-foreground">
      <span className="inline-flex items-center gap-1.5">
        {tx("Low score", "Điểm thấp")}
        <span
          className="h-2 w-16 rounded-full"
          style={{
            background: `linear-gradient(to right, ${tone(0)}, ${tone(1)})`,
          }}
        />
        {tx("high", "cao")}
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="size-2 rounded-full border border-muted-foreground" />
        {tx("Connected counterparty", "Tài khoản giao dịch cùng")}
      </span>
    </p>
  )
}

function ClusterPanelSkeleton() {
  const { tx } = useI18n()
  return (
    <div className="flex min-h-0 flex-col gap-5 p-5">
      <Skeleton className="h-5 w-40" />
      <dl className="grid grid-cols-3 gap-3 border-y py-3">
        <Figure label={tx("Top score", "Điểm cao nhất")}>
          <Skeleton className="h-5 w-14" />
        </Figure>
        <Figure label={tx("Alerts", "Cảnh báo")}>
          <Skeleton className="h-5 w-10" />
        </Figure>
        <Figure label={tx("Money flow", "Tiền qua lại")}>
          <Skeleton className="h-5 w-16" />
        </Figure>
      </dl>
      <Skeleton className="aspect-[1/0.45] w-full rounded-lg" />
      <div className="flex flex-col gap-2">
        <h3 className="text-xs text-muted-foreground">
          {tx("Why flagged", "Vì sao")}
        </h3>
        <div className="flex flex-wrap gap-1.5">
          <Skeleton className="h-6 w-28 rounded-md" />
          <Skeleton className="h-6 w-36 rounded-md" />
        </div>
      </div>
    </div>
  )
}

/** What was just recorded on the cluster, and the way to the next open one. */
function DecidedPanel({
  decided: d,
  hasNext,
  onNext,
}: {
  decided: Decided
  hasNext: boolean
  onNext: () => void
}) {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-4 p-5">
      <h2 className="truncate text-base font-semibold">{title(d.cluster)}</h2>
      <DecisionRecord
        label={tx(
          `${ALERT_ACTION[d.action]} · ${n(d.cluster.alerts.length)} alerts`,
          `${ALERT_ACTION[d.action]} · ${n(d.cluster.alerts.length)} cảnh báo`,
        )}
        reason={d.note}
        by=""
        at={d.at}
      />
      {hasNext ? (
        <Button className="w-full" onClick={onNext}>
          {tx("Next alert", "Cảnh báo tiếp")}
          <ArrowRight />
        </Button>
      ) : (
        <p className="text-center text-xs text-muted-foreground">
          {tx("No more alerts waiting", "Không còn cảnh báo chờ")}
        </p>
      )}
    </div>
  )
}

function ClusterPanel({
  cluster: c,
  strength,
  onDecided,
}: {
  cluster: Cluster
  strength: number
  onDecided: (d: Omit<Decided, "cluster">) => void
}) {
  const { tx, t } = useI18n()
  const queryClient = useQueryClient()
  const holder = (id: string) => holderOf(c, id)
  // One decision reaches every account of the cluster: the lock's confirmation names them all.
  const accounts = accountsOf(c)
  const single = accounts.length === 1
  const only = c.alerts[0]
  const one = useMemo(() => [c], [c])
  const [allReasons, setAllReasons] = useState(false)
  // The evidence gets the height; the decision opens on request.
  const [deciding, setDeciding] = useState(false)
  const prefetch = (id: string) =>
    void queryClient.prefetchQuery({
      queryKey: ["alert", id],
      queryFn: () => getAlert(id),
      staleTime: 30_000,
    })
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
        tx(
          `Recorded: ${ALERT_ACTION[b.action]} · ${n(c.alerts.length)} alerts`,
          `Đã ghi: ${ALERT_ACTION[b.action]} · ${n(c.alerts.length)} cảnh báo`,
        ),
      )
      onDecided({ ...b, at: new Date().toISOString() })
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
  const reasons = allReasons ? c.reasons : c.reasons.slice(0, 3)
  // The cluster's own top reasons, as one-click reasons to watch or lock it.
  const own = c.reasons.slice(0, 2).map(shortReason)
  const options: DecisionOption<AlertAction>[] = withPresets(ALERT_OPTIONS, {
    watch: own,
    lock: own.map((r) => tx(`Suspected AML: ${r}`, `Nghi rửa tiền: ${r}`)),
  }).map((o) =>
    o.destructive && accounts.length > 1
      ? {
          ...o,
          destructive: {
            ...o.destructive,
            question: tx(
              `Lock ${n(accounts.length)} accounts?`,
              `Khoá ${n(accounts.length)} tài khoản?`,
            ),
          },
        }
      : o,
  )
  return (
    <>
      <Evidence>
        <div className="flex min-w-0 flex-col gap-1">
          <h2 className="truncate text-base font-semibold">{title(c)}</h2>
          {single && (
            <span className="truncate text-xs text-muted-foreground">
              {only.account_id}
            </span>
          )}
          <Link
            to="/network/alerts/$alertId"
            params={{ alertId: only.case_id }}
            onMouseEnter={() => prefetch(only.case_id)}
            onFocus={() => prefetch(only.case_id)}
            className="inline-flex w-fit items-center gap-1 text-sm text-primary underline-offset-4 hover:text-primary-hover hover:underline"
          >
            {tx("Open full investigation", "Mở điều tra đầy đủ")}
            <ArrowRight className="size-3.5" />
          </Link>
        </div>

        <dl className="grid grid-cols-3 gap-3 border-y py-3">
          <Figure
            label={
              c.alerts.length === 1
                ? tx("Score", "Điểm")
                : tx("Top score", "Điểm cao nhất")
            }
          >
            <span className="inline-flex items-center gap-1.5 font-mono">
              <span
                aria-hidden
                className="size-2 rounded-full"
                style={{ background: tone(strength) }}
              />
              {score(c.score, 3)}
            </span>
          </Figure>
          {single ? (
            <Figure label={tx("Counterparties", "Đối tác")}>
              {n(c.nodes.length - 1)}
            </Figure>
          ) : (
            <Figure label={tx("Alerts", "Cảnh báo")}>
              {n(c.alerts.length)}
            </Figure>
          )}
          <Figure label={tx("Money flow", "Tiền qua lại")}>
            {moneyShort(c.amount_usd, c.currency ?? "USD")}
          </Figure>
        </dl>

        <div className="relative shrink-0 overflow-hidden rounded-lg border">
          <NetworkMap clusters={one} selected={c.id} onSelect={() => {}} />
        </div>

        {c.reasons.length > 0 && (
          <section className="flex flex-col gap-2">
            <h3 className="text-xs text-muted-foreground">
              {tx("Why flagged", "Vì sao")}
            </h3>
            <ul className="flex flex-wrap gap-1.5">
              {reasons.map((r) => {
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
              {c.reasons.length > 3 && (
                <li>
                  <button
                    type="button"
                    onClick={() => setAllReasons((x) => !x)}
                    className="rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                  >
                    {allReasons
                      ? tx("Show less", "Thu gọn")
                      : tx(
                          `+${c.reasons.length - 3} more`,
                          `+${c.reasons.length - 3} khác`,
                        )}
                  </button>
                </li>
              )}
            </ul>
          </section>
        )}

        <AgentSummary
          alerts={c.alerts.slice(0, 3)}
          holder={holder}
          named={!single}
        />

        <Flows cluster={c} holder={holder} single={single} />

        {c.alerts.length > 1 && (
          <section className="flex flex-col gap-1">
            <h3 className="text-xs text-muted-foreground">
              {single ? tx("Alerts", "Cảnh báo") : tx("Accounts", "Tài khoản")}
            </h3>
            <ul className="-mx-2 flex flex-col">
              {c.alerts.map((a) => (
                <li key={a.case_id}>
                  <Link
                    to="/network/alerts/$alertId"
                    params={{ alertId: a.case_id }}
                    onMouseEnter={() => prefetch(a.case_id)}
                    onFocus={() => prefetch(a.case_id)}
                    className="flex items-center gap-3 rounded-md px-2 py-1.5 transition-colors hover:bg-accent/60"
                  >
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-sm">
                        {single
                          ? tx(
                              `Alert ${day(a.opened_at)}`,
                              `Cảnh báo ${day(a.opened_at)}`,
                            )
                          : holder(a.account_id)}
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
        )}

        {traces.length > 0 && (
          <section className="flex flex-col gap-1">
            <h3 className="text-xs text-muted-foreground">
              {t("nav.activity_log")}
            </h3>
            <ul className="-mx-2 flex flex-col">
              {traces.map(([id, at]) => (
                <li key={id}>
                  <Link
                    to="/log"
                    search={{ trace: id }}
                    className="flex items-center gap-3 rounded-md px-2 py-1.5 text-sm transition-colors hover:bg-accent/60"
                  >
                    <span className="flex-1">
                      {tx(`Check run ${day(at)}`, `Lượt kiểm tra ${day(at)}`)}
                    </span>
                    <ChevronRight className="size-4 text-muted-foreground" />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
      </Evidence>

      {/* The decision is one line under the evidence until it is opened; closed, the form keeps
          what was picked. */}
      <section className="flex max-h-[75%] shrink-0 flex-col gap-2 overflow-y-auto border-t p-4">
        <button
          type="button"
          aria-expanded={deciding}
          onClick={() => setDeciding((x) => !x || decide.isPending)}
          className={cn(
            "flex items-center justify-between gap-2 text-left",
            deciding
              ? "text-xs text-muted-foreground hover:text-foreground"
              : "h-9 rounded-md border px-3 text-sm font-medium hover:bg-accent",
          )}
        >
          {deciding
            ? c.alerts.length > 1
              ? tx(
                  `Decision for all ${n(c.alerts.length)} alerts`,
                  `Quyết định cho cả ${n(c.alerts.length)} cảnh báo`,
                )
              : tx("Decision", "Quyết định")
            : c.alerts.length > 1
              ? tx(
                  `Record decision · ${n(c.alerts.length)} alerts`,
                  `Ghi quyết định · ${n(c.alerts.length)} cảnh báo`,
                )
              : tx("Record decision", "Ghi quyết định")}
          <ChevronUp
            className={cn(
              "size-4 shrink-0 transition-transform",
              deciding && "rotate-180",
            )}
          />
        </button>
        <div className={cn("flex flex-col gap-2", !deciding && "hidden")}>
          <DecisionForm
            options={options}
            pending={decide.isPending}
            onSubmit={(action, note) => decide.mutate({ action, note })}
            confirmDetail={
              <ul className="flex max-h-60 flex-col divide-y overflow-y-auto border-y text-sm">
                {accounts.map((id) => (
                  <li
                    key={id}
                    className="flex items-baseline justify-between gap-3 py-1.5"
                  >
                    <span className="min-w-0 truncate">{holder(id)}</span>
                    <span className="shrink-0 font-mono text-xs text-muted-foreground">
                      {id}
                    </span>
                  </li>
                ))}
              </ul>
            }
          />
        </div>
      </section>
    </>
  )
}

/** The panel's scrolling evidence, faded at the bottom while more of it is below. */
function Evidence({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const [more, setMore] = useState(false)
  const measure = () => {
    const el = ref.current
    if (el) setMore(el.scrollTop + el.clientHeight < el.scrollHeight - 4)
  }
  // Content grows after the first paint (the agent's note, the reasons): watch its size.
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    for (const child of el.children) watch.observe(child)
    return () => watch.disconnect()
  })
  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div
        ref={ref}
        onScroll={measure}
        className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-5"
      >
        {children}
      </div>
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-linear-to-t from-card to-transparent transition-opacity duration-200",
          more ? "opacity-100" : "opacity-0",
        )}
      />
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
 * is written. The tools supply the evidence and the agent can add a short summary.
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
  const { tx, t } = useI18n()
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
        return { note: alert.note, rules: alert.rules }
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
        {tx("AI summary", "Trợ lý AI tóm tắt")}
      </Button>
    )
  return (
    <section className="flex flex-col gap-3">
      {alerts.map((a, i) => {
        const q = notes[i]
        const subject = named ? holder(a.account_id) : undefined
        return q.data ? (
          <InvestigationNotePanel
            key={a.case_id}
            subject={subject}
            note={q.data.note}
            refs={alertReferences(q.data.rules)}
          />
        ) : (
          <div key={a.case_id}>
            {subject && <p className="text-xs font-medium">{subject}</p>}
            <p className="text-sm leading-relaxed" role="status">
              {q.isFetching
                ? tx(
                    "AI Assistant is reviewing transactions…",
                    "Trợ lý AI đang đọc giao dịch…",
                  )
                : tx(
                    "AI Assistant could not write a note yet. Please try again.",
                    "Trợ lý AI chưa viết được ghi chú. Thử lại sau.",
                  )}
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
          {t("common.retry")}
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
  const { tx } = useI18n()
  const flows = [...c.edges]
    .sort((a, b) => b.amount_usd - a.amount_usd)
    .slice(0, 6)
  if (flows.length === 0) return null
  const me = c.alerts[0]?.account_id
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-xs text-muted-foreground">
        {tx("Money flow", "Dòng tiền")}
      </h3>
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
                      aria-label={tx("Sent", "Gửi")}
                      className="size-4 shrink-0 text-muted-foreground"
                    />
                  ) : (
                    <ArrowDownLeft
                      aria-label={tx("Received", "Nhận")}
                      className="size-4 shrink-0 text-muted-foreground"
                    />
                  )}
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-sm">{holder(other)}</span>
                    <span className="truncate text-xs text-muted-foreground">
                      {sent ? tx("Sent", "Gửi") : tx("Received", "Nhận")} ·{" "}
                      {tx(
                        `${n(e.count)} transactions`,
                        `${n(e.count)} giao dịch`,
                      )}
                    </span>
                  </span>
                </>
              ) : (
                <span className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
                  <span className="truncate">{holder(e.source)}</span>
                  <ArrowRight
                    aria-label={tx("sent to", "chuyển cho")}
                    className="size-3.5 shrink-0 text-muted-foreground"
                  />
                  <span className="truncate">{holder(e.target)}</span>
                </span>
              )}
              <span className="shrink-0 text-sm tabular-nums">
                {moneyShort(e.amount_usd, c.currency ?? "USD")}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
