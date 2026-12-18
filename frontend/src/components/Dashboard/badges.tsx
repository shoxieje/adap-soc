import type { CheckStatus, Outcome } from "@/api/types"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

const OUTCOME_STYLE: Record<Outcome, { dot: string; pill: string }> = {
  GREEN: {
    dot: "bg-outcome-green",
    pill: "bg-outcome-green-bg text-outcome-green-fg",
  },
  AMBER: {
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  RED: {
    dot: "bg-outcome-red",
    pill: "bg-outcome-red-bg text-outcome-red-fg",
  },
}

/** The policy outcome: dot + word on a soft tinted pill. Never colour alone. */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const { t } = useI18n()
  const o = OUTCOME_STYLE[outcome]
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        o.pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", o.dot)} />
      {t(`outcome.${outcome}`)}
    </span>
  )
}

const STATUS_STYLE: Record<
  CheckStatus,
  { en: string; vi: string; dot: string; pill: string }
> = {
  pass: {
    en: "Passed",
    vi: "Đạt",
    dot: "bg-outcome-green",
    pill: "bg-outcome-green-bg text-outcome-green-fg",
  },
  grey: {
    en: "Needs review",
    vi: "Vùng xám",
    dot: "bg-outcome-amber",
    pill: "bg-outcome-amber-bg text-outcome-amber-fg",
  },
  fail: {
    en: "Failed",
    vi: "Không đạt",
    dot: "bg-outcome-red",
    pill: "bg-outcome-red-bg text-outcome-red-fg",
  },
  hard_fail: {
    en: "Blocked",
    vi: "Chặn",
    dot: "bg-destructive-foreground",
    pill: "bg-destructive text-destructive-foreground",
  },
  error: {
    en: "Error",
    vi: "Lỗi",
    dot: "bg-muted-foreground",
    pill: "bg-muted text-muted-foreground line-through",
  },
}

/** A check's status as a dot + word pill. */
export function StatusBadge({ status }: { status: CheckStatus }) {
  const { tx } = useI18n()
  const s = STATUS_STYLE[status]
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        s.pill,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", s.dot)} />
      {tx(s.en, s.vi)}
    </span>
  )
}
