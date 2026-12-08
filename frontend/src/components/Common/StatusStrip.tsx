import { cn } from "@/lib/utils"

export type StripState = "met" | "below" | "measured" | "open"

const STATE: Record<StripState, { label: string; cls: string }> = {
  met: { label: "Đạt", cls: "bg-outcome-green" },
  below: { label: "Chưa đạt", cls: "bg-outcome-amber" },
  measured: { label: "Đã đo", cls: "bg-data-1" },
  open: { label: "Chưa đo", cls: "bg-foreground/12" },
}

/** One rounded block per item, coloured by its state: a whole set's state at a glance. Each
 * block names its item on hover; the counts per state sit under the blocks, so colour is never
 * the only signal. */
export function StatusStrip({
  items,
  label,
}: {
  items: { key: string; name: string; state: StripState }[]
  /** What the strip shows, for a screen reader. */
  label: string
}) {
  const counts = (Object.keys(STATE) as StripState[])
    .map((s) => ({ s, n: items.filter((i) => i.state === s).length }))
    .filter((x) => x.n > 0)
  return (
    <div className="flex flex-col gap-2">
      <ul aria-label={label} className="flex h-7 flex-wrap gap-1">
        {items.map((i, n) => (
          <li
            key={i.key}
            title={`${i.name}: ${STATE[i.state].label}`}
            className={cn(
              "h-full w-2.5 origin-bottom animate-grow-y rounded-full",
              STATE[i.state].cls,
            )}
            style={{ animationDelay: `${n * 20}ms` }}
          />
        ))}
      </ul>
      <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {counts.map(({ s, n }) => (
          <li key={s} className="flex items-center gap-1.5">
            <span
              aria-hidden
              className={cn("size-2 rounded-full", STATE[s].cls)}
            />
            {STATE[s].label}
            <span className="tabular-nums text-foreground">{n}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
