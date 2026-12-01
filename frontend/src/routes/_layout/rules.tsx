import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect } from "react"

import { getAmlRules } from "@/api/ekyc"
import type { RuleDetail } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { Section } from "@/components/Staff/Section"
import { requireApp } from "@/lib/role"

// Every AML rule code with its logic, parameters and source, as the copilot explains them. A
// rule citation in the copilot opens this page at the rule (`/rules#<rule_id>`).
export const Route = createFileRoute("/_layout/rules")({
  component: Rules,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Quy chuẩn AML · Agentic KYC/AML" }] }),
})

const CATEGORIES: { key: RuleDetail["category"]; title: string }[] = [
  { key: "policy", title: "Chính sách và ngưỡng" },
  { key: "velocity", title: "Luật tốc độ" },
  { key: "drift", title: "Độ trôi mô hình" },
  { key: "network", title: "Mạng lưới" },
  { key: "model_reason", title: "Lý do của mô hình" },
]

const ROLE: Record<RuleDetail["role"], string> = {
  alert_trigger: "Mở cảnh báo",
  error_flag: "Cờ lỗi kiểm tra",
  feature_and_evidence: "Đặc trưng và bằng chứng",
  monitoring_flag: "Cờ giám sát",
  network_grouping: "Gom cụm mạng lưới",
  shap_reason_code: "Lý do SHAP",
}

function value(v: unknown): string {
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)
}

function Rule({ rule }: { rule: RuleDetail }) {
  const params = Object.entries(rule.parameters)
  return (
    <article
      id={rule.rule_id}
      className="scroll-mt-6 flex flex-col gap-2 rounded-md border p-4 target:border-foreground"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-mono text-sm font-semibold">{rule.rule_id}</h3>
        <span className="text-xs text-muted-foreground">{ROLE[rule.role]}</span>
      </div>
      <p className="text-sm font-medium">{rule.name_vi}</p>
      <p className="text-sm">{rule.exact_logic}</p>
      {params.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
          {params.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="font-mono text-muted-foreground">{k}</dt>
              <dd className="font-mono break-all">{value(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="text-xs text-muted-foreground">{rule.reviewer_guidance}</p>
      <p className="font-mono text-[11px] text-muted-foreground">
        {rule.source_code_ref}
      </p>
    </article>
  )
}

function Rules() {
  const rules = useQuery({ queryKey: ["aml-rules"], queryFn: getAmlRules })

  // The rules arrive after the first paint: scroll to the cited one once they are there.
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1))
    if (rules.data && id) document.getElementById(id)?.scrollIntoView()
  }, [rules.data])

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Quy chuẩn AML"
        description="Không quy chuẩn nào tự khoá tài khoản."
      />
      {rules.isError && (
        <p className="text-sm text-muted-foreground">
          Không tải được danh mục quy chuẩn.
        </p>
      )}
      {CATEGORIES.map(({ key, title }) => {
        const inCategory = (rules.data?.rules ?? []).filter(
          (r) => r.category === key,
        )
        if (inCategory.length === 0) return null
        return (
          <Section key={key} title={title} note={`${inCategory.length} mã`}>
            <div className="grid gap-3">
              {inCategory.map((rule) => (
                <Rule key={rule.rule_id} rule={rule} />
              ))}
            </div>
          </Section>
        )
      })}
    </div>
  )
}
