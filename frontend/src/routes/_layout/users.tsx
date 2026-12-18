import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { useMemo } from "react"

import {
  getAlert,
  getCase,
  getTrace,
  getTraces,
  getTraceUsers,
} from "@/api/ekyc"
import type { Outcome, TraceUser } from "@/api/types"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import {
  type Column,
  type Source,
  StaffTable,
} from "@/components/Data/StaffTable"
import { OUTCOME_LABEL, spanLabel } from "@/components/Staff/labels"
import { Section } from "@/components/Staff/Section"
import { Skeleton } from "@/components/ui/skeleton"
import { cost, dateTime, ms, tokens } from "@/lib/format"
import { tx as txLocale, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/users")({
  component: Users,
  beforeLoad: requireApp("staff"),
  head: () => ({
    meta: [{ title: txLocale("Users · Adap SOC", "Người dùng · Adap SOC") }],
  }),
})

const isOutcome = (v: string | null): v is Outcome =>
  v === "GREEN" || v === "AMBER" || v === "RED"

const userSource: Source<TraceUser> = async (s) => {
  const res = await getTraceUsers({
    q: s.q || undefined,
    sort: s.sort?.id as "cost_usd" | "traces" | "last_at" | undefined,
    dir: s.sort ? (s.sort.desc ? "desc" : "asc") : undefined,
    offset: s.page * s.size,
    limit: s.size,
  })
  return { rows: res.items, total: res.total, facets: [] }
}

const USER_TRACE_SKELETONS = [
  { name: "w-28", subject: "w-24", badge: "w-16" },
  { name: "w-32", subject: "w-20", badge: "w-14" },
  { name: "w-24", subject: "w-24", badge: "w-20" },
  { name: "w-36", subject: "w-16", badge: "w-16" },
  { name: "w-28", subject: "w-20", badge: "w-14" },
]

