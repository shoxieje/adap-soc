import type { ReactNode } from "react"

import { ThemeMenu } from "@/components/Common/ThemeMenu"
import { UserMenu } from "@/components/Common/UserMenu"
import { Wordmark } from "@/components/Common/Wordmark"
import { cn } from "@/lib/utils"

/** The applicant's steps, as the header names them. */
export const STEP_NAMES = [
  "Consent",
  "Card front",
  "Card back",
  "Selfie",
  "Result",
] as const

/**
 * The page around the onboarding steps that are not the camera: the name, where the applicant
 * is, and their account; a thin bar under the header fills as the steps go by. One centred
 * column below is the task.
 */
export function OnboardingShell({
  at,
  title,
  lede,
  children,
}: {
  at: number
  title: string
  lede?: string
  children: ReactNode
}) {
  const of = STEP_NAMES.length
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <header className="sticky top-0 z-20 bg-background/90 backdrop-blur">
        <div className="grid h-14 grid-cols-[1fr_auto_1fr] items-center gap-4 px-4 sm:px-6">
          <Wordmark asLink={false} />
          <p className="text-sm tabular-nums text-muted-foreground">
            <span className="text-foreground">
              Step {at + 1} of {of}
            </span>
            <span className="hidden sm:inline"> · {STEP_NAMES[at]}</span>
          </p>
          <div className="flex items-center justify-end gap-1">
            <ThemeMenu />
            <UserMenu />
          </div>
        </div>
        <div
          role="progressbar"
          aria-label="Progress"
          aria-valuemin={1}
          aria-valuemax={of}
          aria-valuenow={at + 1}
          className="h-0.5 w-full bg-border"
        >
          <div
            className="h-full bg-foreground transition-[width] duration-300 ease-out"
            style={{ width: `${((at + 1) / of) * 100}%` }}
          />
        </div>
      </header>
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-6 px-4 py-16 sm:px-6">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {lede && <p className="text-pretty text-muted-foreground">{lede}</p>}
        </div>
        {children}
      </main>
    </div>
  )
}

/** The camera screens' progress: a row of dots on black, the current one drawn long. */
export function ProgressDots({ at, of }: { at: number; of: number }) {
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
            "h-1.5 rounded-full bg-white transition-[width,opacity] duration-200 ease-out",
            step === at ? "w-5" : "w-1.5",
            step < at && "opacity-60",
            step > at && "opacity-20",
          )}
        />
      ))}
    </div>
  )
}
