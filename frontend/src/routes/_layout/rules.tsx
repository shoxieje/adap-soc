import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useLocation } from "@tanstack/react-router"
import { ArrowUpRight, Search } from "lucide-react"
import { type ReactNode, useEffect, useMemo, useState } from "react"
import { getAmlRules } from "@/api/ekyc"
import type { RuleDetail } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { Panel } from "@/components/Common/Panel"
import { LegalRef, RefText } from "@/components/References/RefText"
import { buildLegalMap, buildRuleMap } from "@/components/References/references"
import {
  RULE_CATEGORY_LABEL,
  RULE_ROLE_LABEL,
} from "@/components/Staff/assistantState"
import { formatRuleParameters } from "@/components/Staff/ruleParameters"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// Every AML rule code with its logic, parameters and source, as the assistant explains them. A
// rule citation in the assistant opens this page at the rule (`/rules#<rule_id>`).
export const Route = createFileRoute("/_layout/rules")({
  component: Rules,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.aml_rules")} · Adap SOC` }] }),
})

type CategoryKey = RuleDetail["category"]

const CATEGORIES: CategoryKey[] = [
  "policy",
  "velocity",
  "drift",
  "network",
  "model_reason",
]

function RuleCard({ rule, targeted }: { rule: RuleDetail; targeted: boolean }) {
  const { tx } = useI18n()
  const params = formatRuleParameters(rule.parameters)
  const citedRules = buildRuleMap([
    { ruleId: rule.rule_id, nameVi: rule.name_vi },
  ])
  const citedLegal = buildLegalMap(rule.legal_refs ?? [])
  const refs = { citedRules, citedLegal }
  const hasMeta =
    citedLegal.size > 0 || (rule.references && rule.references.length > 0)
  return (
    <article
      id={rule.rule_id}
      tabIndex={targeted ? -1 : undefined}
      className={cn(
        "scroll-mt-20 flex flex-col gap-2.5 px-5 py-4 outline-none",
        targeted && "bg-accent",
      )}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
          <span className="font-mono text-[13px] font-medium text-foreground">
            {rule.rule_id}
          </span>
          <span className="text-sm font-medium text-foreground">
            <RefText text={rule.name_vi} refs={refs} />
          </span>
        </h3>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <span>{RULE_ROLE_LABEL[rule.role] ?? rule.role}</span>
          <Link
            to="/assistant"
            search={{
              q: tx(
                `Explain AML rule ${rule.rule_id}`,
                `Giải thích quy chuẩn ${rule.rule_id}`,
              ),
            }}
            className="font-medium text-foreground hover:text-primary"
          >
            {tx("Ask Assistant", "Hỏi Trợ lý")}
          </Link>
        </div>
      </div>

      <p className="max-w-3xl text-sm leading-relaxed text-foreground">
        <RefText text={rule.exact_logic} refs={refs} />
      </p>

      {params.length > 0 && (
        <dl className="flex flex-wrap gap-1.5">
          {params.map((p) => (
            <div
              key={p.key}
              className="inline-flex items-baseline gap-1.5 rounded-md bg-muted px-2 py-0.5 text-xs"
            >
              <dt className="text-muted-foreground">{p.label}</dt>
              <dd className="font-medium tabular-nums text-foreground">
                <RefText text={p.value} refs={refs} />
              </dd>
            </div>
          ))}
        </dl>
      )}

      <p className="max-w-3xl text-[13px] text-muted-foreground">
        <RefText text={rule.reviewer_guidance} refs={refs} />
      </p>

      {hasMeta && (
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-xs">
          {citedLegal.size > 0 && (
            <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="text-muted-foreground">
                {tx("Legal basis:", "Căn cứ pháp lý:")}
              </span>
              {[...citedLegal.values()].map((legal) => (
                <span key={legal.ref}>
                  <LegalRef legal={legal} />
                </span>
              ))}
            </span>
          )}
          {rule.references && rule.references.length > 0 && (
            <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="text-muted-foreground">
                {tx("Further reading:", "Đọc thêm:")}
              </span>
              {rule.references.map((ref) => (
                <a
                  key={ref.url}
                  href={ref.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 underline decoration-border underline-offset-4 hover:text-primary hover:decoration-primary"
                >
                  <span>{ref.title}</span>
                  <ArrowUpRight className="size-3" />
                </a>
              ))}
            </span>
          )}
        </div>
      )}
    </article>
  )
}

function RailItem({
  active,
  label,
  count,
  onClick,
}: {
  active: boolean
  label: string
  count: ReactNode
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex h-8 w-full items-center justify-between gap-2 rounded-md px-2.5 text-left text-[13px] transition-colors",
        active
          ? "bg-accent font-medium text-foreground"
          : "text-muted-foreground hover:bg-accent hover:text-foreground",
      )}
    >
      <span className="truncate">{label}</span>
      <span className="text-xs tabular-nums text-muted-foreground">
        {count}
      </span>
    </button>
  )
}

