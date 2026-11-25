// Recording the liveness challenge as one clip (D-035): VP8 WebM on Chrome, H.264 MP4 on
// Safari. VP8 before VP9: VP9 software encoding next to the face landmarker drops frames on
// a low-end phone.

const MIME_PREFERENCE = [
  "video/webm;codecs=vp8",
  "video/webm;codecs=vp9",
  "video/mp4;codecs=avc1.42E01E",
  "video/mp4",
]

/** The first supported type, or "" for the browser default. */
export function pickMimeType(
  isTypeSupported: (type: string) => boolean,
): string {
  return MIME_PREFERENCE.find((t) => isTypeSupported(t)) ?? ""
}

export function bitrateFor(height: number): number {
  return height >= 700 ? 4_000_000 : 2_500_000
}

export class ClipRecorder {
  private recorder: MediaRecorder
  private chunks: Blob[] = []
  private stopped: Promise<Blob>

  constructor(stream: MediaStream, height: number) {
    const mimeType = pickMimeType((t) => MediaRecorder.isTypeSupported(t))
    this.recorder = new MediaRecorder(stream, {
      mimeType: mimeType || undefined,
      videoBitsPerSecond: bitrateFor(height),
    })
    this.recorder.ondataavailable = (e) => {
      if (e.data.size) this.chunks.push(e.data)
    }
    this.stopped = new Promise((resolve, reject) => {
      this.recorder.onstop = () =>
        resolve(new Blob(this.chunks, { type: this.recorder.mimeType }))
      this.recorder.onerror = () => reject(new Error("recorder error"))
    })
    this.stopped.catch(() => {}) // handled by the caller of stop()
  }

  get mimeType(): string {
    return this.recorder.mimeType
  }

  /**
   * Resolves with the time of the recorder's `start` event: t0 of the challenge. Without the
   * event, after 1 s: resolves if the recorder is recording (t0 = the call), rejects if not, so
   * a browser that never fires `start` cannot leave the step waiting for ever.
   */
  start(): Promise<number> {
    const called = performance.now()
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.recorder.state === "recording") resolve(called)
        else reject(new Error("recorder did not start"))
      }, 1000)
      this.recorder.onstart = () => {
        clearTimeout(timer)
        resolve(performance.now())
      }
      try {
        this.recorder.start() // no timeslice: one dataavailable at stop()
      } catch (e) {
        clearTimeout(timer)
        reject(e)
      }
    })
  }

  stop(): Promise<Blob> {
    if (this.recorder.state !== "inactive") this.recorder.stop()
    return this.stopped
  }

  /** Stop and drop the data. */
  discard(): void {
    if (this.recorder.state !== "inactive") this.recorder.stop()
    this.chunks = []
  }
}

/** File extension for the uploaded clip. */
export function clipExtension(mimeType: string): string {
  return mimeType.startsWith("video/mp4") ? "mp4" : "webm"
}
