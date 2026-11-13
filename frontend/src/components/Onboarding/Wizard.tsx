import { CircleCheck, Clock } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { CaptureStep, type LivenessFrames } from "./CaptureStep"
import { OnboardingShell, ProgressDots } from "./OnboardingShell"

// MOCK FLOW: nothing is uploaded. Captured frames stay in the browser, the quality gate and
// the result are simulated. The real flow calls the onboarding API (M2) when it lands.

type ImageKey = "front" | "back" | "selfie"
type Step = "consent" | ImageKey | "processing" | "result"
type MockResult = "verified" | "under_review"

const ORDER: Step[] = [
  "consent",
  "front",
  "back",
  "selfie",
  "processing",
  "result",
]

const IMAGE_STEPS: Record<
  ImageKey,
  { title: string; instruction: string; kind: "card" | "selfie" }
> = {
  front: {
    title: "ID card: front",
    instruction:
      "Place the card on a flat, dark surface and fit it inside the frame. The photo is taken automatically.",
    kind: "card",
  },
  back: {
    title: "ID card: back",
    instruction: "Turn the card over. Keep the chip and the QR code sharp.",
    kind: "card",
  },
  selfie: {
    title: "Selfie",
    instruction:
      "Fit your face inside the oval, in good light. No glasses, hat or mask. Only you in the frame.",
    kind: "selfie",
  },
}

// What the real quality gate (#1) would say for a blurry front photo: specific guidance.
const BLUR_GUIDANCE =
  "The photo is blurry. Hold the phone still, about 20 cm from the card, in good light."

export function Wizard() {
  const [step, setStep] = useState<Step>("consent")
  const [consent, setConsent] = useState(false)
  const [images, setImages] = useState<Partial<Record<ImageKey, string>>>({})
  const [retake, setRetake] = useState<string | null>(null)
  const [retakesUsed, setRetakesUsed] = useState(0)
  // The selfie sequence frames, for liveness (#6). Uploaded with the selfie once the
  // onboarding API (M2) exists; the mock flow only keeps them.
  const liveness = useRef<LivenessFrames | null>(null)
  // Dev-only simulation switches (see DevPanel).
  const [simulateBlur, setSimulateBlur] = useState(false)
  const [simulatedResult, setSimulatedResult] = useState<MockResult>("verified")

  const go = (offset: number) => {
    setRetake(null)
    setStep(ORDER[ORDER.indexOf(step) + offset])
  }

  // Works from the latest state: the quality-gate callback runs after a delay.
  const setImage = (key: ImageKey, image: Blob | undefined) => {
    const url = image ? URL.createObjectURL(image) : undefined
    setImages((prev) => {
      const old = prev[key]
      if (old) URL.revokeObjectURL(old)
      return { ...prev, [key]: url }
    })
  }

  // The browser chose a frame: send it to the quality gate (#1). Pass → next step; fail →
  // the agent asks for a retake with specific guidance and the camera reopens.
  const captured = (key: ImageKey, image: Blob) => {
    setImage(key, image)
    setRetake(null)
    setTimeout(() => {
      // MOCK quality gate: the first front photo fails once when the dev switch is on.
      if (key === "front" && simulateBlur && retakesUsed === 0) {
        setImage(key, undefined)
        setRetakesUsed(1)
        setRetake(BLUR_GUIDANCE)
      } else go(1)
    }, 1000)
  }

  // Going back retakes the previous photo.
  const back = () => {
    const previous = ORDER[ORDER.indexOf(step) - 1]
    if (previous === "front" || previous === "back")
      setImage(previous, undefined)
    go(-1)
  }

  useEffect(() => {
    if (step !== "processing") return
    const timer = setTimeout(() => setStep("result"), 1500)
    return () => clearTimeout(timer)
  }, [step])

  const restart = () => {
    for (const url of Object.values(images)) if (url) URL.revokeObjectURL(url)
    setImages({})
    setConsent(false)
    setRetakesUsed(0)
    setRetake(null)
    setStep("consent")
  }

  // Five dots: consent, front, back, selfie, result (processing shares the last one).
  const dots = (inverted = false) => (
    <ProgressDots
      at={Math.min(ORDER.indexOf(step), 4)}
      of={5}
      inverted={inverted}
    />
  )

  if (step === "front" || step === "back" || step === "selfie") {
    return (
      <CaptureStep
        key={step}
        {...IMAGE_STEPS[step]}
        progress={dots(true)}
        image={images[step]}
        retakeGuidance={retake}
        onCapture={(image, frames) => {
          if (frames) liveness.current = frames
          captured(step, image)
        }}
        onBack={back}
      />
    )
  }

  if (step === "consent") {
    return (
      <OnboardingShell
        progress={dots()}
        title="Verify your identity"
        lede="You will scan both sides of your CCCD with your camera, then take a selfie. It takes about two minutes."
      >
        {/* PLACEHOLDER wording: the PDPA consent text is still to be written. */}
        <p className="text-sm text-muted-foreground">
          We use the photos, including your facial biometric data, only to
          verify your identity. A person may review your application.
        </p>
        <div className="flex items-start gap-2">
          <Checkbox
            id="consent"
            checked={consent}
            onCheckedChange={(v) => setConsent(v === true)}
          />
          <Label htmlFor="consent" className="leading-snug">
            I agree to the processing of my personal and biometric data for
            identity verification.
          </Label>
        </div>
        <Button size="lg" disabled={!consent} onClick={() => go(1)}>
          Start
        </Button>
        {import.meta.env.DEV && (
          <DevPanel
            simulateBlur={simulateBlur}
            onSimulateBlur={setSimulateBlur}
            result={simulatedResult}
            onResult={setSimulatedResult}
          />
        )}
      </OnboardingShell>
    )
  }

  if (step === "processing") {
    return (
      <OnboardingShell
        progress={dots()}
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
      progress={dots()}
      title={verified ? "You are verified" : "Your application is under review"}
      lede={
        verified
          ? "Your account is active."
          : "A member of our team will check it. We will let you know the result."
      }
    >
      {verified ? (
        <CircleCheck className="size-10 text-emerald-600" />
      ) : (
        <Clock className="size-10 text-amber-500" />
      )}
      <Button variant="outline" className="self-start" onClick={restart}>
        Start again
      </Button>
    </OnboardingShell>
  )
}

function DevPanel(props: {
  simulateBlur: boolean
  onSimulateBlur: (v: boolean) => void
  result: MockResult
  onResult: (v: MockResult) => void
}) {
  return (
    <div className="mt-6 flex flex-col gap-2 rounded-lg border border-dashed p-3 text-sm">
      <p className="font-medium text-muted-foreground">Dev: simulate</p>
      <div className="flex items-center gap-2">
        <Checkbox
          id="sim-blur"
          checked={props.simulateBlur}
          onCheckedChange={(v) => props.onSimulateBlur(v === true)}
        />
        <Label htmlFor="sim-blur">
          First front photo fails the quality gate
        </Label>
      </div>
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
    </div>
  )
}
