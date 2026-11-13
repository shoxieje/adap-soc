import { ArrowLeft, ArrowRight, Camera, ChevronLeft } from "lucide-react"
import {
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react"

import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { cn } from "@/lib/utils"
import { loadFaceLandmarker } from "./camera/faceLandmarker"
import {
  CARD_CORNER,
  type CaptureKind,
  expandRect,
  type FrameMetrics,
  frameMetrics,
  guideRect,
  lightingHint,
  PIXEL_HINT_TEXT,
  type Rect,
  stabilityHint,
  toGray,
  toVideoRect,
} from "./camera/frameQuality"
import {
  challengeOrder,
  checkStep,
  HOLD_SAMPLES,
  type LivenessStep,
  OVAL_SHARE,
  SEQUENCE_HINT_TEXT,
  STEP_TEXT,
} from "./camera/livenessSequence"
import { type CameraStatus, useCamera } from "./camera/useCamera"

const SAMPLE_MS = 125 // ~8 samples per second
const SAMPLE_WIDTH = 240
const CARD_GOOD_SAMPLES = 10 // ~1.25 s of good frames in a row
const MANUAL_SHUTTER_AFTER_MS = 20_000 // D-033: offer the shutter if auto-capture stalls
const CARD_MARGIN = 0.08 // keep a margin around the outline so no corner is cut
const STEP_TIMEOUT_MS = 12_000 // a liveness step not done by then starts again

/** The frames of the selfie sequence, sent with the selfie for liveness (#6, D-035). */
export interface LivenessFrames {
  order: LivenessStep[]
  frames: { step: LivenessStep; image: Blob }[]
}

interface CaptureStepProps {
  kind: CaptureKind
  title: string
  instruction: string
  progress: ReactNode
  image: string | undefined // object URL of the chosen frame, while it is being checked
  retakeGuidance: string | null
  onCapture: (image: Blob, liveness?: LivenessFrames) => void
  onBack: () => void
}

/**
 * Full-bleed live capture (D-033). The card is taken automatically (best frame); the
 * selfie is an active liveness sequence (D-035). No confirm screen: the chosen frame goes
 * to the quality gate, and on a fail the wizard reopens this step with the guidance.
 */
export function CaptureStep(props: CaptureStepProps) {
  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-black text-white">
      {props.image ? (
        <>
          <img
            src={props.image}
            alt={props.title}
            className="absolute inset-0 h-full w-full object-contain opacity-50"
          />
          <div className="absolute inset-0 flex items-center justify-center gap-2 text-lg font-medium">
            <Spinner className="size-5" /> Checking photo…
          </div>
        </>
      ) : props.kind === "card" ? (
        <CardCamera {...props} />
      ) : (
        <SelfieCamera {...props} />
      )}

      <header className="absolute inset-x-0 top-0 flex items-center justify-between gap-3 bg-gradient-to-b from-black/70 to-transparent px-3 pt-[max(0.75rem,env(safe-area-inset-top))] pb-8">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Back"
          className="text-white hover:bg-white/15 hover:text-white"
          onClick={props.onBack}
          disabled={Boolean(props.image)}
        >
          <ChevronLeft className="size-6" />
        </Button>
        <span className="font-medium">{props.title}</span>
        <div className="flex w-10 justify-end">{props.progress}</div>
      </header>
    </div>
  )
}

// ---------------------------------------------------------------- shared

function useViewSize(ref: RefObject<HTMLDivElement | null>) {
  const [size, setSize] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) =>
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height }),
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [ref])
  return size
}

function snapshot(video: HTMLVideoElement, r: Rect, canvas: HTMLCanvasElement) {
  canvas.width = Math.round(r.w)
  canvas.height = Math.round(r.h)
  canvas
    .getContext("2d")
    ?.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, canvas.width, canvas.height)
}

const toBlob = (canvas: HTMLCanvasElement) =>
  new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", 0.92),
  )

