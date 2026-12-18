import { createFileRoute, Link } from "@tanstack/react-router"

import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import aml from "@/components/Model/aml-r04.json"
import { dec, pct, Steps } from "@/components/Model/Steps"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// MLOps: how the AML model was trained and how good it is, from a static file of real
// validation numbers (aml-r04.json), so the page works offline and in real-API mode alike.
export const Route = createFileRoute("/_layout/model")({
  component: Model,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.aml_model")} · Adap SOC` }] }),
})

function Headline() {
  const { tx } = useI18n()
  const r04 = aml.models.find((m) => m.id === "r04")!
  const g = aml.gain
  const ci = ([a, b]: number[], digits = 1, sign = false) =>
    `${sign && a >= 0 ? "+" : ""}${dec(a, digits)} ${tx("to", "đến")} ${sign ? "+" : ""}${dec(b, digits)}`

  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <StatTile
        label={tx("Money laundering detected", "Giao dịch rửa tiền bị bắt")}
        value={pct(r04.recall)}
        sub={tx(
          "with only 1 false alarm per 1,000 normal transactions",
          "khi chỉ báo nhầm 1 trên 1.000 giao dịch sạch",
        )}
      />
      <StatTile
        label={tx(
          "Gain from a 3-day window vs. 1 day",
          "Nhờ nhìn 3 ngày thay vì 1",
        )}
        value={tx(`+${dec(g.recall)} pts`, `+${dec(g.recall)} điểm`)}
        sub={tx(
          `95% confidence interval: ${ci(g.recall_ci, 1, true)}`,
          `khoảng tin cậy 95%: ${ci(g.recall_ci, 1, true)}`,
        )}
      />
      <StatTile
        label={tx("Alert accuracy (AP)", "Độ chính xác trung bình (AP)")}
        value={dec(r04.ap!, 3)}
        sub={tx(
          `single day: ${dec(g.base_ap, 3)}`,
          `một ngày: ${dec(g.base_ap, 3)}`,
        )}
      />
    </div>
  )
}

function Ladder() {
  const { tx } = useI18n()
  return (
    <ul className="flex flex-col gap-3">
      {aml.models.map((m, i) => {
        const best = m.id === "r04"
        const rules = m.id === "rules"
        const name = rules ? tx("Velocity rules", "Quy tắc tốc độ") : m.name
        return (
          <li
            key={m.id}
            className="grid grid-cols-[96px_1fr_auto] items-center gap-3 text-sm sm:grid-cols-[140px_1fr_200px]"
          >
            <span
              className={cn(best ? "font-medium" : "text-muted-foreground")}
            >
              {name}
            </span>
            <span className="relative h-2 rounded-full bg-muted">
              <span
                className={cn(
                  "absolute inset-y-0 left-0 origin-left animate-grow-x rounded-full",
                  best ? "bg-data-1" : rules ? "bg-data-other" : "bg-data-2",
                )}
                style={{ width: `${m.recall}%`, animationDelay: `${i * 80}ms` }}
              />
            </span>
            <span className="flex items-baseline justify-end gap-2 tabular-nums">
              <span className={cn(best && "font-semibold")}>
                {pct(m.recall)}
              </span>
              <span
                className={cn(
                  "text-xs",
                  rules ? "text-outcome-red-fg" : "text-muted-foreground",
                )}
              >
                {rules
                  ? tx(`false alarms ${pct(m.far)}`, `báo nhầm ${pct(m.far)}`)
                  : `AP ${dec(m.ap!, 3)}`}
              </span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function Findings() {
  const { tx } = useI18n()
  const f = aml.findings
  const items = [
    {
      value: tx(
        `−${dec(f.payment_format.drop)} pts`,
        `−${dec(f.payment_format.drop)} điểm`,
      ),
      title: tx("Without payment method", "Bỏ hình thức thanh toán"),
      sub: tx(
        `Simulated data: ACH makes up ~${f.payment_format.ach_share}% of laundering transactions`,
        `Dữ liệu giả lập: ACH chiếm ~${f.payment_format.ach_share}% giao dịch rửa tiền`,
      ),
    },
    {
      value: pct(f.unpatterned.recall),
      title: tx(
        "Laundering with no known pattern",
        "Rửa tiền không theo mẫu đã biết",
      ),
      sub: tx(
        `${f.unpatterned.rows} transactions, ${f.unpatterned.share_of_laundering}% of laundering in validation`,
        `${f.unpatterned.rows} giao dịch, ${f.unpatterned.share_of_laundering}% số rửa tiền ở kiểm định`,
      ),
    },
    {
      value: tx("Sealed", "Niêm phong"),
      title: tx("Sep 9–10 test split", "Bộ kiểm tra 9–10/9"),
      sub: tx(
        "Read once when finalizing the model",
        "Đọc một lần khi chốt mô hình",
      ),
    },
  ]
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {items.map((i) => (
        <div
          key={i.title}
          className="flex flex-col gap-1 rounded-lg bg-muted p-4"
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
  const { t, tx } = useI18n()
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <PageHeader
          title={tx("AML Detection Model", "Mô hình phát hiện rửa tiền")}
          meta={
            <span className="rounded-full bg-muted px-2.5 py-0.5 text-xs text-muted-foreground">
              {tx(
                "r04 · XGBoost · Sep 7–8 validation",
                "r04 · XGBoost · kiểm định 7–8/9",
              )}
            </span>
          }
          actions={
            <>
              <Button variant="outline" size="sm" asChild>
                <Link to="/rules">{t("nav.aml_rules")}</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link
                  to="/assistant"
                  search={{
                    q: tx(
                      "Check score shift (above 0.2) and open alert groups",
                      "Kiểm tra độ lệch điểm (trên 0,2) và các nhóm cảnh báo đang mở",
                    ),
                  }}
                >
                  {tx("Ask AML Assistant", "Hỏi Trợ lý AML")}
                </Link>
              </Button>
            </>
          }
        />
        <Headline />
      </div>
      <Section
        title={tx("From rules to r04", "Từ quy tắc đến r04")}
        note={tx(
          "r02 and r03 used the earlier evaluation setup",
          "r02, r03 đo theo cách cũ",
        )}
      >
        <Ladder />
      </Section>
      <Section title={tx("How the model was built", "Cách mô hình được dạy")}>
        <Steps />
      </Section>
      <Section title={tx("Known limitations", "Giới hạn")}>
        <Findings />
      </Section>
    </div>
  )
}
