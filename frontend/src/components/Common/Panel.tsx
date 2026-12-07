import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** Standard white card surface on the staff canvas (8px radius, hairline border, no shadow). */
export function Panel({
  title,
  note,
  actions,
  padded = true,
  className,
  children,
}: {
  title?: ReactNode
  note?: ReactNode
  actions?: ReactNode
  padded?: boolean
  className?: string
  children: ReactNode
}) {
  const hasHeader = Boolean(title || note || actions)
  return (
    <section
      className={cn(
        "flex flex-col rounded-lg border border-border bg-card text-card-foreground",
        padded && "gap-4 p-5",
        className,
      )}
    >
      {hasHeader && (
        <div
          className={cn(
            "flex flex-wrap items-baseline justify-between gap-2",
            !padded && "border-b border-border-subtle px-5 py-3.5",
          )}
        >
          <div className="flex flex-wrap items-baseline gap-2.5">
            {title && (
              <h2 className="text-base font-medium text-foreground">{title}</h2>
            )}
            {note && (
              <span className="text-xs tabular-nums text-muted-foreground">
                {note}
              </span>
            )}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}