/** Pixel metrics of the guide area, on a small sample. */
function sampleMetrics(
  video: HTMLVideoElement,
  g: Rect,
  sample: HTMLCanvasElement,
  ctx: CanvasRenderingContext2D,
  previous: Float32Array | null,
) {
  sample.width = SAMPLE_WIDTH
  sample.height = Math.max(1, Math.round((SAMPLE_WIDTH * g.h) / g.w))
  ctx.drawImage(video, g.x, g.y, g.w, g.h, 0, 0, sample.width, sample.height)
  const gray = toGray(ctx.getImageData(0, 0, sample.width, sample.height).data)
  return {
    gray,
    metrics: frameMetrics(gray, sample.width, sample.height, previous),
  }
}

/** The video, the guide shape, the hint pill and the bottom panel. */
function CameraSurface({
  viewRef,
  videoRef,
  status,
  mirrored,
  guide,
  oval,
  met,
  message,
  overlay,
  bottom,
}: {
  viewRef: RefObject<HTMLDivElement | null>
  videoRef: RefObject<HTMLVideoElement | null>
  status: CameraStatus
  mirrored: boolean
  guide: Rect | null
  oval: boolean
  met: boolean
  message: string | null
  overlay?: ReactNode
  bottom: ReactNode
}) {
  const failed =
    status === "denied" || status === "unavailable" || status === "error"
  return (
    <div ref={viewRef} className="absolute inset-0">
      <video
        ref={videoRef}
        playsInline
        muted
        className={cn(
          "absolute inset-0 h-full w-full object-cover",
          mirrored && "-scale-x-100",
        )}
      />
      {status === "ready" && guide && (
        <div
          className={cn(
            "absolute shadow-[0_0_0_9999px_rgba(0,0,0,0.6)] transition-[left,top,width,height,border-color] duration-500 ease-out",
            oval ? "rounded-[50%] border-4" : "border-[3px]",
            met ? "border-white" : "border-white/45",
          )}
          style={{
            left: guide.x,
            top: guide.y,
            width: guide.w,
            height: guide.h,
            borderRadius: oval ? undefined : guide.w * CARD_CORNER,
          }}
        >
          {overlay}
        </div>
      )}
      {status === "starting" && (
        <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm">
          <Spinner /> Starting camera…
        </div>
      )}
      <div className="absolute inset-x-0 top-[calc(max(0.75rem,env(safe-area-inset-top))+3.5rem)] flex justify-center px-4">
        {status === "ready" && message && (
          <p
            aria-live="polite"
            className="rounded-full bg-black/70 px-4 py-2 text-center text-sm font-medium"
          >
            {message}
          </p>
        )}
      </div>
      <div className="absolute inset-x-0 bottom-0 flex flex-col items-center gap-3 bg-gradient-to-t from-black/80 to-transparent px-6 pt-12 pb-[max(1.5rem,env(safe-area-inset-bottom))] text-center">
        {failed ? (
          <div className="max-w-sm">
            <p className="font-medium">
              {status === "denied"
                ? "Camera access is blocked"
                : "No camera available"}
            </p>
            <p className="text-sm text-white/75">
              {status === "denied"
                ? "Allow camera access for this site in your browser settings, then reload the page."
                : "We need a live camera to verify your identity. Please use a phone or a computer with a camera."}
            </p>
          </div>
        ) : (
          bottom
        )}
      </div>
    </div>
  )
}

function Instruction({
  text,
  retakeGuidance,
}: {
  text: string
  retakeGuidance: string | null
}) {
  return retakeGuidance ? (
    <p className="max-w-sm rounded-md bg-white px-4 py-2 text-sm font-medium text-black">
      {retakeGuidance}
    </p>
  ) : (
    <p className="max-w-sm text-sm text-white/80">{text}</p>
  )
}

function DevMetrics({ m, extra }: { m: FrameMetrics | null; extra?: string }) {
  if (!import.meta.env.DEV || !m) return null
  return (
    <p className="font-mono text-[10px] text-white/60">
      b {m.brightness.toFixed(0)} · glare {(m.glareRatio * 100).toFixed(1)}% ·
      sharp {m.sharpness.toFixed(0)} · motion {m.motion.toFixed(1)}
      {extra ? ` · ${extra}` : ""}
    </p>
  )
}

