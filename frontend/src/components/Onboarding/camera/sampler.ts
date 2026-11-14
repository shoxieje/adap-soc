// One sampling loop for both camera steps: about 8 samples a second, each tied to one
// presented video frame, never two samples at once.

export const SAMPLE_MS = 110 // minimum spacing: ~8 fps

type VideoWithFrameCallback = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: () => void) => number
  cancelVideoFrameCallback?: (handle: number) => void
}

/**
 * Calls `sample` for presented frames, at most every SAMPLE_MS, skipping frames while the
 * previous sample still runs. `requestVideoFrameCallback` where the browser has it (Chrome,
 * Safari 15.4+, Firefox 132+), a timer otherwise. Returns a stop function.
 */
export function startSampler(
  video: HTMLVideoElement,
  sample: () => Promise<void> | void,
): () => void {
  const v = video as VideoWithFrameCallback
  let stopped = false
  let busy = false
  let last = 0
  let handle = 0

  const run = async () => {
    const now = performance.now()
    if (busy || stopped || now - last < SAMPLE_MS || video.readyState < 2)
      return
    busy = true
    last = now
    try {
      await sample()
    } finally {
      busy = false
    }
  }

  if (v.requestVideoFrameCallback) {
    const loop = () => {
      if (stopped) return
      void run()
      handle = v.requestVideoFrameCallback!(loop)
    }
    handle = v.requestVideoFrameCallback(loop)
    return () => {
      stopped = true
      v.cancelVideoFrameCallback?.(handle)
    }
  }
  const timer = setInterval(() => void run(), SAMPLE_MS / 2)
  return () => {
    stopped = true
    clearInterval(timer)
  }
}
