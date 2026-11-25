// A hint is shown only after it has been the top hint for 2 samples in a row, and then stays
// at least 600 ms, so the pill does not flicker between two messages.

export class HintDebouncer<K> {
  private shown: K | null = null
  private shownAt = Number.NEGATIVE_INFINITY
  private candidate: K | null = null
  private streak = 0

  constructor(
    private readonly confirmSamples = 2,
    private readonly minShowMs = 600,
  ) {}

  /** The raw top hint of this sample (null = all good) → the hint to show. */
  next(raw: K | null, now: number): K | null {
    if (raw === this.candidate) this.streak++
    else {
      this.candidate = raw
      this.streak = 1
    }
    if (
      raw !== this.shown &&
      this.streak >= this.confirmSamples &&
      now - this.shownAt >= this.minShowMs
    ) {
      this.shown = raw
      this.shownAt = now
    }
    return this.shown
  }

  get current(): K | null {
    return this.shown
  }
}

/**
 * The card step's pill, on time rather than samples: a new hint shows once it has been the
 * top hint for 700 ms, and then stays at least 1.2 s. Two moves are quicker: "all good" after
 * 300 ms (the capture is already counting), and "no card" after 400 ms when the card leaves.
 */
export class TimedHintDebouncer<K> {
  private shown: K | null
  private shownAt = Number.NEGATIVE_INFINITY
  private candidate: K | null
  private since = 0

  constructor(
    initial: K | null,
    private readonly fastHint: K | null = null,
    private readonly holdMs = 700,
    private readonly minShowMs = 1200,
  ) {
    this.shown = initial
    this.candidate = initial
  }

  next(raw: K | null, now: number): K | null {
    if (raw !== this.candidate) {
      this.candidate = raw
      this.since = now
    }
    if (raw === this.shown) return this.shown
    const held = now - this.since
    const toReady = raw === null
    const leaving = this.shown === null && raw === this.fastHint
    const hold = toReady ? 300 : leaving ? 400 : this.holdMs
    const minShow = toReady || leaving ? 0 : this.minShowMs
    if (held >= hold && now - this.shownAt >= minShow) {
      this.shown = raw
      this.shownAt = now
    }
    return this.shown
  }

  get current(): K | null {
    return this.shown
  }
}
