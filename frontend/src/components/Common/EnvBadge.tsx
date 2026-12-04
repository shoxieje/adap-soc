import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"

import { getSystem } from "@/api/ekyc"
import { cn } from "@/lib/utils"

/** Which environment this staff app talks to, from the API itself; opens the System page. */
export function EnvBadge({ className }: { className?: string }) {
  const { data } = useQuery({
    queryKey: ["system"],
    queryFn: getSystem,
    staleTime: Number.POSITIVE_INFINITY,
  })
  if (!data) return null
  const prod = data.environment === "production"
  return (
    <Link
      to="/system"
      title="Môi trường đang chạy"
      className={cn(
        "inline-flex h-5 items-center gap-1.5 rounded-full border px-2 text-[11px] font-medium whitespace-nowrap",
        prod
          ? "border-outcome-green/30 text-outcome-green-fg"
          : "border-outcome-amber/40 text-outcome-amber-fg",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          "size-1.5 rounded-full",
          prod ? "bg-outcome-green" : "bg-outcome-amber",
        )}
      />
      {prod ? "Production" : "Dev"}
    </Link>
  )
}
