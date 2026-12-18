import { useQuery } from "@tanstack/react-query"
import { Video } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { sampleFrames, sampleImage, takeSampleStep } from "@/api/ekyc"
import type { CardCapturePublic } from "@/client"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { useI18n } from "@/lib/i18n"
import { AutoplayBar } from "./AutoplayBar"
import { AUTO_FPS, HOLD_MS, isRunning, useAutoplay } from "./autoplay"
import {
  type CaptureStepProps,
  FlashCover,
  flashWarning,
  ShutterButton,
  StepHeader,
} from "./CaptureStep"
import { CardRecovery } from "./CardRecovery"
import { DEMO_FLASH } from "./camera/liveness"

const FPS = 10 // the sample's face frames, as the API stores them (AUTO_FPS during a run)

/**
 * Demo only: a capture step that shows the picked sample where the camera would be. The
 * button makes the step's capture from the sample through the camera upload's ingest, so every
 * check runs as usual. The pattern of a test image in place of the camera, step by step, is
 * Stripe Identity's test mode.
 */
export function SampleStep(
  props: CaptureStepProps & {
    sample: string
    step: "front" | "back" | "selfie"
    instruction: string
    onDone: (captureId: string) => void
    onReview?: (captureId: string) => void
  },
) {
  const { tx } = useI18n()
  const [state, setState] = useState<
    "idle" | "recording" | "flashing" | "sending"
  >("idle")
  const [colour, setColour] = useState<string | null>(null)
  const [error, setError] = useState(false)
  const [admission, setAdmission] = useState<CardCapturePublic | null>(null)
  const busy = useRef(false) // one capture per tap, even two taps in the same tick
  const frames = useFrames(props.sample, props.step === "selfie")
  const card = useCardUrl(props.sample, props.step)
  const running = isRunning(useAutoplay())

  const send = async () => {
    if (busy.current) return
    busy.current = true
    setState("sending")
    setError(false)
    try {
      const capture = await takeSampleStep(props.sample, props.step)
      if ("admission" in capture && capture.admission.action !== "ready") {
        setAdmission(capture)
        setState("idle")
      } else props.onDone(capture.capture_id)
    } catch {
      setError(true)
      setState("idle")
      busy.current = false
    }
  }

  // The run presses the button once the picture has been up for a moment.
  const ready = props.step === "selfie" ? !!frames.data : !!card
  const auto = running && ready && state === "idle" && !error && !admission
  const press = useRef(() => {})
  press.current = () =>
    props.step === "selfie" ? setState("recording") : send()
  useEffect(() => {
    if (!auto) return
    const timer = setTimeout(() => press.current(), HOLD_MS)
    return () => clearTimeout(timer)
  }, [auto])

  // After the face frames, the flash step as the live camera shows it: the warning, then each
  // colour over the whole screen, then the upload.
  const sendRef = useRef(send)
  sendRef.current = send
  useEffect(() => {
    if (state !== "flashing") return
    const { colours, segment_ms, lead_ms } = DEMO_FLASH
    const timers = colours.map((c, i) =>
      setTimeout(() => setColour(c), lead_ms + i * segment_ms),
    )
    timers.push(
      setTimeout(
        () => {
          setColour(null)
          void sendRef.current()
        },
        lead_ms + colours.length * segment_ms,
      ),
    )
    return () => {
      timers.forEach(clearTimeout)
      setColour(null)
    }
  }, [state])

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-black text-white">
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-6 px-4 pt-[calc(max(0.75rem,var(--safe-top))+3.5rem)] pb-[max(1.5rem,var(--safe-bottom))]">
        <div className="flex min-h-0 w-full flex-1 items-center justify-center">
          {props.step === "selfie" ? (
            <FacePlayer
              urls={frames.data ?? null}
              playing={state === "recording"}
              fps={running ? AUTO_FPS : FPS}
              onEnd={() => setState("flashing")}
            />
          ) : card ? (
            <img
              src={card}
              alt={tx("Sample ID card", "Ảnh mẫu căn cước")}
              className="h-auto max-h-full w-auto max-w-[min(100%,28rem)] rounded-lg border-2 border-white"
            />
          ) : (
            <Spinner className="size-8" />
          )}
        </div>
        <div className="flex flex-col items-center gap-3 text-center">
          {state === "flashing" && !colour && (
            <p aria-live="polite" className="max-w-sm text-sm text-white/80">
              {tx(
                "Hold still and look at the screen.",
                "Giữ yên, nhìn vào màn hình.",
              )}
            </p>
          )}
          {(state === "recording" || state === "flashing") && (
            <p className="flex items-center gap-2 text-xs text-white/70">
              <span className="size-2 animate-pulse rounded-full bg-white" />{" "}
              {tx("Recording", "Đang quay")}
            </p>
          )}
          {state === "sending" && (
            <p className="flex items-center gap-2 text-sm text-white/80">
              <Spinner className="size-4" />{" "}
              {tx("Checking photo…", "Đang kiểm tra ảnh…")}
            </p>
          )}
          {admission && (
            <CardRecovery
              admission={admission.admission}
              onRetry={() => {
                setAdmission(null)
                busy.current = false
              }}
              onReview={() => props.onReview?.(admission.capture_id)}
            />
          )}
          {state === "idle" && !admission && (
            <>
              <p className="max-w-sm text-sm text-white/80">
                {error || frames.isError
                  ? tx(
                      "Couldn't send. Please try again.",
                      "Chưa gửi được. Thử lại.",
                    )
                  : props.instruction}
              </p>
              {props.step === "selfie" && (
                <p className="max-w-sm text-xs text-white/60">
                  {flashWarning()}
                </p>
              )}
              {props.step === "selfie" ? (
                <Button
                  size="lg"
                  className="rounded-full bg-white text-black hover:bg-white/90"
                  disabled={!frames.data}
                  onClick={() =>
                    frames.isError ? frames.refetch() : setState("recording")
                  }
                >
                  <Video /> {tx("Record video", "Quay video")}
                </Button>
              ) : (
                <ShutterButton onClick={send} disabled={false} />
              )}
            </>
          )}
        </div>
      </div>
      <StepHeader
        {...props}
        onBack={() => state !== "sending" && props.onBack()}
      />
      <AutoplayBar />
      {colour && <FlashCover colour={colour} fadeMs={DEMO_FLASH.fade_ms} />}
    </div>
  )
}

