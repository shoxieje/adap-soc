import { createFileRoute } from "@tanstack/react-router"
import { type ReactNode, useEffect, useRef, useState } from "react"

import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import { StatusStrip } from "@/components/Common/StatusStrip"
import { Chip } from "@/components/Data/Chip"
import {
  getEvaluationData,
  type ScoreRow,
  type Status,
} from "@/components/MLOps/evaluation"
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// The evaluation scorecard (docs/tech/eval-plan.md): L1 per component, L2 end to end, L3
// safety. Static, from the runs recorded in the repo (components/MLOps/evaluation.ts).
export const Route = createFileRoute("/_layout/evaluation")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.evaluation")} · Adap SOC` }] }),
})

function Target({ row }: { row: ScoreRow }) {
  const { tx } = useI18n()
  if (!row.target) return <span className="text-muted-foreground">—</span>
  const statuses: Record<Status, { label: string; dot: string; text: string }> =
    {
      met: {
        label: tx("Met", "Đạt"),
        dot: "bg-outcome-green",
        text: "text-outcome-green-fg",
      },
      below: {
        label: tx("Below target", "Chưa đạt"),
        dot: "bg-outcome-amber",
        text: "text-outcome-amber-fg",
      },
    }
  const s = row.status && statuses[row.status]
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
  const { tx } = useI18n()
  if (!row.result)
    return (
      <span className="text-muted-foreground">
        {row.detail ?? tx("Not measured", "Chưa đo")}
      </span>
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
const shown = (show: Show) => (r: ScoreRow) =>
  show === "all" ||
  (show === "below"
    ? r.status === "below"
    : (show === "measured") === Boolean(r.result))

function ShowControl({
  allRows,
  value,
  onChange,
}: {
  allRows: ScoreRow[]
  value: Show
  onChange: (s: Show) => void
}) {
  const { tx } = useI18n()
  const options: { key: Show; label: string }[] = [
    { key: "all", label: tx("All", "Tất cả") },
    { key: "measured", label: tx("Measured", "Đã đo") },
    { key: "below", label: tx("Below target", "Chưa đạt") },
    { key: "open", label: tx("Not measured", "Chưa đo") },
  ]
  return (
    <fieldset
      className="inline-flex rounded-lg bg-muted p-0.5 text-xs"
      aria-label={tx("Filter rows", "Hiện")}
    >
      {options.map((s) => (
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
            {allRows.filter(shown(s.key)).length}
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
  const { tx } = useI18n()
  const rows = all.filter(shown(show))
  if (rows.length === 0) return null
  const baseline = rows.some((r) => r.baseline)
  const head = [
    tx("Component", "Thành phần"),
    tx("Metric", "Số đo"),
    tx("Result", "Kết quả"),
    tx("Target", "Mục tiêu"),
    ...(baseline ? [tx("Baseline", "Mốc so sánh")] : []),
    tx("Source", "Nguồn"),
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

type LayerId = "l1" | "l2" | "l3"

const LAYER_IDS: readonly LayerId[] = ["l1", "l2", "l3"]

/** The three layers as anchors, pinned under the MLOps tabs while the page scrolls. */
function JumpBar({
  layers,
}: {
  layers: readonly { id: LayerId; label: string }[]
}) {
  const { tx } = useI18n()
  const bar = useRef<HTMLElement>(null)
  const [active, setActive] = useState<string>("l1")

  useEffect(() => {
    const sections = LAYER_IDS.map((id) =>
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
      aria-label={tx("Evaluation layers", "Các lớp đánh giá")}
      className="sticky top-[calc(var(--staff-top)+var(--section-tabs))] z-10 -my-5 flex h-10 items-center gap-5 border-b bg-background text-[13px]"
    >
      {layers.map((l) => (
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
  label,
  note,
  empty,
  children,
}: {
  id: LayerId
  label: string
  note: string
  empty: boolean
  children: ReactNode
}) {
  const { tx } = useI18n()
  return (
    <section
      id={id}
      className="flex scroll-mt-[calc(var(--staff-top)+var(--section-tabs)+3.5rem)] flex-col gap-3.5"
    >
      <div className="flex flex-wrap items-baseline gap-2.5">
        <h2 className="text-base font-medium">{label}</h2>
        <span className="text-xs text-muted-foreground">{note}</span>
      </div>
      {empty ? (
        <p className="text-sm text-muted-foreground">
          {tx("No matching items", "Không có mục nào")}
        </p>
      ) : (
        children
      )}
    </section>
  )
}

/** A layer's rows as one block each: met, below, measured without a target, not measured. */
function Strip({ rows, label }: { rows: ScoreRow[]; label: string }) {
  const { tx } = useI18n()
  return (
    <StatusStrip
      label={tx(`${label} item status`, `Trạng thái các mục ${label}`)}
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
  const { tx } = useI18n()
  const judged = rows.filter((r) => r.result && r.status)
  const met = judged.filter((r) => r.status === "met").length
  const open = rows.filter((r) => !r.result).length
  return (
    <StatTile
      label={label}
      value={`${met}/${judged.length}`}
      tone={met < judged.length || open > 0 ? "amber" : "default"}
      sub={tx(
        `targets met${open > 0 ? ` · ${open} not measured` : ""} · ${run}`,
        `mục đạt mục tiêu${open > 0 ? ` · ${open} mục chưa đo` : ""} · ${run}`,
      )}
      chart={<Strip rows={rows} label={label.split(" ")[0]} />}
    />
  )
}

function Page() {
  const { t, tx } = useI18n()
  const [show, setShow] = useState<Show>("all")
  const data = getEvaluationData()
  const allRows = [
    ...data.l1,
    ...data.l2Onboarding,
    ...data.l2Transactions,
    ...data.l3,
    ...data.l3Assistant,
  ]
  const layers = [
    { id: "l1" as const, label: tx("L1 · Components", "L1 · Từng thành phần") },
    { id: "l2" as const, label: tx("L2 · End-to-end", "L2 · Toàn hệ thống") },
    { id: "l3" as const, label: tx("L3 · Safety", "L3 · An toàn") },
  ]
  const measured = data.l1.filter((r) => r.result).length
  const none = (...sets: ScoreRow[][]) => !sets.flat().some(shown(show))

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <PageHeader
          title={t("nav.evaluation")}
          meta={
            <Chip>
              {tx(
                `Final run planned ${data.finalRun}`,
                `Đợt cuối dự kiến ${data.finalRun}`,
              )}
            </Chip>
          }
          actions={
            <ShowControl allRows={allRows} value={show} onChange={setShow} />
          }
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <StatTile
            label={layers[0].label}
            value={`${measured}/${data.l1.length}`}
            sub={tx(
              "measured; dataset listed per row",
              "đã đo; tập dữ liệu ghi tại từng dòng",
            )}
            chart={<Strip rows={data.l1} label="L1" />}
          />
          <LayerTile
            label={layers[1].label}
            rows={[...data.l2Onboarding, ...data.l2Transactions]}
            run={tx(
              `${data.l2Cases} cases completed · Nov 24, 2026`,
              `${data.l2Cases} hồ sơ chạy hết · 24/11/2026`,
            )}
          />
          <LayerTile
            label={layers[2].label}
            rows={[...data.l3, ...data.l3Assistant]}
            run={tx(
              `${data.l3Passed} safety tests passed · Dec 5, 2026`,
              `${data.l3Passed} bài kiểm tra an toàn đạt · 05/12/2026`,
            )}
          />
        </div>
      </div>
      <JumpBar layers={layers} />
      <Layer
        id="l1"
        label={layers[0].label}
        note={tx(
          "Thresholds were set on validation data. Each row names its dataset. The DOC-1 and photo-quality test sets were opened on Dec 4; the other final test sets stay sealed.",
          "Ngưỡng chọn trên tập kiểm định. Từng dòng ghi rõ dữ liệu; tập kiểm tra DOC-1 và chất lượng ảnh đã mở ngày 04/12. Các tập cuối còn lại được giữ riêng.",
        )}
        empty={none(data.l1)}
      >
        <ScoreTable rows={data.l1} show={show} />
      </Layer>
      <Layer
        id="l2"
        label={layers[1].label}
        note={tx(
          "The Nov 24 run lacked inputs for 7 image checks. The Dec 5 run used sample data and only the still-photo live person check.",
          "Đợt 24/11 thiếu đầu vào cho 7 kiểm tra ảnh. Đợt 05/12 dùng dữ liệu tổng hợp và chỉ kiểm tra người thật trên ảnh tĩnh.",
        )}
        empty={none(data.l2Onboarding, data.l2Transactions)}
      >
        <ScoreTable
          title={t("nav.onboarding")}
          note={tx(
            "500 applications per run · See date and source per row",
            "500 hồ sơ mỗi đợt · Xem ngày và nguồn ở từng dòng",
          )}
          rows={data.l2Onboarding}
          show={show}
        />
        <ScoreTable
          title={t("nav.transactions")}
          note={tx(
            "IBM AML HI-Small · threshold-split replay",
            "IBM AML HI-Small · phát lại tập chọn ngưỡng",
          )}
          rows={data.l2Transactions}
          show={show}
        />
      </Layer>
      <Layer
        id="l3"
        label={layers[2].label}
        note={tx(
          "S-1 through S-15 are safety test scenarios. The target is 0 violations.",
          "S-1 đến S-15 là mã kịch bản an toàn. Mục tiêu là 0 vi phạm.",
        )}
        empty={none(data.l3, data.l3Assistant)}
      >
        <ScoreTable
          title={tx("Safety checks", "Kiểm tra an toàn")}
          rows={data.l3}
          show={show}
        />
        <ScoreTable
          title={tx("AML Assistant", "Trợ lý thẩm định")}
          note={tx(
            "Development test sets were used for tuning. The reserved test set was then opened and measured.",
            "Bộ phát triển đã dùng để điều chỉnh. Tập giữ riêng đã mở và đo lại.",
          )}
          rows={data.l3Assistant}
          show={show}
        />
      </Layer>
    </div>
  )
}
