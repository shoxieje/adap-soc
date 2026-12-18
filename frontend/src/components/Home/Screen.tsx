import type { ReactNode } from "react"

import { UserMenu } from "@/components/Common/UserMenu"
import useAuth from "@/hooks/useAuth"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** The top of the applicant's screens: their initials (the account menu) and a greeting, or a
 * tab's title. Opaque and held at the top, so nothing scrolls under the status bar. */
export function AppHeader({ title }: { title?: string }) {
  const { user } = useAuth()
  const { tx } = useI18n()
  return (
    <header className="sticky top-0 z-20 bg-background pt-(--safe-top)">
      <div className="flex h-16 items-center gap-3 px-5">
        {title ? (
          <h1 className="flex-1 text-xl font-semibold">{title}</h1>
        ) : (
          <div className="flex min-w-0 flex-1 flex-col">
            <span className="text-xs text-muted-foreground">
              {tx("Hello", "Xin chào")}
            </span>
            <span className="truncate font-medium">
              {user?.full_name || user?.email}
            </span>
          </div>
        )}
        <UserMenu className="size-10 border-0 bg-crimson-50 text-sm text-crimson-700 hover:bg-crimson-100" />
      </div>
    </header>
  )
}

/** A full screen with the header, its content and, when given, its actions held at the bottom.
 * The actions sit above the header, so a sheet one of them opens dims the whole screen. */
export function Screen({
  children,
  actions,
}: {
  children: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="flex min-h-(--screen-h) flex-col bg-background">
      <AppHeader />
      <main className="flex flex-1 flex-col gap-6 px-5 pt-4 pb-6">
        {children}
      </main>
      {actions && (
        <div className="sticky bottom-0 z-30 flex flex-col gap-1 bg-background px-5 pt-3 pb-[calc(var(--safe-bottom)+1rem)]">
          {actions}
        </div>
      )}
    </div>
  )
}

const TONE = {
  start: "bg-crimson-50 text-crimson-700",
  wait: "bg-outcome-amber-bg text-outcome-amber-fg",
  good: "bg-outcome-green-bg text-outcome-green",
  bad: "bg-outcome-red-bg text-outcome-red-fg",
}

/** A state's emblem, coloured by where the person stands, its title and one line under it. */
export function StateHead({
  tone,
  icon,
  title,
  lede,
}: {
  tone: keyof typeof TONE
  icon: ReactNode
  title: string
  lede: string
}) {
  return (
    <div className="flex flex-col gap-3">
      <span
        className={cn(
          "flex size-14 items-center justify-center rounded-full",
          TONE[tone],
        )}
      >
        {icon}
      </span>
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="text-pretty text-muted-foreground">{lede}</p>
    </div>
  )
}
