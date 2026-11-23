import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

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
  const open = (queue.data ?? []).filter((q) => q.status === "open")

  return (
    <div className="flex min-h-[60svh] flex-col justify-between gap-10">
      <div className="flex flex-col gap-8">
        <dl className="flex flex-wrap gap-x-12 gap-y-4">
          {[
            [
              "Hồ sơ mở tài khoản chờ duyệt",
              open.filter((q) => q.kind === "kyc").length,
            ],
            [
              "Cảnh báo rửa tiền chờ xử lý",
              open.filter((q) => q.kind === "aml").length,
            ],
          ].map(([term, value]) => (
            <div key={term} className="flex flex-col gap-0.5">
              <dt className="text-xs text-muted-foreground">{term}</dt>
              <dd className="text-3xl font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="text-sm text-muted-foreground">
          Chọn một hồ sơ ở bên trái.
        </p>
      </div>
      {model.data && (
        <p className="border-t pt-4 text-xs text-muted-foreground">
          Mô hình {model.data.name} {model.data.version} · ngưỡng cảnh báo{" "}
          {model.data.threshold.toFixed(3)} · bắt được {pct(model.data.recall)}{" "}
          ca rửa tiền · báo nhầm {pct(model.data.false_alarm_rate)} tài khoản
          sạch
        </p>
      )}
    </div>
  )
}
