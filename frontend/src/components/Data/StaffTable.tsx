import { keepPreviousData, useQuery } from "@tanstack/react-query"
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Columns3,
  Search,
  X,
} from "lucide-react"
import { type ReactNode, useEffect, useMemo, useState } from "react"

import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetTitle,
} from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

// One table for every staff list (traces, accounts, transactions, cases, people), shaped like
// an observability console: filters with counts on the left, search, a column chooser,
// sortable columns, pages, and a row that opens a side panel.

export interface Column<T> {
  id: string
  label: string
  cell: (row: T) => ReactNode
  /** Sort by this column (the source decides how). */
  sortable?: boolean
  align?: "left" | "right"
  /** Off until the reader turns it on in Cột. */
  hidden?: boolean
  className?: string
}

/** A filter on the left: its values and how many rows have each. */
export interface Facet {
  id: string
  label: string
  /** Single-choice facet (e.g. a server API taking one status enum). */
  single?: boolean
  values: { value: string; label: string; count: number | null }[]
}

export interface ViewState {
  q: string
  filters: Record<string, string[]>
  sort: { id: string; desc: boolean } | null
  page: number // from 0
  size: number
}

export interface ViewPage<T> {
  rows: T[]
  total: number
  facets: Facet[]
}

export type Source<T> = (state: ViewState) => Promise<ViewPage<T>>

const SIZES = [25, 50, 100]
const SKELETON_ROWS = [0, 1, 2, 3, 4, 5]
const LEFT_SKEL_WIDTHS = ["w-28", "w-36", "w-24", "w-32", "w-20", "w-28"]
const RIGHT_SKEL_WIDTHS = ["w-14", "w-16", "w-12", "w-16", "w-14", "w-12"]
const FILTER_SKEL_WIDTHS = ["w-20", "w-24", "w-16", "w-28"]

export interface FacetPlaceholder {
  label: string
  rows?: number
}

