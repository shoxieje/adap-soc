import { createFileRoute, Link } from "@tanstack/react-router"

import { PageHeader } from "@/components/Common/PageHeader"
import aml from "@/components/Model/aml-r04.json"
import { dec, pct, Steps } from "@/components/Model/Steps"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// How the AML model was trained and how good it is, from a static file of real validation
// numbers (aml-r04.json), so the page works offline and in real-API mode alike.
export const Route = createFileRoute("/_layout/model")({
  component: Model,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Mô hình · Agentic KYC/AML" }] }),
})

const ci = ([a, b]: number[], digits = 1, sign = false) =>
  `${sign && a >= 0 ? "+" : ""}${dec(a, digits)} đến ${sign ? "+" : ""}${dec(b, digits)}`

function Headline() {
  const r04 = aml.models.find((m) => m.id === "r04")!
  const g = aml.gain
  return (
    <div className="grid gap-6 sm:grid-cols-3">
      <Stat
        value={pct(r04.recall)}
        label="giao dịch rửa tiền bị bắt"
        sub="khi chỉ báo nhầm 1 trên 1.000 giao dịch sạch"
      />
      <Stat
        value={`+${dec(g.recall)} điểm`}
        label="nhờ nhìn 3 ngày thay vì 1"
        sub={`khoảng tin cậy 95%: ${ci(g.recall_ci, 1, true)}`}
      />
      <Stat
        value={dec(r04.ap!, 3)}
        label="độ chính xác trung bình (AP)"
        sub={`một ngày: ${dec(g.base_ap, 3)}`}
      />
    </div>
  )
}

function Stat({
  value,
  label,
  sub,
}: {
  value: string
  label: string
  sub: string
}) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border p-5">
      <span className="text-4xl font-semibold tabular-nums">{value}</span>
      <span className="text-sm">{label}</span>
      <span className="text-xs text-muted-foreground">{sub}</span>
    </div>
  )
}

function Ladder() {
  return (
    <ul className="flex flex-col gap-3">
      {aml.models.map((m) => {
        const best = m.id === "r04"
        const rules = m.id === "rules"
        return (
          <li
            key={m.id}
            className="grid grid-cols-[96px_1fr_auto] items-center gap-3 text-sm sm:grid-cols-[140px_1fr_200px]"
          >
            <span
              className={cn(best ? "font-medium" : "text-muted-foreground")}
            >
              {m.name}
            </span>
            <span className="relative h-2.5 rounded-full bg-muted">
              <span
                className={cn(
                  "absolute inset-y-0 left-0 rounded-full",
                  best ? "bg-foreground" : "bg-foreground/30",
                )}
                style={{ width: `${m.recall}%` }}
              />
            </span>
            <span className="flex items-baseline justify-end gap-2 tabular-nums">
              <span className={cn(best && "font-semibold")}>
                {pct(m.recall)}
              </span>
              <span
                className={cn(
                  "text-xs",
                  rules ? "text-outcome-red" : "text-muted-foreground",
                )}
              >
                {rules ? `báo nhầm ${pct(m.far)}` : `AP ${dec(m.ap!, 3)}`}
              </span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function Findings() {
  const f = aml.findings
  const items = [
    {
      value: `−${dec(f.payment_format.drop)} điểm`,
      title: "Bỏ hình thức thanh toán",
      sub: `Dữ liệu giả lập: ACH chiếm ~${f.payment_format.ach_share}% giao dịch rửa tiền`,
    },
    {
      value: pct(f.unpatterned.recall),
      title: "Rửa tiền không theo mẫu",
      sub: `${f.unpatterned.rows} giao dịch, ${f.unpatterned.share_of_laundering}% số rửa tiền ở kiểm định`,
    },
    {
      value: "Niêm phong",
      title: "Bộ kiểm tra 9–10/9",
      sub: "Đọc một lần khi chốt mô hình",
    },
  ]
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      {items.map((i) => (
        <div
          key={i.title}
          className="flex flex-col gap-1 rounded-lg bg-muted/50 p-4"
        >
          <span className="text-xl font-semibold tabular-nums">{i.value}</span>
          <span className="text-sm">{i.title}</span>
          <span className="text-xs text-muted-foreground">{i.sub}</span>
        </div>
      ))}
    </div>
  )
}

function Model() {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-12">
      <PageHeader
        title="Mô hình phát hiện rửa tiền"
        meta={
          <span className="rounded-md bg-muted px-2.5 py-0.5 text-xs">
            r04 · XGBoost · kiểm định 7–8/9
          </span>
        }
        actions={
          <>
            <Button variant="outline" size="sm" asChild>
              <Link to="/rules">Quy chuẩn AML</Link>
            </Button>
            <Button variant="outline" size="sm" asChild>
              <Link
                to="/copilot"
                search={{
                  q: "Kiểm tra độ trôi mô hình (PSI > 0.2) và các cụm mạng lưới đang mở",
                }}
              >
                Hỏi Trợ lý AML
              </Link>
            </Button>
          </>
        }
      />
      <Headline />
      <Section title="Từ quy tắc đến r04" note="r02, r03 đo theo cách cũ">
        <Ladder />
      </Section>
      <Section title="Cách mô hình được dạy">
        <Steps />
      </Section>
      <Section title="Giới hạn">
        <Findings />
      </Section>
    </div>
  )
}
