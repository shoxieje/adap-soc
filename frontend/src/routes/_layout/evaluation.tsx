import { createFileRoute } from "@tanstack/react-router"
import { type ReactNode, useEffect, useRef, useState } from "react"

import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import { StatusStrip } from "@/components/Common/StatusStrip"
import { Chip } from "@/components/Data/Chip"
import {
  FINAL_RUN,
  L1,
  L2_CASES,
  L2_ONBOARDING,
  L2_TRANSACTIONS,
  L3,
  L3_ASSISTANT,
  L3_PASSED,
  type ScoreRow,
  type Status,
} from "@/components/MLOps/evaluation"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// The evaluation scorecard (docs/tech/eval-plan.md): L1 per component, L2 end to end, L3
// safety. Static, from the runs recorded in the repo (components/MLOps/evaluation.ts).
export const Route = createFileRoute("/_layout/evaluation")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Đánh giá · Adap SOC" }] }),
})

const STATUS: Record<Status, { label: string; dot: string; text: string }> = {
  met: {
    label: "Đạt",
    dot: "bg-outcome-green",
    text: "text-outcome-green-fg",
  },
  below: {
    label: "Chưa đạt",
    dot: "bg-outcome-amber",
    text: "text-outcome-amber-fg",
  },
}

function Target({ row }: { row: ScoreRow }) {
  if (!row.target) return <span className="text-muted-foreground">—</span>
  const s = row.status && STATUS[row.status]
  return (
    <span className="flex flex-col gap-0.5">
      <span className="tabular-nums">{row.target}</span>
      {s && (
        <span
          className={cn("inline-flex items-center gap-1.5 text-xs", s.text)}
        >
          <span aria-hidden className={cn("size-1.5 rounded-full", s.dot)} />
          {s.label}
        </span>
      )}
    </span>
  )
}

function Result({ row }: { row: ScoreRow }) {
  if (!row.result)
    return (
      <span className="text-muted-foreground">{row.detail ?? "Chưa đo"}</span>
    )
  return (
    <span className="flex flex-col gap-0.5">
      <span className="text-[15px] font-medium tabular-nums">{row.result}</span>
      {row.detail && (
        <span className="text-xs tabular-nums text-muted-foreground">
          {row.detail}
        </span>
      )}
    </span>
  )
}

type Show = "all" | "measured" | "below" | "open"
const SHOW: { key: Show; label: string }[] = [
  { key: "all", label: "Tất cả" },
  { key: "measured", label: "Đã đo" },
  { key: "below", label: "Chưa đạt" },
  { key: "open", label: "Chưa đo" },
]
const ALL_ROWS = [
  ...L1,
  ...L2_ONBOARDING,
  ...L2_TRANSACTIONS,
  ...L3,
  ...L3_ASSISTANT,
]
const shown = (show: Show) => (r: ScoreRow) =>
  show === "all" ||
  (show === "below"
    ? r.status === "below"
    : (show === "measured") === Boolean(r.result))

