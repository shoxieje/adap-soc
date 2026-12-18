import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { Check } from "lucide-react"
import { type ReactNode, useEffect, useState } from "react"

import { findPayee, transfer } from "@/api/ekyc"
import type { MyTransaction } from "@/api/types"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { accountNumber, dateTime, vnd } from "@/lib/format"
import { localizedRecord, tx, useI18n } from "@/lib/i18n"
import { getInitials } from "@/utils"
import { Sheet } from "./Sheet"
import {
  canSubmitAmount,
  isSelfAccount,
  MAX_ACCOUNT_INPUT_LENGTH,
  MAX_NOTE_LENGTH,
  MIN_ACCOUNT_DIGITS,
  normalizeAccountDigits,
  PAYEE_DEBOUNCE_MS,
  parseTransferAmount,
} from "./transferValidation"

const ERRORS: Record<string, string> = localizedRecord({
  ACCOUNT_LOCKED: [
    "Your account is temporarily locked.",
    "Tài khoản đang tạm khoá.",
  ],
  PAYEE_NOT_FOUND: [
    "We couldn't find this account number.",
    "Không tìm thấy số tài khoản này.",
  ],
  INSUFFICIENT_FUNDS: ["Insufficient balance.", "Số dư không đủ."],
  SELF_TRANSFER: [
    "You can't transfer to your own account.",
    "Không thể chuyển tiền cho chính tài khoản của bạn.",
  ],
  INVALID_AMOUNT: [
    "Please enter a valid transfer amount.",
    "Số tiền chuyển không hợp lệ.",
  ],
})

function errorText(e: unknown) {
  const detail = e instanceof AxiosError ? e.response?.data?.detail : null
  const code = typeof detail === "object" && detail ? detail.code : null
  return (
    (code && ERRORS[code]) ||
    tx(
      "Transfer couldn't be completed. Please try again later.",
      "Chưa chuyển được. Thử lại sau.",
    )
  )
}

type Step = "to" | "amount" | "confirm"
const BACK: Record<Step, Step | null> = {
  to: null,
  amount: "to",
  confirm: "amount",
}

/**
 * Transfer, as a phone bank does it: the payee's account (their name shows as it is found),
 * the amount and a note, a check of all three, then the receipt. One send per confirm
 * (`transfer` goes through sendOnce).
 */
