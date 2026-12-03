import type { ReactNode } from "react"

import { RefText } from "@/components/References/RefText"
import type { References } from "@/components/References/references"
import { cn } from "@/lib/utils"

import { AI_LABEL } from "./labels"

export function Section({
  title,
  note,
  actions,
  variant = "card",
  className,
  children,
}: {
  title: string
  note?: ReactNode
  actions?: ReactNode
  variant?: "card" | "plain"
  className?: string
  children: ReactNode
}) {
  return (
    <section
      className={cn(
        "flex flex-col gap-3.5",
        variant === "card" &&
          "rounded-lg border border-border bg-card p-5 text-card-foreground",
        className,
      )}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <h2 className="text-base font-medium text-foreground">{title}</h2>
          {note && <p className="text-xs text-muted-foreground">{note}</p>}
        </div>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  )
}

/** The explainer / investigator agent's text, read first; its label says it does not decide. */
export function AiNote({
  text,
  refs,
  subject,
  className,
}: {
  text: string
  refs?: References
  subject?: string
  className?: string
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-1.5 rounded-lg bg-muted px-4 py-3",
        className,
      )}
    >
      <p className="text-xs font-medium text-muted-foreground">
        {AI_LABEL}
        {subject && ` · ${subject}`}
      </p>
      <p className="max-w-3xl text-sm leading-relaxed text-foreground whitespace-pre-line">
        <RefText text={text} refs={refs} />
      </p>
    </div>
  )
}
