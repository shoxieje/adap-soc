import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useLocation } from "@tanstack/react-router"
import { ArrowLeft } from "lucide-react"
import { useEffect, useRef } from "react"

import type { LawBacklink, LegalNode } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import {
  lawDocumentQuery,
  provisionChildren,
  provisionOpening,
  showProvisionSource,
} from "@/components/References/lawReader"
import {
  LegalSourceLink,
  REFERENCE_LINK_CLASS,
  RuleRef,
} from "@/components/References/RefText"
import { buildLegalMap, buildRuleMap } from "@/components/References/references"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { formatIsoDay } from "@/lib/format"
import { tx as txLocale, useI18n } from "@/lib/i18n"
import { requireAccount, requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/laws/$docId")({
  beforeLoad: async () => {
    await requireApp("staff")()
    await requireAccount()
  },
  component: () => (
    <main className="mx-auto min-h-svh max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
      <LawReader />
    </main>
  ),
  head: () => ({
    meta: [
      {
        title: txLocale(
          "Legal document · Adap SOC",
          "Văn bản pháp lý · Adap SOC",
        ),
      },
    ],
  }),
})

function nodeTitle(node: LegalNode, tx: (en: string, vi: string) => string) {
  if (node.kind === "document") return tx("Preamble", "Lời dẫn")
  return node.heading === node.label
    ? node.label
    : `${node.label} · ${node.heading}`
}