/** Dev builds only: synthetic cards are images, and filming a screen is a recapture (D-033). */
function DevFilePicker({ onPick }: { onPick: (image: Blob) => void }) {
  const id = useId()
  if (!import.meta.env.DEV) return null
  return (
    <div className="text-xs text-white/60">
      <label
        htmlFor={id}
        className="cursor-pointer underline underline-offset-4"
      >
        Dev: use an image file instead
      </label>
      <input
        id={id}
        type="file"
        accept="image/*"
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) onPick(file)
          e.target.value = ""
        }}
      />
    </div>
  )
}

// ---------------------------------------------------------------- card

function CardCamera({
  instruction,
  retakeGuidance,
  onCapture,
}: CaptureStepProps) {
  const { videoRef, status } = useCamera("environment")
  const viewRef = useRef<HTMLDivElement>(null)
  const view = useViewSize(viewRef)
  const [hint, setHint] = useState<
    keyof (typeof PIXEL_HINT_TEXT)["card"] | null
  >(null)
  const [metrics, setMetrics] = useState<FrameMetrics | null>(null)
  const [showShutter, setShowShutter] = useState(false)
  const done = useRef(false)
  const onCaptureRef = useRef(onCapture)
  onCaptureRef.current = onCapture

  const submit = async (canvas: HTMLCanvasElement) => {
    if (done.current) return
    done.current = true
    const blob = await toBlob(canvas)
    if (blob) onCaptureRef.current(blob)
    else done.current = false
  }
  const submitRef = useRef(submit)
  submitRef.current = submit

  const shutter = () => {
    const video = videoRef.current
    if (!video) return
    const canvas = document.createElement("canvas")
    snapshot(video, cardRects(video, view).keep, canvas)
    void submit(canvas)
  }

  useEffect(() => {
    if (status !== "ready") return
    const timer = setTimeout(
      () => setShowShutter(true),
      MANUAL_SHUTTER_AFTER_MS,
    )
    return () => clearTimeout(timer)
  }, [status])

  useEffect(() => {
    const video = videoRef.current
    if (status !== "ready" || !video || view.w === 0) return
    const sample = document.createElement("canvas")
    const ctx = sample.getContext("2d", { willReadFrequently: true })
    // Best-frame selection: during a run of good samples, keep a full-resolution copy of the
    // sharpest frame; when the run is long enough, submit that copy.
    const best = document.createElement("canvas")
    let bestSharpness = -1
    let previous: Float32Array | null = null
    let good = 0

    const timer = setInterval(() => {
      if (!ctx || video.readyState < 2) return
      const { g, keep } = cardRects(video, view)
      const { gray, metrics: m } = sampleMetrics(
        video,
        g,
        sample,
        ctx,
        previous,
      )
      previous = gray
      if (import.meta.env.DEV) setMetrics(m)
      const next = lightingHint("card", m) ?? stabilityHint(m)
      setHint(next)
      if (next !== null) {
        good = 0
        bestSharpness = -1
        return
      }
      good++
      if (m.sharpness > bestSharpness) {
        bestSharpness = m.sharpness
        snapshot(video, keep, best)
      }
      if (good >= CARD_GOOD_SAMPLES) void submitRef.current(best)
    }, SAMPLE_MS)
    return () => clearInterval(timer)
  }, [status, videoRef, view])

  return (
    <CameraSurface
      viewRef={viewRef}
      videoRef={videoRef}
      status={status}
      mirrored={false}
      guide={view.w ? guideRect("card", view.w, view.h) : null}
      oval={false}
      met={hint === null}
      message={hint ? PIXEL_HINT_TEXT.card[hint] : "Hold still…"}
      bottom={
        <>
          <Instruction text={instruction} retakeGuidance={retakeGuidance} />
          {status === "ready" && showShutter && (
            <ShutterButton onClick={shutter} />
          )}
          <DevFilePicker onPick={onCapture} />
          <DevMetrics m={metrics} />
        </>
      }
    />
  )
}

