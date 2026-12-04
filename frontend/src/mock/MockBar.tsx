import { FlaskConical, X } from "lucide-react"
import { useState } from "react"

import type { Outcome } from "@/api/types"
import { Button } from "@/components/ui/button"
import { APP } from "@/lib/role"
import { cn } from "@/lib/utils"
import { mutate, plantLaunderers, reset, simulate, world } from "./world"

/**
 * Mock mode only: the demo team's controls, folded into a corner of either app. Switch app,
 * set what the next application's checks return, and move the transaction world forward.
 */
export function MockBar() {
  const [open, setOpen] = useState(false)
  const [, bump] = useState(0)
  const s = world()
  const run = (fn: () => void) => {
    fn()
    bump((n) => n + 1)
  }
  const switchTo = (app: "applicant" | "staff") => {
    sessionStorage.setItem("mock-app", app)
    if (app === "staff")
      localStorage.setItem("access_token:staff", "mock:u-reviewer")
    else localStorage.removeItem("access_token:applicant")
    window.location.href = "/"
  }

  if (!open)
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed bottom-20 left-3 z-40 phone-frame:bottom-3 flex items-center gap-1.5 rounded-md border border-dashed bg-background/95 px-2 py-1 text-xs text-muted-foreground shadow-sm backdrop-blur hover:text-foreground"
      >
        <FlaskConical className="size-3.5" /> Dữ liệu mẫu
      </button>
    )

  const seg = <T extends string>(
    value: T,
    options: [T, string][],
    on: (v: T) => void,
  ) => (
    <div className="flex flex-wrap gap-1">
      {options.map(([v, label]) => (
        <button
          key={v}
          type="button"
          onClick={() => on(v)}
          className={cn(
            "rounded-md border px-2 py-1 text-xs",
            v === value
              ? "border-foreground bg-foreground text-background"
              : "hover:bg-accent",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  )
  const open_alerts = s.alerts.filter((a) => a.status === "open").length

  return (
    <div className="fixed bottom-20 left-3 z-40 phone-frame:bottom-3 flex w-72 flex-col gap-4 rounded-md border bg-background p-4 text-sm shadow-lg">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-medium">
          <FlaskConical className="size-4" /> Dữ liệu mẫu
        </span>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Đóng"
          onClick={() => setOpen(false)}
        >
          <X />
        </Button>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-muted-foreground">Xem như</span>
        {seg(
          APP,
          [
            ["applicant", "Khách hàng"],
            ["staff", "Thẩm định viên"],
          ],
          switchTo,
        )}
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-muted-foreground">
          Kết quả hồ sơ tiếp theo
        </span>
        {seg(
          s.settings.nextOutcome,
          [
            ["auto", "Ngẫu nhiên"],
            ["GREEN", "GREEN"],
            ["AMBER", "AMBER"],
            ["RED", "RED"],
          ],
          (v) =>
            run(() =>
              mutate((x) => {
                x.settings.nextOutcome = v as "auto" | Outcome
              }),
            ),
        )}
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs text-muted-foreground">
          Giao dịch · {s.txns.length.toLocaleString("vi-VN")} giao dịch,{" "}
          {open_alerts} cảnh báo mở
        </span>
        <div className="flex flex-wrap gap-1">
          {[1, 6, 24].map((h) => (
            <Button
              key={h}
              variant="outline"
              size="xs"
              onClick={() => run(() => mutate((x) => simulate(x, h)))}
            >
              +{h} giờ
            </Button>
          ))}
          <Button
            variant="outline"
            size="xs"
            onClick={() => run(() => mutate((x) => plantLaunderers(x, 0.1)))}
          >
            Chọn ngẫu nhiên tài khoản rửa tiền
          </Button>
        </div>
      </div>
      <Button
        variant="ghost"
        size="xs"
        className="self-start text-muted-foreground"
        onClick={() => run(reset)}
      >
        Xoá và tạo lại dữ liệu mẫu
      </Button>
    </div>
  )
}
