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
import { getLocale, intlLocale, useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import {
  buildLegalQuery,
  type CellFormat,
  formatCellValue,
  groupReasons,
  percentBarValue,
  RULE_CATEGORY_LABEL,
  RULE_ROLE_LABEL,
  sanitizeMarkdownHref,
} from "./assistantState"
import { formatRuleParameters } from "./ruleParameters"

type ChatBlock = NonNullable<ChatResponse["blocks"]>[number]

/** Every result card: one surface, its title as a quiet caption inside it. */
const CARD = "overflow-hidden rounded-lg border bg-card"
const CARD_HEAD =
  "flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 px-4 pt-3 pb-2 text-xs"
const CARD_TITLE = "font-medium text-foreground"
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

/** Two figures a row on a phone; from `sm`, four when they fill rows of four, else three. */
const kpiCols = (count: number) =>
  count % 4 === 0 ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-2 sm:grid-cols-3"

function KpiBlockCard({ block, refs }: BlockProps<ChatKpiBlock>) {
  return (
    <section className={CARD}>
      <div className={CARD_HEAD}>
        <h3 className={CARD_TITLE}>
          <RefText text={block.title} refs={refs} />
        </h3>
      </div>
      <dl
        className={cn(
          "grid gap-x-6 gap-y-4 px-4 pt-1 pb-4",
          kpiCols(block.items.length),
        )}
      >
        {block.items.map((item) => (
          <div key={item.label} className="flex min-w-0 flex-col gap-0.5">
            <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {item.tone && item.tone !== "neutral" && (
                <span
                  aria-hidden="true"
                  className="size-1.5 shrink-0 rounded-full"
                  style={{ background: `var(--outcome-${item.tone})` }}
                />
              )}
              <span className="truncate">
                <RefText text={item.label} refs={refs} />
              </span>
            </dt>
            <dd className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-lg font-semibold tracking-tight tabular-nums text-foreground">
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
            </dd>
            {item.note && (
              <dd className="text-xs text-muted-foreground">
                {item.note.split(" · ").map((part, i) => (
                  <Fragment key={part}>
                    {i > 0 && " · "}
                    <span className="whitespace-nowrap">
                      <RefText text={part} refs={refs} />
                    </span>
                  </Fragment>
                ))}
              </dd>
            )}
          </div>
        ))}
      </dl>
    </section>
  )
}

function shortDay(iso: string): string {
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!m) return iso
  if (getLocale() === "vi") return `${m[3]}/${m[2]}`
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  return d.toLocaleDateString(intlLocale(), { month: "short", day: "numeric" })
}

