import { ArrowUpRight } from "lucide-react"

import type { CitedLegalInfo } from "./copilotState"

export function LegalRef({
  legal,
  label,
}: {
  legal: CitedLegalInfo
  label: string
}) {
  return (
    <span>
      <a
        href={legal.href}
        target="_blank"
        rel="noopener noreferrer"
        title={legal.path}
        className="underline decoration-foreground/50 underline-offset-4 hover:decoration-foreground"
      >
        {label}
      </a>
      <a
        href={legal.sourceUrl}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`Xem bản gốc: ${legal.path} (mở trong tab mới)`}
        title="Xem bản gốc"
        className="ml-0.5 inline-block align-baseline text-muted-foreground hover:text-foreground"
      >
        <ArrowUpRight aria-hidden="true" className="size-3 translate-y-0.5" />
      </a>
    </span>
  )
}
