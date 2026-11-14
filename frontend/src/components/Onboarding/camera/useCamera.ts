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

/**
 * Live camera stream into a <video>. Frames stay in the browser (D-033); only a captured
 * frame or the recorded challenge leaves it. Needs a secure context: https, or
 * http://localhost. `lost` turns true when the track ends or is muted (another app took the
 * camera, the device was unplugged).
 */
export function useCamera(kind: "card" | "selfie") {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [status, setStatus] = useState<CameraStatus>("starting")
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [lost, setLost] = useState(false)

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus("unavailable")
      return
    }
    let current: MediaStream | null = null
    let cancelled = false
    setStatus("starting")
    setLost(false)

    const stop = (s: MediaStream) => {
      for (const track of s.getTracks()) track.stop()
    }

    navigator.mediaDevices
      .getUserMedia({ audio: false, video: CONSTRAINTS[kind] })
      .then(async (s) => {
        if (cancelled) return stop(s)
        current = s
        const track = s.getVideoTracks()[0]
        track?.addEventListener("ended", () => setLost(true))
        track?.addEventListener("mute", () => setLost(true))
        track?.addEventListener("unmute", () => setLost(false))
        const video = videoRef.current
        if (!video) return
        video.srcObject = s
        await video.play()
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
      if (current) stop(current)
      setStream(null)
    }
  }, [kind])

  return { videoRef, status, stream, lost }
}
