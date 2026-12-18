import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Camera,
  ChevronLeft,
} from "lucide-react"
import {
  type ReactNode,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react"
import { createPortal } from "react-dom"

import type { CardCapturePublic } from "@/client"
import { CapturesService } from "@/client"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { tx, useI18n } from "@/lib/i18n"
import { sendOnce } from "@/lib/idempotent"
import { MOCK } from "@/lib/role"
import { cn } from "@/lib/utils"
import { CardRecovery } from "./CardRecovery"
import { detectQuad } from "./camera/cardDetect"
import {
  type CardHint,
  type CardSide,
  CardTracker,
  cardHint,
  cardHintText,
} from "./camera/cardHints"
import { detectWithModel, loadCardModel } from "./camera/cardModel"
import {
  type CardQuality,
  measureCard,
  rectifyRgba,
} from "./camera/cardQuality"
import { TimedHintDebouncer } from "./camera/debounce"
import { devLog, saveDevLog } from "./camera/devlog"
import { FACE_HINT_TEXT } from "./camera/faceHints"
import { loadFaceLandmarker } from "./camera/faceLandmarker"
import { FaceMeasurer } from "./camera/faceMeasure"
import { CARD_CORNER, guideRect, toVideoRect } from "./camera/guide"
import {
  type ChallengeStep,
  cameraTooSmall,
  FLASH_CSS,
  type FlashPlan,
  flashDuration,
  LIVENESS,
  LivenessRun,
  type View,
} from "./camera/liveness"
import {
  blurEffect,
  boundingBox,
  type Point,
  type Rect,
  toGray,
} from "./camera/pixels"
import { ClipRecorder, clipExtension } from "./camera/recorder"
import {
  cameraTooSmallMessage,
  cannotRecordMessage,
  deviceProblem,
  rejectionCode,
  rejectionMessage,
} from "./camera/rejection"
import { startSampler } from "./camera/sampler"
import { type CameraStatus, facingOf, useCamera } from "./camera/useCamera"

const SAMPLE_LONG_SIDE = 480 // card detection runs on the area around the guide at this size
const ANALYSIS_MARGIN = 0.4 // the line detector's area: the guide plus 40% on each side
// The model's area: the guide plus 10% on each side, at 320 px (it sees 224). A tight crop
// matters: on real ID photos it finds 68% of cards there against 45% with a 40% margin.
const MODEL_MARGIN = 0.1
const MODEL_LONG_SIDE = 320
// The card is taken by the person, with the shutter (advice to Shox, 2026-11-23): the hints
// only guide. After a tap, the sharpest of the next 4 samples is kept (dodges the tap's shake).
const MANUAL_SAMPLES = 4
const QR_EVERY = 4 // samples between two QR looks (~2 per second)
const WRONG_SIDE_MS = 1500
const JPEG_QUALITY = 0.95

export interface CaptureStepProps {
  title: string
  progress: ReactNode
  onBack: () => void
}

/** Full-bleed live capture (D-033): the card sides and the liveness challenge (D-035). Over the
 * whole window even where the app is drawn in a phone (PhoneFrame): the guide is sized from the
 * view, and a phone-sized crop of a laptop camera would leave the card too few pixels. */
export function CaptureStep(
  props: CaptureStepProps &
    (
      | {
          kind: "card"
          side: CardSide
          instruction: string
          onDone: (captureId: string) => void
          onReview: (captureId: string) => void
        }
      | { kind: "selfie"; onDone: (captureId: string) => void }
    ),
) {
  return createPortal(
    <div className="fixed inset-0 z-50 overflow-hidden bg-black text-white">
      {props.kind === "card" ? (
        <CardCamera
          side={props.side}
          instruction={props.instruction}
          onDone={props.onDone}
          onReview={props.onReview}
        />
      ) : (
        <SelfieCamera onDone={props.onDone} />
      )}
      <StepHeader {...props} />
    </div>,
    document.body,
  )
}

/** The bar over a full-bleed step: back, the step's name, the progress dots. */
export function StepHeader({ title, progress, onBack }: CaptureStepProps) {
  const { t } = useI18n()
  return (
    <header className="absolute inset-x-0 top-0 flex items-center justify-between gap-3 bg-gradient-to-b from-black/70 to-transparent px-3 pt-[max(0.75rem,var(--safe-top))] pb-8">
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("common.back")}
        className="text-white hover:bg-white/15 hover:text-white"
        onClick={onBack}
      >
        <ChevronLeft className="size-6" />
      </Button>
      <span className="font-medium">{title}</span>
      <div className="flex w-10 justify-end">{progress}</div>
    </header>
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

/** When the next frame is on screen: after the second animation frame the first has painted. */
function painted(): Promise<number> {
  return new Promise((resolve) =>
    requestAnimationFrame(() =>
      requestAnimationFrame(() => resolve(performance.now())),
    ),
  )
}

const wait = (ms: number) =>
  new Promise((resolve) => setTimeout(resolve, Math.max(0, ms)))

function bitmapToJpeg(
  bitmap: ImageBitmap | HTMLVideoElement,
): Promise<Blob | null> {
  const canvas = document.createElement("canvas")
  canvas.width =
    bitmap instanceof HTMLVideoElement ? bitmap.videoWidth : bitmap.width
  canvas.height =
    bitmap instanceof HTMLVideoElement ? bitmap.videoHeight : bitmap.height
  canvas.getContext("2d")?.drawImage(bitmap, 0, 0)
  return new Promise((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY),
  )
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
  busy,
  cover,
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
  busy?: string | null
  cover?: ReactNode // drawn over the live video; the video stays mounted under it
  bottom: ReactNode
}) {
  const { tx: tr } = useI18n()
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
          <Spinner /> {tr("Opening camera…", "Đang mở camera…")}
        </div>
      )}
      {busy && (
        <div className="absolute inset-0 flex items-center justify-center gap-2 bg-black/60 text-lg font-medium">
          <Spinner className="size-5" /> {busy}
        </div>
      )}
      {cover && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-4 bg-black px-8 text-center">
          {cover}
        </div>
      )}
      <div className="absolute inset-x-0 top-[calc(max(0.75rem,env(safe-area-inset-top))+3.5rem)] flex justify-center px-4">
        {status === "ready" && message && !busy && (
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
                ? tr("Camera access is blocked", "Camera đang bị chặn")
                : tr("No camera found", "Không tìm thấy camera")}
            </p>
            <p className="text-sm text-white/75">
              {status === "denied"
                ? tr(
                    "Allow camera access for this site in your browser settings, then reload the page.",
                    "Cho phép trang này dùng camera trong cài đặt trình duyệt, rồi tải lại trang.",
                  )
                : tr(
                    "A camera is required to verify your identity. Please use a phone or computer with a camera.",
                    "Cần camera để xác minh danh tính. Hãy dùng điện thoại hoặc máy tính có camera.",
                  )}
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
  retake,
}: {
  text: string
  retake: string | null
}) {
  return retake ? (
    <p className="max-w-sm rounded-md bg-white px-4 py-2 text-sm font-medium text-black">
      {retake}
    </p>
  ) : (
    <p className="max-w-sm text-sm text-white/80">{text}</p>
  )
}

