import { useState } from "react"
import type { AlertAction } from "@/api/types"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { Textarea } from "@/components/ui/textarea"
import { dateTime } from "@/lib/format"
import { cn } from "@/lib/utils"

export interface DecisionOption<A extends string> {
  action: A
  label: string
  hint: string
  /** Irreversible for the customer: destructive red, and a reason is required. */
  destructive?: boolean
  needsReason?: boolean
}

/** An alert's three answers, for one alert or a whole cluster. */
export const ALERT_OPTIONS: DecisionOption<AlertAction>[] = [
  { action: "dismiss", label: "Bỏ qua", hint: "Giao dịch bình thường" },
  {
    action: "watch",
    label: "Theo dõi",
    hint: "Chưa chắc, xem tiếp",
    needsReason: true,
  },
  {
    action: "lock",
    label: "Khoá tài khoản",
    hint: "Khách không giao dịch được",
    destructive: true,
  },
]

/** Wireframes rev-01 / rev-02: pick one, say why, record it. A person decides, always. */
export function DecisionForm<A extends string>({
  options,
  pending,
  onSubmit,
}: {
  options: DecisionOption<A>[]
  pending: boolean
  onSubmit: (action: A, reason: string | null) => void
}) {
  const [action, setAction] = useState<A | null>(null)
  const [reason, setReason] = useState("")
  const chosen = options.find((o) => o.action === action)
  const needsReason = !!chosen && (chosen.needsReason || chosen.destructive)
  const ready = !!chosen && (!needsReason || reason.trim().length > 0)

  return (
    <form
      className="flex flex-col gap-3.5"
      onSubmit={(e) => {
        e.preventDefault()
        if (ready && action) onSubmit(action, reason.trim() || null)
      }}
    >
      <div className="flex flex-col gap-1.5">
        {options.map((o) => {
          const on = action === o.action
          return (
            <button
              key={o.action}
              type="button"
              onClick={() => setAction(o.action)}
              aria-pressed={on}
              className={cn(
                "flex items-center gap-3 rounded-md border px-3 py-2 text-left transition-colors",
                on
                  ? o.destructive
                    ? "border-destructive bg-accent ring-1 ring-destructive"
                    : "border-foreground bg-accent ring-1 ring-foreground"
                  : "hover:bg-accent",
              )}
            >
              <span
                aria-hidden
                className={cn(
                  "flex size-4 shrink-0 items-center justify-center rounded-full border",
                  on &&
                    (o.destructive
                      ? "border-destructive"
                      : "border-foreground"),
                )}
              >
                {on && (
                  <span
                    className={cn(
                      "size-2 rounded-full",
                      o.destructive ? "bg-destructive" : "bg-foreground",
                    )}
                  />
                )}
              </span>
              <span className="flex min-w-0 flex-col">
                <span
                  className={cn(
                    "text-sm font-medium",
                    o.destructive && "text-outcome-red-fg",
                  )}
                >
                  {o.label}
                </span>
                <span className="text-xs text-muted-foreground">{o.hint}</span>
              </span>
            </button>
          )
        })}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="reason" className="text-xs text-muted-foreground">
          Lý do{needsReason ? "" : " (không bắt buộc)"}
        </Label>
        <Textarea
          id="reason"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>
      <LoadingButton
        type="submit"
        className="w-full"
        variant={chosen?.destructive ? "destructive" : "default"}
        disabled={!ready}
        loading={pending}
      >
        Ghi quyết định
      </LoadingButton>
    </form>
  )
}

export function DecisionRecord({
  label,
  reason,
  by,
  at,
}: {
  label: string
  reason: string | null
  by: string
  at: string
}) {
  return (
    <div className="flex flex-col gap-1 rounded-md border px-4 py-3 text-sm">
      <p>
        <span className="font-medium">{label}</span>
        <span className="text-muted-foreground">
          {" "}
          · {by ? `${by} · ` : ""}
          {dateTime(at)}
        </span>
      </p>
      {reason && <p className="text-muted-foreground">{reason}</p>}
    </div>
  )
}
