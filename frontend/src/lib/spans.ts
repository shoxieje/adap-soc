/** The time a set of spans covers: overlapping spans (the checks of one wave run at the same
 * time) count once, so a trace's LLM and tool shares never pass its duration. */
export function unionMs(spans: { start_ms: number; dur_ms: number }[]): number {
  if (spans.length === 0) return 0
  const intervals = spans
    .map((s) => [s.start_ms, s.start_ms + s.dur_ms] as const)
    .sort((a, b) => a[0] - b[0])
  let total = 0
  let [curStart, curEnd] = intervals[0]
  for (let i = 1; i < intervals.length; i++) {
    const [s, e] = intervals[i]
    if (s <= curEnd) curEnd = Math.max(curEnd, e)
    else {
      total += curEnd - curStart
      curStart = s
      curEnd = e
    }
  }
  return total + (curEnd - curStart)
}
