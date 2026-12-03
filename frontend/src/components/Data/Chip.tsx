import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** A small fact pill in a header or panel: "3,1 s", "$0,0074", "485 token". */
export function Chip({
  children,
  className,
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border border-border bg-muted px-2.5 py-0.5 text-[11px] font-medium tabular-nums text-muted-foreground",
        className,
      )}
    >
      {children}
    </span>
  )
}
