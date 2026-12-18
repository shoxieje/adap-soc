import {
  BookOpen,
  ChartColumn,
  ChevronDown,
  ChevronRight,
  Database,
  type LucideIcon,
  Network,
  Scale,
  Search,
  ShieldCheck,
} from "lucide-react"
import { useEffect, useState } from "react"

import type { ChatToolCall } from "@/client"
import { RefText } from "@/components/References/RefText"
import type { References } from "@/components/References/references"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import { describeToolStep } from "./assistantState"

/** Each tool's own picture, beside its words, so a law read is told apart from a data query. */
const TOOL_ICON: Record<string, LucideIcon> = {
  get_aml_summary: ChartColumn,
  get_aml_trends: ChartColumn,
  get_top_flagged_rules: ShieldCheck,
  get_channel_and_currency_breakdown: ChartColumn,
  get_aml_drift_and_network_overview: Network,
  list_aml_rules: ShieldCheck,
  get_aml_rule_detail: ShieldCheck,
  lookup_banking_term: BookOpen,
  get_legal_article: Scale,
  search_legal_articles: Search,
  list_legal_documents: Scale,
  get_legal_outline: Scale,
}

function ToolIcon({ name }: { name: string }) {
  const Icon = TOOL_ICON[name] ?? Database
  return (
    <Icon
      aria-hidden="true"
      strokeWidth={1.75}
      className="size-3.5 shrink-0 text-muted-foreground"
    />
  )
}

function ElapsedSeconds({ since }: { since: number }) {
  const { tx } = useI18n()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(tick)
  }, [])
  const secs = Math.max(0, Math.floor((now - since) / 1000))
  return (
    <span aria-live="off" className="tabular-nums text-muted-foreground">
      {tx(`${secs}s`, `${secs} giây`)}
    </span>
  )
}

/**
 * The assistant's work, as one line (Claude's and Linear's chat).
 * - Working: "Thinking" shimmering and the seconds counting; the answer comes in one
 *   piece, so no step is shown before it is done.
 * - Done: the one step, or how many there were, and how long they took; opened, every step
 *   on its own line with what it looked at and how it went.
 */
export function AssistantWorkLine({
  tools = [],
  pendingSince,
  refs,
}: {
  tools?: ChatToolCall[]
  pendingSince?: number | null
  refs?: References
}) {
  const { tx, intlLocale } = useI18n()
  const [open, setOpen] = useState(false)

  const formatSeconds = (ms: number) => {
    const formatted = (ms / 1000).toLocaleString(intlLocale, {
      maximumFractionDigits: 1,
    })
    return tx(`${formatted}s`, `${formatted} giây`)
  }

  if (pendingSince !== null && pendingSince !== undefined) {
    return (
      <div className="flex items-center gap-2 text-[13px]">
        <span className="animate-shimmer bg-[linear-gradient(90deg,var(--muted-foreground)_30%,var(--foreground)_50%,var(--muted-foreground)_70%)] bg-[length:200%_100%] bg-clip-text text-transparent">
          {tx("Thinking", "Đang suy nghĩ")}
        </span>
        <ElapsedSeconds since={pendingSince} />
      </div>
    )
  }

  if (tools.length === 0) return null

  const steps = tools.map(describeToolStep)
  const issue = steps.find((s) => s.status.tone !== "ok")
  const took = tools.reduce((ms, t) => ms + t.latency_ms, 0)
  const Caret = open ? ChevronDown : ChevronRight
  const only = tools.length === 1 ? tools[0] : null

  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="group inline-flex max-w-full items-center gap-1.5 self-start rounded-md text-left text-[13px] text-muted-foreground transition-colors hover:text-foreground"
      >
        {only && <ToolIcon name={only.name} />}
        <span className="truncate">
          {only
            ? steps[0].label
            : tx(
                `Checked ${steps.length} sources`,
                `Đã tra cứu ${steps.length} nguồn`,
              )}
          {issue && (
            <span className="text-outcome-amber-fg">
              {" "}
              · {issue.status.label.toLowerCase()}
            </span>
          )}
          {took >= 100 && <span> · {formatSeconds(took)}</span>}
        </span>
        <Caret aria-hidden="true" className="size-3.5 shrink-0" />
      </button>

      {open && (
        <ol className="ml-1.5 flex flex-col gap-1.5 border-l pl-3.5 text-[13px]">
          {steps.map((step, idx) => (
            <li
              key={`${tools[idx]?.name ?? "step"}-${idx}`}
              className="flex min-w-0 items-start gap-2"
            >
              <span className="mt-0.5">
                <ToolIcon name={tools[idx]?.name ?? ""} />
              </span>
              <span className="min-w-0 flex-1 break-words">
                <span className="text-foreground">{step.label}</span>
                {step.target && (
                  <span className="text-muted-foreground">
                    {" "}
                    · <RefText text={step.target} refs={refs} />
                  </span>
                )}
              </span>
              <span
                className={cn(
                  "shrink-0 text-xs text-muted-foreground tabular-nums",
                  step.status.tone === "error" && "text-outcome-red",
                  (step.status.tone === "empty" ||
                    step.status.tone === "not_found") &&
                    "text-outcome-amber-fg",
                )}
              >
                {step.status.tone !== "ok"
                  ? step.status.label
                  : (tools[idx]?.latency_ms ?? 0) >= 100
                    ? formatSeconds(tools[idx]?.latency_ms ?? 0)
                    : ""}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
