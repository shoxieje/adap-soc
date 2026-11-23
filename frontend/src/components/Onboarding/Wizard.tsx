import { useQuery } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { CircleCheck, Clock } from "lucide-react"
import { useRef, useState } from "react"

import { OnboardingService } from "@/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { type IdempotencyHeaders, retryable, sendOnce } from "@/lib/idempotent"
import { CaptureStep } from "./CaptureStep"
import { OnboardingShell, ProgressDots, STEP_NAMES } from "./OnboardingShell"

type CaptureKey = "front" | "back" | "selfie"
type Step = "consent" | CaptureKey | "processing"

const ORDER: Step[] = ["consent", "front", "back", "selfie", "processing"]

const CARD_STEPS = {
  front: {
    title: "ID card: front",
    instruction:
      "Place the card on a flat, dark surface and fit it inside the frame. The photo is taken automatically.",
  },
  back: {
    title: "ID card: back",
    instruction: "Turn the card over. Keep the chip and the QR code sharp.",
  },
}

export function Wizard() {
  const [step, setStep] = useState<Step>("consent")
  const [consent, setConsent] = useState(false)
  // Capture ids from the server sent to the onboarding API.
  const [captures, setCaptures] = useState<Partial<Record<CaptureKey, string>>>(
    {},
  )
  const [run, setRun] = useState<{ caseId: string; attempt: number }>()
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<
    null | "retryable" | "terminal"
  >(null)
  const submitHeaders = useRef<IdempotencyHeaders | null>(null)
  const inFlight = useRef(false)

  const current = useQuery({
    queryKey: ["onboarding-session", run?.caseId, run?.attempt],
    enabled: step === "processing" && !!run && !submitting && !submitError,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      if (!run) throw new Error("No onboarding session")
      return (
        await OnboardingService.readSession({
          path: { case_id: run.caseId },
          signal,
        })
      ).data
    },
    refetchInterval: ({ state }) =>
      state.data?.status === "submitted" ? 2000 : false,
  })

  const go = (offset: number) => setStep(ORDER[ORDER.indexOf(step) + offset])

  const submitCaptures = async (ids: typeof captures) => {
    if (inFlight.current) return
    inFlight.current = true
    setStep("processing")
    setSubmitError(null)
    setSubmitting(true)
    try {
      const { front, back, selfie } = ids
      if (!front || !back || !selfie) throw new Error("Missing captures")
      const card = { card_front: front, card_back: back }
      const response = await sendOnce((headers) => {
        submitHeaders.current ??= headers
        return run
          ? OnboardingService.retakeCard({
              headers: submitHeaders.current,
              path: { case_id: run.caseId },
              body: card,
            })
          : OnboardingService.submit({
              headers: submitHeaders.current,
              body: { ...card, liveness_capture: selfie },
            })
      })
      submitHeaders.current = null
      setRun((prev) => ({
        caseId: response.data.case_id,
        attempt: (prev?.attempt ?? 0) + 1,
      }))
    } catch (err) {
      if (retryable(err)) {
        setSubmitError("retryable")
      } else {
        submitHeaders.current = null
        const detail =
          err instanceof AxiosError
            ? (err.response?.data as { detail?: { code?: unknown } })?.detail
            : undefined
        if (
          err instanceof AxiosError &&
          err.response?.status === 409 &&
          detail?.code === "NOT_RETAKE"
        ) {
          setSubmitError(null)
          void current.refetch()
        } else {
          setSubmitError("terminal")
        }
      }
    } finally {
      inFlight.current = false
      setSubmitting(false)
    }
  }

  const captured = (key: CaptureKey, captureId: string) => {
    submitHeaders.current = null
    const next = { ...captures, [key]: captureId }
    setCaptures(next)
    if (key === "selfie" || (key === "back" && run)) {
      void submitCaptures(next)
    } else {
      go(1)
    }
  }

  const restart = () => {
    submitHeaders.current = null
    setCaptures({})
    setConsent(false)
    setRun(undefined)
    setSubmitError(null)
    setStep("consent")
  }

  // Five steps: consent, front, back, selfie, result (processing shares the last one).
  const at = Math.min(ORDER.indexOf(step), STEP_NAMES.length - 1)
  const progress = <ProgressDots at={at} of={STEP_NAMES.length} />

  if (step === "front" || step === "back") {
    return (
      <CaptureStep
        key={step}
        kind="card"
        side={step}
        {...CARD_STEPS[step]}
        progress={progress}
        onDone={(id) => captured(step, id)}
        onBack={() =>
          step === "front" && run ? setStep("processing") : go(-1)
        }
      />
    )
  }

  if (step === "selfie") {
    return (
      <CaptureStep
        kind="selfie"
        title="Selfie"
        progress={progress}
        onDone={(id) => captured("selfie", id)}
        onBack={() => go(-1)}
      />
    )
  }

  if (step === "consent") {
    return (
      <OnboardingShell
        at={at}
        title="Verify your identity"
        lede="You will scan both sides of your CCCD with your camera, then record a short video of your face. It takes about two minutes."
      >
        {/* PLACEHOLDER wording: the PDPA consent text is still to be written. */}
        <p className="text-sm text-muted-foreground">
          We use the photos and the video, including your facial biometric data,
          only to verify your identity. A person may review your application.
        </p>
        <div className="flex items-start gap-2">
          <Checkbox
            id="consent"
            className="mt-0.5"
            checked={consent}
            onCheckedChange={(v) => setConsent(v === true)}
          />
          <Label htmlFor="consent" className="leading-5">
            I agree to the processing of my personal and biometric data for
            identity verification.
          </Label>
        </div>
        <Button size="lg" disabled={!consent} onClick={() => go(1)}>
          Start
        </Button>
      </OnboardingShell>
    )
  }

  if (submitError || (!submitting && current.isError)) {
    return (
      <OnboardingShell at={at} title="Không thể xử lý yêu cầu lúc này.">
        {submitError === "terminal" ? (
          <div className="flex flex-wrap gap-2">
            {run && (
              <Button
                onClick={() => {
                  setSubmitError(null)
                  setStep("front")
                }}
              >
                Chụp lại thẻ
              </Button>
            )}
            <Button variant={run ? "outline" : "default"} onClick={restart}>
              Bắt đầu lại
            </Button>
          </div>
        ) : (
          <Button
            disabled={submitting || current.isFetching}
            onClick={() =>
              submitError === "retryable"
                ? void submitCaptures(captures)
                : void current.refetch()
            }
          >
            Thử lại
          </Button>
        )}
      </OnboardingShell>
    )
  }

  const result = submitting ? undefined : current.data
  const verified = result?.status === "approved"
  const retake = result?.status === "retake"
  const pending = !result || result.status === "submitted"
  return (
    <OnboardingShell
      at={at}
      title={result?.message ?? "Hồ sơ đang được xử lý."}
    >
      {pending ? (
        <Spinner className="size-8" />
      ) : retake ? (
        <Button onClick={() => setStep("front")}>Chụp lại thẻ</Button>
      ) : verified ? (
        <CircleCheck className="size-10" strokeWidth={1.5} />
      ) : (
        <Clock className="size-10 text-muted-foreground" strokeWidth={1.5} />
      )}
      {verified && (
        <Button variant="outline" className="self-start" onClick={restart}>
          Bắt đầu lại
        </Button>
      )}
    </OnboardingShell>
  )
}