function UserPanel({ user }: { user: TraceUser }) {
  const { t, tx, intlLocale } = useI18n()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const traces = useQuery({
    queryKey: ["user-traces", user.user_id],
    queryFn: () =>
      getTraces({
        user_id: user.user_id,
        sort: "started_at",
        dir: "desc",
        limit: 50,
      }),
  })
  const prefetchTrace = (traceId: string) =>
    void qc.prefetchQuery({
      queryKey: ["trace", traceId],
      queryFn: () => getTrace(traceId),
      staleTime: 30_000,
    })
  const prefetchCase = (caseId: string) =>
    void qc.prefetchQuery({
      queryKey: ["case", caseId],
      queryFn: () => getCase(caseId),
      staleTime: 30_000,
    })
  const prefetchAlert = (alertId: string) =>
    void qc.prefetchQuery({
      queryKey: ["alert", alertId],
      queryFn: () => getAlert(alertId),
      staleTime: 30_000,
    })

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        <h2 className="text-lg font-semibold tracking-tight">
          {user.user_name ?? user.user_id}
        </h2>
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted-foreground tabular-nums">
          <span>
            {tx(
              `${user.traces.toLocaleString(intlLocale)} runs`,
              `${user.traces.toLocaleString(intlLocale)} lượt chạy`,
            )}
          </span>
          <span>
            {tx(
              `Tokens ${tokens(user.tokens)}`,
              `Token ${tokens(user.tokens)}`,
            )}
          </span>
          <span>
            {tx(
              `Cost ${cost(user.cost_usd, user.unpriced)}`,
              `Chi phí ${cost(user.cost_usd, user.unpriced)}`,
            )}
          </span>
        </p>
      </div>

      <Section title={tx("Runs", "Các lượt chạy")} variant="plain">
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-[13px]">
            <thead className="bg-muted/60">
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th className="h-9 px-3 font-medium whitespace-nowrap">
                  {tx("Time", "Thời gian")}
                </th>
                <th className="h-9 px-3 font-medium whitespace-nowrap">
                  {tx("Name", "Tên")}
                </th>
                <th className="h-9 px-3 font-medium whitespace-nowrap">
                  {tx("Case", "Hồ sơ")}
                </th>
                <th className="h-9 px-3 font-medium whitespace-nowrap">
                  {tx("Outcome", "Kết quả")}
                </th>
                <th className="h-9 px-3 text-right font-medium whitespace-nowrap">
                  {tx("Duration", "Thời gian chạy")}
                </th>
                <th className="h-9 px-3 text-right font-medium whitespace-nowrap">
                  {tx("Tokens", "Token")}
                </th>
                <th className="h-9 px-3 text-right font-medium whitespace-nowrap">
                  {tx("Cost", "Chi phí")}
                </th>
              </tr>
            </thead>
            <tbody>
              {traces.isPending &&
                USER_TRACE_SKELETONS.map((row, i) => (
                  <tr
                    key={i}
                    className="border-b border-border-subtle last:border-0"
                  >
                    <td className="px-3 py-2.5">
                      <Skeleton className="h-4 w-28" />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className={`h-4 ${row.name}`} />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className={`h-4 ${row.subject}`} />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className={`h-5 rounded-full ${row.badge}`} />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className="ml-auto h-4 w-12" />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className="ml-auto h-4 w-10" />
                    </td>
                    <td className="px-3 py-2.5">
                      <Skeleton className="ml-auto h-4 w-14" />
                    </td>
                  </tr>
                ))}
              {traces.isError && (
                <tr>
                  <td
                    colSpan={7}
                    className="px-3 py-8 text-center text-muted-foreground"
                  >
                    <span>
                      {tx("Could not load data. ", "Không tải được dữ liệu. ")}
                    </span>
                    <button
                      type="button"
                      onClick={() => void traces.refetch()}
                      className="text-primary underline underline-offset-4 hover:text-primary-hover"
                    >
                      {t("common.retry")}
                    </button>
                  </td>
                </tr>
              )}
              {(traces.data?.items ?? []).map((r) => (
                <tr
                  key={r.trace_id}
                  onMouseEnter={() => prefetchTrace(r.trace_id)}
                  onClick={() =>
                    navigate({ to: "/log", search: { trace: r.trace_id } })
                  }
                  className="cursor-pointer border-b border-border-subtle transition-colors last:border-0 hover:bg-accent"
                >
                  <td className="px-3 py-2.5 whitespace-nowrap tabular-nums text-muted-foreground">
                    {dateTime(r.started_at)}
                  </td>
                  <td className="px-3 py-2.5">{spanLabel(r.name)}</td>
                  <td className="px-3 py-2.5 font-mono text-xs">
                    {r.name === "replay.day" || !r.subject_id ? (
                      "—"
                    ) : /^\d{4}-\d{2}-\d{2}$/.test(r.subject_id) ? (
                      r.subject_id
                    ) : r.subject_id.startsWith("AML-") ? (
                      <Link
                        to="/network/alerts/$alertId"
                        params={{ alertId: r.subject_id }}
                        onClick={(e) => e.stopPropagation()}
                        onMouseEnter={() => prefetchAlert(r.subject_id!)}
                        onFocus={() => prefetchAlert(r.subject_id!)}
                        className="hover:text-primary hover:underline"
                      >
                        {r.subject_id}
                      </Link>
                    ) : r.outcome === "GREEN" || r.outcome === "retake" ? (
                      <span>{r.subject_id}</span>
                    ) : (
                      <Link
                        to="/dashboard/$caseId"
                        params={{ caseId: r.subject_id }}
                        onClick={(e) => e.stopPropagation()}
                        onMouseEnter={() => prefetchCase(r.subject_id!)}
                        onFocus={() => prefetchCase(r.subject_id!)}
                        className="hover:text-primary hover:underline"
                      >
                        {r.subject_id}
                      </Link>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    {isOutcome(r.outcome) ? (
                      <OutcomeBadge outcome={r.outcome} />
                    ) : (
                      <span className="text-muted-foreground">
                        {r.outcome
                          ? (OUTCOME_LABEL[r.outcome] ?? r.outcome)
                          : "–"}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {ms(r.duration_ms)}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {tokens(r.tokens_in + r.tokens_out)}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {cost(r.cost_usd, r.unpriced)}
                  </td>
                </tr>
              ))}
              {traces.isSuccess && traces.data.items.length === 0 && (
                <tr>
                  <td
                    colSpan={7}
                    className="px-3 py-8 text-center text-muted-foreground"
                  >
                    {tx("No runs yet", "Không có lượt chạy nào")}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  )
}

function Users() {
  const { locale, tx, intlLocale } = useI18n()
  const columns = useMemo<Column<TraceUser>[]>(
    () => [
      {
        id: "user_name",
        label: txLocale("User", "Người dùng", locale),
        cell: (r) => (
          <span className="font-medium">{r.user_name ?? r.user_id}</span>
        ),
      },
      {
        id: "traces",
        label: txLocale("Runs", "Lượt chạy", locale),
        sortable: true,
        align: "right",
        cell: (r) => r.traces.toLocaleString(intlLocale),
      },
      {
        id: "tokens",
        label: txLocale("Tokens", "Token", locale),
        align: "right",
        cell: (r) => tokens(r.tokens),
      },
      {
        id: "cost_usd",
        label: txLocale("Cost", "Chi phí", locale),
        sortable: true,
        align: "right",
        cell: (r) => cost(r.cost_usd, r.unpriced),
      },
      {
        id: "first_at",
        label: txLocale("First seen", "Lần đầu", locale),
        className: "whitespace-nowrap tabular-nums text-muted-foreground",
        cell: (r) => dateTime(r.first_at),
      },
      {
        id: "last_at",
        label: txLocale("Last seen", "Lần cuối", locale),
        sortable: true,
        className: "whitespace-nowrap tabular-nums text-muted-foreground",
        cell: (r) => dateTime(r.last_at),
      },
    ],
    [intlLocale, locale],
  )

  return (
    <StaffTable
      id="trace-users"
      title={tx("Users", "Người dùng")}
      columns={columns}
      source={userSource}
      rowId={(r) => r.user_id}
      initialSort={{ id: "cost_usd", desc: true }}
      searchHint={tx("Search by user name", "Tìm theo tên người dùng")}
      detail={(row) => <UserPanel key={row.user_id} user={row} />}
    />
  )
}
