import type { ReactNode } from "react"

import { RefText } from "@/components/References/RefText"
import type { References } from "@/components/References/references"

import { AI_LABEL } from "./labels"

export function Section({
  title,
  note,
  children,
}: {
  title: string
  note?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">{title}</h2>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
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
}: {
  text: string
  refs?: References
  subject?: string
}) {
  return (
    <div className="flex flex-col gap-1.5 border-l-2 border-foreground pl-4">
      <p className="text-xs font-medium text-muted-foreground">
        {AI_LABEL}
        {subject && ` · ${subject}`}
      </p>
      <p className="max-w-3xl text-[15px] leading-relaxed whitespace-pre-line">
        <RefText text={text} refs={refs} />
      </p>
    </div>
  )
}