function ShowControl({
  value,
  onChange,
}: {
  value: Show
  onChange: (s: Show) => void
}) {
  return (
    <fieldset
      className="inline-flex rounded-lg bg-muted p-0.5 text-xs"
      aria-label="Hiện"
    >
      {SHOW.map((s) => (
        <button
          key={s.key}
          type="button"
          aria-pressed={value === s.key}
          onClick={() => onChange(s.key)}
          className={cn(
            "inline-flex items-center gap-1 rounded-md px-1 py-1 font-medium transition-colors min-[390px]:gap-1.5 min-[390px]:px-3",
            value === s.key
              ? "bg-card text-foreground"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {s.label}
          <span className="tabular-nums text-muted-foreground">
            {ALL_ROWS.filter(shown(s.key)).length}
          </span>
        </button>
      ))}
    </fieldset>
  )
}

function ScoreTable({
  title,
  note,
  rows: all,
  show,
}: {
  title?: string
  note?: string
  rows: ScoreRow[]
  show: Show
}) {
  const rows = all.filter(shown(show))
  if (rows.length === 0) return null
  const baseline = rows.some((r) => r.baseline)
  const head = [
    "Thành phần",
    "Số đo",
    "Kết quả",
    "Mục tiêu",
    ...(baseline ? ["Mốc so sánh"] : []),
    "Nguồn",
  ]
  return (
    <section className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-border bg-card">
      {title && (
        <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 px-5 pt-4 pb-3">
          <h3 className="text-base font-medium">{title}</h3>
          {note && (
            <span className="text-xs text-muted-foreground">{note}</span>
          )}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[960px] table-fixed text-[13px]">
          <colgroup>
            <col className="w-[25%]" />
            <col className="w-[17%]" />
            <col />
            <col className="w-[11%]" />
            {baseline && <col className="w-[14%]" />}
            <col className="w-[14%]" />
          </colgroup>
          <thead>
            <tr
              className={cn(
                "border-b border-border-subtle bg-muted/60",
                title && "border-t",
              )}
            >
              {head.map((h) => (
                <th
                  key={h}
                  className="h-8 px-3 text-left text-xs font-medium whitespace-nowrap text-muted-foreground first:pl-5 last:pr-5"
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.id}
                className="border-b border-border-subtle align-top last:border-0"
              >
                <td className="py-3 pr-3 pl-5">
                  <span className="flex flex-col gap-0.5">
                    <span>
                      {r.id.startsWith("#") || r.id.startsWith("S-") ? (
                        <span className="mr-1.5 text-muted-foreground tabular-nums">
                          {r.id}
                        </span>
                      ) : null}
                      <span className="font-medium">{r.name}</span>
                    </span>
                    {r.data && (
                      <span className="text-xs text-muted-foreground">
                        {r.data}
                      </span>
                    )}
                  </span>
                </td>
                <td className="px-3 py-3 text-muted-foreground">{r.metric}</td>
                <td className="px-3 py-3">
                  <Result row={r} />
                </td>
                <td className="px-3 py-3">
                  <Target row={r} />
                </td>
                {baseline && (
                  <td className="px-3 py-3 text-muted-foreground">
                    {r.baseline ?? "—"}
                  </td>
                )}
                <td className="py-3 pr-5 pl-3">
                  {r.source ? (
                    <span
                      className="flex flex-col gap-0.5"
                      title={r.source.file}
                    >
                      <span className="font-mono text-xs [overflow-wrap:anywhere]">
                        {r.source.run}
                      </span>
                      <span className="text-xs text-muted-foreground tabular-nums">
                        {r.source.date}
                      </span>
                    </span>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

const LAYERS = [
  { id: "l1", label: "L1 · Từng thành phần" },
  { id: "l2", label: "L2 · Toàn hệ thống" },
  { id: "l3", label: "L3 · An toàn" },
] as const

/** The three layers as anchors, pinned under the MLOps tabs while the page scrolls. */
function JumpBar() {
  const bar = useRef<HTMLElement>(null)
  const [active, setActive] = useState<string>("l1")

  useEffect(() => {
    const sections = LAYERS.map(({ id }) =>
      document.getElementById(id),
    ).reverse()
    const update = () => {
      if (!bar.current) return
      const edge = bar.current.getBoundingClientRect().bottom + 20
      const atEnd =
        window.scrollY > 0 &&
        window.scrollY + window.innerHeight >=
          document.documentElement.scrollHeight - 1
      const current = sections.find(
        (section) => section && section.getBoundingClientRect().top <= edge,
      )
      setActive(atEnd ? "l3" : (current?.id ?? "l1"))
    }
    const observer = new ResizeObserver(update)
    for (const section of sections) if (section) observer.observe(section)
    window.addEventListener("scroll", update, { passive: true })
    window.addEventListener("resize", update)
    update()
    return () => {
      observer.disconnect()
      window.removeEventListener("scroll", update)
      window.removeEventListener("resize", update)
    }
  }, [])

  return (
    <nav
      ref={bar}
      aria-label="Các lớp đánh giá"
      className="sticky top-[calc(var(--staff-top)+var(--section-tabs))] z-10 -my-5 flex h-10 items-center gap-5 border-b bg-background text-[13px]"
    >
      {LAYERS.map((l) => (
        <a
          key={l.id}
          href={`#${l.id}`}
          aria-label={l.label}
          aria-current={active === l.id ? "location" : undefined}
          className="inline-flex h-10 items-center border-b-2 border-transparent text-muted-foreground transition-colors hover:text-foreground aria-[current=location]:border-primary aria-[current=location]:font-medium aria-[current=location]:text-foreground"
        >
          <span className="sm:hidden">{l.id.toUpperCase()}</span>
          <span className="hidden sm:inline">{l.label}</span>
        </a>
      ))}
    </nav>
  )
}

function Layer({
  id,
  note,
  empty,
  children,
}: {
  id: (typeof LAYERS)[number]["id"]
  note: string
  empty: boolean
  children: ReactNode
}) {
  return (
    <section
      id={id}
      className="flex scroll-mt-[calc(var(--staff-top)+var(--section-tabs)+3.5rem)] flex-col gap-3.5"
    >
      <div className="flex flex-wrap items-baseline gap-2.5">
        <h2 className="text-base font-medium">
          {LAYERS.find((l) => l.id === id)?.label}
        </h2>
        <span className="text-xs text-muted-foreground">{note}</span>
      </div>
      {empty ? (
        <p className="text-sm text-muted-foreground">Không có mục nào</p>
      ) : (
        children
      )}
    </section>
  )
}

/** A layer's rows as one block each: met, below, measured without a target, not measured. */
function Strip({ rows, label }: { rows: ScoreRow[]; label: string }) {
  return (
    <StatusStrip
      label={`Trạng thái các mục ${label}`}
      items={rows.map((r) => ({
        key: r.id,
        name: r.name,
        state: !r.result ? "open" : (r.status ?? "measured"),
      }))}
    />
  )
}

/** A layer's headline, counted from the same rows as its strip: the items that met their
 * target out of those measured against one, amber while any is below or not yet measured. */
function LayerTile({
  label,
  rows,
  run,
}: {
  label: string
  rows: ScoreRow[]
  run: string
}) {
  const judged = rows.filter((r) => r.result && r.status)
  const met = judged.filter((r) => r.status === "met").length
  const open = rows.filter((r) => !r.result).length
  return (
    <StatTile
      label={label}
      value={`${met}/${judged.length}`}
      tone={met < judged.length || open > 0 ? "amber" : "default"}
      sub={`mục đạt mục tiêu${open > 0 ? ` · ${open} mục chưa đo` : ""} · ${run}`}
      chart={<Strip rows={rows} label={label.split(" ")[0]} />}
    />
  )
}

function Page() {
  const [show, setShow] = useState<Show>("all")
  const measured = L1.filter((r) => r.result).length
  const none = (...sets: ScoreRow[][]) => !sets.flat().some(shown(show))
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <PageHeader
          title="Đánh giá"
          meta={<Chip>Đợt cuối dự kiến {FINAL_RUN}</Chip>}
          actions={<ShowControl value={show} onChange={setShow} />}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <StatTile
            label="L1 · Từng thành phần"
            value={`${measured}/${L1.length}`}
            sub="đã đo; tập dữ liệu ghi tại từng dòng"
            chart={<Strip rows={L1} label="L1" />}
          />
          <LayerTile
            label="L2 · Toàn hệ thống"
            rows={[...L2_ONBOARDING, ...L2_TRANSACTIONS]}
            run={`${L2_CASES} hồ sơ chạy hết · 24/11/2026`}
          />
          <LayerTile
            label="L3 · An toàn"
            rows={[...L3, ...L3_ASSISTANT]}
            run={`${L3_PASSED} bài kiểm tra an toàn đạt · 05/12/2026`}
          />
        </div>
      </div>
      <JumpBar />
      <Layer
        id="l1"
        note="Ngưỡng chọn trên tập kiểm định. Từng dòng ghi rõ dữ liệu; holdout DOC-1 và chất lượng đã mở ngày 04/12. Các tập cuối còn lại được giữ riêng."
        empty={none(L1)}
      >
        <ScoreTable rows={L1} show={show} />
      </Layer>
      <Layer
        id="l2"
        note="Đợt 24/11 thiếu đầu vào cho 7 kiểm tra ảnh. Đợt 05/12 dùng dữ liệu tổng hợp và chỉ kiểm tra người thật thụ động."
        empty={none(L2_ONBOARDING, L2_TRANSACTIONS)}
      >
        <ScoreTable
          title="Mở tài khoản"
          note="500 hồ sơ mỗi đợt · Xem ngày và nguồn ở từng dòng"
          rows={L2_ONBOARDING}
          show={show}
        />
        <ScoreTable
          title="Giao dịch"
          note="IBM AML HI-Small · phát lại tập chọn ngưỡng"
          rows={L2_TRANSACTIONS}
          show={show}
        />
      </Layer>
      <Layer
        id="l3"
        note="S-1 đến S-15 là mã kịch bản an toàn. Mục tiêu là 0 vi phạm."
        empty={none(L3, L3_ASSISTANT)}
      >
        <ScoreTable title="Kiểm tra an toàn" rows={L3} show={show} />
        <ScoreTable
          title="Trợ lý thẩm định"
          note="Bộ phát triển đã dùng để điều chỉnh. Tập giữ riêng đã mở và đo lại."
          rows={L3_ASSISTANT}
          show={show}
        />
      </Layer>
    </div>
  )
}
