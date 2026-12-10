import { useRef } from "react"

import { Globe, type Scene } from "@/components/Landing/Globe"
import { Wordmark } from "./Wordmark"

/* A soft field of colour behind the globe: peach, pink and sky. */
const FIELD = [
  "radial-gradient(55% 45% at 12% 8%, #ffd6c2 0%, #ffd6c200 70%)",
  "radial-gradient(50% 45% at 92% 18%, #ffcfe6 0%, #ffcfe600 70%)",
  "radial-gradient(70% 50% at 50% 104%, #cfe0ff 0%, #cfe0ff00 70%)",
  "#fff8f4",
].join(", ")

/** Log in, sign up and password pages: the form on the left and, on a wide screen, the landing
 * page's globe turning in a colour panel on the right. Always the whole window, never inside the
 * drawn phone (see __root). */
export function AuthLayout({ children }: { children: React.ReactNode }) {
  const scene = useRef<Scene>("panel")
  const panel = useRef<HTMLDivElement>(null)
  return (
    <div className="grid min-h-svh bg-background lg:grid-cols-[minmax(440px,1fr)_minmax(0,1.2fr)]">
      <div className="flex min-h-svh flex-col px-6 sm:px-12">
        <header className="py-6">
          {/* the landing page; a full load, as the landing page is the same in both apps */}
          <a
            href="/"
            className="rounded-md focus-visible:outline-2 focus-visible:outline-ring"
          >
            <Wordmark asLink={false} />
          </a>
        </header>
        <main className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[23rem]">{children}</div>
        </main>
        <footer className="py-6 text-xs text-muted-foreground">
          Bản thử nghiệm, chỉ dùng dữ liệu mẫu.{" "}
          <a href="/privacy" className="underline underline-offset-2">
            Quyền riêng tư
          </a>
        </footer>
      </div>

      <div className="hidden p-3 lg:block">
        <div
          ref={panel}
          aria-hidden
          className="sticky top-3 h-[calc(100svh-1.5rem)] overflow-hidden rounded-[28px] [&_canvas]:absolute [&_canvas]:inset-0 [&_canvas]:size-full"
          style={{ background: FIELD }}
        >
          <Globe scene={scene} host={panel} />
          <p className="absolute top-12 left-12 text-[clamp(28px,2.6vw,44px)] leading-[1.06] font-semibold tracking-[-0.03em] text-[#151515]">
            Xác minh đúng người.
            <br />
            Theo sát dòng tiền.
          </p>
        </div>
      </div>
    </div>
  )
}
