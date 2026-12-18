import { ArrowDown, ArrowUp, ChevronDown, Search } from "lucide-react"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

// The one bar above every staff list: search, the page's filters, sort, how many rows match
// and a way back to all of them. The page declares its fields; this owns the look.

/** A filter: its values and how many rows have each (null when the source does not count). */
export interface Facet {
  id: string
  label: string
  /** One value at a time (e.g. a server API taking one status enum). */
  single?: boolean
  values: { value: string; label: string; count: number | null }[]
}

export interface Sort {
  id: string
  desc: boolean
}

export interface SortField {
  id: string
  label: string
}

export interface TableToolbarProps {
  search: string
  onSearch: (q: string) => void
  searchHint?: string
  /** A filter with no values yet shows its name, disabled, so the bar does not jump. */
  filters?: Facet[]
  selected: Record<string, string[]>
  onFilter: (id: string, values: string[]) => void
  sortFields?: SortField[]
  sort: Sort | null
  onSort: (sort: Sort | null) => void
  /** Rows that match; null while loading. */
  count: number | null
  /** Clears the search and every filter; shown only when one is on. */
  onClear: () => void
  /** The page's own controls at the end of the bar (a column chooser, "Thêm"). */
  actions?: ReactNode
  className?: string
}

export function TableToolbar({
  search,
  onSearch,
  searchHint,
  filters = [],
  selected,
  onFilter,
  sortFields = [],
  sort,
  onSort,
  count,
  onClear,
  actions,
  className,
}: TableToolbarProps) {
  const { tx, intlLocale } = useI18n()
  const placeholder = searchHint ?? tx("Search", "Tìm")
  const filtered =
    search.trim() !== "" ||
    Object.values(selected).some((values) => values.length > 0)

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      <div className="relative min-w-48 flex-1 sm:max-w-96">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          type="search"
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          placeholder={placeholder}
          aria-label={placeholder}
          className="h-8 pl-8 text-[13px]"
        />
      </div>
      {filters.map((f) => (
        <FilterMenu
          key={f.id}
          facet={f}
          on={selected[f.id] ?? []}
          onChange={(values) => onFilter(f.id, values)}
        />
      ))}
      {sortFields.length > 0 && (
        <SortMenu fields={sortFields} sort={sort} onSort={onSort} />
      )}
      <div className="ml-auto flex items-center gap-3 text-[13px]">
        {filtered && (
          <button
            type="button"
            onClick={onClear}
            className="text-primary hover:text-primary-hover"
          >
            {tx("Clear filters", "Xoá lọc")}
          </button>
        )}
        {count === null ? (
          <Skeleton className="h-3.5 w-14" />
        ) : (
          <span className="tabular-nums text-muted-foreground">
            {count.toLocaleString(intlLocale)}{" "}
            {tx(count === 1 ? "row" : "rows", "dòng")}
          </span>
        )}
        {actions}
      </div>
    </div>
  )
}

function FilterMenu({
  facet,
  on,
  onChange,
}: {
  facet: Facet
  on: string[]
  onChange: (values: string[]) => void
}) {
  const { intlLocale } = useI18n()
  const picked =
    on.length === 1
      ? (facet.values.find((v) => v.value === on[0])?.label ?? on[0])
      : on.length > 1
        ? `${on.length}`
        : null
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          disabled={facet.values.length === 0 && on.length === 0}
          className={cn("max-w-64", on.length > 0 && "bg-accent")}
        >
          <span className={cn(picked && "text-muted-foreground")}>
            {facet.label}
          </span>
          {picked && <span className="truncate">{picked}</span>}
          <ChevronDown className="size-3.5 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-52">
        {facet.values.map((v) => (
          <DropdownMenuCheckboxItem
            key={v.value}
            checked={on.includes(v.value)}
            // A multi-choice menu stays open so several values can be picked.
            onSelect={facet.single ? undefined : (e) => e.preventDefault()}
            onCheckedChange={() =>
              onChange(
                on.includes(v.value)
                  ? on.filter((x) => x !== v.value)
                  : facet.single
                    ? [v.value]
                    : [...on, v.value],
              )
            }
            className="text-[13px]"
          >
            <span className="min-w-0 flex-1 truncate" title={v.label}>
              {v.label}
            </span>
            {v.count !== null && (
              <span className="ml-4 tabular-nums text-muted-foreground">
                {v.count.toLocaleString(intlLocale)}
              </span>
            )}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SortMenu({
  fields,
  sort,
  onSort,
}: {
  fields: SortField[]
  sort: Sort | null
  onSort: (sort: Sort | null) => void
}) {
  const { tx } = useI18n()
  const field = fields.find((f) => f.id === sort?.id)
  const Arrow = sort?.desc ? ArrowDown : ArrowUp
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm">
          {field ? (
            <>
              <Arrow className="size-3.5 text-muted-foreground" />
              {field.label}
            </>
          ) : (
            tx("Sort", "Sắp xếp")
          )}
          <ChevronDown className="size-3.5 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-44 text-[13px]">
        <DropdownMenuRadioGroup
          value={sort?.id ?? ""}
          onValueChange={(id) => onSort({ id, desc: sort?.desc ?? true })}
        >
          {fields.map((f) => (
            <DropdownMenuRadioItem key={f.id} value={f.id}>
              {f.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {sort && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuRadioGroup
              value={sort.desc ? "desc" : "asc"}
              onValueChange={(dir) =>
                onSort({ id: sort.id, desc: dir === "desc" })
              }
            >
              <DropdownMenuRadioItem value="desc">
                {tx("Descending", "Giảm dần")}
              </DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="asc">
                {tx("Ascending", "Tăng dần")}
              </DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