function SeriesBlockCard({ block, refs }: BlockProps<ChatSeriesBlock>) {
  const { tx } = useI18n()
  const fmt = (block.metric_format ?? "int") as CellFormat

  if (block.points.length === 0) {
    return (
      <section className={CARD}>
        <div className={CARD_HEAD}>
          <h3 className={CARD_TITLE}>
            <RefText text={block.title} refs={refs} />
          </h3>
        </div>
        <p className="px-4 pb-4 text-xs text-muted-foreground">
          {tx("No data points.", "Không có điểm dữ liệu.")}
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
      <section className={CARD}>
        <div className={CARD_HEAD}>
          <h3 className={CARD_TITLE}>
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.threshold !== null && block.threshold !== undefined && (
            <span className="text-xs tabular-nums text-muted-foreground">
              {tx("Threshold", "Ngưỡng")}{" "}
              {formatCellValue(block.threshold, fmt)}
            </span>
          )}
        </div>
        <div className="flex flex-col gap-2 px-4 pt-1 pb-4">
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
    <section className={CARD}>
      <div className={CARD_HEAD}>
        <h3 className={CARD_TITLE}>
          <RefText text={block.title} refs={refs} />
        </h3>
        <span className="text-xs tabular-nums text-muted-foreground">
          <RefText text={block.metric_label} refs={refs} />
          {block.threshold !== null && block.threshold !== undefined
            ? ` · ${tx("Threshold", "Ngưỡng")} ${formatCellValue(block.threshold, fmt)}`
            : ""}
        </span>
      </div>
      <div className="px-4 pt-1 pb-3">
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

const REASON_PREVIEW = 3

/** A reasons cell as a short list: each family once with its first values, the rest on demand. */
function ReasonList({ text, refs }: { text: string; refs: References }) {
  const { tx } = useI18n()
  const [all, setAll] = useState(false)
  const groups = groupReasons(text)
  const shown = all ? groups : groups.slice(0, REASON_PREVIEW)
  const cut = (values: string[]) =>
    all ? values : values.slice(0, REASON_PREVIEW)
  const hidden =
    groups.length -
    shown.length +
    shown.reduce((n, g) => n + g.values.length - cut(g.values).length, 0)
  return (
    <ul className="flex flex-col gap-1">
      {shown.map((g) => (
        <li key={g.label} className="leading-snug">
          <span className="text-foreground">
            <RefText text={g.label} refs={refs} />
          </span>
          {g.values.length > 0 && (
            <span className="text-muted-foreground">
              {": "}
              <RefText text={cut(g.values).join(", ")} refs={refs} />
              {cut(g.values).length < g.values.length && "…"}
            </span>
          )}
        </li>
      ))}
      {hidden > 0 && (
        <li>
          <button
            type="button"
            onClick={() => setAll(true)}
            className="text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
          >
            {tx(`Show ${hidden} more`, `Xem thêm ${hidden}`)}
          </button>
        </li>
      )}
    </ul>
  )
}

const TABLE_PREVIEW_ROWS = 5

function TableBlockCard({ block, refs }: BlockProps<ChatTableBlock>) {
  const { tx, intlLocale } = useI18n()
  const headingId = useId()
  const [expanded, setExpanded] = useState(false)
  const hidden = expanded
    ? 0
    : Math.max(0, block.rows.length - TABLE_PREVIEW_ROWS)
  const rows = hidden ? block.rows.slice(0, TABLE_PREVIEW_ROWS) : block.rows

  return (
    <section aria-labelledby={headingId} className={CARD}>
      <div className={CARD_HEAD}>
        <div className="flex flex-col gap-0.5">
          <h3 id={headingId} className={CARD_TITLE}>
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.subtitle && (
            <span className="text-muted-foreground">
              <RefText text={block.subtitle} refs={refs} />
            </span>
          )}
        </div>
        <span className="tabular-nums text-muted-foreground">
          {tx(
            `${block.rows.length.toLocaleString(intlLocale)} ${block.rows.length === 1 ? "row" : "rows"}`,
            `${block.rows.length.toLocaleString(intlLocale)} dòng`,
          )}
        </span>
      </div>
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="border-y bg-muted/40 hover:bg-muted/40">
              {block.columns.map((col) => (
                <TableHead
                  key={col.key}
                  scope="col"
                  className={cn(
                    "h-8 px-3 text-xs font-normal whitespace-nowrap text-muted-foreground first:pl-4 last:pr-4",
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
                  {tx("No data.", "Không có dữ liệu.")}
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row, rowIdx) => (
                <TableRow key={rowIdx} className="hover:bg-muted/30">
                  {block.columns.map((col) => {
                    const raw = row[col.key]
                    const fmt = (col.format ?? "text") as CellFormat
                    const formatted = formatCellValue(raw, fmt)
                    const percent = percentBarValue(raw, fmt)

                    return (
                      <TableCell
                        key={col.key}
                        className={cn(
                          "px-3 py-2.5 text-xs align-top first:pl-4 last:pr-4",
                          col.align === "right" &&
                            "text-right whitespace-nowrap tabular-nums",
                          col.format === "code" &&
                            "font-mono whitespace-nowrap",
                          col.align !== "right" &&
                            col.format !== "code" &&
                            "max-w-[280px] min-w-[180px] break-words whitespace-normal",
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
                        ) : fmt === "text" && col.key.includes("reason") ? (
                          <ReasonList text={formatted} refs={refs} />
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
          className="w-full border-t px-4 py-2 text-left text-xs text-muted-foreground hover:bg-muted/30 hover:text-foreground"
        >
          {expanded
            ? tx("Show less", "Thu gọn")
            : tx(
                `Show ${hidden.toLocaleString(intlLocale)} more ${hidden === 1 ? "row" : "rows"}`,
                `Xem thêm ${hidden.toLocaleString(intlLocale)} dòng`,
              )}
        </button>
      )}
    </section>
  )
}

function RuleBlockCard({ block, refs }: BlockProps<ChatRuleBlock>) {
  const { tx } = useI18n()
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
    <section className="flex flex-col gap-3 rounded-lg border bg-card p-4 text-sm">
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
          <span className="text-muted-foreground">
            {tx("Legal basis:", "Căn cứ pháp lý:")}
          </span>
          {[...legalBasis.values()].map((legal) => (
            <span key={legal.ref}>
              <LegalRef legal={legal} />
            </span>
          ))}
        </div>
      )}
      {readMore.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">
            {tx("Read more:", "Đọc thêm:")}
          </span>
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
  const { tx } = useI18n()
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
    <article className="flex flex-col gap-2.5 rounded-lg border bg-card p-4 text-sm">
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
              tx(
                ` · Effective ${formatIsoDay(entry.effective_from)}`,
                ` · Hiệu lực từ ${formatIsoDay(entry.effective_from)}`,
              )}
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
          {tx(
            `View full ${articleLabel ?? (provision?.label.toLowerCase() || "provision")}`,
            `Xem toàn bộ ${articleLabel ?? (provision?.label.toLowerCase() || "điều khoản")}`,
          )}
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
  const { tx } = useI18n()
  const safeExternalRefs = (block.external_refs ?? [])
    .map((ref) => {
      const checked = safeExternalUrl(ref.url)
      return checked ? { ...ref, ...checked } : null
    })
    .filter((ref): ref is NonNullable<typeof ref> => ref !== null)

  return (
    <section className="flex flex-col gap-2.5 rounded-lg border bg-card p-4 text-sm">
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
          <span className="font-medium text-foreground">
            {tx("In this system: ", "Trong hệ thống: ")}
          </span>
          <RefText text={block.relevance_in_system} refs={refs} />
        </p>
      )}
      {block.related_rule_ids && block.related_rule_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">
            {tx("Related rules:", "Quy chuẩn liên quan:")}
          </span>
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
                    ? tx(
                        ` (effective ${formatIsoDay(ref.effective_from)})`,
                        ` (hiệu lực ${formatIsoDay(ref.effective_from)})`,
                      )
                    : ""}
                </span>
                {id && (
                  <button
                    type="button"
                    onClick={() => onAsk(buildLegalQuery(id))}
                    className="text-xs underline underline-offset-4 hover:text-foreground"
                  >
                    {tx("Ask Assistant", "Hỏi Trợ lý")}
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
            {tx("Reference documents", "Tài liệu tham chiếu")}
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
