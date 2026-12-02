import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useLocation } from "@tanstack/react-router"
import { ArrowUpRight, Search } from "lucide-react"
import { useEffect, useMemo, useState } from "react"

import { getAmlRules } from "@/api/ekyc"
import type { RuleDetail } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { LegalRef, RefText, RuleRef } from "@/components/References/RefText"
import { buildLegalMap, buildRuleMap } from "@/components/References/references"
import {
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
} from "@/components/Staff/copilotState"
import { Section } from "@/components/Staff/Section"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// Every AML rule code with its logic, parameters and source, as the copilot explains them. A
// rule citation in the copilot opens this page at the rule (`/rules#<rule_id>`).
export const Route = createFileRoute("/_layout/rules")({
  component: Rules,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Quy chuẩn AML · Agentic KYC/AML" }] }),
})

type CategoryKey = RuleDetail["category"]

const CATEGORIES: CategoryKey[] = [
  "policy",
  "velocity",
  "drift",
  "network",
  "model_reason",
]

function formatParamValue(v: unknown): string {
  if (typeof v === "boolean") return v ? "Có" : "Không"
  if (Array.isArray(v)) {
    return v
      .map((item) =>
        typeof item === "object" && item !== null
          ? JSON.stringify(item)
          : String(item),
      )
      .join(", ")
  }
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)
}

function RuleCard({ rule, targeted }: { rule: RuleDetail; targeted: boolean }) {
  const params = Object.entries(rule.parameters)
  const citedRules = buildRuleMap([
    { ruleId: rule.rule_id, nameVi: rule.name_vi },
  ])
  const citedLegal = buildLegalMap(rule.legal_refs ?? [])
  const refs = { citedRules, citedLegal }
  const self = citedRules.get(rule.rule_id)
  return (
    <article
      id={rule.rule_id}
      tabIndex={targeted ? -1 : undefined}
      className={cn(
        "scroll-mt-6 flex flex-col gap-3 rounded-md border bg-card p-4",
        targeted &&
          "border-foreground ring-2 ring-ring ring-offset-2 ring-offset-background",
      )}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <h3 className="font-mono text-sm font-semibold text-foreground">
            {self ? <RuleRef rule={self} label={rule.rule_id} /> : rule.rule_id}
          </h3>
          <span className="text-sm font-medium text-foreground">
            <RefText text={rule.name_vi} refs={refs} />
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <span>{RULE_ROLE_LABEL[rule.role] ?? rule.role}</span>
          <Link
            to="/copilot"
            search={{ q: `Giải thích quy chuẩn ${rule.rule_id}` }}
            className="underline underline-offset-4 hover:text-foreground"
          >
            Hỏi Trợ lý
          </Link>
        </div>
      </div>

      <p className="text-sm leading-relaxed text-foreground">
        <RefText text={rule.exact_logic} refs={refs} />
      </p>

      {params.length > 0 && (
        <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1.5 rounded-md border bg-muted/25 px-3 py-2.5 text-xs">
          {params.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">
                {RULE_PARAM_LABEL[k] ?? k}{" "}
                <span className="font-mono text-[11px] opacity-75">({k})</span>
              </dt>
              <dd className="text-right font-mono font-medium break-all tabular-nums text-foreground">
                <RefText text={formatParamValue(v)} refs={refs} />
              </dd>
            </div>
          ))}
        </dl>
      )}

      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs text-muted-foreground">
        <span>
          <RefText text={rule.reviewer_guidance} refs={refs} />
        </span>
        <span className="font-mono text-[11px]">
          <RefText text={rule.source_code_ref} refs={refs} />
        </span>
      </div>

      {citedLegal.size > 0 && (
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Căn cứ pháp lý:</span>
          {[...citedLegal.values()].map((legal) => (
            <span key={legal.ref}>
              <LegalRef legal={legal} sourceLabel="bản gốc" />
            </span>
          ))}
        </div>
      )}

      {rule.references && rule.references.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Tài liệu tham chiếu:</span>
          {rule.references.map((ref) => {
            let host = ""
            try {
              host = new URL(ref.url).hostname
            } catch {
              host = ""
            }
            return (
              <a
                key={ref.url}
                href={ref.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-muted-foreground"
              >
                <span>
                  {ref.title}
                  {host ? ` (${host})` : ""}
                </span>
                <ArrowUpRight className="size-3" />
              </a>
            )
          })}
        </div>
      )}
    </article>
  )
}

