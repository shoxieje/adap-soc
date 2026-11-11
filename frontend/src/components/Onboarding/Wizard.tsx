import { CircleCheck, Clock } from "lucide-react"
import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { ImageStep } from "./ImageStep"

// MOCK FLOW: nothing is uploaded. The images stay in the browser, the quality gate and the
// result are simulated. The real flow calls the onboarding API (M2) when it lands.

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
  { title: string; hint: string; capture: "user" | "environment" }
> = {
  front: {
    title: "ID card: front",
    hint: "Place the card on a flat, dark surface. All four corners visible, no glare.",
    capture: "environment",
  },
  back: {
    title: "ID card: back",
    hint: "Turn the card over. Keep the chip and the QR code sharp.",
    capture: "environment",
  },
  selfie: {
    title: "Selfie",
    hint: "Face the camera in good light. No glasses, hat or mask. Only you in the frame.",
    capture: "user",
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
  // Dev-only simulation switches (see DevPanel).
  const [simulateBlur, setSimulateBlur] = useState(false)
  const [simulatedResult, setSimulatedResult] = useState<MockResult>("verified")

  const go = (offset: number) => {
    setRetake(null)
    setStep(ORDER[ORDER.indexOf(step) + offset])
  }

  const pick = (key: ImageKey, file: File) => {
    if (images[key]) URL.revokeObjectURL(images[key])
    setImages((prev) => ({ ...prev, [key]: URL.createObjectURL(file) }))
    setRetake(null)
  }

  const next = (key: ImageKey) => {
    // Mock quality gate: the first front photo fails once when the dev switch is on.
    if (key === "front" && simulateBlur && retakesUsed === 0) {
      if (images.front) URL.revokeObjectURL(images.front)
      setImages((prev) => ({ ...prev, front: undefined }))
      setRetakesUsed(1)
      setRetake(BLUR_GUIDANCE)
      return
    }
    go(1)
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

  const progress = (ORDER.indexOf(step) / (ORDER.length - 1)) * 100

  return (
    <div className="mx-auto flex w-full max-w-xl flex-col gap-4">
      <h1 className="text-2xl font-semibold">Verify your identity</h1>
      <Progress value={progress} />

      <Card>
        <CardContent>
          {step === "consent" && (
            <div className="flex flex-col gap-4">
              <h2 className="text-lg font-semibold">Before you start</h2>
              {/* PLACEHOLDER wording: the PDPA consent text is still to be written. */}
              <p className="text-sm text-muted-foreground">
                We will ask for photos of both sides of your CCCD and a selfie.
                We use them, including your facial biometric data, only to
                verify your identity. A person may review your application.
              </p>
              <div className="flex items-start gap-2">
                <Checkbox
                  id="consent"
                  checked={consent}
                  onCheckedChange={(v) => setConsent(v === true)}
                />
                <Label htmlFor="consent" className="leading-snug">
                  I agree to the processing of my personal and biometric data
                  for identity verification.
                </Label>
              </div>
              <Button
                className="self-end"
                disabled={!consent}
                onClick={() => go(1)}
              >
                Start
              </Button>
            </div>
          )}

          {(step === "front" || step === "back" || step === "selfie") && (
            <ImageStep
              key={step}
              {...IMAGE_STEPS[step]}
              image={images[step]}
              retakeGuidance={retake}
              onPick={(file) => pick(step, file)}
              onBack={() => go(-1)}
              onNext={() => next(step)}
            />
          )}

          {step === "processing" && (
            <div className="flex flex-col items-center gap-3 py-8 text-center">
              <Spinner className="size-8" />
              <p className="font-medium">Checking your documents</p>
              <p className="text-sm text-muted-foreground">
                This usually takes less than a minute.
              </p>
            </div>
          )}

          {step === "result" && (
            <div className="flex flex-col items-center gap-3 py-8 text-center">
              {simulatedResult === "verified" ? (
                <>
                  <CircleCheck className="size-10 text-emerald-600" />
                  <p className="text-lg font-semibold">You are verified</p>
                  <p className="text-sm text-muted-foreground">
                    Your account is active.
                  </p>
                </>
              ) : (
                // Risk outcomes get generic wording (anti-probing, PRD §3).
                <>
                  <Clock className="size-10 text-amber-500" />
                  <p className="text-lg font-semibold">
                    Your application is under review
                  </p>
                  <p className="text-sm text-muted-foreground">
                    A member of our team will check it. We will let you know the
                    result.
                  </p>
                </>
              )}
              <Button variant="outline" onClick={restart}>
                Start again
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {import.meta.env.DEV && (
        <DevPanel
          simulateBlur={simulateBlur}
          onSimulateBlur={setSimulateBlur}
          result={simulatedResult}
          onResult={setSimulatedResult}
        />
      )}
    </div>
  )
}

function DevPanel(props: {
  simulateBlur: boolean
  onSimulateBlur: (v: boolean) => void
  result: MockResult
  onResult: (v: MockResult) => void
}) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-dashed p-3 text-sm">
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
