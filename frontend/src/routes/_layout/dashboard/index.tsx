import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Navigate } from "@tanstack/react-router"

import { getModel, getQueue } from "@/api/ekyc"

export const Route = createFileRoute("/_layout/dashboard/")({
  component: Overview,
})

function pct(n: number, digits = 1) {
  return `${(n * 100).toLocaleString("vi-VN", { maximumFractionDigits: digits })}%`
}

function Overview() {
  const queue = useQuery({ queryKey: ["queue"], queryFn: getQueue })
  const model = useQuery({ queryKey: ["model"], queryFn: getModel })
  const all = (queue.data ?? []).filter((q) => q.kind === "kyc")
  const open = all.filter((q) => q.status === "open")

  // Open the first waiting case at once, as a mail client opens the top message.
  const first = open[0]
  if (first)
    return (
      <Navigate to="/dashboard/$caseId" params={{ caseId: first.id }} replace />
    )
  if (queue.isPending) return null

  return (
    <div className="flex min-h-[60svh] flex-col justify-between gap-10">
      <div className="flex flex-col gap-1">
        <p className="text-lg font-medium">Đã xử lý hết</p>
        <p className="text-sm text-muted-foreground tabular-nums">
          {all.length.toLocaleString("vi-VN")} hồ sơ đã có quyết định
        </p>
      </div>
      {model.data && (
        <p className="border-t pt-4 text-xs text-muted-foreground">
          Mô hình {model.data.name} {model.data.version} · ngưỡng cảnh báo{" "}
          {model.data.threshold.toFixed(2)} · bắt được {pct(model.data.recall)}{" "}
          ca rửa tiền · báo nhầm {pct(model.data.false_alarm_rate)} tài khoản
          sạch
        </p>
      )}
    </div>
  )
}