function DevLine({ text }: { text: string }) {
  if (!import.meta.env.DEV || MOCK) return null
  return (
    <div className="flex items-center gap-3 text-[10px] text-white/60 tabular-nums">
      <span>{text}</span>
      <button type="button" className="underline" onClick={saveDevLog}>
        save log
      </button>
    </div>
  )
}

export function ShutterButton({
  onClick,
  disabled,
}: {
  onClick: () => void
  disabled: boolean
}) {
  const { tx: tr } = useI18n()
  return (
    <Button
      size="lg"
      className="rounded-full bg-white text-black hover:bg-white/90"
      onClick={onClick}
      disabled={disabled}
    >
      <Camera /> {tr("Take photo", "Chụp")}
    </Button>
  )
}

// ---------------------------------------------------------------- card

interface BarcodeDetectorLike {
  detect(source: ImageBitmapSource): Promise<{ boundingBox: DOMRectReadOnly }[]>
}

/** `BarcodeDetector` for QR codes where the browser has it (Chrome on Android and macOS). */
async function qrDetector(): Promise<BarcodeDetectorLike | null> {
  const Ctor = (window as unknown as { BarcodeDetector?: any }).BarcodeDetector
  if (!Ctor) return null
  try {
    const formats: string[] = await Ctor.getSupportedFormats()
    return formats.includes("qr_code")
      ? new Ctor({ formats: ["qr_code"] })
      : null
  } catch {
    return null
  }
}

function insideQuad(c: Point[], p: Point): boolean {
  let sign = 0
  for (let i = 0; i < 4; i++) {
    const a = c[i]
    const b = c[(i + 1) % 4]
    const s = Math.sign((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x))
    if (s === 0) continue
    if (sign && s !== sign) return false
    sign = s
  }
  return true
}

/** A native-resolution crop around the quad: its pixels and the quad in crop coordinates. */
function cropAround(
  bitmap: ImageBitmap,
  quad: Point[],
  canvas: HTMLCanvasElement,
) {
  const b = boundingBox(quad)
  const m = 0.02 * b.w
  const x = Math.max(0, Math.floor(b.x - m))
  const y = Math.max(0, Math.floor(b.y - m))
  const w = Math.min(bitmap.width - x, Math.ceil(b.w + 2 * m))
  const h = Math.min(bitmap.height - y, Math.ceil(b.h + 2 * m))
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!
  ctx.drawImage(bitmap, x, y, w, h, 0, 0, w, h)
  return {
    rgba: ctx.getImageData(0, 0, w, h).data,
    w,
    h,
    quad: quad.map((p) => ({ x: p.x - x, y: p.y - y })),
  }
}

