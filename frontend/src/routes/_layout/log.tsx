import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { useState } from "react"
import { z } from "zod"
import { getAlert, getCase, getLog, getTrace, getTraces } from "@/api/ekyc"
import type { LogEntry, Outcome, Span, TraceQuery, TraceRow } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import type { Facet } from "@/components/Common/TableToolbar"
import { OutcomeBadge } from "@/components/Dashboard/badges"
import { Chip } from "@/components/Data/Chip"
import {
  type Column,
  localSource,
  type Source,
  StaffTable,
} from "@/components/Data/StaffTable"
import {
  ACTOR,
  attrLabel,
  attrValue,
  OUTCOME_LABEL,
  spanLabel,
} from "@/components/Staff/labels"
import { Section } from "@/components/Staff/Section"
import {
  AgentLoop,
  sumSpanMsByKind,
  Trace,
  traceShares,
} from "@/components/Staff/Trace"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cost, dateTime, ms, tokens, usd } from "@/lib/format"
import { MOCK, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/log")({
  component: Log,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ trace: z.string().optional() }),
  head: () => ({ meta: [{ title: "Nhật ký · Adap SOC" }] }),
})

const isOutcome = (v: string | null): v is Outcome =>
  v === "GREEN" || v === "AMBER" || v === "RED"

function SubjectLink({
  name,
  subjectId,
  outcome,
  stop,
}: {
  name: string
  subjectId: string | null
  outcome?: string | null
  stop?: boolean
}) {
  const qc = useQueryClient()
  if (!subjectId) return <span className="text-muted-foreground">—</span>
  if (name === "replay.day" || /^\d{4}-\d{2}-\d{2}$/.test(subjectId))
    return (
      <span className="tabular-nums text-muted-foreground">{subjectId}</span>
    )
  const cls = "font-mono text-xs hover:text-primary hover:underline"
  const onClick = stop
    ? (e: React.MouseEvent) => e.stopPropagation()
    : undefined
  if (subjectId.startsWith("AML-")) {
    const prefetch = () =>
      void qc.prefetchQuery({
        queryKey: ["alert", subjectId],
        queryFn: () => getAlert(subjectId),
        staleTime: 30_000,
      })
    return (
      <Link
        to="/network/alerts/$alertId"
        params={{ alertId: subjectId }}
        onClick={onClick}
        onMouseEnter={prefetch}
        onFocus={prefetch}
        className={cls}
      >
        {subjectId}
      </Link>
    )
  }
  if (outcome === "GREEN" || outcome === "retake")
    return <span className="font-mono text-xs">{subjectId}</span>
  const prefetch = () =>
    void qc.prefetchQuery({
      queryKey: ["case", subjectId],
      queryFn: () => getCase(subjectId),
      staleTime: 30_000,
    })
  return (
    <Link
      to="/dashboard/$caseId"
      params={{ caseId: subjectId }}
      onClick={onClick}
      onMouseEnter={prefetch}
      onFocus={prefetch}
      className={cls}
    >
      {subjectId}
    </Link>
  )
}

function mapFacet(
  id: string,
  label: string,
  items: { value: string; count: number }[] | undefined,
  selected: string[] | undefined,
  labelOf: (v: string) => string,
): Facet {
  const map = new Map<string, number>()
  for (const x of items ?? []) map.set(x.value, x.count)
  for (const v of selected ?? []) if (!map.has(v)) map.set(v, 0)
  return {
    id,
    label,
    values: [...map].map(([value, count]) => ({
      value,
      label: labelOf(value),
      count,
    })),
  }
}

