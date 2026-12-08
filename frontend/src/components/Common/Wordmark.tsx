import { Link } from "@tanstack/react-router"

import { HOME } from "@/lib/role"
import { cn } from "@/lib/utils"
import { Mark } from "./Mark"

/** The product name after its mark. */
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
      <Mark />
      Adap SOC
    </span>
  )
  return asLink ? (
    <Link
      to={HOME}
      // flex, not inline: an inline link adds a text line box and sets the mark 3px high.
      className="flex rounded-md focus-visible:outline-2 focus-visible:outline-ring"
    >
      {mark}
    </Link>
  ) : (
    mark
  )
}
