import { Pause, Play, SkipForward, X } from "lucide-react"
import { useEffect, useState } from "react"
import { createPortal } from "react-dom"

import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import {
  isRunning,
  nextCase,
  OUTCOME_MS,
  setPaused,
  stopAutoplay,
  useAutoplay,
} from "./autoplay"

/**
 * Demo only: the run's controls, over every screen of a case. `outcome` is set on the screen
 * that shows a case's result: the bar counts down and opens the next case. Drawn over the
 * window, not the app: beside the drawn phone on a wide screen (PhoneFrame).
 */
export function AutoplayBar({ outcome = false }: { outcome?: boolean }) {
  const { tx } = useI18n()
  const a = useAutoplay()
  const [left, setLeft] = useState(OUTCOME_MS)
  const counting = outcome && isRunning(a)

  useEffect(() => {
    if (!counting) return
    const end = Date.now() + OUTCOME_MS
    setLeft(OUTCOME_MS)
    const timer = setInterval(() => {
      const ms = end - Date.now()
      setLeft(ms)
      if (ms <= 0) {
        clearInterval(timer)
        nextCase()
      }
    }, 200)
    return () => clearInterval(timer)
  }, [counting])

  if (!a) return null
  const c = a.cases[a.at]
  const button =
    "flex size-8 items-center justify-center rounded-full hover:bg-white/15"

  const secsLeft = Math.max(0, Math.ceil(left / 1000))

  return createPortal(
    <div className="fixed inset-x-0 bottom-4 z-[60] flex justify-center px-4 phone-frame:inset-x-auto phone-frame:right-6 phone-frame:bottom-6 phone-frame:px-0">
      <div className="flex items-center gap-1 rounded-full bg-neutral-900/95 py-1 pr-1 pl-4 text-sm text-white shadow-lg ring-1 ring-white/10 backdrop-blur">
        <span className="tabular-nums text-white/60">
          {a.done ? tx("Done", "Xong") : tx("Case", "Ca")} {a.at + 1}/
          {a.cases.length}
        </span>
        <span className="mx-2 max-w-56 truncate font-medium">
          {a.done ? tx("All cases completed", "Đã chạy hết các ca") : c.label}
        </span>
        {counting && (
          <span className="mr-1 text-xs tabular-nums text-white/60">
            {a.at + 1 < a.cases.length
              ? tx(`next in ${secsLeft}s`, `ca tiếp sau ${secsLeft}s`)
              : tx(`finishing in ${secsLeft}s`, `kết thúc sau ${secsLeft}s`)}
          </span>
        )}
        {!a.done && (
          <>
            <button
              type="button"
              aria-label={
                a.paused ? tx("Resume", "Tiếp tục") : tx("Pause", "Tạm dừng")
              }
              className={button}
              onClick={() => setPaused(!a.paused)}
            >
              {a.paused ? (
                <Play className="size-4" />
              ) : (
                <Pause className="size-4" />
              )}
            </button>
            <button
              type="button"
              aria-label={tx("Next case", "Ca tiếp theo")}
              className={button}
              onClick={() => nextCase()}
            >
              <SkipForward className="size-4" />
            </button>
          </>
        )}
        <button
          type="button"
          aria-label={tx("Stop autoplay", "Dừng chạy tự động")}
          className={cn(button, "text-white/60")}
          onClick={stopAutoplay}
        >
          <X className="size-4" />
        </button>
      </div>
    </div>,
    document.body,
  )
}
