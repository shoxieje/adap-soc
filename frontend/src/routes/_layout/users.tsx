import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"

import { getTraces, getTraceUsers } from "@/api/ekyc"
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
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/users")({
  component: Users,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Người dùng · Agentic KYC/AML" }] }),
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

const COLUMNS: Column<TraceUser>[] = [
  {
    id: "user_name",
    label: "Người dùng",
    cell: (r) => (
      <span className="font-medium">{r.user_name ?? r.user_id}</span>
    ),
  },
  {
    id: "traces",
    label: "Lượt chạy",
    sortable: true,
    align: "right",
    cell: (r) => r.traces.toLocaleString("vi-VN"),
  },
  {
    id: "tokens",
    label: "Token",
    align: "right",
    cell: (r) => tokens(r.tokens),
  },
  {
    id: "cost_usd",
    label: "Chi phí",
    sortable: true,
    align: "right",
    cell: (r) => cost(r.cost_usd, r.unpriced),
  },
  {
    id: "first_at",
    label: "Lần đầu",
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (r) => dateTime(r.first_at),
  },
  {
    id: "last_at",
    label: "Lần cuối",
    sortable: true,
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (r) => dateTime(r.last_at),
  },
]

function UserPanel({ user }: { user: TraceUser }) {
  const navigate = useNavigate()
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

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 className="text-base font-semibold">
          {user.user_name ?? user.user_id}
        </h2>
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground tabular-nums">
          <span>{user.traces.toLocaleString("vi-VN")} lượt chạy</span>
          <span>Token {tokens(user.tokens)}</span>
          <span>Chi phí {cost(user.cost_usd, user.unpriced)}</span>
        </p>
      </div>

      <Section title="Các lượt chạy">
        {traces.isPending ? (
          <Skeleton className="h-40" />
        ) : (
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <th className="px-3 py-2 font-normal">Thời gian</th>
                  <th className="px-3 py-2 font-normal">Tên</th>
                  <th className="px-3 py-2 font-normal">Hồ sơ</th>
                  <th className="px-3 py-2 font-normal">Kết quả</th>
                  <th className="px-3 py-2 text-right font-normal">
                    Thời gian chạy
                  </th>
                  <th className="px-3 py-2 text-right font-normal">Token</th>
                  <th className="px-3 py-2 text-right font-normal">Chi phí</th>
                </tr>
              </thead>
              <tbody>
                {(traces.data?.items ?? []).map((r) => (
                  <tr
                    key={r.trace_id}
                    onClick={() =>
                      navigate({ to: "/log", search: { trace: r.trace_id } })
                    }
                    className="cursor-pointer border-b transition-colors last:border-0 hover:bg-muted/50"
                  >
                    <td className="px-3 py-2 whitespace-nowrap tabular-nums text-muted-foreground">
                      {dateTime(r.started_at)}
                    </td>
                    <td className="px-3 py-2">{spanLabel(r.name)}</td>
                    <td className="px-3 py-2 tabular-nums">
                      {r.name === "replay.day" || !r.subject_id ? (
                        "—"
                      ) : /^\d{4}-\d{2}-\d{2}$/.test(r.subject_id) ? (
                        r.subject_id
                      ) : r.subject_id.startsWith("AML-") ? (
                        <Link
                          to="/network/alerts/$alertId"
                          params={{ alertId: r.subject_id }}
                          onClick={(e) => e.stopPropagation()}
                          className="hover:underline"
                        >
                          {r.subject_id}
                        </Link>
                      ) : r.outcome === "GREEN" || r.outcome === "retake" ? (
                        <span className="text-xs tabular-nums">
                          {r.subject_id}
                        </span>
                      ) : (
                        <Link
                          to="/dashboard/$caseId"
                          params={{ caseId: r.subject_id }}
                          onClick={(e) => e.stopPropagation()}
                          className="hover:underline"
                        >
                          {r.subject_id}
                        </Link>
                      )}
                    </td>
                    <td className="px-3 py-2">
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
                    <td className="px-3 py-2 text-right tabular-nums">
                      {ms(r.duration_ms)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {tokens(r.tokens_in + r.tokens_out)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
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
                      Không có lượt chạy nào
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}

function Users() {
  return (
    <StaffTable
      id="trace-users"
      title="Người dùng"
      columns={COLUMNS}
      source={userSource}
      rowId={(r) => r.user_id}
      initialSort={{ id: "cost_usd", desc: true }}
      searchHint="Tìm theo tên người dùng"
      detail={(row) => <UserPanel key={row.user_id} user={row} />}
    />
  )
}
