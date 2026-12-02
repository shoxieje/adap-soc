import { ChevronDown, ChevronRight } from "lucide-react"
import { useEffect, useState } from "react"

import type { ChatToolCall } from "@/client"
import { RefText } from "@/components/References/RefText"
import type { References } from "@/components/References/references"
import { cn } from "@/lib/utils"
import {
  describeToolStep,
  formatDuration,
  type ToolStatusMeta,
} from "./copilotState"

function StatusDot({ tone }: { tone: ToolStatusMeta["tone"] }) {
  if (tone === "error") {
    return (
      <span
        aria-hidden="true"
        className="block size-1.5 shrink-0 rounded-full bg-outcome-red"
      />
    )
  }
  if (tone === "empty" || tone === "not_found") {
    return (
      <span
        aria-hidden="true"
        className="block size-1.5 shrink-0 rounded-full bg-outcome-amber"
      />
    )
  }
  return (
    <span
      aria-hidden="true"
      className="block size-1.5 shrink-0 rounded-full bg-muted-foreground/50"
    />
  )
}

function ElapsedSeconds({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(tick)
  }, [])

  const seconds = Math.max(0, Math.floor((now - since) / 1000))
  return (
    <span aria-live="off" className="tabular-nums">
      {seconds} giây
    </span>
  )
}

/**
 * Quiet work line for the reviewer copilot:
 * - While waiting: honest "Đang xử lý… N giây" (no invented stages, no spinner).
 * - Once answered: real steps from `tools_called` with Vietnamese label, args summary,
 *   status, and latency.
 */
export function CopilotWorkLine({
  tools = [],
  pendingSince,
  refs,
}: {
  tools?: ChatToolCall[]
  pendingSince?: number | null
  refs?: References
}) {
  const [open, setOpen] = useState(false)

  if (pendingSince !== null && pendingSince !== undefined) {
    return (
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <span>Đang xử lý…</span>
        <ElapsedSeconds since={pendingSince} />
      </div>
    )
  }

  if (tools.length === 0) return null

  const steps = tools.map(describeToolStep)
  const totalMs = steps.reduce((sum, s) => sum + s.latencyMs, 0)
  const first = steps[0]
  const issueStep = steps.find((s) => s.status.tone !== "ok")
  const Caret = open ? ChevronDown : ChevronRight

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="inline-flex max-w-full items-center gap-1.5 self-start rounded-md py-0.5 text-left text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <StatusDot tone={issueStep?.status.tone ?? "ok"} />
          <span className="truncate">
            {steps.length === 1 ? (
              <>
                <span className="text-foreground/85">{first.label}</span>
                {first.status.tone !== "ok" && (
                  <span> · {first.status.label}</span>
                )}
              </>
            ) : (
              <>
                <span className="text-foreground/85">
                  Đã tra cứu {steps.length} bước
                </span>
                {issueStep && (
                  <span> · có mục {issueStep.status.label.toLowerCase()}</span>
                )}
              </>
            )}
          </span>
          <span className="shrink-0 tabular-nums text-muted-foreground/80">
            · {formatDuration(totalMs)}
          </span>
          <Caret
            aria-hidden="true"
            className="size-3.5 shrink-0 text-muted-foreground"
          />
        </button>
        {!open && steps.length === 1 && first.target && (
          <RefText text={first.target} refs={refs} />
        )}
      </div>

      {open && (
        <ol className="flex flex-col gap-1.5 border-l border-border pl-3.5 text-xs">
          {steps.map((step, idx) => (
            <li
              key={`${tools[idx]?.name ?? "step"}-${idx}`}
              className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-0.5"
            >
              <StatusDot tone={step.status.tone} />
              <span className="min-w-0 break-words">
                <span className="font-medium text-foreground">
                  {step.label}
                </span>
                {step.target && (
                  <span className="text-muted-foreground">
                    {" "}
                    · <RefText text={step.target} refs={refs} />
                  </span>
                )}
              </span>
              <span className="flex shrink-0 items-center gap-1.5 pl-2 tabular-nums text-muted-foreground">
                <span
                  className={cn(
                    step.status.tone === "error" && "text-outcome-red",
                    (step.status.tone === "empty" ||
                      step.status.tone === "not_found") &&
                      "text-foreground",
                  )}
                >
                  {step.status.label}
                </span>
                <span>·</span>
                <span>{step.duration}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
