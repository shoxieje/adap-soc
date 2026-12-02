import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useLocation } from "@tanstack/react-router"
import { ArrowLeft } from "lucide-react"
import { useEffect, useRef } from "react"

import { CopilotService, type LawBacklink, type LegalNode } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import {
  LegalSourceLink,
  REFERENCE_LINK_CLASS,
  RuleRef,
} from "@/components/References/RefText"
import { buildLegalMap, buildRuleMap } from "@/components/References/references"
import { Button } from "@/components/ui/button"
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
  head: () => ({ meta: [{ title: "Văn bản pháp lý · Agentic KYC/AML" }] }),
})

function nodeTitle(node: LegalNode) {
  if (node.kind === "document") return "Lời dẫn"
  return node.heading === node.label
    ? node.label
    : `${node.label} · ${node.heading}`
}

function nodeText(node: LegalNode, children: LegalNode[]) {
  // The manifest also exposes each provision as a verbatim whole. In the tree,
  // show its opening text, then render the separately addressable paragraphs.
  const first = children[0]
  if (first?.kind !== "point" && first?.kind !== "clause") return node.text
  const label = first.label.slice(first.label.lastIndexOf(" ") + 1)
  const marker = `${label}${first.kind === "clause" ? "." : ")"} ${first.text}`
  const start = node.text.indexOf(marker)
  return start < 0 ? node.text : node.text.slice(0, start).trimEnd()
}

function Backlinks({ entries }: { entries: LawBacklink[] }) {
  const rules = buildRuleMap(
    entries
      .filter((entry) => entry.kind === "rule")
      .map(({ id, label }) => ({ ruleId: id, nameVi: label })),
  )
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs">
      <span className="text-muted-foreground">Được dẫn bởi</span>
      <ul className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        {entries.map((entry) => {
          const rule = rules.get(entry.id)
          return (
            <li key={`${entry.kind}:${entry.id}`}>
              {entry.kind === "glossary" ? (
                <Link
                  to="/copilot"
                  search={{ q: `Thuật ngữ ${entry.label} nghĩa là gì?` }}
                  className={REFERENCE_LINK_CLASS}
                  aria-label={`Tra từ điển: ${entry.label}`}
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
}: {
  node: LegalNode
  selected: string
  childrenByRef: Map<string, LegalNode[]>
  citedBy?: Record<string, LawBacklink[]>
}) {
  const children = childrenByRef.get(node.ref) ?? []
  const text = nodeText(node, children)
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
          "scroll-mt-6 space-y-2 rounded-md px-3 py-2",
          targeted && "bg-accent ring-2 ring-ring",
        )}
      >
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <Heading className="font-medium text-foreground">
            {nodeTitle(node)}
          </Heading>
          {legal && (
            <LegalSourceLink
              legal={legal}
              label={`Xem bản gốc (trang ${node.source_page})`}
              className="text-xs"
            />
          )}
        </div>
        {targeted && (
          <p className="text-xs text-muted-foreground">
            Hiệu lực từ {node.effective_from}
            {node.effective_to && ` đến ${node.effective_to}`}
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
            />
          ))}
        </div>
      )}
    </section>
  )
}

function LawReader() {
  const { docId } = Route.useParams()
  const hash = useLocation({ select: (location) => location.hash })
  const query = useQuery({
    queryKey: ["legal-document", docId],
    queryFn: async () =>
      (await CopilotService.readLaw({ path: { doc_id: docId } })).data,
    retry: false,
  })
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

  if (query.isPending) return <p role="status">Đang tải văn bản pháp lý…</p>
  if (!tree || query.isError) {
    return (
      <div className="space-y-3">
        <p role="alert">Không tải được văn bản pháp lý.</p>
        <Button variant="outline" onClick={() => void query.refetch()}>
          Thử lại
        </Button>
      </div>
    )
  }

  const childrenByRef = new Map<string, LegalNode[]>()
  for (const node of tree.nodes) {
    if (node.parent) {
      const children = childrenByRef.get(node.parent) ?? []
      children.push(node)
      childrenByRef.set(node.parent, children)
    }
  }
  const root = tree.nodes[0]
  return (
    <div className="space-y-6">
      <PageHeader
        title={tree.document.title}
        description={tree.document.doc_number}
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/copilot">
              <ArrowLeft aria-hidden="true" className="size-4" />
              Trợ lý AML
            </Link>
          </Button>
        }
      />
      {tree.document.status_note && (
        <p className="max-w-3xl text-sm text-muted-foreground">
          {tree.document.status_note}
        </p>
      )}
      {hash && !tree.nodes.some((node) => node.ref === hash) && (
        <p role="status" className="text-sm text-muted-foreground">
          Không tìm thấy mục được trích dẫn trong văn bản này.
        </p>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(13rem,17rem)_minmax(0,1fr)]">
        <nav
          ref={outline}
          aria-label="Mục lục"
          className="max-h-72 overflow-y-auto rounded-md border p-3 lg:sticky lg:top-4 lg:max-h-[75vh]"
        >
          <h2 className="px-2 pb-2 text-sm font-semibold">Mục lục</h2>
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
                      "block rounded-sm px-2 py-1 text-xs leading-relaxed hover:bg-accent aria-[current=location]:bg-accent",
                      node.kind === "article" && "pl-5",
                    )}
                  >
                    {node.kind === "document" ? "Toàn văn" : nodeTitle(node)}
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
