import { Link } from "@tanstack/react-router"
import { ArrowUpRight, ChevronDown, Globe } from "lucide-react"

import type { ChatCitation } from "@/client"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"
import { dedupeSources } from "./copilotState"

function SourceMark({
  external,
  className,
}: {
  external: boolean
  className?: string
}) {
  if (!external) {
    return (
      <span
        aria-hidden="true"
        className={cn(
          "grid size-5 shrink-0 place-items-center rounded-md bg-foreground text-background",
          className,
        )}
      >
        <span className="size-1.5 bg-background" />
      </span>
    )
  }
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid size-5 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground",
        className,
      )}
    >
      <Globe className="size-3" />
    </span>
  )
}

/** Sources trigger and list linking to internal staff screens or verified `https:` references. */
export function CopilotSources({ citations }: { citations: ChatCitation[] }) {
  const items = dedupeSources(citations)
  if (items.length === 0) return null

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-7 gap-1 px-2 text-xs text-muted-foreground hover:text-foreground"
        >
          <span className="tabular-nums">{items.length} nguồn</span>
          <ChevronDown aria-hidden="true" className="size-3.5" />
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="start" className="w-80 p-1.5">
        <p className="px-2.5 pt-1 pb-2 text-xs text-muted-foreground tabular-nums">
          {items.length} nguồn tham chiếu
        </p>
        <div className="flex max-h-80 flex-col overflow-y-auto">
          {items.map((item, idx) => {
            const inner = (
              <>
                <SourceMark external={item.external} />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-xs font-medium text-foreground">
                    {item.title}
                  </span>
                  <span className="truncate text-xs text-muted-foreground">
                    {item.subtitle}
                  </span>
                </span>
                <ArrowUpRight
                  aria-hidden="true"
                  className="size-3.5 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
                />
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
                    rel="noopener noreferrer"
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