const traceSource: Source<TraceRow> = async (s) => {
  const res = await getTraces({
    q: s.q || undefined,
    name: s.filters.name?.length ? s.filters.name : undefined,
    outcome: s.filters.outcome?.length ? s.filters.outcome : undefined,
    sort: s.sort?.id as TraceQuery["sort"],
    dir: s.sort ? (s.sort.desc ? "desc" : "asc") : undefined,
    offset: s.page * s.size,
    limit: s.size,
  })
  return {
    rows: res.items,
    total: res.total,
    facets: [
      mapFacet("name", "Tên", res.facets?.name, s.filters.name, spanLabel),
      mapFacet(
        "outcome",
        "Kết quả",
        res.facets?.outcome,
        s.filters.outcome,
        (v) => OUTCOME_LABEL[v] ?? v,
      ),
    ],
  }
}

const TRACE_COLUMNS: Column<TraceRow>[] = [
  {
    id: "started_at",
    label: "Thời gian",
    sortable: true,
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (r) => dateTime(r.started_at),
  },
  {
    id: "name",
    label: "Tên",
    cell: (r) => <span className="font-medium">{spanLabel(r.name)}</span>,
  },
  {
    id: "subject_id",
    label: "Hồ sơ",
    cell: (r) => (
      <SubjectLink
        name={r.name}
        subjectId={r.subject_id}
        outcome={r.outcome}
        stop
      />
    ),
  },
  {
    id: "user_name",
    label: "Người dùng",
    cell: (r) => r.user_name ?? "–",
  },
  {
    id: "outcome",
    label: "Kết quả",
    cell: (r) =>
      isOutcome(r.outcome) ? (
        <OutcomeBadge outcome={r.outcome} />
      ) : (
        <span className="text-muted-foreground">
          {r.outcome ? (OUTCOME_LABEL[r.outcome] ?? r.outcome) : "–"}
        </span>
      ),
  },
  {
    id: "duration_ms",
    label: "Thời gian chạy",
    sortable: true,
    align: "right",
    cell: (r) => ms(r.duration_ms),
  },
  {
    id: "spans",
    label: "Bước",
    align: "right",
    hidden: true,
    cell: (r) => r.spans.toLocaleString("vi-VN"),
  },
  {
    id: "tokens",
    label: "Token",
    sortable: true,
    align: "right",
    cell: (r) => tokens(r.tokens_in + r.tokens_out),
  },
  {
    id: "cost_usd",
    label: "Chi phí",
    sortable: true,
    align: "right",
    cell: (r) => cost(r.cost_usd, r.unpriced),
  },
]

const WATERFALL_SKELETONS = [
  { indent: 0, label: "w-32", left: "0%", width: "100%", dur: "w-12" },
  { indent: 1, label: "w-28", left: "4%", width: "34%", dur: "w-10" },
  { indent: 1, label: "w-36", left: "26%", width: "28%", dur: "w-11" },
  { indent: 1, label: "w-24", left: "54%", width: "30%", dur: "w-10" },
  { indent: 2, label: "w-32", left: "68%", width: "26%", dur: "w-12" },
]