/** A face printed on the card: on the back step, the front is being shown. */
async function faceOnCard(
  rgba: Uint8ClampedArray,
  w: number,
  h: number,
  quad: Point[],
) {
  try {
    // Never holds the upload: a model not loaded within 1 s skips the check.
    const landmarker = await Promise.race([
      loadFaceLandmarker(),
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error("face model not ready")), 1000),
      ),
    ])
    const card = rectifyRgba(rgba, w, h, quad)
    const canvas = document.createElement("canvas")
    canvas.width = card.width
    canvas.height = card.height
    canvas.getContext("2d")?.putImageData(card, 0, 0)
    return (
      landmarker.detectForVideo(canvas, performance.now()).faceLandmarks
        .length > 0
    )
  } catch {
    return false // no model: the side check only confirms, it never blocks
  }
}

type Busy = "uploading" | "feedback" | null

function CardCamera({
  side,
  instruction,
  onDone,
  onReview,
}: {
  side: CardSide
  instruction: string
  onDone: (captureId: string) => void
  onReview: (captureId: string) => void
}) {
  const { tx: tr } = useI18n()
  const { videoRef, status, stream } = useCamera("card")
  const viewRef = useRef<HTMLDivElement>(null)
  const view = useViewSize(viewRef)
  // Through a ref, as the selfie does: a resize (a phone's address bar) must not restart the
  // count of good samples.
  const viewSize = useRef(view)
  viewSize.current = view
  const hasView = view.w > 0
  // A laptop webcam (no facing, or facing the user) is shown as a mirror, so the card moves
  // on screen the way the hand moves. A phone's back camera is not mirrored.
  const mirrored = !!stream && facingOf(stream) !== "environment"
  const [hint, setHint] = useState<CardHint | null>("no_card")
  const [admission, setAdmission] = useState<CardCapturePublic | null>(null)
  const [retake, setRetake] = useState<string | null>(null)
  const [busy, setBusy] = useState<Busy>(null)
  const [taking, setTaking] = useState(false) // between the tap and the upload
  const [dev, setDev] = useState("")
  const manual = useRef<number | null>(null) // samples left after a tap on the shutter
  const onDoneRef = useRef(onDone)
  onDoneRef.current = onDone

  const upload = async (image: Blob) => {
    setBusy("uploading")
    try {
      const file = new File(
        [image],
        `${side}.${image.type === "image/png" ? "png" : "jpg"}`,
        {
          type: image.type || "image/jpeg",
        },
      )
      const r = await sendOnce((headers) =>
        CapturesService.uploadCard({
          headers,
          path: { side },
          body: { image: file },
        }),
      )
      if (r.data.admission.action === "ready")
        onDoneRef.current(r.data.capture_id)
      else {
        setAdmission(r.data)
        setBusy("feedback")
        setTaking(false)
      }
    } catch (e) {
      setRetake(rejectionMessage(e))
      setBusy(null) // restarts the sampling loop
      setTaking(false)
    }
  }
  const uploadRef = useRef(upload)
  uploadRef.current = upload

  // The face model (~13 MB) starts loading now, so the selfie step does not wait for it.
  useEffect(() => {
    loadFaceLandmarker().catch(() => undefined)
  }, [])

  useEffect(() => {
    const video = videoRef.current
    if (status !== "ready" || !video || !hasView || busy) return
    const sample = document.createElement("canvas")
    const sctx = sample.getContext("2d", { willReadFrequently: true })!
    const modelInput = document.createElement("canvas")
    let modelReady = false
    loadCardModel().then(
      () => {
        modelReady = true
      },
      (e: unknown) => console.warn("card model unavailable; lines only", e),
    )
    const crop = document.createElement("canvas")
    const tracker = new CardTracker()
    const debouncer = new TimedHintDebouncer<CardHint>("no_card", "no_card")
    let ready = false // the last sample was good: STAY limits apply
    const glareSeen: boolean[] = [] // last 3 samples
    let glareOn = false
    let qr: BarcodeDetectorLike | null = null
    void qrDetector().then((d) => {
      qr = d
    })
    let n = 0
    let wrongSideAt = Number.NEGATIVE_INFINITY
    type Crop = ReturnType<typeof cropAround>
    let best: { bitmap: ImageBitmap; score: number; crop: Crop | null } | null =
      null
    let done = false

    const submit = async (bitmap: ImageBitmap, cropped: Crop | null) => {
      done = true
      if (
        side === "back" &&
        cropped &&
        (await faceOnCard(cropped.rgba, cropped.w, cropped.h, cropped.quad))
      ) {
        // The front is being shown: say so and keep looking.
        wrongSideAt = performance.now()
        bitmap.close()
        best = null
        done = false
        setTaking(false)
        return
      }
      const jpeg = await bitmapToJpeg(bitmap)
      bitmap.close()
      if (jpeg) void uploadRef.current(jpeg)
      else {
        done = false
        setTaking(false)
      }
    }

    const stop = startSampler(video, async () => {
      if (done) return
      const now = performance.now()
      const bitmap = await createImageBitmap(video)
      const vw = bitmap.width
      const vh = bitmap.height
      const { w: cw, h: ch } = viewSize.current
      const guide = toVideoRect(guideRect("card", cw, ch), cw, ch, vw, vh)
      // What the person sees (object-cover crops the frame) and, inside it, the area around
      // the guide that is analysed: the card is found at a useful size whatever the camera's
      // resolution or orientation.
      const visible = toVideoRect({ x: 0, y: 0, w: cw, h: ch }, cw, ch, vw, vh)
      const mx = guide.w * ANALYSIS_MARGIN
      const my = guide.h * ANALYSIS_MARGIN
      const ax = Math.max(visible.x, guide.x - mx)
      const ay = Math.max(visible.y, guide.y - my)
      const area = {
        x: ax,
        y: ay,
        w: Math.min(visible.x + visible.w, guide.x + guide.w + mx) - ax,
        h: Math.min(visible.y + visible.h, guide.y + guide.h + my) - ay,
      }
      const s = SAMPLE_LONG_SIDE / Math.max(area.w, area.h)
      sample.width = Math.round(area.w * s)
      sample.height = Math.round(area.h * s)
      sctx.drawImage(
        bitmap,
        area.x,
        area.y,
        area.w,
        area.h,
        0,
        0,
        sample.width,
        sample.height,
      )
      const gray = toGray(
        sctx.getImageData(0, 0, sample.width, sample.height).data,
      )
      const guideSmall = {
        x: (guide.x - area.x) * s,
        y: (guide.y - area.y) * s,
        w: guide.w * s,
        h: guide.h * s,
      }
      // The model first, on a tight crop of the guide; the line detector when the model sees
      // nothing (it finds a card held in front of a face, which the model misses).
      let found: {
        corners: Point[]
        by: "model" | "lines"
        score: number
      } | null = null
      if (modelReady) {
        const m = {
          x: Math.max(visible.x, guide.x - guide.w * MODEL_MARGIN),
          y: Math.max(visible.y, guide.y - guide.h * MODEL_MARGIN),
          w: 0,
          h: 0,
        }
        m.w =
          Math.min(
            visible.x + visible.w,
            guide.x + guide.w * (1 + MODEL_MARGIN),
          ) - m.x
        m.h =
          Math.min(
            visible.y + visible.h,
            guide.y + guide.h * (1 + MODEL_MARGIN),
          ) - m.y
        const ms = MODEL_LONG_SIDE / Math.max(m.w, m.h)
        modelInput.width = Math.round(m.w * ms)
        modelInput.height = Math.round(m.h * ms)
        modelInput
          .getContext("2d")
          ?.drawImage(
            bitmap,
            m.x,
            m.y,
            m.w,
            m.h,
            0,
            0,
            modelInput.width,
            modelInput.height,
          )
        const q = await detectWithModel(modelInput)
        if (q)
          found = {
            corners: q.corners.map((p) => ({
              x: m.x + p.x / ms,
              y: m.y + p.y / ms,
            })),
            by: "model",
            score: q.score,
          }
      }
      const quad = found
        ? null
        : detectQuad(gray, sample.width, sample.height, guideSmall)
      if (quad)
        found = {
          corners: quad.corners.map((p) => ({
            x: area.x + p.x / s,
            y: area.y + p.y / s,
          })),
          by: "lines",
          score: quad.score,
        }
      const track = tracker.push(found, 1, visible, guide)

      let quality: CardQuality | null = null
      let cropped: ReturnType<typeof cropAround> | null = null
      if (track.present && !track.portrait && !track.nearEdge && track.quad) {
        cropped = cropAround(bitmap, track.quad, crop)
        quality = measureCard(cropped.rgba, cropped.w, cropped.h, cropped.quad)
        // Glare shows after 2 of the last 3 samples and clears after 3 clean ones.
        glareSeen.push(quality.glare)
        if (glareSeen.length > 3) glareSeen.shift()
        const hits = glareSeen.filter(Boolean).length
        if (hits >= 2) glareOn = true
        else if (hits === 0 && glareSeen.length === 3) glareOn = false
        quality = { ...quality, glare: glareOn }
      }

      // Front step: a QR code on the card means the back is shown. Only the box is used;
      // the decoded content is dropped at once (a real card's QR holds personal data).
      n++
      if (side === "front" && qr && track.quad && n % QR_EVERY === 0) {
        const corners = track.quad
        void createImageBitmap(video).then((frame) =>
          qr!
            .detect(frame)
            .then((codes) => {
              if (
                codes.some((c) =>
                  insideQuad(corners, {
                    x: c.boundingBox.x + c.boundingBox.width / 2,
                    y: c.boundingBox.y + c.boundingBox.height / 2,
                  }),
                )
              )
                wrongSideAt = performance.now()
            })
            .catch(() => {})
            .finally(() => frame.close()),
        )
      }
      const wrongSide = now - wrongSideAt < WRONG_SIDE_MS
      const raw = cardHint(track, quality, wrongSide, ready)
      ready = raw === null
      setHint(debouncer.next(raw, now))

      // Manual shutter: the sharpest of the next few samples, whatever the hints say.
      if (manual.current !== null) {
        const score = quality
          ? quality.sharpness
          : 1 - blurEffect(gray, sample.width, sample.height)
        if (!best || score > best.score) {
          best?.bitmap.close()
          best = { bitmap, score, crop: cropped }
        } else bitmap.close()
        manual.current--
        if (manual.current <= 0) {
          manual.current = null
          const chosen = best
          best = null
          void submit(chosen.bitmap, chosen.crop)
        }
        return
      }

      bitmap.close()

      devLog({
        step: `card_${side}`,
        present: track.present,
        by: found?.by,
        score: found?.score,
        widthPx: Math.round(track.widthPx),
        fill: track.fill,
        perspective: track.perspective,
        motion: track.motion,
        sharpness: quality?.sharpness,
        exposure: quality?.exposure,
        glareBlobs: quality?.glareBlobs,
        wrongSide,
        raw,
      })
      if (import.meta.env.DEV)
        setDev(
          `w ${Math.round(track.widthPx)} · sharp ${quality?.sharpness.toFixed(1) ?? "-"} · med ${quality?.exposure.median ?? "-"} · ${found ? `${found.by} ${found.score.toFixed(2)}` : "-"} · ${raw ?? "ok"}`,
        )
    })
    return () => {
      stop()
      best?.bitmap.close()
    }
  }, [status, videoRef, hasView, side, busy])

  return (
    <CameraSurface
      viewRef={viewRef}
      videoRef={videoRef}
      status={status}
      mirrored={mirrored}
      guide={view.w ? guideRect("card", view.w, view.h) : null}
      oval={false}
      met={hint === null}
      message={
        hint ? cardHintText(hint, side) : tr("Tap Take photo.", "Bấm Chụp.")
      }
      busy={
        busy === "uploading"
          ? tr("Checking photo…", "Đang kiểm tra ảnh…")
          : null
      }
      bottom={
        <>
          {admission ? (
            <CardRecovery
              admission={admission.admission}
              onRetry={() => {
                setAdmission(null)
                setBusy(null)
              }}
              onReview={() => onReview(admission.capture_id)}
            />
          ) : (
            <Instruction text={instruction} retake={retake} />
          )}
          {status === "ready" && !busy && (
            <ShutterButton
              disabled={taking}
              onClick={() => {
                setTaking(true)
                manual.current = MANUAL_SAMPLES
              }}
            />
          )}
          <DevLine text={dev} />
        </>
      }
    />
  )
}