function Rules() {
  const targetId = useLocation({ select: (location) => location.hash })
  const rulesQuery = useQuery({ queryKey: ["aml-rules"], queryFn: getAmlRules })
  const [search, setSearch] = useState("")
  const [category, setCategory] = useState<CategoryKey | "all">("all")

  const allRules = rulesQuery.data?.rules ?? []

  // A fresh tab can load the rules after the browser looks for the hash.
  useEffect(() => {
    if (!rulesQuery.data?.rules.some((rule) => rule.rule_id === targetId))
      return
    setCategory("all")
    setSearch("")
    const frame = requestAnimationFrame(() => {
      const card = document.getElementById(targetId)
      card?.scrollIntoView()
      card?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(frame)
  }, [rulesQuery.data, targetId])

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return allRules.filter((r) => {
      if (category !== "all" && r.category !== category) return false
      if (!needle) return true
      return (
        r.rule_id.toLowerCase().includes(needle) ||
        r.name_vi.toLowerCase().includes(needle) ||
        r.exact_logic.toLowerCase().includes(needle) ||
        r.reviewer_guidance.toLowerCase().includes(needle)
      )
    })
  }, [allRules, category, search])

  const counts = useMemo(() => {
    const map = new Map<CategoryKey, number>()
    for (const r of allRules) {
      map.set(r.category, (map.get(r.category) ?? 0) + 1)
    }
    return map
  }, [allRules])

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-8">
      <PageHeader
        title="Quy chuẩn AML"
        description="Danh mục quy tắc, ngưỡng mô hình và chỉ số giám sát. Không quy chuẩn nào tự khoá tài khoản (D-008)."
        actions={
          <Button variant="outline" size="sm" asChild>
            <Link to="/copilot" search={{}}>
              Mở Trợ lý AML
            </Link>
          </Button>
        }
      />

      <div className="flex flex-col gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm theo mã quy chuẩn (vd: PASS_THROUGH, T1), tên hoặc logic..."
            className="pl-9 text-sm"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setCategory("all")}
            className={cn(
              "rounded-md border px-3 py-1 text-xs font-medium transition-colors",
              category === "all"
                ? "border-foreground bg-foreground text-background"
                : "bg-background text-muted-foreground hover:text-foreground",
            )}
          >
            Tất cả ({allRules.length})
          </button>
          {CATEGORIES.map((key) => {
            const count = counts.get(key) ?? 0
            if (count === 0) return null
            const active = category === key
            return (
              <button
                key={key}
                type="button"
                onClick={() => setCategory(key)}
                className={cn(
                  "rounded-md border px-3 py-1 text-xs font-medium transition-colors",
                  active
                    ? "border-foreground bg-foreground text-background"
                    : "bg-background text-muted-foreground hover:text-foreground",
                )}
              >
                {RULE_CATEGORY_LABEL[key] ?? key} ({count})
              </button>
            )
          })}
        </div>
      </div>

      {rulesQuery.isError && (
        <p className="text-sm text-muted-foreground">
          Không tải được danh mục quy chuẩn.
        </p>
      )}

      {rulesQuery.isSuccess && filtered.length === 0 && (
        <p className="py-10 text-center text-sm text-muted-foreground">
          Không tìm thấy quy chuẩn nào phù hợp.
        </p>
      )}

      {CATEGORIES.map((key) => {
        const inCategory = filtered.filter((r) => r.category === key)
        if (inCategory.length === 0) return null
        return (
          <Section
            key={key}
            title={RULE_CATEGORY_LABEL[key] ?? key}
            note={`${inCategory.length} mã`}
          >
            <div className="grid gap-3">
              {inCategory.map((rule) => (
                <RuleCard
                  key={rule.rule_id}
                  rule={rule}
                  targeted={rule.rule_id === targetId}
                />
              ))}
            </div>
          </Section>
        )
      })}
    </div>
  )
}
