import { RadioGroup } from "radix-ui"
import { type ReactNode, useId, useState } from "react"
import type { AlertAction } from "@/api/types"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { Textarea } from "@/components/ui/textarea"
import { dateTime } from "@/lib/format"
import { t, tx, useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** The API stores the reason as the decision's reason code (`DecisionIn.reason_code`, at most
 * 64 characters). */
const REASON_MAX = 64

export interface DecisionOption<A extends string> {
  action: A
  label: string
  hint: string
  /** Irreversible for the customer: Crimson-800, a reason is required, and the decision is
   * recorded only after a confirmation that asks `question` and states `consequence`. */
  destructive?: { question: string; consequence: string }
  needsReason?: boolean
  /** One-click reasons (FR-10): a click fills the reason field, which stays editable. */
  presets?: string[]
}

/** An alert's three answers, for one alert or a whole cluster. */
export const ALERT_OPTIONS: DecisionOption<AlertAction>[] = [
  {
    action: "dismiss",
    get label() {
      return t("action.dismiss")
    },
    get hint() {
      return tx("Normal transaction activity", "Giao dịch bình thường")
    },
    get presets() {
      return [
        tx(
          "Activity matches normal customer behavior",
          "Giao dịch phù hợp hoạt động thường ngày",
        ),
      ]
    },
  },
  {
    action: "watch",
    get label() {
      return t("action.watch")
    },
    get hint() {
      return tx("Uncertain — keep monitoring", "Chưa chắc, xem tiếp")
    },
    needsReason: true,
    get presets() {
      return [
        tx(
          "Monitor transactions over the next few days",
          "Cần xem thêm giao dịch các ngày tới",
        ),
        tx("Source of funds unclear", "Chưa rõ nguồn tiền"),
      ]
    },
  },
  {
    action: "lock",
    get label() {
      return t("action.lock")
    },
    get hint() {
      return tx("Customer cannot transact", "Khách không giao dịch được")
    },
    get destructive() {
      return {
        question: tx("Lock this account?", "Khoá tài khoản này?"),
        consequence: tx(
          "The account holder will no longer be able to send or receive money. Once recorded, this decision cannot be edited.",
          "Chủ tài khoản không chuyển hay nhận tiền được nữa. Quyết định đã ghi thì không sửa được.",
        ),
      }
    },
    get presets() {
      return [
        tx("Clear signs of money laundering", "Dấu hiệu rửa tiền rõ ràng"),
      ]
    },
  },
]

/** The options with the case's own reasons first (e.g. its flags), at most four per action. */
export function withPresets<A extends string>(
  options: DecisionOption<A>[],
  own: Partial<Record<A, string[]>>,
): DecisionOption<A>[] {
  return options.map((o) => ({
    ...o,
    presets: [...new Set([...(own[o.action] ?? []), ...(o.presets ?? [])])]
      .map((p) => p.slice(0, REASON_MAX))
      .slice(0, 4),
  }))
}

/** Wireframes rev-01 / rev-02: pick one, say why, record it. A person decides, always. */
export function DecisionForm<A extends string>({
  options,
  pending,
  onSubmit,
  confirmDetail,
}: {
  options: DecisionOption<A>[]
  pending: boolean
  onSubmit: (action: A, reason: string | null) => void
  /** Shown in the confirmation under the consequence, e.g. the accounts a lock reaches. */
  confirmDetail?: ReactNode
}) {
  const { t: tr, tx: trInline } = useI18n()
  const id = useId()
  const [action, setAction] = useState<A | null>(null)
  const [reason, setReason] = useState("")
  const [confirming, setConfirming] = useState(false)
  const chosen = options.find((o) => o.action === action)
  const needsReason = !!chosen && (chosen.needsReason || chosen.destructive)
  const ready = !!chosen && (!needsReason || reason.trim().length > 0)
  const blocked = !chosen
    ? trInline("Select a decision", "Chọn một quyết định")
    : !ready
      ? trInline(
          "A reason is required to record this decision",
          "Cần lý do để ghi quyết định",
        )
      : null

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault()
        if (!ready || !action || pending) return
        if (chosen.destructive) setConfirming(true)
        else onSubmit(action, reason.trim() || null)
      }}
    >
      <RadioGroup.Root
        aria-label={trInline("Decision", "Quyết định")}
        value={action ?? ""}
        onValueChange={(v) => setAction(v as A)}
        className="flex flex-col gap-1.5"
      >
        {options.map((o) => {
          const on = action === o.action
          return (
            <RadioGroup.Item
              key={o.action}
              value={o.action}
              className={cn(
                "flex items-center gap-3 rounded-md border px-3 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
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
            </RadioGroup.Item>
          )
        })}
      </RadioGroup.Root>
      {chosen && (
        <div className="grid gap-1.5">
          <Label htmlFor={id} className="text-xs text-muted-foreground">
            {needsReason
              ? trInline("Reason", "Lý do")
              : trInline("Reason (optional)", "Lý do (không bắt buộc)")}
          </Label>
          {chosen.presets && chosen.presets.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {chosen.presets.map((p) => (
                <button
                  key={p}
                  type="button"
                  aria-pressed={reason === p}
                  onClick={() => setReason(p)}
                  className={cn(
                    "rounded-full border px-2.5 py-0.5 text-xs transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    reason === p && "border-foreground bg-accent",
                  )}
                >
                  {p}
                </button>
              ))}
            </div>
          )}
          <Textarea
            id={id}
            rows={2}
            maxLength={REASON_MAX}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
      )}
      <LoadingButton
        type="submit"
        className="w-full"
        variant={chosen?.destructive ? "destructive" : "default"}
        disabled={!ready}
        loading={pending}
        aria-describedby={blocked ? `${id}-blocked` : undefined}
      >
        {trInline("Record decision", "Ghi quyết định")}
      </LoadingButton>
      {blocked && (
        <p
          id={`${id}-blocked`}
          className="-mt-1 text-center text-xs text-muted-foreground"
        >
          {blocked}
        </p>
      )}
      {chosen?.destructive && (
        <AlertDialog open={confirming} onOpenChange={setConfirming}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{chosen.destructive.question}</AlertDialogTitle>
              <AlertDialogDescription>
                {chosen.destructive.consequence}
              </AlertDialogDescription>
            </AlertDialogHeader>
            {confirmDetail}
            <AlertDialogFooter>
              <AlertDialogCancel disabled={pending}>
                {tr("common.cancel")}
              </AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                disabled={pending}
                onClick={() => {
                  if (pending) return
                  onSubmit(chosen.action, reason.trim() || null)
                }}
              >
                {chosen.label}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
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
  useI18n()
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
