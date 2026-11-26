import { Link } from "@tanstack/react-router"
import { ArrowRight, Check, Lock } from "lucide-react"
import { type ReactNode, useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import useAuth from "@/hooks/useAuth"
import { isAdmin } from "@/lib/role"
import { cn } from "@/lib/utils"

import aml from "./aml-r04.json"
import { DAYS, DayStrip, Legend } from "./DayStrip"

const NUM = new Intl.NumberFormat("vi-VN")
export const int = (n: number) => NUM.format(n)
export const dec = (n: number, digits = 1) =>
  n.toLocaleString("vi-VN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
export const pct = (n: number) => `${dec(n)}%`

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{label}</span>
    </div>
  )
}

function Ticks({ items }: { items: string[] }) {
  return (
    <ul className="flex flex-col gap-2 text-sm">
      {items.map((t) => (
        <li key={t} className="flex items-start gap-2">
          <Check className="mt-0.5 size-4 shrink-0 text-outcome-green" />
          {t}
        </li>
      ))}
    </ul>
  )
}

function DataStep() {
  const d = aml.data
  return (
    <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
      <Figure value={int(d.rows)} label="giao dịch" />
      <Figure
        value={`≈ ${int(d.accounts_approx / 1000)} nghìn`}
        label="tài khoản"
      />
      <Figure value={int(d.laundering)} label="giao dịch rửa tiền · 0,10%" />
      <Figure value={String(d.currencies)} label="loại tiền tệ" />
    </div>
  )
}

function CleanStep() {
  return (
    <Ticks
      items={[
        "Mỗi giao dịch có một mã cố định: số dòng trong tệp gốc",
        "Tài khoản ghi kèm ngân hàng, vì số tài khoản chỉ riêng trong một ngân hàng",
        "Tiền là số thập phân chính xác, không âm; số thực bị từ chối",
        "Nhãn rửa tiền không bao giờ đi cùng giao dịch",
        `Bỏ ${int(aml.data.tail_dropped)} dòng lẻ sau ngày 10/9`,
      ]}
    />
  )
}

