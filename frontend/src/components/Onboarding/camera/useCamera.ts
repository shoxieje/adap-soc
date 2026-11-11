import { useEffect, useRef, useState } from "react"

export type CameraStatus =
  | "starting"
  | "ready"
  | "denied"
  | "unavailable"
  | "error"

/**
 * Live camera stream into a <video>. Frames stay in the browser (D-033); only a captured
 * frame leaves this component. Needs a secure context: https, or http://localhost.
 */
export function useCamera(facingMode: "user" | "environment") {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [status, setStatus] = useState<CameraStatus>("starting")

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus("unavailable")
      return
    }
    let stream: MediaStream | null = null
    let cancelled = false
    setStatus("starting")

    const stop = (s: MediaStream) => {
      for (const track of s.getTracks()) track.stop()
    }

    navigator.mediaDevices
      .getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: facingMode },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
      })
      .then(async (s) => {
        if (cancelled) return stop(s)
        stream = s
        const video = videoRef.current
        if (!video) return
        video.srcObject = s
        await video.play()
        if (!cancelled) setStatus("ready")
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
      if (stream) stop(stream)
    }
  }, [facingMode])

  return { videoRef, status }
}
