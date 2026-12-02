import { cn } from "@/lib/utils"
import { type CitedRuleInfo, tokenizeRuleRefs } from "./copilotState"

/**
 * Cited AML rule reference: renders the exact rule id underlined like a link,
 * opening `/rules#<RULE_ID>` (derived from the response's `aml_rule` citation)
 * in a new tab with an accessible label and Vietnamese tooltip when available.
 */
export function RuleRef({
  rule,
  className,
}: {
  rule: CitedRuleInfo
  className?: string
}) {
  const ariaLabel = rule.nameVi
    ? `Quy chuẩn ${rule.ruleId}: ${rule.nameVi} (mở trong tab mới)`
    : `Quy chuẩn ${rule.ruleId} (mở trong tab mới)`

  return (
    <a
      href={rule.href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={ariaLabel}
      title={rule.nameVi ?? undefined}
      className={cn(
        "font-mono text-[0.9em] font-medium text-foreground underline decoration-foreground/50 underline-offset-4 transition-colors hover:decoration-foreground focus-visible:rounded-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    >
      {rule.ruleId}
    </a>
  )
}

/** Render plain text with whole-token cited AML rule ids upgraded to `RuleRef`. */
export function RuleText({
  text,
  citedRules,
}: {
  text: string
  citedRules?: ReadonlyMap<string, CitedRuleInfo> | null
}) {
  if (!citedRules || citedRules.size === 0) return <>{text}</>
  const segments = tokenizeRuleRefs(text, citedRules)
  return (
    <>
      {segments.map((seg, idx) =>
        seg.kind === "rule" ? (
          <RuleRef key={`${seg.rule.ruleId}-${idx}`} rule={seg.rule} />
        ) : (
          <span key={`t-${idx}`}>{seg.value}</span>
        ),
      )}
    </>
  )
}
