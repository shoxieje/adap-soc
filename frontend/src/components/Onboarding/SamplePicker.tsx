import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { useState } from "react"

import { chooseSample, getSamples, pickSample } from "@/api/ekyc"
import { Sheet } from "@/components/Home/Sheet"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"
import { MOCK } from "@/lib/role"
import { startAutoplay } from "./autoplay"

/**
 * Demo only: pick a prepared applicant instead of the camera, or run them all one after another
 * (`autoplay`). The application then runs the same checks as any other. Hidden when the API
 * offers no samples. The list is a sheet inside the app, so it stays in the drawn phone.
 */
export function SamplePicker() {
  const { tx } = useI18n()
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const samples = useQuery({ queryKey: ["samples"], queryFn: getSamples })
  // The real API walks the sample through every step (SampleStep); mock mode answers at once.
  const pick = useMutation({
    mutationFn: async (id: string) => {
      if (MOCK) return pickSample(id)
      chooseSample(id)
      return null
    },
    onSuccess: (a) => {
      queryClient.setQueryData(["myApplication"], a)
      setOpen(false)
      navigate({ to: "/onboarding" })
    },
  })
  const run = useMutation({ mutationFn: startAutoplay })
  const list = samples.data
  if (!list?.length) return null

  return (
    <>
      <Button
        variant="ghost"
        className="self-center text-muted-foreground"
        onClick={() => setOpen(true)}
      >
        {tx("Use a sample profile", "Dùng hồ sơ mẫu")}
      </Button>
      {open && (
        <Sheet
          variant="sheet"
          title={tx("Sample profiles", "Hồ sơ mẫu")}
          onBack={() => setOpen(false)}
          footer={
            <>
              {(pick.isError || run.isError) && (
                <p role="alert" className="text-sm text-destructive">
                  {tx(
                    "Couldn't submit. Please try again in a moment.",
                    "Chưa gửi được. Thử lại sau giây lát.",
                  )}
                </p>
              )}
              {!MOCK && (
                <Button
                  size="lg"
                  disabled={run.isPending}
                  onClick={() => run.mutate(list)}
                >
                  {tx(
                    `Auto-run ${list.length} cases`,
                    `Chạy tự động ${list.length} ca`,
                  )}
                </Button>
              )}
            </>
          }
        >
          <ul className="flex flex-col divide-y border-y">
            {list.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  disabled={pick.isPending}
                  onClick={() => pick.mutate(s.id)}
                  className="flex w-full flex-col gap-0.5 px-1 py-3 text-left transition-colors hover:bg-accent/60 disabled:opacity-50"
                >
                  <span className="text-sm font-medium">{s.label}</span>
                  <span className="text-xs text-muted-foreground">
                    {s.hint}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </>
  )
}
