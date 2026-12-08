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
          {note && <div className="text-xs text-muted-foreground">{note}</div>}
        </div>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  )
}

/** The text without the label sentence the explainer writes into it: AI text is never labelled. */
export const withoutAiLabel = (text: string) =>
  text.replace(new RegExp(`\\s*${AI_LABEL}\\.?`, "g"), "").trim()

/** The explainer / investigator agent's text, read first, as plain prose. */
export function AiNote({ text, refs }: { text: string; refs?: References }) {
  return (
    <p className="max-w-3xl text-sm leading-relaxed text-foreground whitespace-pre-line">
      <RefText text={withoutAiLabel(text)} refs={refs} />
    </p>
  )
}
