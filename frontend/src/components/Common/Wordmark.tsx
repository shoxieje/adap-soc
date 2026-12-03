import { Link } from "@tanstack/react-router"

import { cn } from "@/lib/utils"

/** The product name, set in type after a small crimson square. */
export function Wordmark({
  asLink = true,
  className,
}: {
  asLink?: boolean
  className?: string
}) {
  const mark = (
    <span
      className={cn(
        "inline-flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground",
        className,
      )}
    >
      <span
        aria-hidden
        className="size-2.5 shrink-0 rounded-[3px] bg-primary"
      />
      Agentic KYC/AML
    </span>
  )
  return asLink ? (
    <Link
      to="/"
      className="rounded-md focus-visible:outline-2 focus-visible:outline-ring"
    >
      {mark}
    </Link>
  ) : (
    mark
  )
}