const RULE_ID_SKELETON_W = ["w-28", "w-24", "w-32", "w-20", "w-36", "w-24"]
const RULE_CARD_SKELETONS = [
  {
    id: "w-28",
    title: "w-52",
    line1: "w-[88%]",
    line2: "w-[62%]",
    guide: "w-[74%]",
  },
  {
    id: "w-20",
    title: "w-44",
    line1: "w-[92%]",
    line2: "w-[54%]",
    guide: "w-[68%]",
  },
  {
    id: "w-32",
    title: "w-60",
    line1: "w-[82%]",
    line2: "w-[70%]",
    guide: "w-[60%]",
  },
]

function RuleCardSkeleton({
  spec,
}: {
  spec: (typeof RULE_CARD_SKELETONS)[number]
}) {
  return (
    <div className="flex flex-col gap-2.5 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <div className="flex items-center gap-2.5">
          <Skeleton className={cn("h-4", spec.id)} />
          <Skeleton className={cn("h-4", spec.title)} />
        </div>
        <div className="flex items-center gap-3">
          <Skeleton className="h-3.5 w-20" />
          <Skeleton className="h-3.5 w-16" />
        </div>
      </div>
      <div className="flex max-w-3xl flex-col gap-1.5">
        <Skeleton className={cn("h-4", spec.line1)} />
        <Skeleton className={cn("h-4", spec.line2)} />
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Skeleton className="h-5 w-24 rounded-md" />
        <Skeleton className="h-5 w-28 rounded-md" />
      </div>
      <Skeleton className={cn("h-3.5 max-w-3xl", spec.guide)} />
    </div>
  )
}

