import type { ReactNode } from "react"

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

/** The investigator / explainer agent's text: grey box, always labelled as non-binding. */
export function AiNote({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-2 rounded-md bg-muted px-4 py-3">
      <p className="text-sm leading-relaxed whitespace-pre-line">{text}</p>
      <p className="text-xs text-muted-foreground">
        Do AI viết, không có giá trị quyết định
      </p>
    </div>
  )
}
