import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { useState } from "react"
import { toast } from "sonner"

import { findPayee, transfer } from "@/api/ekyc"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { vnd } from "@/lib/format"

const ERRORS: Record<string, string> = {
  ACCOUNT_LOCKED: "Tài khoản đang tạm khoá.",
  PAYEE_NOT_FOUND: "Không tìm thấy số tài khoản này.",
  INSUFFICIENT_FUNDS: "Số dư không đủ.",
}

function errorText(e: unknown) {
  const detail = e instanceof AxiosError ? e.response?.data?.detail : null
  const code = typeof detail === "object" && detail ? detail.code : null
  return (code && ERRORS[code]) || "Chưa chuyển được. Thử lại sau."
}

export function TransferDialog({
  balance,
  disabled,
}: {
  balance: number
  disabled: boolean
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [to, setTo] = useState("")
  const [amount, setAmount] = useState("")
  const [note, setNote] = useState("")
  const digits = to.replace(/\D/g, "")
  const value = Number(amount.replace(/\D/g, "")) || 0

  const payee = useQuery({
    queryKey: ["payee", digits],
    queryFn: () => findPayee(digits),
    enabled: digits.length >= 10,
  })

  const send = useMutation({
    mutationFn: () =>
      transfer({ to: digits, amount: value, note: note.trim() }),
    onSuccess: () => {
      toast.success(`Đã chuyển ${vnd(value)} cho ${payee.data?.holder}`)
      queryClient.invalidateQueries({ queryKey: ["myAccount"] })
      queryClient.invalidateQueries({ queryKey: ["myTransactions"] })
      setOpen(false)
      setTo("")
      setAmount("")
      setNote("")
    },
    onError: (e) => toast.error(errorText(e)),
  })

  const ready = !!payee.data && value > 0 && value <= balance

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="lg" disabled={disabled}>
          Chuyển tiền
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Chuyển tiền</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (ready) send.mutate()
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor="to">Số tài khoản</Label>
            <Input
              id="to"
              inputMode="numeric"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              autoComplete="off"
            />
            <p className="min-h-5 text-sm text-muted-foreground">
              {digits.length >= 10 &&
                (payee.isFetching ? (
                  "Đang tìm…"
                ) : payee.data ? (
                  <span className="font-medium text-foreground">
                    {payee.data.holder}
                  </span>
                ) : (
                  "Không tìm thấy"
                ))}
            </p>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="amount">Số tiền</Label>
            <Input
              id="amount"
              inputMode="numeric"
              value={value ? value.toLocaleString("vi-VN") : ""}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="0"
            />
            {value > balance && (
              <p className="text-sm text-destructive">Số dư không đủ.</p>
            )}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="note">Nội dung</Label>
            <Input
              id="note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={80}
            />
          </div>
          <LoadingButton
            type="submit"
            disabled={!ready}
            loading={send.isPending}
          >
            Chuyển {value > 0 ? vnd(value) : ""}
          </LoadingButton>
        </form>
      </DialogContent>
    </Dialog>
  )
}