function Backlinks({ entries }: { entries: LawBacklink[] }) {
  const { tx } = useI18n()
  const rules = buildRuleMap(
    entries
      .filter((entry) => entry.kind === "rule")
      .map(({ id, label }) => ({ ruleId: id, nameVi: label })),
  )
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs">
      <span className="text-muted-foreground">
        {tx("Cited by", "Được dẫn bởi")}
      </span>
      <ul className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        {entries.map((entry) => {
          const rule = rules.get(entry.id)
          return (
            <li key={`${entry.kind}:${entry.id}`}>
              {entry.kind === "glossary" ? (
                <Link
                  to="/assistant"
                  search={{
                    q: tx(
                      `What does the term ${entry.label} mean?`,
                      `Thuật ngữ ${entry.label} nghĩa là gì?`,
                    ),
                  }}
                  className={REFERENCE_LINK_CLASS}
                  aria-label={tx(
                    `Look up glossary term: ${entry.label}`,
                    `Tra từ điển: ${entry.label}`,
                  )}
                >
                  {entry.label}
                </Link>
              ) : rule ? (
                <RuleRef rule={rule} />
              ) : (
                entry.label
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function Provision({
  node,
  selected,
  childrenByRef,
  citedBy,
  articlePage,
}: {
  node: LegalNode
  selected: string
  childrenByRef: Map<string, LegalNode[]>
  citedBy?: Record<string, LawBacklink[]>
  articlePage?: number
}) {
  const { tx } = useI18n()
  const children = childrenByRef.get(node.ref) ?? []
  const text = provisionOpening(node, children)
  const backlinks = citedBy?.[node.ref]
  const citedLegal = buildLegalMap([node])
  const legal = citedLegal.get(node.ref.toLowerCase())
  const heading =
    node.kind === "document" || node.kind === "chapter"
      ? "h2"
      : node.kind === "section"
        ? "h3"
        : node.kind === "article"
          ? "h4"
          : "h5"
  const Heading = heading
  const targeted = selected === node.ref
  return (
    <section className={cn(node.kind === "article" && "border-t pt-4")}>
      <div
        id={node.ref}
        tabIndex={targeted ? -1 : undefined}
        className={cn(
          "scroll-mt-6 space-y-2 rounded-md px-3 py-2 outline-none",
          targeted && "bg-accent",
        )}
      >
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <Heading className="font-medium text-foreground">
            {nodeTitle(node, tx)}
          </Heading>
          {legal && showProvisionSource(node, articlePage) && (
            <LegalSourceLink legal={legal} className="text-xs" />
          )}
        </div>
        {targeted && (
          <p className="text-xs text-muted-foreground">
            {tx(
              `Effective from ${formatIsoDay(node.effective_from)}`,
              `Hiệu lực từ ${formatIsoDay(node.effective_from)}`,
            )}
            {node.effective_to &&
              tx(
                ` to ${formatIsoDay(node.effective_to)}`,
                ` đến ${formatIsoDay(node.effective_to)}`,
              )}
          </p>
        )}
        {text && text !== node.heading && (
          <p className="text-sm leading-relaxed">{text}</p>
        )}
        {!!backlinks?.length && <Backlinks entries={backlinks} />}
      </div>
      {children.length > 0 && (
        <div
          className={cn(
            "mt-3 space-y-3",
            node.kind !== "document" && "border-l pl-2 sm:pl-4",
          )}
        >
          {children.map((child) => (
            <Provision
              key={child.ref}
              node={child}
              selected={selected}
              childrenByRef={childrenByRef}
              citedBy={citedBy}
              articlePage={
                node.kind === "article" ? node.source_page : articlePage
              }
            />
          ))}
        </div>
      )}
    </section>
  )
}

const OUTLINE_SKELETONS = [
  { w: "w-20", indent: false },
  { w: "w-36", indent: false },
  { w: "w-32", indent: true },
  { w: "w-40", indent: true },
  { w: "w-28", indent: true },
  { w: "w-36", indent: false },
]

const ARTICLE_SKELETONS = [
  { title: "w-56", l1: "w-[94%]", l2: "w-[86%]", l3: "w-[58%]" },
  { title: "w-64", l1: "w-[90%]", l2: "w-[78%]", l3: "w-[48%]" },
  { title: "w-48", l1: "w-[92%]", l2: "w-[82%]", l3: "w-[64%]" },
  { title: "w-60", l1: "w-[88%]", l2: "w-[74%]", l3: "w-[52%]" },
]

function LawReaderSkeleton() {
  const { tx } = useI18n()
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label={tx("Loading legal document", "Đang tải văn bản pháp lý")}
      className="grid items-start gap-6 lg:grid-cols-[minmax(13rem,17rem)_minmax(0,1fr)]"
    >
      <nav
        aria-label={tx("Contents", "Mục lục")}
        className="max-h-72 overflow-y-auto rounded-lg border bg-card p-3 lg:sticky lg:top-4 lg:max-h-[75vh]"
      >
        <h2 className="px-2 pb-2 text-xs font-medium text-muted-foreground">
          {tx("Contents", "Mục lục")}
        </h2>
        <ul className="space-y-1.5">
          {OUTLINE_SKELETONS.map((item, i) => (
            <li key={i} className={cn("px-2 py-1", item.indent && "pl-5")}>
              <Skeleton className={cn("h-3.5", item.w)} />
            </li>
          ))}
        </ul>
      </nav>
      <div className="space-y-4">
        <div className="space-y-2 px-3 py-2">
          <Skeleton className="h-5 w-24" />
          <Skeleton className="h-4 w-[86%]" />
          <Skeleton className="h-4 w-[64%]" />
        </div>
        {ARTICLE_SKELETONS.map((art, i) => (
          <section key={i} className="border-t pt-4">
            <div className="space-y-2 px-3 py-2">
              <Skeleton className={cn("h-5", art.title)} />
              <Skeleton className={cn("h-4", art.l1)} />
              <Skeleton className={cn("h-4", art.l2)} />
              <Skeleton className={cn("h-4", art.l3)} />
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}

function LawReader() {
  const { t, tx } = useI18n()
  const { docId } = Route.useParams()
  const hash = useLocation({ select: (location) => location.hash })
  const query = useQuery(lawDocumentQuery(docId))
  const selected = hash || docId
  const tree = query.data
  const outline = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!hash || !tree) return
    const nav = outline.current
    const current = nav?.querySelector("[aria-current=location]")
    if (nav && current) {
      nav.scrollTop +=
        current.getBoundingClientRect().top -
        nav.getBoundingClientRect().top -
        48
    }
    const element = document.getElementById(hash)
    element?.scrollIntoView({ block: "start" })
    element?.focus({ preventScroll: true })
  }, [hash, tree])

  const backAction = (
    <Button asChild variant="outline" size="sm">
      <Link to="/assistant">
        <ArrowLeft aria-hidden="true" className="size-4" />
        {t("nav.aml_assistant")}
      </Link>
    </Button>
  )

  if (query.isPending) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={<Skeleton className="h-7 w-72 sm:w-96" />}
          description={<Skeleton className="mt-0.5 h-4 w-44" />}
          actions={backAction}
        />
        <Skeleton className="h-4 w-96 max-w-full" />
        <LawReaderSkeleton />
      </div>
    )
  }

  if (!tree || query.isError) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={tx("Legal document", "Văn bản pháp lý")}
          actions={backAction}
        />
        <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
          <p role="alert">
            {tx(
              "Could not load the legal document.",
              "Không tải được văn bản pháp lý.",
            )}
          </p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void query.refetch()}
          >
            {t("common.retry")}
          </Button>
        </div>
      </div>
    )
  }

  const childrenByRef = provisionChildren(tree.nodes)
  const root = tree.nodes[0]
  return (
    <div className="space-y-6">
      <PageHeader
        title={tree.document.title}
        description={tree.document.doc_number}
        actions={backAction}
      />
      {tree.document.status_note && (
        <p className="max-w-3xl text-[13px] text-muted-foreground">
          {tree.document.status_note}
        </p>
      )}
      {hash && !tree.nodes.some((node) => node.ref === hash) && (
        <p role="status" className="text-sm text-muted-foreground">
          {tx(
            "The cited section could not be found in this document.",
            "Không tìm thấy mục được trích dẫn trong văn bản này.",
          )}
        </p>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(13rem,17rem)_minmax(0,1fr)]">
        <nav
          ref={outline}
          aria-label={tx("Contents", "Mục lục")}
          className="max-h-72 overflow-y-auto rounded-lg border bg-card p-3 lg:sticky lg:top-4 lg:max-h-[75vh]"
        >
          <h2 className="px-2 pb-2 text-xs font-medium text-muted-foreground">
            {tx("Contents", "Mục lục")}
          </h2>
          <ul className="space-y-1">
            {tree.nodes
              .filter((node) => node.kind !== "clause" && node.kind !== "point")
              .map((node) => (
                <li key={node.ref}>
                  <a
                    href={`#${node.ref}`}
                    aria-current={
                      selected.startsWith(`${node.ref}/K`) ||
                      selected === node.ref
                        ? "location"
                        : undefined
                    }
                    className={cn(
                      "block rounded-md px-2 py-1 text-xs leading-relaxed transition-colors hover:bg-accent aria-[current=location]:bg-accent aria-[current=location]:font-medium",
                      node.kind === "article" && "pl-5",
                    )}
                  >
                    {node.kind === "document"
                      ? tx("Full text", "Toàn văn")
                      : nodeTitle(node, tx)}
                  </a>
                </li>
              ))}
          </ul>
        </nav>
        {root && (
          <Provision
            node={root}
            selected={selected}
            childrenByRef={childrenByRef}
            citedBy={tree.cited_by}
          />
        )}
      </div>
    </div>
  )
}
