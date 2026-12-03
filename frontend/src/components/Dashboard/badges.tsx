import type { CheckStatus, Outcome } from "@/api/types"
import { cn } from "@/lib/utils"

const OUTCOME: Record<Outcome, { label: string; dot: string; pill: string }> = {
  GREEN: {
    label: "Xanh",
    dot: "bg-outcome-green",
    pill: "bg-outcome-green-bg text-outcome-green-fg",
  },
  AMBER: {
    label: "Vàng",
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  RED: {
    label: "Đỏ",
    dot: "bg-outcome-red",
    pill: "bg-outcome-red-bg text-outcome-red-fg",
  },
}

/** The policy outcome: dot + word on a soft tinted pill. Never colour alone. */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const o = OUTCOME[outcome]
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        o.pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", o.dot)} />
      {o.label}
    </span>
  )
}

const STATUS: Record<
  CheckStatus,
  { label: string; dot: string; pill: string }
> = {
  pass: {
    label: "Đạt",
    dot: "bg-outcome-green",
    pill: "bg-outcome-green-bg text-outcome-green-fg",
  },
  grey: {
    label: "Vùng xám",
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  fail: {
    label: "Không đạt",
    dot: "bg-outcome-red",
    pill: "bg-outcome-red-bg text-outcome-red-fg",
  },
  hard_fail: {
    label: "Chặn",
    dot: "bg-destructive-foreground",
    pill: "bg-destructive text-destructive-foreground",
  },
  error: {
    label: "Lỗi",
    dot: "bg-muted-foreground",
    pill: "bg-muted text-muted-foreground line-through",
  },
}

/** A check's status as a dot + word pill. */
export function StatusBadge({ status }: { status: CheckStatus }) {
  const s = STATUS[status]
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        s.pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", s.dot)} />
      {s.label}
    </span>
  )
}

export function MockDataBadge() {
  return (
    <span className="inline-flex items-center rounded-full border border-dashed border-border bg-card px-2.5 py-0.5 text-xs text-muted-foreground">
      Dữ liệu mẫu
    </span>
  )
}