function useObjectUrl(
  key: string,
  load: () => Promise<string>,
  enabled: boolean,
) {
  const q = useQuery({
    queryKey: ["sample-image", key],
    queryFn: load,
    staleTime: Infinity,
    enabled,
  })
  return q.data ?? null
}

/** The sample's card side as an object URL; none at the face step. */
function useCardUrl(sample: string, step: "front" | "back" | "selfie") {
  const path = `${sample}/card/${step}`
  return useObjectUrl(path, () => sampleImage(path), step !== "selfie")
}

function useFrames(sample: string, enabled: boolean) {
  return useQuery({
    queryKey: ["sample-frames", sample],
    queryFn: async () => {
      const n = await sampleFrames(sample)
      return Promise.all(
        Array.from({ length: n }, (_, i) => sampleImage(`${sample}/face/${i}`)),
      )
    },
    enabled,
    staleTime: Infinity,
  })
}

/** The sample's face frames in the oval: the first frame still, then played once at `fps` as
 * the recording, then `onEnd`. */
function FacePlayer({
  urls,
  playing,
  fps,
  onEnd,
}: {
  urls: string[] | null
  playing: boolean
  fps: number
  onEnd: () => void
}) {
  const { tx } = useI18n()
  const [at, setAt] = useState(0)
  const end = useRef(onEnd)
  end.current = onEnd
  const count = urls?.length ?? 0
  useEffect(() => {
    if (!playing || count === 0) return
    setAt(0)
    let i = 0
    const timer = setInterval(() => {
      i += 1
      if (i >= count) {
        clearInterval(timer)
        end.current()
      } else setAt(i)
    }, 1000 / fps)
    return () => clearInterval(timer)
  }, [playing, count, fps])

  if (!urls?.length) return <Spinner className="size-8" />
  return (
    <div className="aspect-[3/4] w-[min(18rem,calc(var(--screen-w)*0.72),calc(var(--screen-h)*0.45))] overflow-hidden rounded-[50%] border-2 border-white">
      <img
        src={urls[at]}
        alt={tx("Sample face photo", "Ảnh mẫu khuôn mặt")}
        className="size-full object-cover"
      />
    </div>
  )
}
