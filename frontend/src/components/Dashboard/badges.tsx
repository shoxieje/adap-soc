import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { CheckStatus, Outcome } from "@/mocks/ekyc"

const OUTCOME_STYLE: Record<Outcome, string> = {
  GREEN: "bg-emerald-600 text-white",
  AMBER: "bg-amber-500 text-black",
  RED: "bg-red-600 text-white",
}

const STATUS_STYLE: Record<CheckStatus, string> = {
  pass: "border-emerald-600/40 text-emerald-700 dark:text-emerald-400",
  grey: "border-amber-500/50 text-amber-700 dark:text-amber-400",
  fail: "border-red-600/50 text-red-700 dark:text-red-400",
  hard_fail: "bg-red-600 text-white",
  error: "border-border text-muted-foreground",
}

export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  return <Badge className={OUTCOME_STYLE[outcome]}>{outcome}</Badge>
}

export function StatusBadge({ status }: { status: CheckStatus }) {
  return (
    <Badge variant="outline" className={cn(STATUS_STYLE[status])}>
      {status}
    </Badge>
  )
}

export function MockDataBadge() {
  return (
    <Badge variant="outline" className="border-dashed text-muted-foreground">
      Mock data
    </Badge>
  )
}
