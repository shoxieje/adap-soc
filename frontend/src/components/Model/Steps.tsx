import { Link } from "@tanstack/react-router"
import { ArrowRight, Check, Lock } from "lucide-react"
import { type ReactNode, useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { intlLocale, useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

import aml from "./aml-r04.json"
import { DAYS, DayStrip, Legend } from "./DayStrip"

export const int = (n: number) => new Intl.NumberFormat(intlLocale()).format(n)
export const dec = (n: number, digits = 1) =>
  n.toLocaleString(intlLocale(), {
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
  const { tx } = useI18n()
  const d = aml.data
  return (
    <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
      <Figure value={int(d.rows)} label={tx("transactions", "giao dịch")} />
      <Figure
        value={tx(
          `≈ ${int(d.accounts_approx / 1000)}k`,
          `≈ ${int(d.accounts_approx / 1000)} nghìn`,
        )}
        label={tx("accounts", "tài khoản")}
      />
      <Figure
        value={int(d.laundering)}
        label={tx(
          `laundering transactions · ${dec(0.1, 2)}%`,
          `giao dịch rửa tiền · ${dec(0.1, 2)}%`,
        )}
      />
      <Figure
        value={String(d.currencies)}
        label={tx("currencies", "loại tiền tệ")}
      />
    </div>
  )
}

function CleanStep() {
  const { tx } = useI18n()
  return (
    <Ticks
      items={[
        tx(
          "Every transaction gets a fixed ID from its line number in the source file",
          "Mỗi giao dịch có một mã cố định: số dòng trong tệp gốc",
        ),
        tx(
          "Each account includes its bank ID, since account numbers are only unique per bank",
          "Tài khoản ghi kèm ngân hàng, vì số tài khoản chỉ riêng trong một ngân hàng",
        ),
        tx(
          "Amounts must be exact decimals of zero or more; imprecise or negative values are rejected",
          "Số tiền phải là số thập phân chính xác, không âm; giá trị âm hoặc không chính xác bị từ chối",
        ),
        tx(
          "Laundering labels are removed and never stored with the transactions",
          "Nhãn rửa tiền không bao giờ đi cùng giao dịch",
        ),
        tx(
          `Removed ${int(aml.data.tail_dropped)} extra rows dated after Sep 10`,
          `Bỏ ${int(aml.data.tail_dropped)} dòng lẻ sau ngày 10/9`,
        ),
      ]}
    />
  )
}

function ClockStep() {
  const { tx, intlLocale: loc } = useI18n()
  const fx = aml.fx
  return (
    <div className="grid gap-8 md:grid-cols-2">
      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium">
          {tx("Single clock", "Một đồng hồ")}
        </h3>
        <div className="flex items-center gap-2 text-sm">
          <span className="rounded bg-muted px-2 py-1 tabular-nums">00:00</span>
          <span className="h-px flex-1 bg-foreground/30" />
          <span className="rounded bg-foreground px-2 py-1 text-background tabular-nums">
            24:00
          </span>
        </div>
        <p className="text-xs text-muted-foreground">
          {tx(
            "Scored once per day when the business day closes",
            "Mỗi ngày chấm điểm một lần, khi ngày đóng",
          )}
        </p>
      </div>
      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium">
          {tx("Single currency: USD", "Một đơn vị tiền: USD")}
        </h3>
        <table className="text-sm tabular-nums">
          <tbody className="divide-y">
            {fx.rates.map(([name, rate]) => (
              <tr key={name}>
                <td className="py-1.5 text-muted-foreground">{name}</td>
                <td className="py-1.5 text-right">
                  {Number(rate).toLocaleString(loc, {
                    maximumSignificantDigits: 6,
                  })}{" "}
                  / 1 USD
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-muted-foreground">
          {tx(
            `Fixed exchange-rate table (fx_v1) from training data · ${int(fx.cross_currency_rows_checked)} cross-currency transactions verified · original currency totals preserved`,
            `Bảng tỷ giá fx_v1 cố định, lấy từ dữ liệu học · ${int(fx.cross_currency_rows_checked)} giao dịch đổi tiền khớp · tổng theo từng loại tiền giữ nguyên`,
          )}
        </p>
      </div>
    </div>
  )
}

function SplitStep() {
  const { tx } = useI18n()
  const partLabel = {
    train: tx("Train", "Học"),
    val: tx("Validation", "Kiểm định"),
    test: tx("Test", "Kiểm tra"),
  } as const
  const partRange = {
    train: tx("Sep 1–6", "1–6/9"),
    val: tx("Sep 7–8", "7–8/9"),
    test: tx("Sep 9–10", "9–10/9"),
  } as const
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
              title={tx(
                `${int(d.rows)} transactions`,
                `${int(d.rows)} giao dịch`,
              )}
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
                {partLabel[p]} · {partRange[p]}
              </span>
              <span className="tabular-nums text-muted-foreground">
                {tx(
                  `${int(part.rows)} transactions`,
                  `${int(part.rows)} giao dịch`,
                )}
                {"laundering" in part
                  ? tx(
                      ` · ${int(part.laundering)} laundering`,
                      ` · ${int(part.laundering)} rửa tiền`,
                    )
                  : tx(" · sealed", " · niêm phong")}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function WindowStep() {
  const { tx } = useI18n()
  const w = aml.window
  const [day, setDay] = useState(5)
  const pick = (n: number) => setDay(Math.min(8, Math.max(3, n)))
  const windowFeatures = [
    tx("Sent and received transaction counts", "Số giao dịch gửi, nhận"),
    tx("Unique senders and recipients", "Số người gửi đến, nhận từ"),
    tx("Active days in the window", "Số ngày có hoạt động"),
    tx("Total sent and received amounts", "Tổng tiền gửi, nhận"),
    tx("Pass-through funds (in then straight out)", "Tiền vào rồi ra ngay"),
    tx(
      "Sudden spending burst after quiet days",
      "Chi đột ngột sau nhiều ngày im",
    ),
  ]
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
          ["target", tx(`Sep ${day} scored`, `Ngày ${day}/9 được chấm`)],
          [
            "window",
            tx(
              "Prior two days, same account",
              "Hai ngày trước, cùng tài khoản",
            ),
          ],
        ]}
      />
      <div className="flex flex-col gap-6">
        <ul className="grid grid-cols-1 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
          {windowFeatures.map((f) => (
            <li key={f} className="flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-foreground/50" />
              {f}
            </li>
          ))}
        </ul>
        <div className="flex gap-6">
          <Figure
            value={`×${w.burst_ratio}`}
            label={tx(
              "higher spending bursts in laundering",
              "chi đột ngột ở giao dịch rửa tiền",
            )}
          />
          <Figure
            value={`×${dec(w.pass_through_ratio)}`}
            label={tx("higher pass-through ratio", "tiền vào rồi ra")}
          />
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        {tx(
          `${w.per_account} inputs per account for sender and recipient, plus transfer network signals · ${w.inputs} model inputs`,
          `${w.per_account} số mỗi tài khoản, cho người gửi và người nhận, cộng mạng lưới giao dịch · ${w.inputs} đầu vào`,
        )}
      </p>
    </div>
  )
}

function TuneStep() {
  const { tx } = useI18n()
  const t = aml.tuning
  const [f1, f2] = t.folds
  const inFit = (fit: string[], n: number) =>
    fit.some((d) => Number(d.slice(8)) === n)
  const checkN = (c: string) => Number(c.slice(8))
  return (
    <div className="flex flex-col gap-3">
      <DayStrip
        label={tx("Trial 1", "Thử 1")}
        role={(n) =>
          inFit(f1.fit, n) ? "fit" : n === checkN(f1.check) ? "check" : "idle"
        }
      />
      <DayStrip
        label={tx("Trial 2", "Thử 2")}
        role={(n) =>
          inFit(f2.fit, n) ? "fit" : n === checkN(f2.check) ? "check" : "idle"
        }
      />
      <DayStrip
        label={tx("Final training", "Học bản cuối")}
        role={(n) => (n >= 3 && n <= 6 ? "fit" : "idle")}
      />
      <DayStrip
        label={tx("Opened once", "Mở một lần")}
        role={(n) => (n === 7 || n === 8 ? "val" : n > 8 ? "sealed" : "idle")}
      />
      <Legend
        items={[
          ["fit", tx("Train", "Học")],
          ["check", tx("Trial check", "Chấm thử")],
          ["val", tx("Validation", "Kiểm định")],
          ["sealed", tx("Sealed", "Niêm phong")],
        ]}
      />
      <div className="mt-2 grid grid-cols-3 gap-6">
        <Figure
          value={String(t.configs)}
          label={tx("model settings tested", "cấu hình mô hình đã thử")}
        />
        <Figure
          value={pct(t.fold_recall)}
          label={tx(
            "detection rate, average of two trials",
            "bắt được, trung bình hai lần thử",
          )}
        />
        <Figure
          value={String(t.refit_rounds)}
          label={tx(
            "training rounds in the final model",
            "vòng học ở bản cuối",
          )}
        />
      </div>
    </div>
  )
}

const REASON_GROUP_VI: Record<string, string> = {
  Velocity: "Tốc độ",
  "Payment method": "Hình thức thanh toán",
  Currency: "Tiền tệ",
  Counterparties: "Đối tác",
  "Transaction count": "Số giao dịch",
  Amount: "Số tiền",
  Network: "Mạng lưới",
}

function ReasonStep() {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded-md border px-2.5 py-1">
          {tx("XGBoost score", "Điểm của XGBoost")}
        </span>
        <span className="text-muted-foreground">→</span>
        <span className="rounded-md border px-2.5 py-1">TreeSHAP</span>
        <span className="text-muted-foreground">→</span>
        <span className="rounded-md bg-foreground px-2.5 py-1 text-background">
          {tx("Plain-language reasons", "Lý do bằng tiếng Việt")}
        </span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {aml.reasons.groups.map((g) => (
          <span key={g} className="rounded-full bg-muted px-2.5 py-1 text-xs">
            {tx(g, REASON_GROUP_VI[g] ?? g)}
          </span>
        ))}
      </div>
      <Ticks
        items={[
          tx(
            `${aml.reasons.codes} reason codes with fixed wording, no AI involved`,
            `${aml.reasons.codes} mã lý do, câu chữ cố định, không dùng AI`,
          ),
          tx(
            "Triggered rules appear first, followed by the strongest risk factors",
            "Quy tắc bị chạm đứng trước, rồi các yếu tố đẩy điểm nhiều nhất",
          ),
          tx(
            "Converted USD estimates stay internal; reviewers see original transaction amounts",
            "Số tiền quy đổi không hiện ra; người duyệt xem số tiền gốc",
          ),
        ]}
      />
    </div>
  )
}

const REPLAY = DAYS.filter((d) => d.part !== "train")

function ReplayStep() {
  const { tx } = useI18n()
  const stages = [
    tx("Ingest day's transactions", "Nhận giao dịch trong ngày"),
    tx("Compute model inputs at day close", "Tính đầu vào khi ngày đóng"),
    tx("Score accounts & open alerts", "Chấm điểm, mở cảnh báo"),
    tx("Reviewer inspects reasons", "Người duyệt xem lý do"),
  ]
  const [i, setI] = useState(0)
  const [stage, setStage] = useState(stages.length - 1)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return
    const t = setTimeout(() => {
      if (stage < stages.length - 1) setStage(stage + 1)
      else if (i < REPLAY.length - 1) {
        setI(i + 1)
        setStage(0)
      } else setPlaying(false)
    }, 450)
    return () => clearTimeout(t)
  }, [playing, i, stage, stages.length])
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
            setStage(stages.length - 1)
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
          {playing
            ? tx("Stop", "Dừng")
            : tx("Step through days", "Chạy từng ngày")}
        </Button>
        <span className="text-sm tabular-nums">
          {tx(
            `Sep ${d.n} · ${int(d.rows)} transactions`,
            `Ngày ${d.n}/9 · ${int(d.rows)} giao dịch`,
          )}
        </span>
        <span className="text-xs text-muted-foreground">
          {d.part === "test"
            ? tx("Test · sealed", "Kiểm tra · niêm phong")
            : tx("Validation", "Kiểm định")}
        </span>
      </div>
      <ol className="grid gap-2 text-sm sm:grid-cols-4">
        {stages.map((s, k) => (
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
          {tx(
            "Replay runs r04 · 3-day window",
            "Phát lại chạy r04 · cửa sổ 3 ngày",
          )}
        </p>
        <Button size="sm" variant="outline" asChild>
          <Link to="/pipeline">
            {tx("Open live operations", "Mở bảng vận hành trực tiếp")}
            <ArrowRight className="size-3.5" />
          </Link>
        </Button>
      </div>
    </div>
  )
}

const STEP_BODIES: {
  id: string
  en: string
  vi: string
  body: () => ReactNode
}[] = [
  { id: "data", en: "Data", vi: "Dữ liệu", body: DataStep },
  { id: "clean", en: "Cleaning", vi: "Làm sạch", body: CleanStep },
  {
    id: "clock",
    en: "Time & currency",
    vi: "Thời gian và tiền tệ",
    body: ClockStep,
  },
  { id: "split", en: "Daily split", vi: "Chia theo ngày", body: SplitStep },
  { id: "window", en: "3-day window", vi: "Cửa sổ 3 ngày", body: WindowStep },
  { id: "tune", en: "Tuning", vi: "Tinh chỉnh", body: TuneStep },
  { id: "reason", en: "Reasons", vi: "Lý do", body: ReasonStep },
  { id: "replay", en: "Replay", vi: "Phát lại", body: ReplayStep },
]

/** How r04 was built, one step at a time: a numbered row of steps and the open step's figure. */
export function Steps() {
  const { tx } = useI18n()
  const [open, setOpen] = useState(0)
  const Body = STEP_BODIES[open].body
  return (
    <div className="flex flex-col gap-6">
      <ol className="flex flex-wrap gap-1">
        {STEP_BODIES.map((s, k) => (
          <li key={s.id}>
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
              {tx(s.en, s.vi)}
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
