import { useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useEffect, useRef } from "react"
import { z } from "zod"

import { getAiCalls, getAlert, getCase, getTrace } from "@/api/ekyc"
import type { AiCall } from "@/api/types"
import { PageHeader } from "@/components/Common/PageHeader"
import type { Facet } from "@/components/Common/TableToolbar"
import {
  type Column,
  type Source,
  StaffTable,
} from "@/components/Data/StaffTable"
import {
  AiOutcomeBadge,
  aiOutcomeLabel,
} from "@/components/Observability/Metrics"
import { AGENT_LABEL, agentName, spanLabel } from "@/components/Staff/labels"
import { dateTime, formatIsoDay, ms, tokens, usd } from "@/lib/format"
import { t, tx, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/ai-log")({
  component: AiLog,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ prompt: z.string().optional() }),
  head: () => ({ meta: [{ title: `${t("nav.ai_log")} · Adap SOC` }] }),
})

const linkCls = "font-mono text-xs hover:text-primary hover:underline"

/** Where the reader finds what this call wrote: the case, the alert, the conversation or the run. */
function Subject({ c }: { c: AiCall }) {
  const qc = useQueryClient()
  const id = c.subject_id
  if (!id) return <span className="text-muted-foreground">—</span>
  const prefetchCase = () =>
    void qc.prefetchQuery({
      queryKey: ["case", id],
      queryFn: () => getCase(id),
      staleTime: 30_000,
    })
  const prefetchAlert = () =>
    void qc.prefetchQuery({
      queryKey: ["alert", id],
      queryFn: () => getAlert(id),
      staleTime: 30_000,
    })
  const prefetchTrace = () =>
    void qc.prefetchQuery({
      queryKey: ["trace", c.trace_id],
      queryFn: () => getTrace(c.trace_id),
      staleTime: 30_000,
    })
  switch (c.where) {
    case "onboarding.run":
    case "agent.explainer":
      return (
        <Link
          to="/dashboard/$caseId"
          params={{ caseId: id }}
          onMouseEnter={prefetchCase}
          onFocus={prefetchCase}
          className={linkCls}
        >
          {id}
        </Link>
      )
    case "investigator.run":
      return (
        <Link
          to="/network/alerts/$alertId"
          params={{ alertId: id }}
          onMouseEnter={prefetchAlert}
          onFocus={prefetchAlert}
          className={linkCls}
        >
          {id}
        </Link>
      )
    case "assistant.chat":
      return (
        <Link to="/assistant" search={{ id }} className={linkCls}>
          {id.length > 14 ? `${id.slice(0, 13)}…` : id}
        </Link>
      )
    case "replay.day":
      return (
        <Link
          to="/log"
          search={{ trace: c.trace_id }}
          onMouseEnter={prefetchTrace}
          onFocus={prefetchTrace}
          className="tabular-nums hover:text-primary hover:underline"
        >
          {formatIsoDay(id)}
        </Link>
      )
    default:
      return <span className="font-mono text-xs">{id}</span>
  }
}

function TraceLink({ traceId }: { traceId: string }) {
  const { tx } = useI18n()
  const qc = useQueryClient()
  const prefetch = () =>
    void qc.prefetchQuery({
      queryKey: ["trace", traceId],
      queryFn: () => getTrace(traceId),
      staleTime: 30_000,
    })
  return (
    <Link
      to="/log"
      search={{ trace: traceId }}
      onMouseEnter={prefetch}
      onFocus={prefetch}
      className="text-muted-foreground hover:text-primary hover:underline"
    >
      {tx("View", "Xem")}
    </Link>
  )
}