export function StaffTable<T>({
  id,
  title,
  columns,
  source,
  rowId,
  detail,
  openId,
  onOpenChange,
  detailById,
  searchHint = "Tìm",
  initialSort = null,
  initialFilters = {},
  toolbar,
  refetchInterval,
  facetPlaceholders,
  onRowPrefetch,
}: {
  /** Names the stored column choice and the query cache. */
  id: string
  title?: string
  columns: Column<T>[]
  source: Source<T>
  rowId: (row: T) => string
  /** The side panel for a picked row (uncontrolled). */
  detail?: (row: T, close: () => void) => ReactNode
  /** Controlled side panel selection (e.g. synced to a URL search param). */
  openId?: string | null
  onOpenChange?: (id: string | null) => void
  detailById?: (id: string, row: T | null, close: () => void) => ReactNode
  searchHint?: string
  initialSort?: ViewState["sort"]
  /** Filters on when the table opens (e.g. from a link). */
  initialFilters?: ViewState["filters"]
  toolbar?: ReactNode
  refetchInterval?: number
  /** Static filter labels to hold the left column during the first load so the table does not jump. */
  facetPlaceholders?: FacetPlaceholder[]
  /** Prefetch a row's detail on hover/focus. */
  onRowPrefetch?: (row: T) => void
}) {
  const [q, setQ] = useState("")
  const [query, setQuery] = useState("")
  const [filters, setFilters] =
    useState<Record<string, string[]>>(initialFilters)
  const [sort, setSort] = useState(initialSort)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [picked, setPicked] = useState<T | null>(null)
  const [shown, setShown] = useShownColumns(id, columns)

  const controlled = openId !== undefined
  const hasDetail = Boolean(detail || detailById)

  // Search as the reader types, a moment after they stop.
  useEffect(() => {
    const t = setTimeout(() => {
      setQuery(q.trim())
      setPage(0)
    }, 250)
    return () => clearTimeout(t)
  }, [q])

  const state: ViewState = { q: query, filters, sort, page, size }
  const data = useQuery({
    queryKey: ["view", id, state],
    queryFn: () => source(state),
    placeholderData: keepPreviousData,
    refetchInterval,
  })
  const rows = data.data?.rows ?? []
  const total = data.data?.total ?? 0
  const facets = data.data?.facets ?? []
  const pages = Math.max(1, Math.ceil(total / size))
  const visible = columns.filter((c) => shown.has(c.id))

  const toggle = (facet: string, value: string, single?: boolean) => {
    setPage(0)
    setFilters((f) => {
      const cur = new Set(f[facet] ?? [])
      if (single) {
        return { ...f, [facet]: cur.has(value) ? [] : [value] }
      }
      cur.has(value) ? cur.delete(value) : cur.add(value)
      return { ...f, [facet]: [...cur] }
    })
  }
  const sortBy = (c: Column<T>) => {
    if (!c.sortable) return
    setPage(0)
    setSort((s) =>
      s?.id === c.id
        ? s.desc
          ? { id: c.id, desc: false }
          : null
        : { id: c.id, desc: true },
    )
  }

  const activeId = controlled ? (openId ?? null) : picked ? rowId(picked) : null
  const closePanel = () => {
    if (controlled) onOpenChange?.(null)
    else setPicked(null)
  }
  const openRow = (row: T) => {
    if (controlled) onOpenChange?.(rowId(row))
    else setPicked(row)
  }

  const panelContent =
    activeId && hasDetail
      ? detailById
        ? detailById(
            activeId,
            rows.find((r) => rowId(r) === activeId) ?? null,
            closePanel,
          )
        : picked && detail
          ? detail(picked, closePanel)
          : null
      : null

  const showFilterSkeleton =
    facets.length === 0 &&
    data.isPending &&
    Boolean(facetPlaceholders && facetPlaceholders.length > 0)
  const hasFilterCol = facets.length > 0 || showFilterSkeleton

  return (
    <div className="flex flex-col gap-3.5 text-[13px]">
      {title && (
        <div className="flex items-baseline gap-2.5">
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            {title}
          </h1>
          {data.isPending ? (
            <Skeleton className="h-5 w-10 self-center rounded-full" />
          ) : (
            <span className="rounded-full bg-card px-2 py-0.5 text-xs font-medium tabular-nums text-muted-foreground ring-1 ring-border">
              {total.toLocaleString("vi-VN")}
            </span>
          )}
        </div>
      )}
      <div className="overflow-hidden rounded-lg border border-border bg-card">
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-2 py-1.5">
          <div className="relative min-w-56 flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={searchHint}
              className="h-8 border-transparent bg-transparent pl-8 text-[13px] tabular-nums shadow-none focus-visible:border-transparent focus-visible:ring-0"
            />
          </div>
          {toolbar}
          <ColumnChooser columns={columns} shown={shown} onChange={setShown} />
        </div>

        <div
          className={cn(
            "grid",
            hasFilterCol && "lg:grid-cols-[12.5rem_minmax(0,1fr)]",
          )}
        >
          <Filters
            facets={facets}
            placeholders={showFilterSkeleton ? facetPlaceholders : undefined}
            filters={filters}
            onToggle={toggle}
            onClear={(facet) => {
              setPage(0)
              setFilters((f) => ({ ...f, [facet]: [] }))
            }}
          />

          <div className="flex min-w-0 flex-col">
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="bg-muted">
                  <tr className="border-b border-border">
                    {visible.map((c) => (
                      <th
                        key={c.id}
                        className={cn(
                          "h-9 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground",
                          c.align === "right" ? "text-right" : "text-left",
                        )}
                      >
                        {c.sortable ? (
                          <button
                            type="button"
                            onClick={() => sortBy(c)}
                            className={cn(
                              "inline-flex items-center gap-1 transition-colors hover:text-foreground",
                              sort?.id === c.id && "text-foreground",
                            )}
                          >
                            {c.label}
                            {sort?.id === c.id &&
                              (sort.desc ? (
                                <ArrowDown className="size-3 text-primary" />
                              ) : (
                                <ArrowUp className="size-3 text-primary" />
                              ))}
                          </button>
                        ) : (
                          c.label
                        )}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody
                  className={cn(
                    "transition-opacity duration-150",
                    data.isPlaceholderData && "opacity-60",
                  )}
                >
                  {data.isPending &&
                    SKELETON_ROWS.map((i) => (
                      <tr
                        key={i}
                        className="border-b border-border-subtle last:border-0"
                      >
                        {visible.map((c, colIdx) => (
                          <td
                            key={c.id}
                            className={cn(
                              "px-3 py-2.5 align-middle whitespace-nowrap",
                              c.align === "right" && "text-right",
                            )}
                          >
                            <Skeleton
                              className={cn(
                                "my-[1.5px] h-4",
                                c.align === "right"
                                  ? cn(
                                      "ml-auto",
                                      RIGHT_SKEL_WIDTHS[
                                        (i + colIdx) % RIGHT_SKEL_WIDTHS.length
                                      ],
                                    )
                                  : LEFT_SKEL_WIDTHS[
                                      (i + colIdx * 2) % LEFT_SKEL_WIDTHS.length
                                    ],
                              )}
                            />
                          </td>
                        ))}
                      </tr>
                    ))}
                  {data.isError && (
                    <tr>
                      <td
                        colSpan={visible.length}
                        className="px-3 py-10 text-center text-muted-foreground"
                      >
                        <span>Không tải được dữ liệu. </span>
                        <button
                          type="button"
                          onClick={() => data.refetch()}
                          className="text-primary underline underline-offset-4 hover:text-primary-hover"
                        >
                          Thử lại
                        </button>
                      </td>
                    </tr>
                  )}
                  {data.isSuccess && rows.length === 0 && (
                    <tr>
                      <td
                        colSpan={visible.length}
                        className="px-3 py-12 text-center text-muted-foreground"
                      >
                        Không có dòng nào
                      </td>
                    </tr>
                  )}
                  {rows.map((row) => {
                    const key = rowId(row)
                    const active = activeId !== null && activeId === key
                    return (
                      <tr
                        key={key}
                        onMouseEnter={
                          onRowPrefetch ? () => onRowPrefetch(row) : undefined
                        }
                        onFocus={
                          onRowPrefetch ? () => onRowPrefetch(row) : undefined
                        }
                        // A row that opens is reached with Tab and opened with Enter or Space.
                        tabIndex={hasDetail ? 0 : undefined}
                        onClick={
                          hasDetail
                            ? (event) => {
                                if (
                                  event.target instanceof Element &&
                                  event.target.closest("a, button")
                                )
                                  return
                                openRow(row)
                              }
                            : undefined
                        }
                        onKeyDown={
                          hasDetail
                            ? (event) => {
                                if (
                                  event.target !== event.currentTarget ||
                                  (event.key !== "Enter" && event.key !== " ")
                                )
                                  return
                                event.preventDefault()
                                openRow(row)
                              }
                            : undefined
                        }
                        className={cn(
                          "border-b border-border-subtle transition-colors last:border-0",
                          hasDetail &&
                            "cursor-pointer hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                          active && "bg-accent hover:bg-accent",
                        )}
                      >
                        {visible.map((c) => (
                          <td
                            key={c.id}
                            className={cn(
                              "px-3 py-2.5 align-middle whitespace-nowrap",
                              c.align === "right" && "text-right tabular-nums",
                              c.className,
                            )}
                          >
                            {c.cell(row)}
                          </td>
                        ))}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <Pager
              page={page}
              pages={pages}
              size={size}
              onPage={setPage}
              onSize={(s) => {
                setSize(s)
                setPage(0)
              }}
            />
          </div>
        </div>
      </div>

      {/* The row's detail: a modal sheet, so a click outside or Esc closes it. */}
      <Sheet
        open={!!panelContent}
        onOpenChange={(open) => {
          if (!open) closePanel()
        }}
      >
        <SheetContent
          showCloseButton={false}
          aria-describedby={undefined}
          className="w-full gap-0 sm:max-w-[52rem]"
        >
          <div className="flex h-12 shrink-0 items-center justify-between border-b px-3">
            <SheetTitle className="sr-only">Chi tiết</SheetTitle>
            <span />
            <SheetClose asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Đóng">
                <X className="size-4" />
              </Button>
            </SheetClose>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5 text-[13px]">
            {panelContent}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  )
}

function Filters({
  facets,
  placeholders,
  filters,
  onToggle,
  onClear,
}: {
  facets: Facet[]
  placeholders?: FacetPlaceholder[]
  filters: Record<string, string[]>
  onToggle: (facet: string, value: string, single?: boolean) => void
  onClear: (facet: string) => void
}) {
  if (facets.length === 0 && (!placeholders || placeholders.length === 0)) {
    return null
  }
  return (
    <div className="flex flex-col gap-4 border-b border-border p-3.5 text-xs lg:border-r lg:border-b-0">
      <p className="font-medium text-foreground">Bộ lọc</p>
      {facets.length === 0 && placeholders
        ? placeholders.map((p, groupIdx) => (
            <section key={p.label} className="flex flex-col gap-1">
              <h3 className="font-medium text-muted-foreground">{p.label}</h3>
              {Array.from({ length: p.rows ?? 3 }, (_, i) => (
                <div
                  key={`${p.label}-${i}`}
                  className="flex items-center gap-2 px-1.5 py-1"
                >
                  <Skeleton className="size-3.5 shrink-0 rounded-[4px]" />
                  <Skeleton
                    className={cn(
                      "h-3.5",
                      FILTER_SKEL_WIDTHS[
                        (groupIdx + i) % FILTER_SKEL_WIDTHS.length
                      ],
                    )}
                  />
                  <Skeleton className="ml-auto h-3.5 w-5" />
                </div>
              ))}
            </section>
          ))
        : facets.map((f) => {
            const on = filters[f.id] ?? []
            return (
              <section key={f.id} className="flex flex-col gap-1">
                <div className="flex items-baseline justify-between">
                  <h3 className="font-medium text-muted-foreground">
                    {f.label}
                  </h3>
                  {on.length > 0 && (
                    <button
                      type="button"
                      onClick={() => onClear(f.id)}
                      className="text-primary hover:text-primary-hover"
                    >
                      Bỏ lọc
                    </button>
                  )}
                </div>
                {f.values.map((v) => (
                  // biome-ignore lint/a11y/noLabelWithoutControl: the checkbox inside is the control
                  <label
                    key={v.value}
                    className="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 transition-colors hover:bg-muted"
                  >
                    <Checkbox
                      className="size-3.5"
                      checked={on.includes(v.value)}
                      onCheckedChange={() => onToggle(f.id, v.value, f.single)}
                    />
                    <span
                      className="line-clamp-2 min-w-0 flex-1"
                      title={v.label}
                    >
                      {v.label}
                    </span>
                    {v.count !== null && (
                      <span className="tabular-nums text-muted-foreground">
                        {v.count.toLocaleString("vi-VN")}
                      </span>
                    )}
                  </label>
                ))}
              </section>
            )
          })}
    </div>
  )
}

function ColumnChooser<T>({
  columns,
  shown,
  onChange,
}: {
  columns: Column<T>[]
  shown: Set<string>
  onChange: (s: Set<string>) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="h-9 gap-1.5 text-xs">
          <Columns3 className="size-3.5" />
          Cột{" "}
          <span className="text-muted-foreground tabular-nums">
            {shown.size}/{columns.length}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {columns.map((c) => (
          <DropdownMenuCheckboxItem
            key={c.id}
            checked={shown.has(c.id)}
            onSelect={(e) => e.preventDefault()}
            onCheckedChange={() => {
              const n = new Set(shown)
              n.has(c.id) ? n.delete(c.id) : n.add(c.id)
              if (n.size > 0) onChange(n)
            }}
          >
            {c.label}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function Pager({
  page,
  pages,
  size,
  onPage,
  onSize,
}: {
  page: number
  pages: number
  size: number
  onPage: (p: number) => void
  onSize: (s: number) => void
}) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-4 border-t border-border px-3 py-2 text-xs">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground">Số dòng mỗi trang</span>
        <Select value={String(size)} onValueChange={(v) => onSize(Number(v))}>
          <SelectTrigger size="sm" className="h-7 w-20 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SIZES.map((s) => (
              <SelectItem key={s} value={String(s)}>
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <span className="tabular-nums text-muted-foreground">
        Trang {page + 1} / {pages}
      </span>
      <div className="flex gap-1">
        {(
          [
            [ChevronsLeft, 0, "Trang đầu"],
            [ChevronLeft, page - 1, "Trang trước"],
            [ChevronRight, page + 1, "Trang sau"],
            [ChevronsRight, pages - 1, "Trang cuối"],
          ] as const
        ).map(([Icon, to, label]) => (
          <Button
            key={label}
            variant="outline"
            size="icon"
            className="size-7"
            aria-label={label}
            disabled={to < 0 || to >= pages || to === page}
            onClick={() => onPage(to)}
          >
            <Icon className="size-3.5" />
          </Button>
        ))}
      </div>
    </div>
  )
}

/** The columns a reader chose, kept in this browser per table. */
function useShownColumns<T>(id: string, columns: Column<T>[]) {
  const key = `view-columns:${id}`
  const initial = useMemo(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(key) ?? "null")
      if (Array.isArray(saved)) return new Set<string>(saved)
    } catch {
      // nothing saved, or storage blocked
    }
    return new Set(columns.filter((c) => !c.hidden).map((c) => c.id))
  }, [key, columns])
  const [shown, setShownState] = useState(initial)
  const setShown = (s: Set<string>) => {
    setShownState(s)
    try {
      localStorage.setItem(key, JSON.stringify([...s]))
    } catch {
      // storage blocked: the choice lasts for this page
    }
  }
  return [shown, setShown] as const
}

// ------------------------------------------------------------------ a source over rows in hand

/**
 * Search, filter, sort and page rows already in the browser (the mock, or a short list), and
 * count each filter's values over the rows the other filters leave.
 */
export function localSource<T>(
  load: () => Promise<T[]>,
  opts: {
    text: (row: T) => string
    facets: {
      id: string
      label: string
      value: (row: T) => string
      labelOf?: (value: string) => string
    }[]
    sort: Record<string, (row: T) => number | string>
  },
): Source<T> {
  return async (s) => {
    const all = await load()
    const needle = s.q.toLowerCase()
    const pass = (row: T, skip?: string) =>
      (!needle || opts.text(row).toLowerCase().includes(needle)) &&
      opts.facets.every((f) => {
        const on = s.filters[f.id] ?? []
        return f.id === skip || on.length === 0 || on.includes(f.value(row))
      })
    let rows = all.filter((r) => pass(r))
    if (s.sort && opts.sort[s.sort.id]) {
      const key = opts.sort[s.sort.id]
      const dir = s.sort.desc ? -1 : 1
      rows = [...rows].sort((a, b) => {
        const ka = key(a)
        const kb = key(b)
        return ka > kb ? dir : ka < kb ? -dir : 0
      })
    }
    const facets = opts.facets.map((f) => {
      const counts = new Map<string, number>()
      for (const r of all)
        if (pass(r, f.id))
          counts.set(f.value(r), (counts.get(f.value(r)) ?? 0) + 1)
      for (const v of s.filters[f.id] ?? [])
        if (!counts.has(v)) counts.set(v, 0)
      return {
        id: f.id,
        label: f.label,
        values: [...counts]
          .sort((a, b) => b[1] - a[1])
          .map(([value, count]) => ({
            value,
            label: f.labelOf?.(value) ?? value,
            count,
          })),
      }
    })
    return {
      rows: rows.slice(s.page * s.size, (s.page + 1) * s.size),
      total: rows.length,
      facets,
    }
  }
}
