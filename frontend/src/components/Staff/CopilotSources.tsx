import { Link } from "@tanstack/react-router"
import { ArrowUpRight, ChevronDown } from "lucide-react"

import type { ChatCitation } from "@/client"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"
import { formatSourceDisplay, type SourceDisplay } from "./copilotState"

function SiteMark({
  siteHost,
  className,
}: {
  siteHost: string | null
  className?: string
}) {
  if (!siteHost) {
    return (
      <span
        aria-hidden="true"
        className={cn(
          "grid size-4 shrink-0 place-items-center rounded-full bg-foreground",
          className,
        )}
      >
        <span className="size-1.5 bg-background" />
      </span>
    )
  }
  return (
    <img
      alt=""
      src={`https://t3.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&size=64&url=${encodeURIComponent(`https://${siteHost}`)}`}
      className={cn("size-4 shrink-0 rounded-full bg-background", className)}
    />
  )
}

function uniqueMarks(items: SourceDisplay[]): (string | null)[] {
  const seen = new Set<string>()
  const marks: (string | null)[] = []
  for (const item of items) {
    const key = item.siteHost ?? "__internal__"
    if (seen.has(key)) continue
    seen.add(key)
    marks.push(item.siteHost)
    if (marks.length === 3) break
  }
  return marks
}

/**
 * Adap-style Sources trigger + popover: overlapping site marks on the button,
 * and a clean scrollable list linking to our own pages or external references.
 */
export function CopilotSources({ citations }: { citations: ChatCitation[] }) {
  if (citations.length === 0) return null
  const items = citations.map(formatSourceDisplay)
  const marks = uniqueMarks(items)

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-7 gap-1.5 px-2 text-xs text-muted-foreground hover:text-foreground"
        >
          <span aria-hidden="true" className="flex">
            {marks.map((host, idx) => (
              <SiteMark
                key={host ?? "app"}
                siteHost={host}
                className={
                  idx > 0
                    ? "-ml-1.5 ring-2 ring-background"
                    : "ring-2 ring-background"
                }
              />
            ))}
          </span>
          <span>{items.length} nguồn</span>
          <ChevronDown className="size-3.5 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="start" className="w-80 p-1.5">
        <p className="px-2.5 pt-1 pb-2 text-xs text-muted-foreground">
          {items.length} nguồn
        </p>
        <div className="flex max-h-80 flex-col overflow-y-auto">
          {items.map((item, idx) => {
            const inner = (
              <>
                <span className="grid size-7 shrink-0 place-items-center rounded-md bg-muted">
                  <SiteMark siteHost={item.siteHost} />
                </span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-xs font-medium text-foreground">
                    {item.title}
                  </span>
                  <span className="truncate text-[11px] text-muted-foreground">
                    {item.subtitle}
                  </span>
                </span>
                <ArrowUpRight className="size-3.5 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" />
              </>
            )

            if (item.external && item.href) {
              return (
                <DropdownMenuItem
                  key={`${item.href}-${idx}`}
                  asChild
                  className="p-0"
                >
                  <a
                    href={item.href}
                    target="_blank"
                    rel="noreferrer"
                    className="group flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 outline-none"
                  >
                    {inner}
                  </a>
                </DropdownMenuItem>
              )
            }

            return (
              <DropdownMenuItem
                key={`${item.internalTo}-${item.internalHash ?? ""}-${idx}`}
                asChild
                className="p-0"
              >
                <Link
                  to={item.internalTo ?? "/network"}
                  hash={item.internalHash}
                  className="group flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 outline-none"
                >
                  {inner}
                </Link>
              </DropdownMenuItem>
            )
          })}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
