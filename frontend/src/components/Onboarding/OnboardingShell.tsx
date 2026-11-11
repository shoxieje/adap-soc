import type { ReactNode } from "react"

import { DevRoleSwitcher } from "@/components/Sidebar/DevRoleSwitcher"
import { Button } from "@/components/ui/button"
import useAuth from "@/hooks/useAuth"
import { cn } from "@/lib/utils"

/**
 * The page around the onboarding steps that are not the camera: no sidebar and no app
 * chrome (there is nowhere else to go yet), the name in one corner, progress and log out in
 * the other, and one centred column that is the task.
 */
export function OnboardingShell({
  progress,
  title,
  lede,
  children,
}: {
  progress: ReactNode
  title: string
  lede?: string
  children: ReactNode
}) {
  const { logout } = useAuth()
  return (
    <div className="relative flex min-h-svh flex-col bg-background">
      <header className="absolute inset-x-0 top-0 flex items-center justify-between gap-4 px-6 py-5">
        <span className="font-semibold tracking-tight">Agentic eKYC</span>
        <div className="flex items-center gap-4">
          {progress}
          <div className="w-32">
            <DevRoleSwitcher />
          </div>
          <Button variant="ghost" size="sm" onClick={logout}>
            Log out
          </Button>
        </div>
      </header>
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-6 px-6 py-24">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-2xl font-semibold text-balance">{title}</h1>
          {lede && <p className="text-pretty text-muted-foreground">{lede}</p>}
        </div>
        {children}
      </main>
    </div>
  )
}

/** Where the applicant is in the run of steps: a row of dots, the current one drawn long. */
export function ProgressDots({
  at,
  of,
  inverted = false,
}: {
  at: number
  of: number
  inverted?: boolean
}) {
  const on = inverted ? "bg-white" : "bg-foreground"
  return (
    <div
      role="img"
      aria-label={`Step ${at + 1} of ${of}`}
      className="flex items-center gap-1.5"
    >
      {Array.from({ length: of }, (_, step) => step).map((step) => (
        <span
          key={step}
          className={cn(
            "h-1.5 rounded-full transition-[width,opacity] duration-200 ease-out",
            on,
            step === at ? "w-5" : "w-1.5",
            step < at && "opacity-60",
            step > at && "opacity-20",
          )}
        />
      ))}
    </div>
  )
}
