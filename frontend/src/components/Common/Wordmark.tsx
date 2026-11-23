import { Link } from "@tanstack/react-router"

import { cn } from "@/lib/utils"

/** The product name, set in type. A filled square stands in for a logo; staff see "Staff". */
export function Wordmark({
  asLink = true,
  staff = false,
  className,
}: {
  asLink?: boolean
  staff?: boolean
  className?: string
}) {
  const mark = (
    <span
      className={cn(
        "inline-flex items-center gap-2 text-[15px] font-semibold tracking-tight",
        className,
      )}
    >
      <span aria-hidden className="size-2.5 bg-current" />
      Agentic KYC/AML
      {staff && (
        <span className="rounded-md border px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
          Nhân viên
        </span>
      )}
    </span>
  )
  return asLink ? (
    <Link to="/" className="rounded-md focus-visible:outline-2">
      {mark}
    </Link>
  ) : (
    mark
  )
}
