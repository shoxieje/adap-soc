import { cn } from "@/lib/utils"

/** Adap SOC's mark: nine dots, one of them coral, the one case out of many that needs a
 * person. The same drawing as public/favicon.svg. The tile is --mark-tile where the page is
 * itself grey (the staff bar), so it never melts into it. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 64 64"
      aria-hidden
      className={cn("size-6 shrink-0", className)}
    >
      <rect width="64" height="64" rx="16" fill="var(--mark-tile, #f3f3f1)" />
      <g fill="#b9b9b5">
        <circle cx="18" cy="18" r="4.2" />
        <circle cx="32" cy="18" r="4.2" />
        <circle cx="46" cy="18" r="4.2" />
        <circle cx="18" cy="32" r="4.2" />
        <circle cx="32" cy="32" r="4.2" />
        <circle cx="18" cy="46" r="4.2" />
        <circle cx="32" cy="46" r="4.2" />
        <circle cx="46" cy="46" r="4.2" />
      </g>
      <circle cx="46" cy="32" r="9" fill="#ff4f9a" opacity=".22" />
      <circle cx="46" cy="32" r="5.4" fill="#ff5a5f" />
    </svg>
  )
}
