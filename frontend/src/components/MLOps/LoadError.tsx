import { Button } from "@/components/ui/button"

/** A query that failed, in its own place, with the one action that fixes it. */
export function LoadError({
  what,
  onRetry,
}: {
  what: string
  onRetry: () => void
}) {
  return (
    <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
      <span>Không tải được {what}.</span>
      <Button variant="outline" size="sm" onClick={onRetry}>
        Thử lại
      </Button>
    </div>
  )
}