function Rules() {
  const { tx, t } = useI18n()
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
    <div className="flex flex-col pb-8">
      <PageHeader
        title={t("nav.aml_rules")}
        description={tx(
          "Catalog of AML rules, model thresholds, and monitoring metrics.",
          "Danh mục quy tắc, ngưỡng mô hình và chỉ số giám sát.",
        )}
        actions={
          <Button variant="outline" size="sm" asChild>
            <Link to="/assistant" search={{}}>
              {tx("Open AML Assistant", "Mở Trợ lý AML")}
            </Link>
          </Button>
        }
      />

      <div className="grid items-start gap-8 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <aside className="flex flex-col gap-4 lg:sticky lg:top-20">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={tx(
                "Search code, name, or logic",
                "Tìm mã, tên hoặc logic",
              )}
              aria-label={tx(
                "Search by rule code (e.g. PASS_THROUGH, T1), name, or logic",
                "Tìm theo mã quy chuẩn (vd: PASS_THROUGH, T1), tên hoặc logic",
              )}
              className="h-8 pl-8 text-[13px]"
            />
          </div>

          <nav
            aria-label={tx("Rule categories", "Nhóm quy chuẩn")}
            className="flex flex-col gap-0.5"
          >
            <RailItem
              active={category === "all"}
              label={t("common.all")}
              count={
                rulesQuery.isPending ? (
                  <Skeleton className="h-3.5 w-6" />
                ) : (
                  allRules.length
                )
              }
              onClick={() => setCategory("all")}
            />
            {rulesQuery.isPending
              ? ["w-24", "w-28"].map((w, i) => (
                  <div
                    key={i}
                    className="flex h-8 w-full items-center justify-between gap-2 px-2.5"
                  >
                    <Skeleton className={cn("h-3.5", w)} />
                    <Skeleton className="h-3.5 w-4" />
                  </div>
                ))
              : CATEGORIES.map((key) => {
                  const count = counts.get(key) ?? 0
                  if (count === 0) return null
                  return (
                    <RailItem
                      key={key}
                      active={category === key}
                      label={RULE_CATEGORY_LABEL[key] ?? key}
                      count={count}
                      onClick={() => setCategory(key)}
                    />
                  )
                })}
          </nav>

          {rulesQuery.isPending ? (
            <ul className="hidden max-h-[50vh] flex-col gap-1 overflow-y-auto border-t border-border-subtle pt-3 lg:flex">
              {RULE_ID_SKELETON_W.map((w, i) => (
                <li key={i} className="px-2.5 py-1">
                  <Skeleton className={cn("h-3.5", w)} />
                </li>
              ))}
            </ul>
          ) : (
            filtered.length > 0 && (
              <ul className="hidden max-h-[50vh] flex-col overflow-y-auto border-t border-border-subtle pt-3 lg:flex">
                {filtered.map((rule) => (
                  <li key={rule.rule_id}>
                    <a
                      href={`#${rule.rule_id}`}
                      className={cn(
                        "block truncate rounded-md px-2.5 py-1 font-mono text-xs transition-colors hover:bg-accent hover:text-foreground",
                        rule.rule_id === targetId
                          ? "text-foreground"
                          : "text-muted-foreground",
                      )}
                    >
                      {rule.rule_id}
                    </a>
                  </li>
                ))}
              </ul>
            )
          )}
        </aside>

        <div className="flex min-w-0 flex-col gap-8">
          {rulesQuery.isPending &&
            [0, 1].map((g) => (
              <Panel
                key={g}
                padded={false}
                className="overflow-hidden"
                title={
                  <Skeleton className={cn("h-5", g === 0 ? "w-32" : "w-40")} />
                }
                note={<Skeleton className="h-3.5 w-10" />}
              >
                <div className="divide-y divide-border-subtle">
                  {RULE_CARD_SKELETONS.map((spec, i) => (
                    <RuleCardSkeleton key={i} spec={spec} />
                  ))}
                </div>
              </Panel>
            ))}

          {rulesQuery.isError && (
            <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
              <span>
                {tx(
                  "Could not load AML rules.",
                  "Không tải được danh mục quy chuẩn.",
                )}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void rulesQuery.refetch()}
              >
                {t("common.retry")}
              </Button>
            </div>
          )}

          {rulesQuery.isSuccess && filtered.length === 0 && (
            <p className="py-10 text-center text-sm text-muted-foreground">
              {tx(
                "No matching AML rules found.",
                "Không tìm thấy quy chuẩn nào phù hợp.",
              )}
            </p>
          )}

          {CATEGORIES.map((key) => {
            const inCategory = filtered.filter((r) => r.category === key)
            if (inCategory.length === 0) return null
            return (
              <Panel
                key={key}
                padded={false}
                className="overflow-hidden"
                title={RULE_CATEGORY_LABEL[key] ?? key}
                note={tx(
                  `${inCategory.length} rules`,
                  `${inCategory.length} mã`,
                )}
              >
                <div className="divide-y divide-border-subtle">
                  {inCategory.map((rule) => (
                    <RuleCard
                      key={rule.rule_id}
                      rule={rule}
                      targeted={rule.rule_id === targetId}
                    />
                  ))}
                </div>
              </Panel>
            )
          })}
        </div>
      </div>
    </div>
  )
}