function TraceBodySkeleton({ hasAi = false }: { hasAi?: boolean }) {
  return (
    <>
      {hasAi && (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {["w-32", "w-28", "w-36", "w-28"].map((w, i) => (
              <div
                key={i}
                className="flex flex-col gap-1 rounded-md border border-border-subtle px-2.5 py-1.5"
              >
                <Skeleton className={cn("h-3.5", w)} />
                <Skeleton className="h-3 w-10" />
              </div>
            ))}
          </div>
          <Skeleton className="h-3.5 w-48" />
        </div>
      )}
      <Section title="Các bước chạy" note={<Skeleton className="h-3.5 w-14" />}>
        <div className="grid grid-cols-[minmax(0,15rem)_1fr_6.5rem] text-xs">
          <div />
          <div className="flex h-6 items-center justify-between">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-3 w-8" />
            ))}
          </div>
          <div />
          {WATERFALL_SKELETONS.map((row, i) => (
            <div
              key={i}
              className="col-span-3 grid grid-cols-subgrid items-center py-1.5"
            >
              <span
                className="flex items-center pr-3"
                style={{ paddingLeft: `${row.indent * 1}rem` }}
              >
                <Skeleton className={cn("h-3.5", row.label)} />
              </span>
              <span className="relative h-5">
                <Skeleton
                  className="absolute top-1/2 h-2.5 -translate-y-1/2 rounded-[2px]"
                  style={{ left: row.left, width: row.width }}
                />
              </span>
              <span className="flex justify-end">
                <Skeleton className={cn("h-3.5", row.dur)} />
              </span>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Chi tiết bước" note={<Skeleton className="h-3.5 w-14" />}>
        <div className="divide-y divide-border-subtle overflow-hidden rounded-lg border text-xs">
          {WATERFALL_SKELETONS.map((row, i) => (
            <div key={i} className="flex h-9 items-center gap-3 px-3">
              <Skeleton className={cn("h-3.5", row.label)} />
              <Skeleton className={cn("ml-auto h-3.5", row.dur)} />
            </div>
          ))}
        </div>
      </Section>
    </>
  )
}

function TracePanel({
  traceId,
  row,
}: {
  traceId: string
  row: TraceRow | null
}) {
  const [picked, setPicked] = useState<string | null>(null)
  const detail = useQuery({
    queryKey: ["trace", traceId],
    queryFn: () => getTrace(traceId),
  })
  const t = detail.data?.trace ?? row
  const spans = detail.data?.spans ?? []
  const span = spans.find((s) => s.id === picked) ?? null

  if (!t) {
    if (detail.isError) {
      return (
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          <span>Không tìm thấy lượt chạy.</span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void detail.refetch()}
          >
            Thử lại
          </Button>
        </div>
      )
    }
    return (
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-2">
          <p className="font-mono text-[11px] text-muted-foreground">
            {traceId}
          </p>
          <div className="flex flex-wrap items-center gap-2.5">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-5 w-16 rounded-full" />
            <Skeleton className="h-4 w-24" />
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Skeleton className="h-6 w-28 rounded-md" />
            <Skeleton className="h-6 w-16 rounded-md" />
            <Skeleton className="h-6 w-24 rounded-md" />
            <Skeleton className="h-6 w-16 rounded-md" />
            <Skeleton className="h-6 w-40 rounded-md" />
          </div>
        </div>
        <TraceBodySkeleton hasAi />
      </div>
    )
  }

  const totalTokens = t.tokens_in + t.tokens_out
  const fromSpans = sumSpanMsByKind(spans)
  const shares = traceShares(
    t.duration_ms,
    t.llm_ms ?? fromSpans.llmMs,
    t.tool_ms ?? fromSpans.toolMs,
  )

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <p className="font-mono text-[11px] text-muted-foreground">
          {t.trace_id}
        </p>
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 className="text-lg font-semibold tracking-tight">
            {spanLabel(t.name)}
          </h2>
          {isOutcome(t.outcome) ? (
            <OutcomeBadge outcome={t.outcome} />
          ) : (
            t.outcome && (
              <span className="text-xs text-muted-foreground">
                {OUTCOME_LABEL[t.outcome] ?? t.outcome}
              </span>
            )
          )}
          <span className="text-xs text-muted-foreground">
            <SubjectLink
              name={t.name}
              subjectId={t.subject_id}
              outcome={t.outcome}
            />
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Chip>{dateTime(t.started_at)}</Chip>
          <Chip>{ms(t.duration_ms)}</Chip>
          <Chip>
            {totalTokens > 0 ? `${tokens(totalTokens)} token` : "0 token"}
          </Chip>
          <Chip>{cost(t.cost_usd, t.unpriced)}</Chip>
          <Chip>
            {t.llm_ms == null && detail.isPending ? (
              <Skeleton className="my-0.5 h-3 w-36" />
            ) : (
              `AI ${shares.llm}% · Công cụ ${shares.tool}% · Khác ${shares.other}%`
            )}
          </Chip>
        </div>
      </div>

      {detail.isPending ? (
        <TraceBodySkeleton hasAi={(t.llm_ms ?? 0) > 0 || totalTokens > 0} />
      ) : detail.isError ? (
        <div className="flex items-center gap-3 rounded-lg border bg-card px-4 py-3 text-sm text-muted-foreground">
          <span>Không tải được chi tiết lượt chạy.</span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void detail.refetch()}
          >
            Thử lại
          </Button>
        </div>
      ) : (
        <>
          <AgentLoop
            spans={spans}
            durationMs={t.duration_ms}
            llmMs={t.llm_ms}
          />

          <Section
            title="Các bước chạy"
            note={
              t.spans > spans.length
                ? `${ms(t.duration_ms)} · hiện ${spans.length.toLocaleString("vi-VN")} / ${t.spans.toLocaleString("vi-VN")} bước`
                : ms(t.duration_ms)
            }
          >
            <Trace spans={spans} selectedId={picked} onSelect={setPicked} />
          </Section>

          <Section
            title="Chi tiết bước"
            note={
              t.spans > spans.length
                ? `${spans.length.toLocaleString("vi-VN")} / ${t.spans.toLocaleString("vi-VN")} bước`
                : `${spans.length.toLocaleString("vi-VN")} bước`
            }
          >
            <div className="divide-y divide-border-subtle overflow-hidden rounded-lg border text-xs">
              {spans.map((s) => (
                <SpanItem
                  key={s.id}
                  span={s}
                  open={span?.id === s.id}
                  onToggle={() => setPicked(picked === s.id ? null : s.id)}
                />
              ))}
            </div>
          </Section>
        </>
      )}
    </div>
  )
}

