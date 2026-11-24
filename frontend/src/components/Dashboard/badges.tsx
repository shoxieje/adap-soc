import type { Decision } from "@/client"
import { cn } from "@/lib/utils"

type Outcome = Decision["outcome"]

const OUTCOME: Record<Outcome, { label: string; dot: string }> = {
  GREEN: { label: "Green", dot: "bg-outcome-green" },
  AMBER: { label: "Amber", dot: "bg-outcome-amber" },
  RED: { label: "Red", dot: "bg-outcome-red" },
}

/** The policy outcome: the only coloured thing in the interface, as a dot beside the word. */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const o = OUTCOME[outcome]
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      <span aria-hidden className={cn("size-2 rounded-full", o.dot)} />
      {o.label}
    </span>
  )
}
