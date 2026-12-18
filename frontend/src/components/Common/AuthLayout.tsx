import { useI18n } from "@/lib/i18n"
import { AuthField } from "./AuthField"
import { LanguageToggle } from "./LanguageToggle"
import { Wordmark } from "./Wordmark"

/* A soft field of colour behind the dot grid: peach, pink and sky. */
const FIELD = [
  "radial-gradient(55% 45% at 12% 8%, #ffd6c2 0%, #ffd6c200 70%)",
  "radial-gradient(50% 45% at 92% 18%, #ffcfe6 0%, #ffcfe600 70%)",
  "radial-gradient(70% 50% at 50% 104%, #cfe0ff 0%, #cfe0ff00 70%)",
  "#fff8f4",
].join(", ")

/** Log in, sign up and password pages: the form on the left and, on a wide screen, the
 * product's story in dots (AuthField) in a colour panel on the right. Always the whole window,
 * never inside the drawn phone (see __root). */
export function AuthLayout({ children }: { children: React.ReactNode }) {
  const { tx } = useI18n()
  return (
    <div className="grid min-h-svh bg-background lg:grid-cols-[minmax(440px,1fr)_minmax(0,1.2fr)]">
      <div className="flex min-h-svh flex-col px-6 sm:px-12">
        <header className="flex items-center justify-between py-6">
          {/* the landing page; a full load, as the landing page is the same in both apps */}
          <a
            href="/"
            className="rounded-md focus-visible:outline-2 focus-visible:outline-ring"
          >
            <Wordmark asLink={false} />
          </a>
          <LanguageToggle />
        </header>
        <main className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[23rem]">{children}</div>
        </main>
        <footer className="py-6 text-xs text-muted-foreground">
          {tx(
            "Demo environment using sample data only.",
            "Bản thử nghiệm, chỉ dùng dữ liệu mẫu.",
          )}{" "}
          <a href="/privacy" className="underline underline-offset-2">
            {tx("Privacy", "Quyền riêng tư")}
          </a>
        </footer>
      </div>

      <div className="hidden p-3 lg:block">
        <div
          aria-hidden
          className="sticky top-3 h-[calc(100svh-1.5rem)] overflow-hidden rounded-[28px]"
          style={{ background: FIELD }}
        >
          <AuthField />
          <p className="absolute top-12 left-12 text-[clamp(28px,2.6vw,44px)] leading-[1.06] font-semibold tracking-[-0.03em] text-[#151515]">
            {tx("Verify every identity.", "Xác minh đúng người.")}
            <br />
            {tx("Follow every flow.", "Theo sát dòng tiền.")}
          </p>
        </div>
      </div>
    </div>
  )
}
