import { CircleCheck, Clock } from "lucide-react"
import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { CaptureStep } from "./CaptureStep"
import { OnboardingShell, ProgressDots, STEP_NAMES } from "./OnboardingShell"

// The captures are real: each card side and the liveness challenge are uploaded to
// /captures (D-033, D-035) and come back as capture ids. MOCK from there: the processing and
// the result are simulated until the onboarding API (M2) runs the checks on those ids.

type CaptureKey = "front" | "back" | "selfie"
type Step = "consent" | CaptureKey | "processing" | "result"
type MockResult = "verified" | "under_review"

const ORDER: Step[] = [
  "consent",
  "front",
  "back",
  "selfie",
  "processing",
  "result",
]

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
  // Capture ids from the server: what the onboarding API (M2) will run the checks on.
  const [captures, setCaptures] = useState<Partial<Record<CaptureKey, string>>>(
    {},
  )
  // Dev-only simulation switch (see DevPanel).
  const [simulatedResult, setSimulatedResult] = useState<MockResult>("verified")

  const go = (offset: number) => setStep(ORDER[ORDER.indexOf(step) + offset])

  const captured = (key: CaptureKey, captureId: string) => {
    setCaptures((prev) => ({ ...prev, [key]: captureId }))
    go(1)
  }

  useEffect(() => {
    if (step !== "processing") return
    const timer = setTimeout(() => setStep("result"), 1500)
    return () => clearTimeout(timer)
  }, [step])

  const restart = () => {
    setCaptures({})
    setConsent(false)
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
        onBack={() => go(-1)}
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
        {import.meta.env.DEV && (
          <DevPanel
            result={simulatedResult}
            onResult={setSimulatedResult}
            captures={captures}
          />
        )}
      </OnboardingShell>
    )
  }

  if (step === "processing") {
    return (
      <OnboardingShell
        at={at}
        title="Checking your documents"
        lede="This usually takes less than a minute."
      >
        <Spinner className="size-8" />
      </OnboardingShell>
    )
  }

  // Risk outcomes get generic wording (anti-probing, PRD §4.1).
  const verified = simulatedResult === "verified"
  return (
    <OnboardingShell
      at={at}
      title={verified ? "You are verified" : "Your application is under review"}
      lede={
        verified
          ? "Your account is active."
          : "A member of our team will check it. We will let you know the result."
      }
    >
      {verified ? (
        <CircleCheck className="size-10" strokeWidth={1.5} />
      ) : (
        <Clock className="size-10 text-muted-foreground" strokeWidth={1.5} />
      )}
      <Button variant="outline" className="self-start" onClick={restart}>
        Start again
      </Button>
    </OnboardingShell>
  )
}

function DevPanel(props: {
  result: MockResult
  onResult: (v: MockResult) => void
  captures: Partial<Record<CaptureKey, string>>
}) {
  return (
    <div className="mt-6 flex flex-col gap-2 rounded-md border border-dashed p-3 text-sm">
      <p className="font-medium text-muted-foreground">Dev: simulate</p>
      <div className="flex items-center gap-2">
        <Checkbox
          id="sim-review"
          checked={props.result === "under_review"}
          onCheckedChange={(v) =>
            props.onResult(v === true ? "under_review" : "verified")
          }
        />
        <Label htmlFor="sim-review">Result: under review (AMBER / RED)</Label>
      </div>
      {Object.keys(props.captures).length > 0 && (
        <p className="font-mono text-xs text-muted-foreground">
          {Object.entries(props.captures)
            .map(([k, v]) => `${k} ${v}`)
            .join(" · ")}
        </p>
      )}
    </div>
  )
}
