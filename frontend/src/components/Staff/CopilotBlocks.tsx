import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import { ArrowUpRight } from "lucide-react"
import { Fragment, useId, useState } from "react"

import type {
  ChatGlossaryBlock,
  ChatKpiBlock,
  ChatLegalBlock,
  ChatLegalEntry,
  ChatResponse,
  ChatRuleBlock,
  ChatSeriesBlock,
  ChatTableBlock,
  LegalNode,
} from "@/client"
import {
  lawDocumentQuery,
  provisionChildren,
  provisionMarker,
  provisionOpening,
} from "@/components/References/lawReader"
import {
  LegalRef,
  LegalSourceLink,
  REFERENCE_LINK_CLASS,
  RefText,
} from "@/components/References/RefText"
import {
  buildLegalMap,
  humanizeLegalRef,
  type References,
} from "@/components/References/references"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatIsoDay } from "@/lib/format"
import { cn } from "@/lib/utils"
import {
  buildLegalQuery,
  type CellFormat,
  formatCellValue,
  percentBarValue,
  RULE_CATEGORY_LABEL,
  RULE_ROLE_LABEL,
  sanitizeMarkdownHref,
} from "./copilotState"
import { formatRuleParameters } from "./ruleParameters"

type ChatBlock = NonNullable<ChatResponse["blocks"]>[number]
type BlockProps<T> = {
  block: T
  refs: References
}

function safeExternalUrl(raw: string | null | undefined): {
  href: string
  host: string
} | null {
  const safe = sanitizeMarkdownHref(raw)
  if (!safe?.external) return null
  try {
    return { href: safe.href, host: new URL(safe.href).hostname }
  } catch {
    return { href: safe.href, host: "" }
  }
}

const SM_COLS = {
  2: "sm:grid-cols-2",
  3: "sm:grid-cols-3",
  4: "sm:grid-cols-4",
}
const SM_SPAN = {
  1: "sm:col-span-1",
  2: "sm:col-span-2",
  3: "sm:col-span-3",
  4: "sm:col-span-4",
}

/** Two columns on a phone, up to four from `sm`; the last card spans what its row leaves
 * empty, so the grid has no blank cell. */
function kpiGrid(count: number): { grid: string; last: string } {
  const sm = count <= 2 ? 2 : count % 3 === 0 || count === 5 ? 3 : 4
  const phoneSpan = count % 2 === 1 ? "col-span-2" : ""
  const smLeft = count % sm
  const smSpan = SM_SPAN[(smLeft === 0 ? 1 : sm - smLeft + 1) as 1 | 2 | 3 | 4]
  return {
    grid: cn("grid-cols-2", SM_COLS[sm as 2 | 3 | 4]),
    last: cn(phoneSpan, phoneSpan || smLeft ? smSpan : ""),
  }
}

