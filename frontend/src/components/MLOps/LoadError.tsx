import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"

/** A query that failed, in its own place, with the one action that fixes it. */
export function LoadError({
  what,
  onRetry,
}: {
  what: string
  onRetry: () => void
}) {
  const { t, tx } = useI18n()
  return (
    <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
      <span>{tx(`Could not load ${what}.`, `Không tải được ${what}.`)}</span>
      <Button variant="outline" size="sm" onClick={onRetry}>
        {t("common.retry")}
      </Button>
    </div>
  )
}
