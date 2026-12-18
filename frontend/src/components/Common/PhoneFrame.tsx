import { useLocation } from "@tanstack/react-router"
import { BatteryFull, Signal, Wifi } from "lucide-react"
import {
  type CSSProperties,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react"

import { useI18n } from "@/lib/i18n"

/** The drawn phone: a 390 × 844 screen in a 12 px bezel, and the margin kept around it. */
const PHONE_W = 390 + 2 * 12
const PHONE_H = 844 + 2 * 12
const MARGIN = 32

/**
 * The applicant app is a phone app. On a phone it is the whole screen and every wrapper here is
 * `display: contents`. On a wider screen (`phone-frame:`) it is drawn inside a phone: a 390 px
 * screen that scrolls on its own, with a status bar over its top. The screen is transformed,
 * so a `fixed` page inside it (a camera step, the transfer flow) fills the screen, not the
 * window; the screen's size and safe areas are the CSS variables in index.css. The phone is
 * always 390 × 844; a window too small for it shows the whole phone scaled down, never squashed.
 */
export function PhoneFrame({ children }: { children: ReactNode }) {
  const scroller = useRef<HTMLDivElement>(null)
  const href = useLocation({ select: (l) => l.href })
  // A new page or tab opens at its top, as a phone app does.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs on each navigation
  useEffect(() => {
    scroller.current?.scrollTo(0, 0)
    window.scrollTo(0, 0)
  }, [href])
  const scale = useFitScale()

  return (
    <div className="contents phone-frame:flex phone-frame:h-svh phone-frame:items-center phone-frame:justify-center phone-frame:overflow-hidden phone-frame:bg-linear-to-b phone-frame:from-crimson-50 phone-frame:to-background">
      <div
        style={{ "--phone-scale": scale } as CSSProperties}
        className="contents phone-frame:block phone-frame:shrink-0 phone-frame:scale-(--phone-scale) phone-frame:rounded-[3.5rem] phone-frame:bg-neutral-950 phone-frame:p-3 phone-frame:shadow-2xl phone-frame:ring-1 phone-frame:ring-black/20"
      >
        <div className="contents phone-frame:relative phone-frame:block phone-frame:h-(--screen-h) phone-frame:w-(--screen-w) phone-frame:transform-gpu phone-frame:overflow-hidden phone-frame:rounded-[2.75rem] phone-frame:bg-background phone-frame:[--safe-bottom:1.25rem] phone-frame:[--safe-top:3rem] phone-frame:[--screen-h:844px] phone-frame:[--screen-w:390px]">
          <div
            ref={scroller}
            className="contents phone-frame:block phone-frame:h-full phone-frame:overflow-y-auto phone-frame:overscroll-contain phone-frame:[scrollbar-width:none]"
          >
            {children}
          </div>
          <StatusBar />
          <span
            aria-hidden
            className="pointer-events-none absolute top-2.5 left-1/2 z-[70] hidden h-8 w-28 -translate-x-1/2 rounded-full bg-black phone-frame:block"
          />
          <span
            aria-hidden
            className="pointer-events-none absolute bottom-2 left-1/2 z-[70] hidden h-1 w-32 -translate-x-1/2 rounded-full bg-white mix-blend-difference phone-frame:block"
          />
        </div>
      </div>
    </div>
  )
}

/** The drawn phone's status bar: the time, then signal, Wi-Fi and battery, light or dark
 * against whatever is under it. */
function StatusBar() {
  const { intlLocale } = useI18n()
  const now = useNow()
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-x-0 top-0 z-[70] hidden h-(--safe-top) items-center justify-between px-8 text-white mix-blend-difference phone-frame:flex"
    >
      <span className="text-[15px] font-semibold">
        {now.toLocaleTimeString(intlLocale, {
          hour: "2-digit",
          minute: "2-digit",
        })}
      </span>
      <span className="flex items-center gap-1.5">
        <Signal className="size-4" strokeWidth={2.5} />
        <Wifi className="size-4" strokeWidth={2.5} />
        <BatteryFull className="size-5" strokeWidth={2} />
      </span>
    </div>
  )
}

/** How far to shrink the drawn phone so all of it fits the window with a margin; 1 when it fits. */
const fitScale = () =>
  Math.min(
    1,
    (window.innerWidth - MARGIN) / PHONE_W,
    (window.innerHeight - MARGIN) / PHONE_H,
  )

function useFitScale() {
  const [scale, setScale] = useState(fitScale)
  useEffect(() => {
    const onResize = () => setScale(fitScale())
    window.addEventListener("resize", onResize)
    return () => window.removeEventListener("resize", onResize)
  }, [])
  return scale
}

function useNow() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15_000)
    return () => clearInterval(timer)
  }, [])
  return now
}