function SpanItem({
  span: s,
  open,
  onToggle,
}: {
  span: Span
  open: boolean
  onToggle: () => void
}) {
  const attrs = Object.entries(s.attrs)
  const hasTokens = (s.tokens_in ?? 0) > 0 || (s.tokens_out ?? 0) > 0
  const isLlm = s.kind === "llm" || Boolean(s.model)
  const hasCost = isLlm || (s.cost_usd !== undefined && s.cost_usd !== null)
  const hasUsage = Boolean(s.model) || hasTokens || hasCost
  return (
    <div>
      <button
        type="button"
        onClick={onToggle}
        className={cn(
          "flex h-9 w-full items-center gap-3 px-3 text-left transition-colors hover:bg-accent",
          open && "bg-accent",
        )}
      >
        <span className="min-w-0 flex-1 truncate font-medium">
          {spanLabel(s.name, s.attrs)}
        </span>
        {s.model && (
          <span className="font-mono text-[11px] text-muted-foreground">
            {s.model}
          </span>
        )}
        <span className="text-xs tabular-nums text-muted-foreground">
          {ms(s.dur_ms)}
        </span>
      </button>
      {open && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 border-t border-border-subtle bg-muted px-3 py-2.5 text-xs">
          {s.model && (
            <>
              <dt className="text-muted-foreground">Mô hình</dt>
              <dd className="tabular-nums">{s.model}</dd>
            </>
          )}
          {hasTokens && (
            <>
              <dt className="text-muted-foreground">Token</dt>
              <dd className="tabular-nums">
                {(s.tokens_in ?? 0).toLocaleString("vi-VN")} vào ·{" "}
                {(s.tokens_out ?? 0).toLocaleString("vi-VN")} ra
              </dd>
            </>
          )}
          {hasCost && (
            <>
              <dt className="text-muted-foreground">Chi phí</dt>
              <dd className="tabular-nums">
                {s.cost_usd == null ? "Chưa có giá" : usd(s.cost_usd)}
              </dd>
            </>
          )}
          {attrs.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{attrLabel(k)}</dt>
              <dd className="tabular-nums">{attrValue(k, v)}</dd>
            </div>
          ))}
          {!hasUsage && attrs.length === 0 && (
            <dd className="col-span-2 text-muted-foreground">
              Không có thông tin thêm
            </dd>
          )}
        </dl>
      )}
    </div>
  )
}