function facet(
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

const source: Source<AiCall> = async (s) => {
  const res = await getAiCalls({
    q: s.q || undefined,
    prompt_id: s.filters.prompt_id?.length ? s.filters.prompt_id : undefined,
    outcome: s.filters.outcome?.length ? s.filters.outcome : undefined,
    model: s.filters.model?.length ? s.filters.model : undefined,
    offset: s.page * s.size,
    limit: s.size,
  })
  return {
    rows: res.items,
    total: res.total,
    facets: [
      facet(
        "prompt_id",
        tx("Assistant", "Tác tử"),
        res.facets?.prompt_id,
        s.filters.prompt_id,
        (v) => agentName(v),
      ),
      facet(
        "outcome",
        tx("Outcome", "Kết quả"),
        res.facets?.outcome,
        s.filters.outcome,
        aiOutcomeLabel,
      ),
      facet(
        "model",
        tx("Model", "Mô hình"),
        res.facets?.model,
        s.filters.model,
        (v) => v,
      ),
    ],
  }
}

function AiLog() {
  const { tx, t, locale } = useI18n()
  const { prompt } = Route.useSearch()
  const qc = useQueryClient()
  const prevLocale = useRef(locale)
  useEffect(() => {
    if (prevLocale.current !== locale) {
      prevLocale.current = locale
      void qc.invalidateQueries({ queryKey: ["view", "ai-calls"] })
    }
  }, [locale, qc])

  const columns: Column<AiCall>[] = [
    {
      id: "at",
      label: tx("Time", "Thời gian"),
      className: "whitespace-nowrap tabular-nums text-muted-foreground",
      cell: (c) => dateTime(c.at),
    },
    {
      id: "prompt_id",
      label: tx("Assistant", "Tác tử"),
      cell: (c) => (
        <span className="flex flex-col leading-tight">
          <span className="font-medium">{agentName(c.prompt_id)}</span>
          {c.prompt_id && AGENT_LABEL[c.prompt_id] && (
            <span className="text-xs text-muted-foreground">
              {AGENT_LABEL[c.prompt_id].where}
            </span>
          )}
        </span>
      ),
    },
    {
      id: "where",
      label: tx("Source", "Nơi chạy"),
      cell: (c) => (
        <span className="flex flex-col leading-tight">
          <span>{spanLabel(c.where)}</span>
          <Subject c={c} />
        </span>
      ),
    },
    {
      id: "user_name",
      label: tx("User", "Người dùng"),
      hidden: true,
      cell: (c) => c.user_name ?? "—",
    },
    {
      id: "model",
      label: tx("Model", "Mô hình"),
      hidden: true,
      cell: (c) =>
        c.model ? (
          <span className="font-mono text-xs">{c.model}</span>
        ) : (
          <span className="text-muted-foreground">—</span>
        ),
    },
    {
      id: "outcome",
      label: tx("Outcome", "Kết quả"),
      cell: (c) => <AiOutcomeBadge outcome={c.outcome} />,
    },
    {
      id: "tokens",
      label: tx("Tokens in / out", "Token vào / ra"),
      align: "right",
      cell: (c) => (
        <>
          {tokens(c.tokens_in)}
          <span className="text-muted-foreground">
            {" "}
            / {tokens(c.tokens_out)}
          </span>
        </>
      ),
    },
    {
      id: "dur_ms",
      label: tx("Response time", "Độ trễ"),
      align: "right",
      cell: (c) => ms(c.dur_ms),
    },
    {
      id: "cost_usd",
      label: tx("Cost", "Chi phí"),
      align: "right",
      cell: (c) => usd(c.cost_usd),
    },
    {
      id: "trace",
      label: tx("Run", "Lượt chạy"),
      align: "right",
      cell: (c) => <TraceLink traceId={c.trace_id} />,
    },
  ]

  return (
    <div className="flex flex-col">
      <PageHeader
        title={t("nav.ai_log")}
        description={tx(
          "Prompts and replies are not stored (privacy policy). Links open the saved outcome.",
          "Không lưu câu lệnh và câu trả lời (S-10). Liên kết mở kết quả đã lưu.",
        )}
      />
      <StaffTable
        key={prompt ?? ""}
        id="ai-calls"
        columns={columns}
        source={source}
        rowId={(c) => `${c.trace_id}:${c.span_id}`}
        initialFilters={prompt ? { prompt_id: [prompt] } : {}}
        searchHint={tx(
          "Search by case ID, alert ID, or conversation",
          "Tìm theo mã hồ sơ, cảnh báo hoặc hội thoại",
        )}
      />
    </div>
  )
}
