import type { ReactNode } from "react"

/** A small fact in a side panel's header: "3,1 s", "$0,0074", "485 token". */
export function Chip({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-muted-foreground">
      {children}
    </span>
  )
}
