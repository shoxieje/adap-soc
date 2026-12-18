import { ChevronLeft, X } from "lucide-react"
import { type ReactNode, useEffect, useRef } from "react"

import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"

/**
 * A layer over the app inside the phone (it is `fixed`, and the drawn phone's screen holds
 * fixed layers, see PhoneFrame): `page` covers the screen with a back button, as a pushed
 * screen does; `sheet` rises from the bottom over a dimmed app. Focus moves into it; Escape
 * closes it.
 */
export function Sheet({
  variant,
  title,
  onBack,
  footer,
  children,
}: {
  variant: "page" | "sheet"
  title: string
  onBack: () => void
  footer?: ReactNode
  children: ReactNode
}) {
  const { t } = useI18n()
  const layer = useRef<HTMLDivElement>(null)
  useEffect(() => layer.current?.focus(), [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onBack()
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [onBack])

  if (variant === "page")
    return (
      <div
        ref={layer}
        tabIndex={-1}
        role="dialog"
        aria-modal
        aria-label={title}
        className="fixed inset-0 z-40 flex flex-col bg-background outline-none duration-200 animate-in fade-in-0 slide-in-from-right-8"
      >
        <header className="shrink-0 pt-(--safe-top)">
          <div className="grid h-12 grid-cols-[2.5rem_1fr_2.5rem] items-center px-2">
            <Button
              variant="ghost"
              size="icon"
              aria-label={t("common.back")}
              onClick={onBack}
            >
              <ChevronLeft className="size-6" />
            </Button>
            <h2 className="text-center font-medium">{title}</h2>
          </div>
        </header>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-5 pt-4 pb-6">
          {children}
        </div>
        {footer && <Footer>{footer}</Footer>}
      </div>
    )

  return (
    <div className="fixed inset-0 z-40 flex flex-col justify-end">
      <button
        type="button"
        aria-label={t("common.close")}
        tabIndex={-1}
        className="absolute inset-0 bg-black/40 duration-200 animate-in fade-in-0"
        onClick={onBack}
      />
      <div
        ref={layer}
        tabIndex={-1}
        role="dialog"
        aria-modal
        aria-label={title}
        className="relative flex outline-none flex-col rounded-t-lg bg-background shadow-lg duration-200 animate-in slide-in-from-bottom-8"
      >
        <header className="flex items-center justify-between px-5 pt-4 pb-2">
          <h2 className="text-lg font-medium">{title}</h2>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={t("common.close")}
            onClick={onBack}
          >
            <X className="size-5" />
          </Button>
        </header>
        <div className="flex flex-col px-5 pb-2">{children}</div>
        {footer && <Footer>{footer}</Footer>}
      </div>
    </div>
  )
}

/** The layer's action, held at the bottom above the safe area. */
function Footer({ children }: { children: ReactNode }) {
  return (
    <div className="flex shrink-0 flex-col gap-2 px-5 pt-3 pb-[calc(var(--safe-bottom)+1rem)]">
      {children}
    </div>
  )
}