export function TransferFlow({
  balance,
  from,
  onClose,
}: {
  balance: number
  from: string
  onClose: () => void
}) {
  const { intlLocale, t, tx: tr } = useI18n()
  const queryClient = useQueryClient()
  const [step, setStep] = useState<Step>("to")
  const [to, setTo] = useState("")
  const [amount, setAmount] = useState("")
  const [note, setNote] = useState("")
  const digits = normalizeAccountDigits(to)
  const selfTransfer = isSelfAccount(digits, from)
  const [debouncedDigits, setDebouncedDigits] = useState("")

  useEffect(() => {
    if (selfTransfer || digits.length < MIN_ACCOUNT_DIGITS) {
      setDebouncedDigits("")
      return
    }
    const timer = setTimeout(
      () => setDebouncedDigits(digits),
      PAYEE_DEBOUNCE_MS,
    )
    return () => clearTimeout(timer)
  }, [digits, selfTransfer])

  const parsedAmount = parseTransferAmount(amount)
  const value = parsedAmount.value
  const amountValid = canSubmitAmount(parsedAmount, balance)

  const payee = useQuery({
    queryKey: ["payee", debouncedDigits],
    queryFn: () => findPayee(debouncedDigits),
    enabled: !selfTransfer && debouncedDigits.length >= MIN_ACCOUNT_DIGITS,
  })

  const send = useMutation({
    mutationFn: () =>
      transfer({
        to: digits,
        amount: value,
        note: note.trim().slice(0, MAX_NOTE_LENGTH),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["myAccount"] })
      queryClient.invalidateQueries({ queryKey: ["myTransactions"] })
    },
  })

  if (send.data)
    return <Receipt t={send.data} payee={digits} onClose={onClose} />

  const back = () => {
    const prev = BACK[step]
    if (send.isPending) return
    send.reset()
    if (prev) setStep(prev)
    else onClose()
  }
  const waitingDebounce =
    !selfTransfer &&
    digits.length >= MIN_ACCOUNT_DIGITS &&
    debouncedDigits !== digits
  const holder =
    !selfTransfer && !waitingDebounce ? payee.data?.holder : undefined

  if (step === "to")
    return (
      <Sheet
        variant="page"
        title={tr("Transfer", "Chuyển tiền")}
        onBack={back}
        footer={
          <Button
            size="lg"
            disabled={!holder}
            onClick={() => setStep("amount")}
          >
            {t("common.continue")}
          </Button>
        }
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (holder) setStep("amount")
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor="to">
              {tr("Recipient account number", "Số tài khoản người nhận")}
            </Label>
            <Input
              id="to"
              inputMode="numeric"
              autoComplete="off"
              maxLength={MAX_ACCOUNT_INPUT_LENGTH}
              placeholder="1234 567 890"
              className="h-11 text-base"
              value={to}
              onChange={(e) => setTo(e.target.value)}
            />
          </div>
          {selfTransfer ? (
            <p className="text-sm text-destructive">
              {tr(
                "You can't transfer to your own account.",
                "Không thể chuyển tiền cho chính tài khoản của bạn.",
              )}
            </p>
          ) : (
            digits.length >= MIN_ACCOUNT_DIGITS &&
            (waitingDebounce || payee.isFetching ? (
              <p className="text-sm text-muted-foreground">
                {tr("Looking up account…", "Đang tìm…")}
              </p>
            ) : holder ? (
              <Payee holder={holder} number={digits} />
            ) : (
              <p className="text-sm text-destructive">
                {tr(
                  "We couldn't find this account number.",
                  "Không tìm thấy số tài khoản này.",
                )}
              </p>
            ))
          )}
        </form>
      </Sheet>
    )

  if (step === "amount" && holder)
    return (
      <Sheet
        variant="page"
        title={tr("Transfer", "Chuyển tiền")}
        onBack={back}
        footer={
          <Button
            size="lg"
            disabled={!amountValid}
            onClick={() => setStep("confirm")}
          >
            {t("common.continue")}
          </Button>
        }
      >
        <form
          className="flex flex-col gap-6"
          onSubmit={(e) => {
            e.preventDefault()
            if (amountValid) setStep("confirm")
          }}
        >
          <Payee holder={holder} number={digits} />
          <div className="grid gap-1.5">
            <Label htmlFor="amount">{tr("Amount", "Số tiền")}</Label>
            <div className="flex items-baseline gap-2 border-b pb-1 focus-within:border-primary">
              <input
                id="amount"
                inputMode="numeric"
                autoComplete="off"
                placeholder="0"
                size={1}
                className="w-full min-w-0 flex-1 bg-transparent text-3xl font-semibold tabular-nums outline-none placeholder:text-muted-foreground/50"
                value={
                  parsedAmount.overflow
                    ? parsedAmount.digits
                    : value
                      ? value.toLocaleString(intlLocale)
                      : ""
                }
                onChange={(e) => setAmount(e.target.value)}
              />
              <span className="shrink-0 text-muted-foreground">VND</span>
            </div>
            {parsedAmount.overflow ? (
              <p className="text-sm text-destructive">
                {tr(
                  "Amount exceeds the maximum limit.",
                  "Số tiền vượt quá giới hạn cho phép.",
                )}
              </p>
            ) : value > balance ? (
              <p className="text-sm text-destructive">
                {tr("Insufficient balance.", "Số dư không đủ.")}
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">
                {tr("Available balance", "Số dư")}{" "}
                <span className="tabular-nums">{vnd(balance)}</span>
              </p>
            )}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="note">{tr("Note", "Nội dung")}</Label>
            <Input
              id="note"
              className="h-11 text-base"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={MAX_NOTE_LENGTH}
            />
          </div>
        </form>
      </Sheet>
    )

  return (
    <Sheet
      variant="page"
      title={t("common.confirm")}
      onBack={back}
      footer={
        <>
          {send.isError && (
            <p role="alert" className="text-center text-sm text-destructive">
              {errorText(send.error)}
            </p>
          )}
          <LoadingButton
            size="lg"
            loading={send.isPending}
            onClick={() => {
              if (!send.isPending) send.mutate()
            }}
          >
            {tr(`Send ${vnd(value)}`, `Chuyển ${vnd(value)}`)}
          </LoadingButton>
        </>
      }
    >
      <div className="flex flex-col items-center gap-1 py-6">
        <span className="text-sm text-muted-foreground">
          {tr("Amount", "Số tiền")}
        </span>
        <span className="text-3xl font-semibold tabular-nums">
          {vnd(value)}
        </span>
      </div>
      <Facts>
        <Fact label={tr("Recipient", "Người nhận")}>{holder}</Fact>
        <Fact label={tr("Account number", "Số tài khoản")}>
          {accountNumber(digits)}
        </Fact>
        <Fact label={tr("From account", "Từ tài khoản")}>
          {accountNumber(from)}
        </Fact>
        {note.trim() && (
          <Fact label={tr("Note", "Nội dung")}>{note.trim()}</Fact>
        )}
      </Facts>
    </Sheet>
  )
}

function Receipt({
  t,
  payee,
  onClose,
}: {
  t: MyTransaction
  payee: string
  onClose: () => void
}) {
  const { tx: tr } = useI18n()
  return (
    <Sheet
      variant="page"
      title={tr("Transfer receipt", "Kết quả")}
      onBack={onClose}
      footer={
        <Button size="lg" onClick={onClose}>
          {tr("Back to home", "Về trang chủ")}
        </Button>
      }
    >
      <div className="flex flex-col items-center gap-3 py-8 text-center">
        <span className="flex size-14 items-center justify-center rounded-full bg-outcome-green-bg text-outcome-green">
          <Check className="size-7" strokeWidth={2.5} />
        </span>
        <h3 className="text-lg font-medium">
          {tr("Transfer successful", "Chuyển tiền thành công")}
        </h3>
        <span className="text-3xl font-semibold tabular-nums">
          {vnd(t.amount)}
        </span>
      </div>
      <Facts>
        <Fact label={tr("Recipient", "Người nhận")}>{t.counterparty}</Fact>
        <Fact label={tr("Account number", "Số tài khoản")}>
          {accountNumber(payee)}
        </Fact>
        {t.note && <Fact label={tr("Note", "Nội dung")}>{t.note}</Fact>}
        <Fact label={tr("Date & time", "Thời gian")}>{dateTime(t.at)}</Fact>
        <Fact label={tr("Reference ID", "Mã giao dịch")}>{t.id}</Fact>
      </Facts>
    </Sheet>
  )
}

function Payee({ holder, number }: { holder: string; number: string }) {
  return (
    <div className="flex items-center gap-3 rounded-lg bg-secondary px-4 py-3">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-background text-sm font-medium">
        {getInitials(holder)}
      </span>
      <span className="flex min-w-0 flex-col">
        <span className="truncate font-medium">{holder}</span>
        <span className="text-sm text-muted-foreground tabular-nums">
          {accountNumber(number)}
        </span>
      </span>
    </div>
  )
}

function Facts({ children }: { children: ReactNode }) {
  return <dl className="flex flex-col divide-y border-y">{children}</dl>
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-3 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium break-words">{children}</dd>
    </div>
  )
}
