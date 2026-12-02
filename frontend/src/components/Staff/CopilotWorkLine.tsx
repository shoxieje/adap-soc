import {
  Activity,
  BarChart3,
  BookOpen,
  ChevronDown,
  ChevronRight,
  FileSearch,
  Flame,
  ListChecks,
  PieChart,
  Search,
  TrendingUp,
} from "lucide-react"
import { useEffect, useState } from "react"

import type { ChatToolCall } from "@/client"
import { describeToolStep } from "./copilotState"

function StepIcon({ name }: { name: string }) {
  const cls = "size-3.5 shrink-0 text-muted-foreground"
  switch (name) {
    case "get_aml_summary":
      return <BarChart3 className={cls} />
    case "get_aml_trends":
      return <TrendingUp className={cls} />
    case "get_top_flagged_rules":
      return <Flame className={cls} />
    case "get_channel_and_currency_breakdown":
      return <PieChart className={cls} />
    case "get_aml_drift_and_network_overview":
      return <Activity className={cls} />
    case "list_aml_rules":
      return <ListChecks className={cls} />
    case "get_aml_rule_detail":
      return <FileSearch className={cls} />
    case "get_legal_article":
    case "list_legal_documents":
    case "lookup_banking_term":
      return <BookOpen className={cls} />
    default:
      return <Search className={cls} />
  }
}

function ElapsedSeconds({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(tick)
  }, [])

  const seconds = Math.max(0, Math.floor((now - since) / 1000))
  return (
    <span className="shrink-0 tabular-nums text-muted-foreground">
      {seconds} giây
    </span>
  )
}

/**
 * One quiet line showing what the copilot did (Adap / Claude.ai style):
 * pending shows "Đang xem xét  Ns" with no spinner; completed collapses to one line
 * and expands to plain-Vietnamese steps with no raw tool names or latency numbers.
 */
export function CopilotWorkLine({
  tools = [],
  pendingSince,
}: {
  tools?: ChatToolCall[]
  pendingSince?: number | null
}) {
  const [open, setOpen] = useState(false)

  if (pendingSince !== null && pendingSince !== undefined) {
    return (
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <span>Đang xem xét</span>
        <ElapsedSeconds since={pendingSince} />
      </div>
    )
  }

  if (tools.length === 0) return null

  const last = tools[tools.length - 1]
  const head = describeToolStep(last)
  const Caret = open ? ChevronDown : ChevronRight

  return (
    <div className="flex flex-col gap-1.5">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex max-w-full items-center gap-1.5 self-start rounded-md text-left text-xs text-muted-foreground transition-colors hover:text-foreground"
      >
        <StepIcon name={last.name} />
        <span className="truncate">
          {head.verb}
          {tools.length === 1 && head.object ? (
            <span className="text-muted-foreground/80"> {head.object}</span>
          ) : tools.length > 1 ? (
            <span className="text-muted-foreground/80">
              {" "}
              · {tools.length} bước
            </span>
          ) : null}
        </span>
        <Caret className="size-3.5 shrink-0 text-muted-foreground" />
      </button>

      {open && (
        <ol className="flex flex-col gap-1.5 border-l border-border pl-3.5 text-xs">
          {tools.map((tc, idx) => {
            const copy = describeToolStep(tc)
            return (
              <li
                key={`${tc.name}-${idx}`}
                className="flex min-w-0 items-center gap-1.5 text-foreground/85"
              >
                <StepIcon name={tc.name} />
                <span className="min-w-0 truncate">
                  {copy.verb}
                  {copy.object && (
                    <span className="text-muted-foreground">
                      {" "}
                      {copy.object}
                    </span>
                  )}
                </span>
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}
