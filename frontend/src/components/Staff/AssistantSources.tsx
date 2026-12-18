import {
  BookOpen,
  ChartColumn,
  ChevronDown,
  ExternalLink,
  Globe,
  type LucideIcon,
  Scale,
  ShieldCheck,
} from "lucide-react"

import type { ChatCitation } from "@/client"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import {
  groupSources,
  type SourceGroup,
  type SourceKind,
} from "./assistantState"

const KIND_ICON: Record<SourceKind, LucideIcon> = {
  data: ChartColumn,
  rule: ShieldCheck,
  law: Scale,
  glossary: BookOpen,
  web: Globe,
}

/** A source's mark: a website's own favicon (one favicon service, so an unknown site gets
 * its default globe and a row never breaks), else the picture of what kind of source it is. */
function SourceMark({
  group,
  className,
}: {
  group: SourceGroup
  className?: string
}) {
  if (group.host) {
    return (
      <img
        alt=""
        src={`https://t3.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&size=64&url=${encodeURIComponent(`https://${group.host}`)}`}
        className={cn("size-4 shrink-0 rounded-full bg-card", className)}
      />
    )
  }
  const Icon = KIND_ICON[group.kind]
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid size-4 shrink-0 place-items-center rounded-full bg-muted text-muted-foreground",
        className,
      )}
    >
      <Icon className="size-2.5" strokeWidth={2} />
    </span>
  )
}

/**
 * The places an answer leaned on, on their own row under it (Claude's and Perplexity's
 * sources): the first places' marks and how many, opening a list. One row a place, what was
 * read there under it; each opens in a new tab, so the conversation stays where it is.
 */
export function AssistantSources({
  citations,
}: {
  citations: readonly ChatCitation[]
}) {
  const { tx } = useI18n()
  const groups = groupSources(citations)
  if (groups.length === 0) return null
  const label = tx(
    `${groups.length} ${groups.length === 1 ? "source" : "sources"}`,
    `${groups.length} nguồn`,
  )

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="flex h-7 items-center gap-1.5 self-start rounded-full border bg-card py-0 pr-2 pl-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground data-[state=open]:text-foreground"
        >
          <span aria-hidden="true" className="flex">
            {groups.slice(0, 3).map((g, i) => (
              <SourceMark
                key={g.key}
                group={g}
                className={cn("ring-2 ring-card", i > 0 && "-ml-1.5")}
              />
            ))}
          </span>
          <span className="tabular-nums">{label}</span>
          <ChevronDown aria-hidden="true" className="size-3.5" />
        </button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="start" className="w-80 p-1.5">
        <p className="px-2.5 pt-1 pb-2 text-xs text-muted-foreground tabular-nums">
          {label}
        </p>
        <div className="flex max-h-80 flex-col overflow-y-auto">
          {groups.map((g) => {
            const body = (
              <>
                <span className="grid size-7 shrink-0 place-items-center rounded-md bg-muted">
                  <SourceMark group={g} />
                </span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-[13px] text-foreground">
                    {g.title}
                  </span>
                  <span className="line-clamp-2 text-xs text-muted-foreground">
                    {g.items.join(" · ")}
                  </span>
                </span>
                {g.href && (
                  <ExternalLink
                    aria-hidden="true"
                    className="size-3.5 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 group-data-[highlighted]:opacity-100"
                  />
                )}
              </>
            )
            return g.href ? (
              <DropdownMenuItem key={g.key} asChild className="p-0">
                <a
                  href={g.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="group flex w-full items-center gap-2.5 rounded-md px-2.5 py-2"
                >
                  {body}
                </a>
              </DropdownMenuItem>
            ) : (
              <div
                key={g.key}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2"
              >
                {body}
              </div>
            )
          })}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