// ---------------------------------------------------------------- selfie

type ModelState = "loading" | "running" | "timed"

function SelfieCamera({ onDone }: { onDone: (captureId: string) => void }) {
  const { t, tx: tr } = useI18n()
  const { videoRef, status, stream, lost } = useCamera("selfie")
  const viewRef = useRef<HTMLDivElement>(null)
  const view = useViewSize(viewRef)
  // The sampler reads the size through a ref: a resize or a rotation must never restart the
  // run (that would drop the recording and spend another session).
  const viewSize = useRef(view)
  viewSize.current = view
  const hasView = view.w > 0
  const [model, setModel] = useState<ModelState>("loading")
  const [screen, setScreen] = useState<View>(() => ({
    phase: "preroll",
    step: null,
    text: tx("Getting ready…", "Đang chuẩn bị…"),
    hint: null,
    arrow: null,
  }))
  const [challenge, setChallenge] = useState<ChallengeStep[]>([])
  const [retake, setRetake] = useState<string | null>(null)
  const [blocked, setBlocked] = useState<string | null>(null) // e.g. the session limit
  const [busy, setBusy] = useState(false)
  // The flash step (D-045): one colour at a time over the whole screen.
  const [flash, setFlash] = useState<{
    colour: string
    fadeMs: number
  } | null>(null)
  const [dev, setDev] = useState("")
  const runRef = useRef<LivenessRun | null>(null)
  const recorderRef = useRef<ClipRecorder | null>(null)
  const onDoneRef = useRef(onDone)
  onDoneRef.current = onDone

  useEffect(() => {
    let cancelled = false
    loadFaceLandmarker().then(
      () => !cancelled && setModel("running"),
      (e: unknown) => {
        console.warn("face landmarker unavailable; timed prompts instead", e)
        if (!cancelled) setModel("timed")
      },
    )
    return () => {
      cancelled = true
    }
  }, [])

  // A lost camera or a hidden page throws the recording away.
  useEffect(() => {
    const onHidden = () => {
      if (document.hidden && recorderRef.current) {
        recorderRef.current.discard()
        recorderRef.current = null
        setFlash(null)
        runRef.current?.discard("hidden")
      }
    }
    document.addEventListener("visibilitychange", onHidden)
    return () => document.removeEventListener("visibilitychange", onHidden)
  }, [])
  useEffect(() => {
    if (lost && recorderRef.current) {
      recorderRef.current.discard()
      recorderRef.current = null
      setFlash(null)
      runRef.current?.discard("camera")
    }
  }, [lost])

  useEffect(() => {
    const video = videoRef.current
    if (
      status !== "ready" ||
      model === "loading" ||
      !video ||
      !stream ||
      !hasView ||
      blocked
    )
      return
    // The server would refuse every clip from this camera: stop before spending a session.
    if (cameraTooSmall(video.videoWidth, video.videoHeight)) {
      setBlocked(cameraTooSmallMessage())
      return
    }
    const timed = model === "timed"
    const run = new LivenessRun(timed)
    runRef.current = run
    const measurer = timed ? null : new FaceMeasurer()
    let nonce: string | null = null
    let plan: FlashPlan | null = null
    let clipStart = 0 // the recorder's start event: clip time 0
    let still: Blob | null = null
    let finishing = false
    let stopped = false

    const openSession = async () => {
      // The recorder is built before the session: a browser that cannot record never
      // spends one, and a recorder failure is final instead of a retry loop.
      let recorder: ClipRecorder
      try {
        recorder = new ClipRecorder(stream, video.videoHeight)
      } catch {
        setBlocked(cannotRecordMessage())
        return
      }
      let r: Awaited<ReturnType<typeof CapturesService.openLivenessSession>>
      try {
        r = await sendOnce((headers) =>
          CapturesService.openLivenessSession({ headers }),
        )
      } catch (e) {
        if (stopped) return
        if (rejectionCode(e) === "LIVENESS_SESSION_LIMIT")
          setBlocked(rejectionMessage(e))
        else setRetake(rejectionMessage(e))
        run.sessionFailed(performance.now())
        return
      }
      if (stopped) return
      nonce = r.data.nonce
      plan = r.data.flash
      setChallenge(r.data.challenge)
      recorderRef.current = recorder
      let t0: number
      try {
        t0 = await recorder.start()
      } catch {
        recorderRef.current = null
        setBlocked(cannotRecordMessage())
        return
      }
      // Discarded while starting (page hidden, camera lost): the run already restarted.
      if (stopped || recorderRef.current !== recorder) return
      clipStart = t0
      run.begin(
        r.data.challenge,
        r.data.cap_ms,
        t0,
        flashDuration(r.data.flash),
      )
    }

    const grabStill = async () => {
      still = await bitmapToJpeg(video)
    }

    // The screen lights the face with the server's colours while the recorder keeps going; the
    // time each colour reached the screen goes up with the clip. Each change is due on a fixed
    // deadline, so the paint waits do not add up. The server searches the camera's delay.
    const runFlash = async () => {
      finishing = true
      const recorder = recorderRef.current
      const p = plan
      // Discarded meanwhile (page hidden, camera lost, the effect restarted): the recorder is
      // no longer this run's, so leave it alone.
      const gone = () => stopped || recorderRef.current !== recorder
      const abandon = () => {
        setFlash(null)
        if (stopped) return
        finishing = false
        nonce = null
        still = null
      }
      if (!recorder || !p || gone()) return abandon()
      setScreen({
        phase: "finishing",
        step: null,
        text: tx(
          "Hold still and look at the screen.",
          "Giữ yên, nhìn vào màn hình.",
        ),
        hint: null,
        arrow: null,
      })
      const times: [number, number][] = []
      const first = performance.now() + p.lead_ms
      await wait(p.lead_ms)
      for (const [i, colour] of p.colours.entries()) {
        if (gone()) return abandon()
        setFlash({ colour, fadeMs: p.fade_ms })
        const shown = Math.round((await painted()) - clipStart)
        if (times.length) times[times.length - 1][1] = shown
        times.push([shown, shown])
        await wait(first + (i + 1) * p.segment_ms - performance.now())
      }
      if (gone()) return abandon()
      setFlash(null)
      times[times.length - 1][1] = Math.round(performance.now() - clipStart)
      await finish(recorder, times)
    }

    const finish = async (
      recorder: ClipRecorder,
      flashTimes: [number, number][],
    ) => {
      await wait(LIVENESS.tailMs)
      if (stopped || recorderRef.current !== recorder || !nonce) {
        // Discarded during the tail (page hidden, camera lost): the run is back in the
        // pre-roll, so let the sampler run again.
        if (stopped) return
        finishing = false
        nonce = null
        still = null
        return
      }
      recorderRef.current = null
      setBusy(true)
      try {
        const clip = await recorder.stop()
        if (!still) still = await bitmapToJpeg(video)
        const body = {
          clip: new File(
            [clip],
            `challenge.${clipExtension(recorder.mimeType)}`,
            { type: clip.type },
          ),
          still: new File([still!], "still.jpg", { type: "image/jpeg" }),
          flash_times: JSON.stringify(flashTimes),
        }
        const path = { nonce }
        const r = await sendOnce((headers) =>
          CapturesService.uploadLiveness({ headers, path, body }),
        )
        if (!stopped) onDoneRef.current(r.data.capture_id)
      } catch (e) {
        // The nonce is spent either way: start again with a new session, unless no retry
        // on this device can pass.
        const final =
          deviceProblem(e) ??
          (rejectionCode(e) === "LIVENESS_SESSION_LIMIT"
            ? rejectionMessage(e)
            : null)
        if (final) setBlocked(final)
        else setRetake(rejectionMessage(e))
        setBusy(false)
        run.discard("recorder")
        finishing = false
        still = null
        nonce = null
      }
    }

    let landmarker: Awaited<ReturnType<typeof loadFaceLandmarker>> | null = null
    if (!timed)
      void loadFaceLandmarker().then((l) => {
        landmarker = l
      })

    let failures = 0
    const stop = startSampler(video, () => {
      if (finishing) return
      const now = performance.now()
      let s = null
      if (measurer) {
        if (!landmarker) return
        const { w, h } = viewSize.current
        const oval = toVideoRect(
          guideRect("selfie", w, h),
          w,
          h,
          video.videoWidth,
          video.videoHeight,
        )
        try {
          s = measurer.measure(
            landmarker.detectForVideo(video, now),
            video,
            oval,
          )
          failures = 0
        } catch (e) {
          // A face model that throws on every frame (seen on WebKit) would leave the screen on
          // "Đang chuẩn bị…" for ever: after 3 in a row, the timed prompts take over.
          console.error("face landmarker failed on a frame", e)
          if (++failures >= 3) setModel("timed")
          return
        }
      }
      const r = run.sample(s, now)
      // Before the commands: a command may set the screen itself (the flash step).
      setScreen(r.view)
      if (r.discard) {
        recorderRef.current?.discard()
        recorderRef.current = null
        nonce = null
        still = null
      }
      for (const c of r.commands) {
        if (c === "open_session") void openSession()
        if (c === "grab_still") void grabStill()
        if (c === "flash") void runFlash()
      }
      devLog({
        step: "selfie",
        phase: r.view.phase,
        index: r.view.step,
        faces: s?.faces,
        yaw: s?.pose?.yawLeft,
        pitch: s?.pose?.pitch,
        roll: s?.pose?.roll,
        width: s?.framing?.width,
        light: s?.light,
        sharpness: s?.sharpness,
        blink: s?.blink,
        jawOpen: s?.jawOpen,
        sunglasses: s?.sunglasses,
        mask: s?.mask,
        hint: r.view.hint,
        discard: r.discard,
        commands: r.commands,
        mime: recorderRef.current?.mimeType,
      })
      if (import.meta.env.DEV && s?.pose)
        setDev(
          `yaw ${s.pose.yawLeft.toFixed(0)} · pitch ${s.pose.pitch.toFixed(0)} · roll ${s.pose.roll.toFixed(0)} · w ${s.framing?.width.toFixed(2)} · sharp ${s.sharpness?.toFixed(1)}`,
        )
    })
    return () => {
      stopped = true
      stop()
      recorderRef.current?.discard()
      recorderRef.current = null
      setBusy(false)
      setFlash(null)
    }
  }, [status, model, videoRef, stream, hasView, blocked])

  const hintText = screen.hint ? FACE_HINT_TEXT[screen.hint] : null
  const recording = screen.phase === "recording"
  const arrow =
    screen.arrow === "left" ? (
      <ArrowLeft className="absolute top-1/2 -left-14 size-10 -translate-y-1/2 animate-pulse" />
    ) : screen.arrow === "right" ? (
      <ArrowRight className="absolute top-1/2 -right-14 size-10 -translate-y-1/2 animate-pulse" />
    ) : screen.arrow === "up" ? (
      <ArrowUp className="absolute -top-14 left-1/2 size-10 -translate-x-1/2 animate-pulse" />
    ) : null

  const tips =
    screen.phase === "tips" && !blocked ? (
      <>
        <p className="text-lg font-medium">
          {tr("A few tips before trying again", "Vài lưu ý trước khi thử lại")}
        </p>
        <ul className="max-w-sm list-disc space-y-1 text-left text-sm text-white/80">
          <li>
            {tr(
              "Face a window or lamp, with no bright light behind you.",
              "Quay mặt về phía cửa sổ hoặc đèn, không có đèn sáng sau lưng.",
            )}
          </li>
          <li>
            {tr(
              "Hold your phone at eye level with only your face in the frame.",
              "Cầm điện thoại ngang tầm mắt, chỉ để khuôn mặt bạn trong khung.",
            )}
          </li>
          <li>
            {tr(
              "Move slowly through each step, following the arrows.",
              "Làm từ từ từng bước, quay theo hướng mũi tên.",
            )}
          </li>
          <li>
            {tr(
              "Keep this page open until verification finishes.",
              "Giữ trang này mở cho tới khi xong.",
            )}
          </li>
        </ul>
        <Button
          size="lg"
          className="rounded-full bg-white text-black hover:bg-white/90"
          onClick={() => {
            runRef.current?.dismissTips()
            setScreen({ ...screen, phase: "preroll" })
          }}
        >
          {t("common.retry")}
        </Button>
      </>
    ) : null

  return (
    <>
      {flash && <FlashCover colour={flash.colour} fadeMs={flash.fadeMs} />}
      <CameraSurface
        viewRef={viewRef}
        videoRef={videoRef}
        status={status}
        mirrored
        guide={view.w ? guideRect("selfie", view.w, view.h) : null}
        oval
        met={recording || (screen.phase === "armed" && !screen.hint)}
        message={blocked ?? hintText ?? screen.text}
        overlay={recording ? arrow : null}
        busy={busy ? tr("Checking…", "Đang kiểm tra…") : null}
        cover={tips}
        bottom={
          <>
            {recording && challenge.length > 0 && screen.step !== null && (
              <StepDots at={screen.step} of={challenge.length} />
            )}
            {recording && (
              <p className="flex items-center gap-2 text-xs text-white/70">
                <span className="size-2 animate-pulse rounded-full bg-white" />{" "}
                {tr("Recording", "Đang quay")}
              </p>
            )}
            <Instruction
              text={
                model === "timed"
                  ? tr(
                      `Follow the on-screen prompts. Recording starts automatically. ${flashWarning()}`,
                      `Làm theo hướng dẫn trên màn hình. Video tự quay. ${flashWarning()}`,
                    )
                  : tr(
                      `Center your face in the frame and follow the prompts. Recording starts automatically. ${flashWarning()}`,
                      `Đưa khuôn mặt vào khung, rồi làm theo hướng dẫn. Video tự quay. ${flashWarning()}`,
                    )
              }
              retake={blocked ?? retake}
            />
            <DevLine text={dev} />
          </>
        }
      />
    </>
  )
}

