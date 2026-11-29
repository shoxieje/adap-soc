/**
 * The final cut of a demo recording (record-demo.ts): raw.webm played by timeline.json, where
 * each `[start, speed]` holds until the next; stretches above 1x carry a ">> x<speed>" badge of their speed.
 *
 *   bun scripts/cut-demo.ts <dir>     → <dir>/demo.mp4
 *
 * Silent unless MUSIC=<file> puts a track under it. Needs ffmpeg (libx264, aac for MUSIC). The badge is a PNG drawn by the browser: Homebrew's ffmpeg has no
 * drawtext.
 */
import { execFileSync } from "node:child_process"
import { readFileSync, renameSync } from "node:fs"
import { dirname, join } from "node:path"
import { chromium } from "@playwright/test"

export async function cut(dir: string) {
  const timeline = JSON.parse(
    readFileSync(join(dir, "timeline.json"), "utf8"),
  ) as [number, number][]
  const segments = timeline
    .slice(0, -1)
    .map(([start, speed], i) => ({ start, end: timeline[i + 1][0], speed }))
    .filter((s) => s.end - s.start > 0.1)
  const speeds = [...new Set(segments.map((s) => s.speed))].filter((v) => v > 1)

  // one badge per speed, drawn by the browser
  const browser = await chromium.launch()
  const page = await browser.newPage()
  const badges = []
  for (const v of speeds) {
    const path = join(dir, `badge-x${v}.png`)
    await page.setContent(
      `<span style="font:600 26px system-ui;color:#fff;background:rgba(0,0,0,.65);padding:8px 14px;border-radius:8px">&gt;&gt; x${v}</span>`,
    )
    await page.locator("span").screenshot({ path, omitBackground: true })
    badges.push(path)
  }
  await browser.close()

  // where each fast stretch falls in the output, per speed, for its badge
  let t = 0
  const shown = new Map<number, string[]>(speeds.map((v) => [v, []]))
  const parts = segments.map((s, i) => {
    const length = (s.end - s.start) / s.speed
    if (s.speed > 1)
      shown
        .get(s.speed)
        ?.push(`between(t,${t.toFixed(2)},${(t + length).toFixed(2)})`)
    t += length
    return `[0:v]trim=${s.start.toFixed(2)}:${s.end.toFixed(2)},setpts=(PTS-STARTPTS)/${s.speed}[v${i}]`
  })
  const joined = segments.map((_, i) => `[v${i}]`).join("")
  const overlays = speeds.map(
    (v, k) =>
      `[o${k}][${k + 1}:v]overlay=W-w-24:72:enable='${shown.get(v)?.join("+")}'[o${k + 1}]`,
  )
  const filter = [
    ...parts,
    `${joined}concat=n=${segments.length}:v=1:a=0[o0]`,
    ...overlays,
  ].join(";")
  const last = `[o${speeds.length}]`
  const out = join(dir, "demo.mp4")
  execFileSync("ffmpeg", [
    "-y",
    "-loglevel",
    "error",
    "-i",
    join(dir, "raw.webm"),
    ...badges.flatMap((b) => ["-i", b]),
    "-filter_complex",
    filter,
    "-map",
    last,
    "-c:v",
    "libx264",
    "-pix_fmt",
    "yuv420p",
    "-r",
    "30",
    out,
  ])
  const secs = execFileSync("ffprobe", [
    "-v",
    "error",
    "-show_entries",
    "format=duration",
    "-of",
    "csv=p=0",
    out,
  ])
  const length = Number(secs.toString())
  if (process.env.MUSIC) withMusic(out, length, process.env.MUSIC)
  console.log(`${out}: ${length.toFixed(0)} s`)
}

/** MUSIC=<file> puts a track of your own under the video (looped, faded in and out). */
function withMusic(video: string, length: number, track: string) {
  const music = join(dirname(video), "music.m4a")
  const fade = `afade=t=in:d=2,afade=t=out:st=${(length - 4).toFixed(2)}:d=4`
  execFileSync("ffmpeg", [
    ..."-y -loglevel error -stream_loop -1 -i".split(" "),
    track,
    ...["-t", length.toFixed(2), "-af", `${fade},volume=0.5`, music],
  ])
  const mixed = join(dirname(video), "demo-music.mp4")
  execFileSync("ffmpeg", [
    ..."-y -loglevel error -i".split(" "),
    video,
    "-i",
    music,
    ..."-map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest".split(" "),
    mixed,
  ])
  renameSync(mixed, video)
}

if (import.meta.main) await cut(process.argv[2] ?? "demo-recording")
