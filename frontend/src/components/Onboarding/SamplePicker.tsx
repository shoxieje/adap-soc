import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { useState } from "react"

import { chooseSample, getSamples, pickSample } from "@/api/ekyc"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { MOCK } from "@/lib/role"

/**
 * Demo only: pick a prepared applicant instead of the camera. The application then runs the
 * same checks as any other. Hidden when the API offers no samples.
 */
export function SamplePicker() {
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
  if (!samples.data?.length) return null

  return (
    <>
      <Button
        variant="ghost"
        className="self-center text-muted-foreground"
        onClick={() => setOpen(true)}
      >
        Dùng hồ sơ mẫu
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Hồ sơ mẫu</DialogTitle>
          </DialogHeader>
          <ul className="flex flex-col divide-y border-y">
            {samples.data.map((s) => (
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
          {pick.isError && (
            <p className="text-sm text-destructive">
              Chưa gửi được. Thử lại sau giây lát.
            </p>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
