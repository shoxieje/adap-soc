import { Link } from "@tanstack/react-router"
import { ArrowUpRight } from "lucide-react"
import { type ComponentProps, Fragment } from "react"

import { cn } from "@/lib/utils"
import {
  type CitedLegalInfo,
  type CitedRuleInfo,
  legalRefLabel,
  type References,
  tokenizeRefs,
} from "./references"

export const REFERENCE_LINK_CLASS =
  "underline decoration-foreground/50 underline-offset-4 hover:decoration-foreground focus-visible:rounded-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"

export function RuleRef({
  rule,
  label,
  className,
}: {
  rule: CitedRuleInfo
  label?: string
  className?: string
}) {
  const nameVi = label && label !== rule.ruleId ? label : rule.nameVi
  const name = nameVi ? `${rule.ruleId} · ${nameVi}` : rule.ruleId
  return (
    <Link
      to="/rules"
      hash={rule.ruleId}
      aria-label={`Quy chuẩn ${name}`}
      title={name}
      className={cn(
        REFERENCE_LINK_CLASS,
        label === undefined && "font-mono text-[0.9em] font-medium",
        className,
      )}
    >
      {label ?? rule.ruleId}
    </Link>
  )
}

export function LegalSourceLink({
  legal,
  label = `Bản gốc · trang ${legal.sourceUrl.split("#page=")[1]}`,
  className,
  ...anchorProps
}: Omit<ComponentProps<"a">, "href" | "children"> & {
  legal: CitedLegalInfo
  label?: string
}) {
  return (
    <a
      {...anchorProps}
      href={legal.sourceUrl}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Xem bản gốc: ${legal.path} (mở trong tab mới)`}
      title="Xem bản gốc"
      className={cn(
        REFERENCE_LINK_CLASS,
        // The arrow alone is 12px: an invisible 24px box around it takes the click.
        "relative text-muted-foreground after:absolute after:-inset-1.5 after:content-[''] hover:text-foreground",
        className,
      )}
    >
      {label}
      <ArrowUpRight
        aria-hidden="true"
        className="inline size-3 align-text-bottom"
      />
    </a>
  )
}

export function LegalRef({
  legal,
  label = legalRefLabel(legal.ref),
  showSource = true,
}: {
  legal: CitedLegalInfo
  label?: string
  showSource?: boolean
}) {
  return (
    <>
      <Link
        to="/laws/$docId"
        params={{ docId: legal.ref.split("/")[0] }}
        hash={legal.ref}
        title={legal.path}
        aria-label={legal.path}
        className={REFERENCE_LINK_CLASS}
      >
        {label}
      </Link>
      {showSource && (
        <LegalSourceLink legal={legal} label="" className="ml-1" />
      )}
    </>
  )
}

export function RefText({ text, refs }: { text: string; refs?: References }) {
  return (
    <>
      {tokenizeRefs(text, refs).map((part, i) => {
        if (part.kind === "ruleRef") return <RuleRef key={i} rule={part.rule} />
        if (part.kind === "legalRef")
          return <LegalRef key={i} legal={part.legal} label={part.value} />
        return <Fragment key={i}>{part.value}</Fragment>
      })}
    </>
  )
}
