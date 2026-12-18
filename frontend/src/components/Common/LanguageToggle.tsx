import { Globe } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** Compact EN / VI switcher for public headers and auth/onboarding shells. */
export function LanguageToggle({ className }: { className?: string }) {
  const { locale, setLocale } = useI18n()
  const next = locale === "en" ? "vi" : "en"
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      onClick={() => setLocale(next)}
      aria-label={
        next === "vi"
          ? "Switch language to Vietnamese"
          : "Chuyển sang tiếng Anh"
      }
      className={cn(
        "h-8 gap-1.5 px-2 text-xs font-medium text-muted-foreground hover:text-foreground",
        className,
      )}
    >
      <Globe className="size-3.5" strokeWidth={1.75} />
      <span>{locale === "en" ? "EN" : "VI"}</span>
    </Button>
  )
}