/** Shown on the face step before anything is recorded (D-045). */
export function flashWarning(): string {
  return tx(
    "At the end of this step, your screen will flash colors. Please take care if you are sensitive to flashing lights.",
    "Cuối bước này, màn hình sẽ nháy màu. Hãy cẩn thận nếu bạn nhạy cảm với ánh sáng nhấp nháy.",
  )
}

/** One colour of the flash step (D-045) over the whole screen, faded in from the last. */
export function FlashCover({
  colour,
  fadeMs,
}: {
  colour: string
  fadeMs: number
}) {
  const { tx: tr } = useI18n()
  return (
    <div
      aria-live="polite"
      className="fixed inset-0 z-[60] flex items-center justify-center px-8 text-center text-lg font-medium"
      style={{
        backgroundColor: FLASH_CSS[colour],
        color: colour === "white" || colour === "green" ? "black" : "white",
        transition: `background-color ${fadeMs}ms linear`,
      }}
    >
      {tr("Hold still…", "Giữ yên…")}
    </div>
  )
}

function StepDots({ at, of }: { at: number; of: number }) {
  const { tx: tr } = useI18n()
  return (
    <div
      role="img"
      className="flex items-center gap-2"
      aria-label={tr(`Step ${at + 1} of ${of}`, `Bước ${at + 1} / ${of}`)}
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
