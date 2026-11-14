// Dev builds only: a ring of per-sample numbers for tuning the hint thresholds on real
// devices (design §9), saved as JSONL. Numbers only: never an image, a landmark array or a
// QR code's content.

const MAX = 4000
const records: Record<string, unknown>[] = []

export function devLog(record: Record<string, unknown>): void {
  if (!import.meta.env.DEV) return
  records.push({ t: Math.round(performance.now()), ...record })
  if (records.length > MAX) records.shift()
}

export function saveDevLog(): void {
  const blob = new Blob([records.map((r) => JSON.stringify(r)).join("\n")], {
    type: "application/jsonl",
  })
  const a = document.createElement("a")
  a.href = URL.createObjectURL(blob)
  a.download = `capture-log-${new Date().toISOString().replace(/[:.]/g, "-")}.jsonl`
  a.click()
  URL.revokeObjectURL(a.href)
}
