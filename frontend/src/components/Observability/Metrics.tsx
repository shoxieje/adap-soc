import { Link } from "@tanstack/react-router"
import type { ReactNode } from "react"

import type { AiCall, Overview } from "@/api/types"
import { AGENT_LABEL, CHECK_LABEL, TOOL_LABEL } from "@/components/Staff/labels"
import { Skeleton } from "@/components/ui/skeleton"
import { ms, tokens, usd } from "@/lib/format"
import { intlLocale, tx, useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

// The observability pieces the AI activity and MLOps pages share: a compact metric table, the
// share bars, and the AI call outcome pill.

export const count = (n: number) => n.toLocaleString(intlLocale())
export const percent = (part: number, whole: number) =>
  whole > 0
    ? `${((part / whole) * 100).toLocaleString(intlLocale(), { maximumFractionDigits: 1 })}%`
    : "—"

/** An onboarding run ends in a verdict or a card retake; every other run is an AI agent's. */
export const isOnboardingOutcome = (v: string) =>
  v === "GREEN" || v === "AMBER" || v === "RED" || v === "retake"

/** Two different counts that must not read as one: LLM calls that got an answer, and AI agent
 * runs that used the prepared text anyway (the answer came back but did not pass its check). */
export function aiHealth(d: Overview) {
  const ai = d.outcomes.filter((o) => !isOnboardingOutcome(o.outcome))
  return {
    calls: d.agents.reduce((a, x) => a + x.calls, 0),
    answered: d.agents.reduce((a, x) => a + x.ok, 0),
    runs: ai.reduce((a, x) => a + x.count, 0),
    fallback: ai.find((o) => o.outcome === "fallback")?.count ?? 0,
  }
}

const AI_OUTCOME: Record<
  AiCall["outcome"],
  { en: string; vi: string; dot: string; pill: string }
> = {
  ok: {
    en: "Succeeded",
    vi: "Thành công",
    dot: "bg-outcome-green",
    pill: "bg-outcome-green-bg text-outcome-green-fg",
  },
  fallback: {
    en: "Fallback",
    vi: "Dự phòng",
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  blocked: {
    en: "Blocked",
    vi: "Bị chặn",
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  error: {
    en: "Error",
    vi: "Lỗi",
    dot: "bg-outcome-red",
    pill: "bg-outcome-red-bg text-outcome-red-fg",
  },
}

export const aiOutcomeLabel = (v: string) => {
  const o = AI_OUTCOME[v as AiCall["outcome"]]
  return o ? tx(o.en, o.vi) : v
}

/** An LLM call's outcome: dot + word on a soft pill. */
export function AiOutcomeBadge({ outcome }: { outcome: AiCall["outcome"] }) {
  const { tx: tr } = useI18n()
  const o = AI_OUTCOME[outcome]
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        o.pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", o.dot)} />
      {tr(o.en, o.vi)}
    </span>
  )
}

/** A thin bar split into state parts (green / amber / red), with the first part's share. */
export function StackBar({
  parts,
  total,
}: {
  parts: { value: number; cls: string; label: string }[]
  total: number
}) {
  useI18n()
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="flex h-1.5 w-24 shrink-0 overflow-hidden rounded-full bg-muted">
        {total > 0 &&
          parts.map((p) =>
            p.value > 0 ? (
              <span
                key={p.label}
                className={cn("h-full", p.cls)}
                style={{ width: `${(p.value / total) * 100}%` }}
                title={`${p.label}: ${count(p.value)}`}
              />
            ) : null,
          )}
      </span>
      <span className="w-12 text-right tabular-nums">
        {percent(parts[0]?.value ?? 0, total)}
      </span>
    </span>
  )
}

export interface MetricColumn<T> {
  label: string
  cell: (row: T) => ReactNode
  align?: "left" | "right"
  className?: string
  skeleton?: (rowIndex: number) => ReactNode
}

const LEFT_SKELETON_W = ["w-36", "w-28", "w-32", "w-24", "w-36", "w-28"]
const RIGHT_SKELETON_W = ["w-12", "w-10", "w-14", "w-12", "w-10", "w-14"]
const AGENT_NAME_W = ["w-28", "w-32", "w-24", "w-36"]
const AGENT_WHERE_W = ["w-20", "w-24", "w-16", "w-20"]

const stackBarSkeleton = () => (
  <span className="inline-flex items-center gap-2.5">
    <Skeleton className="h-1.5 w-24 shrink-0 rounded-full" />
    <Skeleton className="h-4 w-10" />
  </span>
)

const agentNameSkeleton = (i: number) => (
  <span className="flex flex-col gap-1 py-0.5">
    <Skeleton className={cn("h-3.5", AGENT_NAME_W[i % AGENT_NAME_W.length])} />
    <Skeleton className={cn("h-3", AGENT_WHERE_W[i % AGENT_WHERE_W.length])} />
  </span>
)

/** A compact read-only table inside a card: 13px rows, hairlines, right-aligned numbers. */
export function MetricTable<T>({
  title,
  note,
  columns,
  rows,
  rowKey,
  empty,
  loading = false,
  skeletonRows = 4,
  className,
}: {
  title: string
  note?: ReactNode
  columns: MetricColumn<T>[]
  rows: T[]
  rowKey: (row: T) => string
  empty?: string
  loading?: boolean
  skeletonRows?: number
  className?: string
}) {
  const { tx: tr } = useI18n()
  const resolvedEmpty = empty ?? tr("No data yet", "Chưa có dữ liệu")
  return (
    <section
      className={cn(
        "flex min-w-0 flex-col rounded-lg border border-border bg-card",
        className,
      )}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-4 pb-3">
        <h2 className="text-base font-medium">{title}</h2>
        {note && (
          <span className="text-xs tabular-nums text-muted-foreground">
            {note}
          </span>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-y border-border-subtle bg-muted/60">
              {columns.map((c) => (
                <th
                  key={c.label}
                  className={cn(
                    "h-8 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground first:pl-5 last:pr-5",
                    c.align === "right" ? "text-right" : "text-left",
                  )}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: skeletonRows }, (_, i) => (
                <tr
                  key={i}
                  className="border-b border-border-subtle last:border-0"
                >
                  {columns.map((c, j) => (
                    <td
                      key={c.label}
                      className={cn(
                        "h-10 px-3 whitespace-nowrap first:pl-5 last:pr-5",
                        c.align === "right" && "text-right",
                        c.className,
                      )}
                    >
                      {c.skeleton ? (
                        c.skeleton(i)
                      ) : (
                        <Skeleton
                          className={cn(
                            "h-4",
                            c.align === "right"
                              ? cn(
                                  "ml-auto",
                                  RIGHT_SKELETON_W[
                                    (i + j) % RIGHT_SKELETON_W.length
                                  ],
                                )
                              : LEFT_SKELETON_W[
                                  (i + j) % LEFT_SKELETON_W.length
                                ],
                          )}
                        />
                      )}
                    </td>
                  ))}
                </tr>
              ))
            ) : (
              <>
                {rows.length === 0 && (
                  <tr>
                    <td
                      colSpan={columns.length}
                      className="px-5 py-8 text-center text-muted-foreground"
                    >
                      {resolvedEmpty}
                    </td>
                  </tr>
                )}
                {rows.map((r) => (
                  <tr
                    key={rowKey(r)}
                    className="border-b border-border-subtle transition-colors last:border-0 hover:bg-accent"
                  >
                    {columns.map((c) => (
                      <td
                        key={c.label}
                        className={cn(
                          "h-10 px-3 whitespace-nowrap first:pl-5 last:pr-5",
                          c.align === "right" && "text-right tabular-nums",
                          c.className,
                        )}
                      >
                        {c.cell(r)}
                      </td>
                    ))}
                  </tr>
                ))}
              </>
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}

type Agent = Overview["agents"][number]

const AgentName = ({ id }: { id: string }) => {
  useI18n()
  const a = AGENT_LABEL[id]
  const name = (
    <span className="flex flex-col leading-tight">
      <span className="font-medium">{a?.name ?? id}</span>
      {a && <span className="text-xs text-muted-foreground">{a.where}</span>}
    </span>
  )
  return (
    <Link
      to="/ai-log"
      search={{ prompt: id }}
      className="block hover:text-primary"
    >
      {name}
    </Link>
  )
}

const muteZero = (n: number) => (
  <span className={cn(n === 0 && "text-muted-foreground")}>{count(n)}</span>
)

/** Each LLM prompt (an agent): calls, how they ended, tokens, cost and latency. */
export function AgentTable({
  agents,
  loading = false,
  skeletonRows = 4,
}: {
  agents: Agent[]
  loading?: boolean
  skeletonRows?: number
}) {
  const { tx: tr } = useI18n()
  const successBar = (a: Agent) => (
    <StackBar
      total={a.calls}
      parts={[
        {
          value: a.ok,
          cls: "bg-outcome-green",
          label: tr("Succeeded", "Thành công"),
        },
        {
          value: a.fallback,
          cls: "bg-outcome-amber",
          label: tr("Fallback", "Dự phòng"),
        },
        {
          value: a.blocked,
          cls: "bg-outcome-amber/50",
          label: tr("Blocked", "Bị chặn"),
        },
        { value: a.error, cls: "bg-outcome-red", label: tr("Error", "Lỗi") },
      ]}
    />
  )
  const columns: MetricColumn<Agent>[] = [
    {
      label: tr("Agent", "Tác tử"),
      cell: (a) => <AgentName id={a.prompt_id} />,
      skeleton: agentNameSkeleton,
    },
    {
      label: tr("Calls", "Lượt gọi"),
      align: "right",
      cell: (a) => count(a.calls),
    },
    {
      label: tr("Succeeded", "Thành công"),
      align: "right",
      cell: successBar,
      skeleton: stackBarSkeleton,
    },
    {
      label: tr("Fallback", "Dự phòng"),
      align: "right",
      cell: (a) => muteZero(a.fallback),
    },
    {
      label: tr("Blocked", "Bị chặn"),
      align: "right",
      cell: (a) => muteZero(a.blocked),
    },
    {
      label: tr("Errors", "Lỗi"),
      align: "right",
      cell: (a) => muteZero(a.error),
    },
    {
      label: tr("Input tokens", "Token vào"),
      align: "right",
      cell: (a) => tokens(a.tokens_in),
    },
    {
      label: tr("Output tokens", "Token ra"),
      align: "right",
      cell: (a) => tokens(a.tokens_out),
    },
    {
      label: tr("Cost", "Chi phí"),
      align: "right",
      cell: (a) => usd(a.cost_usd),
    },
    { label: "p95", align: "right", cell: (a) => ms(a.p95_ms) },
  ]
  return (
    <MetricTable
      title={tr("AI agents", "Tác tử AI")}
      note={tr(
        "Select an agent to view individual calls",
        "Chọn một tác tử để xem từng lượt gọi",
      )}
      columns={columns}
      rows={agents}
      rowKey={(a) => a.prompt_id}
      loading={loading}
      skeletonRows={skeletonRows}
    />
  )
}

type LlmModel = Overview["by_model"][number]

/** Calls, tokens and cost per language model. */
export function ModelTable({
  models,
  className,
  loading = false,
  skeletonRows = 3,
}: {
  models: LlmModel[]
  className?: string
  loading?: boolean
  skeletonRows?: number
}) {
  const { tx: tr } = useI18n()
  return (
    <MetricTable
      title={tr("Language models", "Mô hình ngôn ngữ")}
      className={className}
      columns={[
        {
          label: tr("Model", "Mô hình"),
          cell: (m) => <span className="font-mono text-xs">{m.model}</span>,
        },
        {
          label: tr("Calls", "Lượt gọi"),
          align: "right",
          cell: (m) => count(m.calls),
        },
        {
          label: tr("Input tokens", "Token vào"),
          align: "right",
          cell: (m) => tokens(m.tokens_in),
        },
        {
          label: tr("Output tokens", "Token ra"),
          align: "right",
          cell: (m) => tokens(m.tokens_out),
        },
        {
          label: tr("Cost", "Chi phí"),
          align: "right",
          cell: (m) => usd(m.cost_usd),
        },
      ]}
      rows={models}
      rowKey={(m) => m.model}
      loading={loading}
      skeletonRows={skeletonRows}
    />
  )
}

type Tool = Overview["tools"][number]

/** The investigator's tools: calls, error rate, p95. */
export function ToolTable({
  tools,
  className,
  loading = false,
  skeletonRows = 4,
}: {
  tools: Tool[]
  className?: string
  loading?: boolean
  skeletonRows?: number
}) {
  const { tx: tr } = useI18n()
  return (
    <MetricTable
      title={tr("Tools", "Công cụ")}
      className={className}
      columns={[
        {
          label: tr("Tool", "Công cụ"),
          cell: (t) => {
            const name = (TOOL_LABEL[t.tool] ?? t.tool).replace(
              /^(?:Công cụ|Tool): /,
              "",
            )
            return name.charAt(0).toUpperCase() + name.slice(1)
          },
        },
        {
          label: tr("Calls", "Lượt gọi"),
          align: "right",
          cell: (t) => count(t.calls),
        },
        {
          label: tr("Error rate", "Tỷ lệ lỗi"),
          align: "right",
          cell: (t) => (
            <span
              className={cn(
                t.error > 0 ? "text-outcome-red-fg" : "text-muted-foreground",
              )}
            >
              {percent(t.error, t.calls)}
            </span>
          ),
        },
        { label: "p95", align: "right", cell: (t) => ms(t.p95_ms) },
      ]}
      rows={tools}
      rowKey={(t) => t.tool}
      loading={loading}
      skeletonRows={skeletonRows}
    />
  )
}

type Check = Overview["checks"][number]

/** The onboarding checks and classifiers: runs, passed / flagged / failed to run, latency. */
export function CheckTable({
  checks,
  loading = false,
  skeletonRows = 6,
}: {
  checks: Check[]
  loading?: boolean
  skeletonRows?: number
}) {
  const { tx: tr } = useI18n()
  return (
    <MetricTable
      title={tr("Checks & classifiers", "Kiểm tra & bộ phân loại")}
      note={tr("Passed · flagged · error", "Đạt · cảnh báo · lỗi")}
      columns={[
        {
          label: tr("Check", "Kiểm tra"),
          cell: (c) => (
            <span className="font-medium">
              {CHECK_LABEL[c.check] ?? c.check}
            </span>
          ),
        },
        {
          label: tr("Runs", "Lượt chạy"),
          align: "right",
          cell: (c) => count(c.runs),
        },
        {
          label: tr("Passed", "Đạt"),
          align: "right",
          cell: (c) => (
            <StackBar
              total={c.runs}
              parts={[
                {
                  value: c.ok,
                  cls: "bg-outcome-green",
                  label: tr("Passed", "Đạt"),
                },
                {
                  value: c.flag,
                  cls: "bg-outcome-amber",
                  label: tr("Flagged", "Cảnh báo"),
                },
                {
                  value: c.error,
                  cls: "bg-outcome-red",
                  label: tr("Error", "Lỗi"),
                },
              ]}
            />
          ),
          skeleton: stackBarSkeleton,
        },
        {
          label: tr("Flagged", "Cảnh báo"),
          align: "right",
          cell: (c) => muteZero(c.flag),
        },
        {
          label: tr("Errors", "Lỗi"),
          align: "right",
          cell: (c) => muteZero(c.error),
        },
        { label: "p50", align: "right", cell: (c) => ms(c.p50_ms) },
        { label: "p95", align: "right", cell: (c) => ms(c.p95_ms) },
      ]}
      rows={checks}
      rowKey={(c) => c.check}
      loading={loading}
      skeletonRows={skeletonRows}
    />
  )
}