/** The card outline in video pixels, and the area kept from a frame (outline + margin). */
function cardRects(video: HTMLVideoElement, view: { w: number; h: number }) {
  const { videoWidth: vw, videoHeight: vh } = video
  const g = toVideoRect(
    guideRect("card", view.w, view.h),
    view.w,
    view.h,
    vw,
    vh,
  )
  return { g, keep: expandRect(g, CARD_MARGIN, vw, vh) }
}

function ShutterButton({ onClick }: { onClick: () => void }) {
  return (
    <div className="flex flex-col items-center gap-1">
      <p className="text-sm text-white/70">
        Having trouble? Take the photo yourself.
      </p>
      <Button
        size="lg"
        className="rounded-full bg-white text-black hover:bg-white/90"
        onClick={onClick}
      >
        <Camera /> Take photo
      </Button>
    </div>
  )
}

// ---------------------------------------------------------------- selfie

type SelfieState = "loading" | "running" | "no_model"

function SelfieCamera({ retakeGuidance, onCapture }: CaptureStepProps) {
  const { videoRef, status } = useCamera("user")
  const viewRef = useRef<HTMLDivElement>(null)
  const view = useViewSize(viewRef)
  const [order] = useState(challengeOrder)
  const [at, setAt] = useState(0)
  const [state, setState] = useState<SelfieState>("loading")
  const [message, setMessage] = useState<string | null>("Getting ready…")
  const [met, setMet] = useState(false)
  const [metrics, setMetrics] = useState<FrameMetrics | null>(null)
  const [yaw, setYaw] = useState<number | null>(null)
  const onCaptureRef = useRef(onCapture)
  onCaptureRef.current = onCapture
  const step = order[at]

  useEffect(() => {
    let cancelled = false
    loadFaceLandmarker().then(
      () => !cancelled && setState("running"),
      (e: unknown) => {
        console.warn("face landmarker unavailable", e)
        if (!cancelled) {
          setState("no_model")
          setMessage(null)
        }
      },
    )
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const video = videoRef.current
    if (status !== "ready" || state !== "running" || !video || view.w === 0)
      return
    let cancelled = false
    const sample = document.createElement("canvas")
    const ctx = sample.getContext("2d", { willReadFrequently: true })
    const best = document.createElement("canvas")
    const frames: LivenessFrames["frames"] = []
    let index = 0
    let held = 0
    let bestScore = -1
    let farWidthPx: number | null = null
    let previous: Float32Array | null = null
    let stepStarted = performance.now()
    let busy = false

    const tick = async (
      landmarker: Awaited<ReturnType<typeof loadFaceLandmarker>>,
    ) => {
      if (busy || cancelled || !ctx || video.readyState < 2) return
      const current = order[index]
      const { videoWidth: vw, videoHeight: vh } = video
      const oval = toVideoRect(
        guideRect("selfie", view.w, view.h, OVAL_SHARE[current]),
        view.w,
        view.h,
        vw,
        vh,
      )
      const { gray, metrics: m } = sampleMetrics(
        video,
        oval,
        sample,
        ctx,
        previous,
      )
      previous = gray
      if (import.meta.env.DEV) setMetrics(m)

      const light = lightingHint("selfie", m)
      const faces = landmarker.detectForVideo(
        video,
        performance.now(),
      ).faceLandmarks
      const check = checkStep(current, faces, oval, vw, vh, farWidthPx)
      if (import.meta.env.DEV) setYaw(check.yaw)
      const turning = current === "turn_left" || current === "turn_right"
      // Turns involve movement; sharpness matters only for the selfie kept for face match.
      const steady = turning ? null : stabilityHint(m)
      const blocking =
        steady === "not_sharp" && current !== "straight" ? null : steady
      const ok = check.ok && !light && !blocking

      setMet(ok)
      setMessage(
        light
          ? PIXEL_HINT_TEXT.selfie[light]
          : check.hint
            ? SEQUENCE_HINT_TEXT[check.hint]
            : blocking
              ? PIXEL_HINT_TEXT.selfie[blocking]
              : STEP_TEXT[current],
      )

      if (!ok) {
        held = 0
        bestScore = -1
        if (performance.now() - stepStarted > STEP_TIMEOUT_MS) {
          stepStarted = performance.now()
          setMessage(`Let's try that again. ${STEP_TEXT[current]}`)
        }
        return
      }

      held++
      // Keep the best frame of the hold: the sharpest, or the furthest turn.
      const score = turning ? Math.abs(check.yaw ?? 0) : m.sharpness
      if (score > bestScore) {
        bestScore = score
        snapshot(video, { x: 0, y: 0, w: vw, h: vh }, best)
        if (current === "far") farWidthPx = check.faceWidthPx
      }
      if (held < HOLD_SAMPLES[current]) return

      busy = true
      const blob = await toBlob(best)
      busy = false
      if (!blob || cancelled) return
      frames.push({ step: current, image: blob })
      held = 0
      bestScore = -1
      stepStarted = performance.now()
      if (index === order.length - 1) {
        cancelled = true
        onCaptureRef.current(blob, { order, frames })
        return
      }
      index++
      setAt(index)
    }

    let timer: ReturnType<typeof setInterval> | undefined
    void loadFaceLandmarker().then((landmarker) => {
      if (cancelled) return
      timer = setInterval(() => void tick(landmarker), SAMPLE_MS)
    })
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [status, state, videoRef, view, order])

  // Without the face model there is no sequence: a manual photo, and the server's liveness
  // check (#6) flags the missing challenge frames.
  const shutter = () => {
    const video = videoRef.current
    if (!video) return
    const canvas = document.createElement("canvas")
    snapshot(
      video,
      { x: 0, y: 0, w: video.videoWidth, h: video.videoHeight },
      canvas,
    )
    void toBlob(canvas).then((blob) => blob && onCapture(blob))
  }

  const turnArrow =
    step === "turn_left" ? (
      <ArrowLeft className="absolute top-1/2 -left-14 size-10 -translate-y-1/2 animate-pulse" />
    ) : step === "turn_right" ? (
      <ArrowRight className="absolute top-1/2 -right-14 size-10 -translate-y-1/2 animate-pulse" />
    ) : null

  return (
    <CameraSurface
      viewRef={viewRef}
      videoRef={videoRef}
      status={status}
      mirrored
      guide={
        view.w ? guideRect("selfie", view.w, view.h, OVAL_SHARE[step]) : null
      }
      oval
      met={met}
      message={message}
      overlay={state === "running" ? turnArrow : null}
      bottom={
        <>
          {state === "running" && <StepDots at={at} of={order.length} />}
          <Instruction
            text={
              state === "no_model"
                ? "Fit your face in the oval and take the photo."
                : "Follow the steps. The photos are taken automatically."
            }
            retakeGuidance={retakeGuidance}
          />
          {state === "no_model" && status === "ready" && (
            <Button
              size="lg"
              className="rounded-full bg-white text-black hover:bg-white/90"
              onClick={shutter}
            >
              <Camera /> Take photo
            </Button>
          )}
          <DevFilePicker onPick={onCapture} />
          <DevMetrics
            m={metrics}
            extra={`step ${step} · yaw ${yaw === null ? "-" : yaw.toFixed(2)}`}
          />
        </>
      }
    />
  )
}

function StepDots({ at, of }: { at: number; of: number }) {
  return (
    <div
      role="img"
      className="flex items-center gap-2"
      aria-label={`Check ${at + 1} of ${of}`}
    >
      {Array.from({ length: of }, (_, i) => i).map((i) => (
        <span
          key={i}
          className={cn(
            "size-2.5 rounded-full transition-colors duration-300",
            i < at
              ? "bg-white/70"
              : i === at
                ? "bg-white ring-2 ring-white/40 ring-offset-2 ring-offset-black"
                : "bg-white/25",
          )}
        />
      ))}
    </div>
  )
}
