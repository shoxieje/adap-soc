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
