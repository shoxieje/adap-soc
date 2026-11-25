import { useQuery } from "@tanstack/react-query"
import { Video } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { sampleFrames, sampleImage, takeSampleStep } from "@/api/ekyc"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { type CaptureStepProps, ShutterButton, StepHeader } from "./CaptureStep"

const FPS = 10 // the sample's face frames, as the API stores them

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
  },
) {
  const [state, setState] = useState<"idle" | "recording" | "sending">("idle")
  const [error, setError] = useState(false)
  const busy = useRef(false) // one capture per tap, even two taps in the same tick
  const frames = useFrames(props.sample, props.step === "selfie")

  const send = async () => {
    if (busy.current) return
    busy.current = true
    setState("sending")
    setError(false)
    try {
      props.onDone(await takeSampleStep(props.sample, props.step))
    } catch {
      setError(true)
      setState("idle")
      busy.current = false
    }
  }

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-black text-white">
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-6 px-4 pt-[calc(max(0.75rem,env(safe-area-inset-top))+3.5rem)] pb-[max(1.5rem,env(safe-area-inset-bottom))]">
        <div className="flex min-h-0 w-full flex-1 items-center justify-center">
          {props.step === "selfie" ? (
            <FacePlayer
              urls={frames.data ?? null}
              playing={state === "recording"}
              onEnd={send}
            />
          ) : (
            <CardImage sample={props.sample} side={props.step} />
          )}
        </div>
        <div className="flex flex-col items-center gap-3 text-center">
          {state === "recording" && (
            <p className="flex items-center gap-2 text-xs text-white/70">
              <span className="size-2 animate-pulse rounded-full bg-white" />{" "}
              Đang quay
            </p>
          )}
          {state === "sending" && (
            <p className="flex items-center gap-2 text-sm text-white/80">
              <Spinner className="size-4" /> Đang kiểm tra ảnh…
            </p>
          )}
          {state === "idle" && (
            <>
              <p className="max-w-sm text-sm text-white/80">
                {error || frames.isError
                  ? "Chưa gửi được. Thử lại."
                  : props.instruction}
              </p>
              {props.step === "selfie" ? (
                <Button
                  size="lg"
                  className="rounded-full bg-white text-black hover:bg-white/90"
                  disabled={!frames.data}
                  onClick={() =>
                    frames.isError ? frames.refetch() : setState("recording")
                  }
                >
                  <Video /> Quay video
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
    </div>
  )
}

function useObjectUrl(key: string, load: () => Promise<string>) {
  const q = useQuery({
    queryKey: ["sample-image", key],
    queryFn: load,
    staleTime: Infinity,
  })
  return q.data ?? null
}

function CardImage({
  sample,
  side,
}: {
  sample: string
  side: "front" | "back"
}) {
  const url = useObjectUrl(`${sample}/card/${side}`, () =>
    sampleImage(`${sample}/card/${side}`),
  )
  return url ? (
    <img
      src={url}
      alt="Ảnh mẫu căn cước"
      className="h-auto max-h-full w-auto max-w-[min(100%,28rem)] rounded-lg border-2 border-white"
    />
  ) : (
    <Spinner className="size-8" />
  )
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

/** The sample's face frames in the oval: the first frame still, then played once as the
 * recording, then `onEnd`. */
function FacePlayer({
  urls,
  playing,
  onEnd,
}: {
  urls: string[] | null
  playing: boolean
  onEnd: () => void
}) {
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
    }, 1000 / FPS)
    return () => clearInterval(timer)
  }, [playing, count])

  if (!urls?.length) return <Spinner className="size-8" />
  return (
    <div className="aspect-[3/4] w-[min(18rem,72vw,45dvh)] overflow-hidden rounded-[50%] border-2 border-white">
      <img
        src={urls[at]}
        alt="Ảnh mẫu khuôn mặt"
        className="size-full object-cover"
      />
    </div>
  )
}