function Ref({ r }: { r: NonNullable<LogEntry["ref"]> }) {
  const qc = useQueryClient()
  const cls = "font-mono text-xs text-muted-foreground hover:text-primary"
  if (r.kind === "kyc") {
    const prefetch = () =>
      void qc.prefetchQuery({
        queryKey: ["case", r.id],
        queryFn: () => getCase(r.id),
        staleTime: 30_000,
      })
    return (
      <Link
        to="/dashboard/$caseId"
        params={{ caseId: r.id }}
        onMouseEnter={prefetch}
        onFocus={prefetch}
        className={cls}
      >
        {r.id}
      </Link>
    )
  }
  if (r.kind === "aml") {
    const prefetch = () =>
      void qc.prefetchQuery({
        queryKey: ["alert", r.id],
        queryFn: () => getAlert(r.id),
        staleTime: 30_000,
      })
    return (
      <Link
        to="/network/alerts/$alertId"
        params={{ alertId: r.id }}
        onMouseEnter={prefetch}
        onFocus={prefetch}
        className={cls}
      >
        {r.id}
      </Link>
    )
  }
  return (
    <Link to="/accounts" search={{ open: r.id }} className={cls}>
      tài khoản
    </Link>
  )
}

const eventSource = localSource(() => getLog({}), {
  text: (r) => `${r.text} ${ACTOR[r.actor]} ${r.ref?.id ?? ""}`,
  facets: [
    {
      id: "actor",
      label: "Ai làm",
      value: (r) => r.actor,
      labelOf: (v) => ACTOR[v as LogEntry["actor"]] ?? v,
    },
  ],
  sort: {
    at: (r) => r.at,
  },
})

const EVENT_COLUMNS: Column<LogEntry>[] = [
  {
    id: "at",
    label: "Thời gian",
    sortable: true,
    className: "whitespace-nowrap tabular-nums text-muted-foreground",
    cell: (r) => dateTime(r.at),
  },
  {
    id: "actor",
    label: "Ai làm",
    className: "whitespace-nowrap",
    cell: (r) => (
      <span
        className={cn(
          r.actor === "reviewer" ? "font-medium" : "text-muted-foreground",
        )}
      >
        {ACTOR[r.actor]}
      </span>
    ),
  },
  {
    id: "text",
    label: "Nội dung",
    cell: (r) => (
      <span className="flex flex-wrap items-baseline gap-x-2">
        <span>{r.text}</span>
        {r.ref && <Ref r={r.ref} />}
      </span>
    ),
  },
]

function Log() {
  const { trace } = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })

  return (
    <div className="flex flex-col">
      <PageHeader title="Nhật ký" />
      <Tabs defaultValue="traces" className="gap-4">
        {/* the events tab is the mock's only; one tab alone needs no tab bar */}
        {MOCK && (
          <TabsList variant="line" className="w-full justify-start">
            <TabsTrigger value="traces" className="flex-none px-3">
              Lượt chạy
            </TabsTrigger>
            <TabsTrigger value="events" className="flex-none px-3">
              Sự kiện
            </TabsTrigger>
          </TabsList>
        )}

        <TabsContent value="traces">
          <StaffTable
            id="traces"
            columns={TRACE_COLUMNS}
            source={traceSource}
            rowId={(r) => r.trace_id}
            initialSort={{ id: "started_at", desc: true }}
            searchHint="Tìm theo mã hồ sơ hoặc tên người dùng"
            openId={trace ?? null}
            onOpenChange={(id) => navigate({ search: id ? { trace: id } : {} })}
            detailById={(id, row) => (
              <TracePanel key={id} traceId={id} row={row} />
            )}
          />
        </TabsContent>

        <TabsContent value="events">
          <StaffTable
            id="events"
            columns={EVENT_COLUMNS}
            source={eventSource}
            rowId={(r) => r.id}
            initialSort={{ id: "at", desc: true }}
            searchHint="Tìm trong sự kiện"
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