function ClockStep() {
  const fx = aml.fx
  return (
    <div className="grid gap-8 md:grid-cols-2">
      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium">Một đồng hồ</h3>
        <div className="flex items-center gap-2 text-sm">
          <span className="rounded bg-muted px-2 py-1 tabular-nums">00:00</span>
          <span className="h-px flex-1 bg-foreground/30" />
          <span className="rounded bg-foreground px-2 py-1 text-background tabular-nums">
            24:00
          </span>
        </div>
        <p className="text-xs text-muted-foreground">
          Mỗi ngày chấm điểm một lần, khi ngày đóng
        </p>
      </div>
      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium">Một đơn vị tiền: USD</h3>
        <table className="text-sm tabular-nums">
          <tbody className="divide-y">
            {fx.rates.map(([name, rate]) => (
              <tr key={name}>
                <td className="py-1.5 text-muted-foreground">{name}</td>
                <td className="py-1.5 text-right">
                  {Number(rate).toLocaleString("vi-VN", {
                    maximumSignificantDigits: 6,
                  })}{" "}
                  / 1 USD
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-muted-foreground">
          Bảng tỷ giá fx_v1 cố định, lấy từ dữ liệu học ·{" "}
          {int(fx.cross_currency_rows_checked)} giao dịch đổi tiền khớp · tổng
          theo từng loại tiền giữ nguyên
        </p>
      </div>
    </div>
  )
}

const PART_LABEL = { train: "Học", val: "Kiểm định", test: "Kiểm tra" } as const

function SplitStep() {
  const max = Math.max(...DAYS.map((d) => d.rows))
  return (
    <div className="flex flex-col gap-4">
      <div className="grid h-32 grid-cols-10 items-end gap-1">
        {DAYS.map((d) => (
          <div key={d.n} className="flex h-full flex-col justify-end gap-1">
            <div
              className={cn(
                "rounded-t",
                d.part === "train"
                  ? "bg-foreground"
                  : d.part === "val"
                    ? "bg-outcome-green/70"
                    : "bg-muted bg-[repeating-linear-gradient(135deg,transparent_0_4px,var(--color-border)_4px_5px)]",
              )}
              style={{ height: `${(d.rows / max) * 100}%` }}
              title={`${int(d.rows)} giao dịch`}
            />
          </div>
        ))}
      </div>
      <DayStrip role={(n) => (n <= 6 ? "fit" : n <= 8 ? "val" : "sealed")} />
      <div className="grid gap-4 sm:grid-cols-3">
        {(["train", "val", "test"] as const).map((p) => {
          const part = aml.parts[p]
          return (
            <div key={p} className="flex flex-col gap-0.5 text-sm">
              <span className="flex items-center gap-1.5 font-medium">
                {p === "test" && <Lock className="size-3.5" />}
                {PART_LABEL[p]} ·{" "}
                {p === "train" ? "1–6/9" : p === "val" ? "7–8/9" : "9–10/9"}
              </span>
              <span className="tabular-nums text-muted-foreground">
                {int(part.rows)} giao dịch
                {"laundering" in part
                  ? ` · ${int(part.laundering)} rửa tiền`
                  : " · niêm phong"}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

const WINDOW_FEATURES = [
  "Số giao dịch gửi, nhận",
  "Số người gửi đến, nhận từ",
  "Số ngày có hoạt động",
  "Tổng tiền gửi, nhận",
  "Tiền vào rồi ra ngay",
  "Chi đột ngột sau nhiều ngày im",
]

function WindowStep() {
  const w = aml.window
  const [day, setDay] = useState(5)
  const pick = (n: number) => setDay(Math.min(8, Math.max(3, n)))
  return (
    <div className="flex flex-col gap-5">
      <DayStrip
        picked={day}
        onPick={pick}
        role={(n) =>
          n === day ? "target" : n >= day - 2 && n < day ? "window" : "idle"
        }
      />
      <Legend
        items={[
          ["target", `Ngày ${day}/9 được chấm`],
          ["window", "Hai ngày trước, cùng tài khoản"],
        ]}
      />
      <div className="flex flex-col gap-6">
        <ul className="grid grid-cols-1 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
          {WINDOW_FEATURES.map((f) => (
            <li key={f} className="flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-foreground/50" />
              {f}
            </li>
          ))}
        </ul>
        <div className="flex gap-6">
          <Figure
            value={`×${w.burst_ratio}`}
            label="chi đột ngột ở giao dịch rửa tiền"
          />
          <Figure
            value={`×${dec(w.pass_through_ratio)}`}
            label="tiền vào rồi ra"
          />
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        {w.per_account} số mỗi tài khoản, cho người gửi và người nhận, cộng mạng
        lưới giao dịch · {w.inputs} đầu vào
      </p>
    </div>
  )
}

function TuneStep() {
  const t = aml.tuning
  const [f1, f2] = t.folds
  const inFit = (fit: string[], n: number) =>
    fit.some((d) => Number(d.slice(8)) === n)
  const checkN = (c: string) => Number(c.slice(8))
  return (
    <div className="flex flex-col gap-3">
      <DayStrip
        label="Thử 1"
        role={(n) =>
          inFit(f1.fit, n) ? "fit" : n === checkN(f1.check) ? "check" : "idle"
        }
      />
      <DayStrip
        label="Thử 2"
        role={(n) =>
          inFit(f2.fit, n) ? "fit" : n === checkN(f2.check) ? "check" : "idle"
        }
      />
      <DayStrip
        label="Học lại"
        role={(n) => (n >= 3 && n <= 6 ? "fit" : "idle")}
      />
      <DayStrip
        label="Đọc một lần"
        role={(n) => (n === 7 || n === 8 ? "val" : n > 8 ? "sealed" : "idle")}
      />
      <Legend
        items={[
          ["fit", "Học"],
          ["check", "Chấm thử"],
          ["val", "Kiểm định"],
          ["sealed", "Niêm phong"],
        ]}
      />
      <div className="mt-2 grid grid-cols-3 gap-6">
        <Figure value={String(t.configs)} label="cấu hình XGBoost đã thử" />
        <Figure
          value={pct(t.fold_recall)}
          label="bắt được, trung bình hai lần thử"
        />
        <Figure value={String(t.refit_rounds)} label="vòng khi học lại" />
      </div>
    </div>
  )
}

function ReasonStep() {
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded-md border px-2.5 py-1">Điểm của XGBoost</span>
        <span className="text-muted-foreground">→</span>
        <span className="rounded-md border px-2.5 py-1">TreeSHAP</span>
        <span className="text-muted-foreground">→</span>
        <span className="rounded-md bg-foreground px-2.5 py-1 text-background">
          Lý do bằng tiếng Việt
        </span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {aml.reasons.groups.map((g) => (
          <span key={g} className="rounded-full bg-muted px-2.5 py-1 text-xs">
            {g}
          </span>
        ))}
      </div>
      <Ticks
        items={[
          `${aml.reasons.codes} mã lý do, câu chữ cố định, không dùng LLM`,
          "Quy tắc bị chạm đứng trước, rồi các yếu tố đẩy điểm nhiều nhất",
          "Số tiền quy đổi không hiện ra; người duyệt xem số tiền gốc",
        ]}
      />
    </div>
  )
}

const REPLAY = DAYS.filter((d) => d.part !== "train")
const STAGES = [
  "Nhận giao dịch trong ngày",
  "Tính đặc trưng khi ngày đóng",
  "Chấm điểm, mở cảnh báo",
  "Người duyệt xem lý do",
]

function ReplayStep() {
  const { user } = useAuth()
  const [i, setI] = useState(0)
  const [stage, setStage] = useState(STAGES.length - 1)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return
    const t = setTimeout(() => {
      if (stage < STAGES.length - 1) setStage(stage + 1)
      else if (i < REPLAY.length - 1) {
        setI(i + 1)
        setStage(0)
      } else setPlaying(false)
    }, 450)
    return () => clearTimeout(t)
  }, [playing, i, stage])
  const d = REPLAY[i]
  return (
    <div className="flex flex-col gap-5">
      <DayStrip
        role={(n) =>
          n === d.n ? "target" : n >= 7 && n < d.n ? "window" : "idle"
        }
        onPick={(n) => {
          const k = REPLAY.findIndex((r) => r.n === n)
          if (k >= 0) {
            setPlaying(false)
            setI(k)
            setStage(STAGES.length - 1)
          }
        }}
        picked={d.n}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            if (!playing) {
              if (i === REPLAY.length - 1) setI(0)
              setStage(0)
            }
            setPlaying(!playing)
          }}
        >
          {playing ? "Dừng" : "Chạy từng ngày"}
        </Button>
        <span className="text-sm tabular-nums">
          Ngày {d.n}/9 · {int(d.rows)} giao dịch
        </span>
        <span className="text-xs text-muted-foreground">
          {d.part === "test" ? "Kiểm tra · niêm phong" : "Kiểm định"}
        </span>
      </div>
      <ol className="grid gap-2 text-sm sm:grid-cols-4">
        {STAGES.map((s, k) => (
          <li
            key={s}
            className={cn(
              "flex items-start gap-2 rounded-md border px-3 py-2 transition-colors duration-300",
              k <= stage ? "border-foreground/40" : "text-muted-foreground",
            )}
          >
            <span
              className={cn(
                "tabular-nums",
                k <= stage ? "text-foreground" : "text-muted-foreground",
              )}
            >
              {k + 1}
            </span>
            {s}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          Phát lại chạy r04 · cửa sổ 3 ngày
        </p>
        {isAdmin(user) && (
          <Button size="sm" variant="outline" asChild>
            <Link to="/pipeline">
              Mở bảng vận hành trực tiếp
              <ArrowRight className="size-3.5" />
            </Link>
          </Button>
        )}
      </div>
    </div>
  )
}

const STEPS: { title: string; body: () => ReactNode }[] = [
  { title: "Dữ liệu", body: DataStep },
  { title: "Làm sạch", body: CleanStep },
  { title: "Thời gian và tiền tệ", body: ClockStep },
  { title: "Chia theo ngày", body: SplitStep },
  { title: "Cửa sổ 3 ngày", body: WindowStep },
  { title: "Tinh chỉnh", body: TuneStep },
  { title: "Lý do", body: ReasonStep },
  { title: "Phát lại", body: ReplayStep },
]

/** How r04 was built, one step at a time: a numbered row of steps and the open step's figure. */
export function Steps() {
  const [open, setOpen] = useState(0)
  const Body = STEPS[open].body
  return (
    <div className="flex flex-col gap-6">
      <ol className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1">
        {STEPS.map((s, k) => (
          <li key={s.title}>
            <button
              type="button"
              onClick={() => setOpen(k)}
              className={cn(
                "flex items-center gap-2 whitespace-nowrap rounded-md px-2.5 py-1.5 text-sm transition-colors",
                open === k
                  ? "bg-accent font-medium"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <span
                className={cn(
                  "flex size-5 items-center justify-center rounded-full text-xs tabular-nums",
                  open === k ? "bg-foreground text-background" : "bg-muted",
                )}
              >
                {k + 1}
              </span>
              {s.title}
            </button>
          </li>
        ))}
      </ol>
      <div key={open} className="animate-in fade-in duration-200">
        <Body />
      </div>
    </div>
  )
}
