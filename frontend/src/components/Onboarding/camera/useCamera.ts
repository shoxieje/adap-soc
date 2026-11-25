import { useEffect, useRef, useState } from "react"

export type CameraStatus =
  | "starting"
  | "ready"
  | "denied"
  | "unavailable"
  | "error"

// The card wants detail (OCR); the selfie is recorded, so 720p keeps an 8 s clip near 4 MB.
const CONSTRAINTS: Record<"card" | "selfie", MediaTrackConstraints> = {
  card: {
    facingMode: { ideal: "environment" },
    width: { ideal: 1920 },
    height: { ideal: 1080 },
  },
  selfie: {
    facingMode: { ideal: "user" },
    width: { ideal: 1280 },
    height: { ideal: 720 },
    frameRate: { ideal: 30 },
  },
}

// One stream for the whole onboarding: the card sides and the selfie reuse it, so the camera
// opens once instead of at every step. A phone switches lenses (back camera for the card, front
// for the face) only when the lens actually differs; a laptop's single webcam is never reopened.
let shared: MediaStream | null = null
let sharedKind: "card" | "selfie" | null = null // the lens `shared` was opened for
let pending: Promise<MediaStream> | null = null

const stopAll = (s: MediaStream) => {
  for (const track of s.getTracks()) track.stop()
}
const isLive = (s: MediaStream) =>
  s.getVideoTracks().some((t) => t.readyState === "live")

const FACING = { card: "environment", selfie: "user" } as const

/**
 * Which way the stream faces: the browser's answer, else the lens it was opened for. Some
 * phone browsers leave `facingMode` out of the settings; trusting that gap reused the back
 * camera for the selfie (2026-11-23).
 */
export function facingOf(s: MediaStream): string | undefined {
  const facing = s.getVideoTracks()[0]?.getSettings().facingMode
  if (facing) return facing
  return s === shared && sharedKind && hasLenses(s)
    ? FACING[sharedKind]
    : undefined
}

/** A device with a choice of lenses (a phone or tablet), not a laptop's single webcam. */
function hasLenses(s: MediaStream): boolean {
  const track = s.getVideoTracks()[0]
  const caps = track?.getCapabilities?.() as
    | { facingMode?: string[] }
    | undefined
  if (caps?.facingMode?.length) return true
  if (track?.getSettings().facingMode) return true
  return /Android|iPhone|iPad/i.test(navigator.userAgent)
}

/** True when the open stream already faces the way `kind` needs, or there is only one lens. */
function facesRight(s: MediaStream, kind: "card" | "selfie") {
  if (sharedKind === kind) return true
  if (!hasLenses(s)) return true
  return facingOf(s) === FACING[kind]
}

async function acquire(kind: "card" | "selfie"): Promise<MediaStream> {
  if (pending) await pending.catch(() => null)
  if (shared && isLive(shared) && facesRight(shared, kind)) {
    // Same lens: change the resolution in place, no new permission, no black frame.
    const { facingMode: _f, ...size } = CONSTRAINTS[kind]
    await shared
      .getVideoTracks()[0]
      ?.applyConstraints(size)
      .catch(() => undefined)
    return shared
  }
  if (shared) stopAll(shared)
  shared = null
  sharedKind = null
  pending = navigator.mediaDevices.getUserMedia({
    audio: false,
    video: CONSTRAINTS[kind],
  })
  try {
    shared = await pending
    sharedKind = kind
    return shared
  } finally {
    pending = null
  }
}

/** Turns the camera off. Called when the onboarding screens go away. */
export function releaseCamera() {
  if (shared) stopAll(shared)
  shared = null
  sharedKind = null
}

/**
 * Live camera stream into a <video>. Frames stay in the browser (D-033); only a captured
 * frame or the recorded challenge leaves it. Needs a secure context: https, or
 * http://localhost. `lost` turns true when the track ends or is muted (another app took the
 * camera, the device was unplugged). The stream outlives the step: see `releaseCamera`.
 */
export function useCamera(kind: "card" | "selfie") {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [status, setStatus] = useState<CameraStatus>(() =>
    shared && isLive(shared) && facesRight(shared, kind) ? "ready" : "starting",
  )
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [lost, setLost] = useState(false)

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus("unavailable")
      return
    }
    let cancelled = false
    let track: MediaStreamTrack | undefined
    const onEnded = () => setLost(true)
    const onMute = () => setLost(true)
    const onUnmute = () => setLost(false)
    setLost(false)

    acquire(kind)
      .then(async (s) => {
        if (cancelled) return
        track = s.getVideoTracks()[0]
        track?.addEventListener("ended", onEnded)
        track?.addEventListener("mute", onMute)
        track?.addEventListener("unmute", onUnmute)
        const video = videoRef.current
        if (!video) return
        if (video.srcObject !== s) video.srcObject = s
        await video.play().catch(() => undefined)
        if (!cancelled) {
          setStream(s)
          setStatus("ready")
        }
      })
      .catch((e: unknown) => {
        if (cancelled) return
        const name = e instanceof DOMException ? e.name : ""
        if (name === "NotAllowedError") setStatus("denied")
        else if (name === "NotFoundError" || name === "OverconstrainedError")
          setStatus("unavailable")
        else setStatus("error")
      })

    return () => {
      cancelled = true
      track?.removeEventListener("ended", onEnded)
      track?.removeEventListener("mute", onMute)
      track?.removeEventListener("unmute", onUnmute)
      setStream(null)
    }
  }, [kind])

  return { videoRef, status, stream, lost }
}