function KpiBlockCard({ block, refs }: BlockProps<ChatKpiBlock>) {
  const layout = kpiGrid(block.items.length)

  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <h3 className="border-b bg-muted/35 px-4 py-2 text-xs font-medium text-muted-foreground">
        <RefText text={block.title} refs={refs} />
      </h3>
      <div className={cn("grid -mr-px -mb-px bg-card", layout.grid)}>
        {block.items.map((item, index) => (
          <div
            key={item.label}
            className={cn(
              "flex flex-col justify-start gap-1 border-r border-b bg-card px-4 py-3",
              index === block.items.length - 1 && layout.last,
            )}
          >
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {item.tone && item.tone !== "neutral" && (
                <span
                  aria-hidden="true"
                  className="size-2 shrink-0 rounded-full"
                  style={{ background: `var(--outcome-${item.tone})` }}
                />
              )}
              <span className="truncate">
                <RefText text={item.label} refs={refs} />
              </span>
            </div>
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="text-base font-semibold tabular-nums text-foreground">
                <RefText
                  text={formatCellValue(
                    item.value,
                    (item.format ?? "text") as CellFormat,
                  )}
                  refs={refs}
                />
              </span>
              {item.delta_pct !== null && item.delta_pct !== undefined && (
                <span className="text-xs tabular-nums text-muted-foreground">
                  {item.delta_pct > 0 ? "+" : ""}
                  {formatCellValue(item.delta_pct, "pct")}
                </span>
              )}
            </div>
            {item.note && (
              <div className="text-xs text-muted-foreground">
                {item.note.split(" · ").map((part, i) => (
                  <Fragment key={part}>
                    {i > 0 && " · "}
                    <span className="whitespace-nowrap">
                      <RefText text={part} refs={refs} />
                    </span>
                  </Fragment>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

const shortDay = (iso: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(iso)
    ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}`
    : iso

function SeriesBlockCard({ block, refs }: BlockProps<ChatSeriesBlock>) {
  const fmt = (block.metric_format ?? "int") as CellFormat

  if (block.points.length === 0) {
    return (
      <section className="overflow-hidden rounded-md border bg-card">
        <h3 className="border-b bg-muted/35 px-4 py-2 text-xs font-medium text-muted-foreground">
          <RefText text={block.title} refs={refs} />
        </h3>
        <p className="px-4 py-4 text-xs text-muted-foreground">
          Không có điểm dữ liệu.
        </p>
      </section>
    )
  }

  const hasGroups = block.points.some((p) => Boolean(p.group))
  const maxVal = block.points.reduce(
    (max, point) => Math.max(max, point.value),
    Math.max(block.threshold ?? 0, 1e-6),
  )

  if (hasGroups) {
    return (
      <section className="overflow-hidden rounded-md border bg-card">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
          <h3 className="text-xs font-medium text-muted-foreground">
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.threshold !== null && block.threshold !== undefined && (
            <span className="text-xs tabular-nums text-muted-foreground">
              Ngưỡng {formatCellValue(block.threshold, fmt)}
            </span>
          )}
        </div>
        <div className="flex flex-col gap-2 p-4">
          {block.points.map((p, idx) => {
            const pct = Math.max(
              2,
              Math.min(100, (Math.max(0, p.value) / maxVal) * 100),
            )
            return (
              <div
                key={`${p.label}-${p.group ?? ""}-${idx}`}
                className="grid grid-cols-[minmax(0,7.5rem)_1fr_auto] items-center gap-3 text-xs sm:grid-cols-[10rem_1fr_auto]"
              >
                <span className="break-words tabular-nums text-muted-foreground">
                  <RefText
                    text={[shortDay(p.label), p.group]
                      .filter(Boolean)
                      .join(" · ")}
                    refs={refs}
                  />
                </span>
                <div className="h-2 overflow-hidden rounded-sm bg-muted">
                  <div
                    className={cn(
                      "h-full",
                      p.flagged ? "bg-foreground" : "bg-foreground/40",
                    )}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="font-medium tabular-nums">
                  {formatCellValue(p.value, fmt)}
                </span>
              </div>
            )
          })}
        </div>
      </section>
    )
  }

  const W = 720
  const H = 188
  const pad = { top: 26, right: 16, bottom: 26, left: 56 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const n = block.points.length
  const slot = cw / Math.max(n, 1)
  const barW = Math.min(44, slot * 0.72)
  const y = (v: number) => pad.top + ch - (Math.max(0, v) / maxVal) * ch
  const tickIndices =
    n <= 8
      ? block.points.map((_, i) => i)
      : Array.from(
          new Set([
            0,
            Math.floor((n - 1) / 3),
            Math.floor(((n - 1) * 2) / 3),
            n - 1,
          ]),
        )

  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
        <h3 className="text-xs font-medium text-muted-foreground">
          <RefText text={block.title} refs={refs} />
        </h3>
        <span className="text-xs tabular-nums text-muted-foreground">
          <RefText text={block.metric_label} refs={refs} />
          {block.threshold !== null && block.threshold !== undefined
            ? ` · Ngưỡng ${formatCellValue(block.threshold, fmt)}`
            : ""}
        </span>
      </div>
      <div className="p-4">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width="100%"
          className="block h-auto w-full text-foreground"
          role="img"
          aria-label={block.title}
        >
          <title>{block.title}</title>
          {[0, 0.5, 1].map((t) => {
            const py = pad.top + ch * (1 - t)
            return (
              <g key={t}>
                <line
                  x1={pad.left}
                  x2={W - pad.right}
                  y1={py}
                  y2={py}
                  stroke="currentColor"
                  strokeOpacity="0.1"
                />
                <text
                  x={pad.left - 8}
                  y={py + 3}
                  textAnchor="end"
                  className="fill-muted-foreground text-[11px] tabular-nums"
                >
                  {formatCellValue(maxVal * t, fmt)}
                </text>
              </g>
            )
          })}
          {block.threshold !== null && block.threshold !== undefined && (
            <line
              x1={pad.left}
              x2={W - pad.right}
              y1={y(block.threshold)}
              y2={y(block.threshold)}
              stroke="currentColor"
              strokeOpacity="0.45"
              strokeDasharray="4 4"
            />
          )}
          {block.points.map((p, idx) => {
            const cx = pad.left + slot * idx + slot / 2
            const barTop = y(p.value)
            const barH = Math.max(2, pad.top + ch - barTop)
            return (
              <g key={`${p.label}-${idx}`}>
                <rect
                  x={cx - barW / 2}
                  y={barTop}
                  width={barW}
                  height={barH}
                  rx={2}
                  fill="currentColor"
                  fillOpacity={p.flagged ? 0.9 : 0.35}
                >
                  <title>{`${formatIsoDay(p.label)}: ${formatCellValue(p.value, fmt)}`}</title>
                </rect>
                {n <= 10 && (
                  <text
                    x={cx}
                    y={barTop - 7}
                    textAnchor="middle"
                    className="fill-foreground text-[10px] font-medium tabular-nums"
                  >
                    {formatCellValue(p.value, fmt)}
                  </text>
                )}
              </g>
            )
          })}
          {tickIndices.map((idx) => {
            const p = block.points[idx]
            if (!p) return null
            const cx = pad.left + slot * idx + slot / 2
            return (
              <text
                key={`${p.label}-${idx}`}
                x={cx}
                y={H - 6}
                textAnchor="middle"
                className="fill-muted-foreground text-[11px] tabular-nums"
              >
                {shortDay(p.label)}
              </text>
            )
          })}
        </svg>
      </div>
    </section>
  )
}

const TABLE_PREVIEW_ROWS = 5

function TableBlockCard({ block, refs }: BlockProps<ChatTableBlock>) {
  const headingId = useId()
  const [expanded, setExpanded] = useState(false)
  const hidden = expanded
    ? 0
    : Math.max(0, block.rows.length - TABLE_PREVIEW_ROWS)
  const rows = hidden ? block.rows.slice(0, TABLE_PREVIEW_ROWS) : block.rows

  return (
    <section
      aria-labelledby={headingId}
      className="overflow-hidden rounded-md border bg-card"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2 text-xs">
        <div className="flex flex-col gap-0.5">
          <h3 id={headingId} className="font-medium text-muted-foreground">
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.subtitle && (
            <span className="text-xs text-muted-foreground/80">
              <RefText text={block.subtitle} refs={refs} />
            </span>
          )}
        </div>
        <span className="tabular-nums text-muted-foreground">
          {block.rows.length.toLocaleString("vi-VN")} dòng
        </span>
      </div>
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/30 hover:bg-muted/30">
              {block.columns.map((col) => (
                <TableHead
                  key={col.key}
                  scope="col"
                  className={cn(
                    "h-8 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground",
                    col.align === "right" && "text-right",
                  )}
                >
                  <RefText text={col.label} refs={refs} />
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {block.rows.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={Math.max(1, block.columns.length)}
                  className="px-3 py-4 text-center text-xs text-muted-foreground"
                >
                  Không có dữ liệu.
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row, rowIdx) => (
                <TableRow key={rowIdx} className="hover:bg-muted/35">
                  {block.columns.map((col) => {
                    const raw = row[col.key]
                    const fmt = (col.format ?? "text") as CellFormat
                    const formatted = formatCellValue(raw, fmt)
                    const percent = percentBarValue(raw, fmt)

                    return (
                      <TableCell
                        key={col.key}
                        className={cn(
                          "px-3 py-2 text-xs align-top",
                          col.align === "right" &&
                            "text-right whitespace-nowrap tabular-nums",
                          col.format === "code" &&
                            "font-mono whitespace-nowrap",
                          col.align !== "right" &&
                            col.format !== "code" &&
                            "max-w-[260px] break-words whitespace-normal",
                        )}
                      >
                        {percent !== null ? (
                          <span className="inline-flex items-center justify-end gap-2">
                            <span
                              aria-hidden="true"
                              className="hidden h-1.5 w-10 overflow-hidden rounded-sm bg-muted sm:inline-block"
                            >
                              <span
                                className="block h-full bg-foreground/70"
                                style={{ width: `${percent}%` }}
                              />
                            </span>
                            <span>{formatted}</span>
                          </span>
                        ) : fmt === "text" || fmt === "code" ? (
                          <RefText text={formatted} refs={refs} />
                        ) : (
                          formatted
                        )}
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
      {block.rows.length > TABLE_PREVIEW_ROWS && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
          className="w-full border-t px-3 py-2 text-left text-xs text-muted-foreground hover:bg-muted/35 hover:text-foreground"
        >
          {expanded
            ? "Thu gọn"
            : `Xem thêm ${hidden.toLocaleString("vi-VN")} dòng`}
        </button>
      )}
    </section>
  )
}

function RuleBlockCard({ block, refs }: BlockProps<ChatRuleBlock>) {
  const legalBasis = buildLegalMap(
    (block.legal_refs ?? []).flatMap((ref) =>
      ref.article_ref && ref.url
        ? [{ ref: ref.article_ref, path: ref.article, source_url: ref.url }]
        : [],
    ),
  )
  const readMore = (block.references ?? [])
    .map((ref) => {
      const checked = safeExternalUrl(ref.url)
      return checked ? { ...ref, ...checked } : null
    })
    .filter((ref): ref is NonNullable<typeof ref> => ref !== null)

  return (
    <section className="flex flex-col gap-3 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <RefText text={block.rule_id} refs={refs} />
          <h3 className="font-medium text-foreground">
            <RefText text={block.name_vi} refs={refs} />
          </h3>
        </div>
        <span className="text-xs text-muted-foreground">
          {RULE_CATEGORY_LABEL[block.category] ?? block.category} ·{" "}
          {RULE_ROLE_LABEL[block.role] ?? block.role}
        </span>
      </div>
      <p className="text-sm leading-relaxed break-words text-foreground">
        <RefText text={block.exact_logic} refs={refs} />
      </p>
      {block.parameters && block.parameters.length > 0 && (
        <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1.5 rounded-md border bg-muted/25 px-3 py-2.5 text-sm">
          {formatRuleParameters(block.parameters).map((p) => (
            <div key={p.key} className="contents">
              <dt className="text-muted-foreground">{p.label}</dt>
              <dd className="text-right tabular-nums text-foreground">
                <RefText text={p.value} refs={refs} />
              </dd>
            </div>
          ))}
        </dl>
      )}
      <p className="text-xs text-muted-foreground">
        <RefText text={block.reviewer_guidance} refs={refs} />
      </p>
      {legalBasis.size > 0 && (
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Căn cứ pháp lý:</span>
          {[...legalBasis.values()].map((legal) => (
            <span key={legal.ref}>
              <LegalRef legal={legal} />
            </span>
          ))}
        </div>
      )}
      {readMore.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Đọc thêm:</span>
          {readMore.map((ref) => (
            <a
              key={ref.href}
              href={ref.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-muted-foreground"
            >
              <span>{ref.title}</span>
              <ArrowUpRight aria-hidden="true" className="size-3" />
            </a>
          ))}
        </div>
      )}
    </section>
  )
}

function LegalPassages({
  nodes,
  childMap,
  highlights,
}: {
  nodes: readonly LegalNode[]
  childMap: ReadonlyMap<string, LegalNode[]>
  highlights: ReadonlySet<string>
}) {
  return (
    <ul className="space-y-2.5">
      {nodes.map((node) => {
        const parts = childMap.get(node.ref) ?? []
        const legal = buildLegalMap([node]).get(node.ref.toLowerCase())
        const marker = provisionMarker(node)
        return (
          <li key={node.ref} className="grid grid-cols-[1.75rem_minmax(0,1fr)]">
            <span className="tabular-nums">
              {legal ? (
                <LegalRef legal={legal} label={marker} showSource={false} />
              ) : (
                marker
              )}
            </span>
            <div className="space-y-2.5">
              <p className={cn(highlights.has(node.ref) && "font-medium")}>
                {provisionOpening(node, parts)}
              </p>
              {parts.length > 0 && (
                <LegalPassages
                  nodes={parts}
                  childMap={childMap}
                  highlights={highlights}
                />
              )}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

const LEGAL_PREVIEW_COUNT = 4

function LegalEntryCard({
  entry,
  refs,
  highlights,
}: {
  entry: ChatLegalEntry
  refs: References
  highlights: ReadonlySet<string>
}) {
  const legal = refs.citedLegal?.get(entry.ref.toLowerCase())
  const [docId] = entry.ref.split("/")
  const shouldLoad = Boolean(legal && entry.parts?.length)
  const query = useQuery({ ...lawDocumentQuery(docId), enabled: shouldLoad })
  const nodes = query.data?.nodes ?? []
  const provision = nodes.find((node) => node.ref === entry.ref)
  const childMap = provisionChildren(nodes)
  const parts = childMap.get(entry.ref) ?? []
  const isLong = parts.length > LEGAL_PREVIEW_COUNT
  const isHighlighted = (node: LegalNode) =>
    highlights.has(node.ref) ||
    (childMap.get(node.ref) ?? []).some((child) => highlights.has(child.ref))
  const citedOutsidePreview = parts
    .slice(LEGAL_PREVIEW_COUNT - 1)
    .filter(isHighlighted)
  const preview =
    isLong && citedOutsidePreview.length
      ? [
          ...parts.slice(
            0,
            Math.max(0, LEGAL_PREVIEW_COUNT - citedOutsidePreview.length),
          ),
          ...citedOutsidePreview,
        ]
      : parts.slice(0, LEGAL_PREVIEW_COUNT)
  const text = provision ? provisionOpening(provision, parts) : entry.text
  const heading = humanizeLegalRef(entry.heading)
  const articleLabel = provision?.kind === "article" ? provision.label : null
  const title = articleLabel ? `${articleLabel} · ${heading}` : heading

  return (
    <article className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b pb-2.5">
        <div>
          <h3 className="font-medium text-foreground">
            {legal ? (
              <LegalRef legal={legal} label={title} showSource={false} />
            ) : (
              title
            )}
          </h3>
          <p className="text-xs tabular-nums text-muted-foreground">
            {entry.document_title ?? humanizeLegalRef(entry.doc_number)}
            {entry.effective_from &&
              ` · Hiệu lực từ ${formatIsoDay(entry.effective_from)}`}
          </p>
        </div>
        {legal && <LegalSourceLink legal={legal} className="text-xs" />}
      </div>
      <div className="max-w-prose space-y-2.5 break-words leading-relaxed">
        {shouldLoad && query.isPending ? (
          <div className="flex flex-col gap-2 py-0.5">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-11/12" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : (
          <>
            {text && (
              <p
                className={cn(
                  "whitespace-pre-wrap",
                  /\/K/.test(entry.ref) && "font-medium",
                )}
              >
                {text}
              </p>
            )}
            {preview.length > 0 && (
              <LegalPassages
                nodes={preview}
                childMap={childMap}
                highlights={highlights}
              />
            )}
          </>
        )}
      </div>
      {isLong && legal && (
        <Link
          className={cn(REFERENCE_LINK_CLASS, "w-fit text-sm")}
          to="/laws/$docId"
          params={{ docId: legal.ref.split("/")[0] }}
          hash={legal.ref}
        >
          Xem toàn bộ{" "}
          {articleLabel ?? (provision?.label.toLowerCase() || "điều khoản")}
        </Link>
      )}
    </article>
  )
}

function LegalBlockCard({
  block,
  refs,
  highlights,
}: BlockProps<ChatLegalBlock> & {
  highlights: ReadonlySet<string>
}) {
  return (
    <section className="flex flex-col gap-3">
      {block.entries.map((entry) => (
        <LegalEntryCard
          key={entry.ref}
          entry={entry}
          refs={refs}
          highlights={highlights}
        />
      ))}
    </section>
  )
}

function GlossaryBlockCard({
  block,
  refs,
  onAsk,
}: BlockProps<ChatGlossaryBlock> & {
  onAsk: (q: string) => void
}) {
  const safeExternalRefs = (block.external_refs ?? [])
    .map((ref) => {
      const checked = safeExternalUrl(ref.url)
      return checked ? { ...ref, ...checked } : null
    })
    .filter((ref): ref is NonNullable<typeof ref> => ref !== null)

  return (
    <section className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <h3 className="font-medium text-foreground">
          <RefText text={block.term_vi} refs={refs} />
        </h3>
        {block.term_en && (
          <span className="text-xs text-muted-foreground">
            <RefText text={block.term_en} refs={refs} />
          </span>
        )}
      </div>
      <p className="max-w-prose leading-relaxed break-words text-foreground">
        <RefText text={block.definition_vi} refs={refs} />
      </p>
      {block.relevance_in_system && (
        <p className="text-xs leading-relaxed text-muted-foreground">
          <span className="font-medium text-foreground">Trong hệ thống: </span>
          <RefText text={block.relevance_in_system} refs={refs} />
        </p>
      )}
      {block.related_rule_ids && block.related_rule_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">Quy chuẩn liên quan:</span>
          {block.related_rule_ids.map((rid) => (
            <RefText key={rid} text={rid} refs={refs} />
          ))}
        </div>
      )}
      {block.legal_refs && block.legal_refs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          {block.legal_refs.map((ref) => {
            const id = ref.article_ref
            const legal = id
              ? refs.citedLegal?.get(id.toLowerCase())
              : undefined
            const label = id
              ? humanizeLegalRef(id)
              : [ref.doc_number, ref.article].filter(Boolean).join(" · ")
            return (
              <div
                key={id ?? label}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <span className="text-muted-foreground">
                  {legal ? (
                    <LegalRef legal={legal} label={label} showSource={false} />
                  ) : (
                    label
                  )}
                  {ref.effective_from
                    ? ` (hiệu lực ${formatIsoDay(ref.effective_from)})`
                    : ""}
                </span>
                {id && (
                  <button
                    type="button"
                    onClick={() => onAsk(buildLegalQuery(id))}
                    className="text-xs underline underline-offset-4 hover:text-foreground"
                  >
                    Hỏi Trợ lý
                  </button>
                )}
              </div>
            )
          })}
        </div>
      )}
      {safeExternalRefs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          <div className="font-medium text-muted-foreground">
            Tài liệu tham chiếu
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {safeExternalRefs.map((ref) => (
              <a
                key={ref.href}
                href={ref.href}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-muted-foreground underline underline-offset-4 hover:text-foreground"
              >
                {ref.title}
                <ArrowUpRight aria-hidden="true" className="size-3" />
              </a>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

export function ChatBlockView({
  block,
  refs,
  onAsk,
  highlights,
}: BlockProps<ChatBlock> & {
  highlights: ReadonlySet<string>
  onAsk: (q: string) => void
}) {
  if (block.kind === "kpi") return <KpiBlockCard block={block} refs={refs} />
  if (block.kind === "table")
    return <TableBlockCard block={block} refs={refs} />
  if (block.kind === "series")
    return <SeriesBlockCard block={block} refs={refs} />
  if (block.kind === "rule") return <RuleBlockCard block={block} refs={refs} />
  if (block.kind === "legal")
    return <LegalBlockCard block={block} refs={refs} highlights={highlights} />
  return <GlossaryBlockCard block={block} refs={refs} onAsk={onAsk} />
}
