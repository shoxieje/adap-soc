/**
 * Runs the 3-minute demo against a running local stack, hands-off, in one take, in one tab:
 *
 *   0. Clean Slate (through the API, before anything is on screen): a face enrolled by an
 *      earlier run would make the valid sample a duplicate.
 *   1. Customer, played fast: sign-up, then "Dùng hồ sơ mẫu" → "Chạy tự động": every prepared
 *      case in turn, a short look at each outcome; the approved one lands on its bank account.
 *   2. Staff, short: the review queue, the forged card's case, reject.
 *   3. AML on Vận hành: load the bank (approved eKYC customers bound to dataset accounts),
 *      replay day 1 through XGBoost, the eKYC customer flagged; then days 2-4 back to back.
 *   4. Rửa tiền: the network of alert clusters; the eKYC customer's node found, hovered (what it
 *      sent and received), summarised by the AI investigator, its money flows.
 *   5. Its alert in full: the investigator's note, the money flow, the rules and SHAP, the
 *      agent's steps; lock the account.
 *   6. Tài khoản, Mô hình (the metrics and how it was trained), Nhật ký, Tổng quan.
 *   7. Customer: the same bank account, now restricted.
 *
 * Nothing is staged: every outcome comes from the checks, the policy, the model or the
 * reviewer's click. The cut (cut-demo.ts) plays eKYC at 6x, the long AML jobs at 16x (days 2-4 at 32x) and other
 * waits at 4x, each with a ">> x<speed>" mark, the rest at 1x: about 3 minutes, silent.
 *
 *   STAFF_EMAIL=... STAFF_PASSWORD=... bun scripts/record-demo.ts [out-dir]   # record
 *   STAFF_EMAIL=... STAFF_PASSWORD=... bun scripts/record-demo.ts --live      # present
 *
 * Record writes raw.webm, timeline.json, a screenshot per scene and demo.mp4 into the out dir
 * (needs ffmpeg). Live opens a visible browser to present from and records nothing.
 * Needs: the compose stack on :8000 with DEMO_SAMPLES_DIR set; STAFF_* is an admin (the
 * reset is an admin action).
 * The compose stack's frontend is the one built into the backend image: rebuild it after a
 * frontend change (`docker compose up -d --build backend`).
 */
import { mkdirSync, readdirSync, renameSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { chromium, type Page, request } from "@playwright/test"
import { cut } from "./cut-demo"

const args = process.argv.slice(2)
const LIVE = args.includes("--live")
const OUT = args.find((a) => !a.startsWith("--")) ?? "demo-recording"
const APP = "http://localhost:8000"
const STAFF = "http://admin.localhost:8000"
const { STAFF_EMAIL, STAFF_PASSWORD } = process.env
if (!STAFF_EMAIL || !STAFF_PASSWORD)
  throw new Error(
    "Set STAFF_EMAIL and STAFF_PASSWORD (a reviewer with admin rights)",
  )
const SIZE = { width: 1280, height: 800 }
// Playback speed in the cut: eKYC is the easy part and plays fast; the long AML jobs (loading
// the bank, a replayed day) play faster still; everything else at 1x.
const KYC = 6
const FAST = 4
const JOB = 16
const DAYS = 32 // the three remaining days, run back to back
if (!LIVE) mkdirSync(OUT, { recursive: true })

// ---------------------------------------------------------------- 0. clean slate
{
  const api = await request.newContext({ baseURL: `${APP}/api/v1/` })
  const login = await api.post("login/access-token", {
    form: { username: STAFF_EMAIL, password: STAFF_PASSWORD },
  })
  if (!login.ok()) throw new Error(`Staff login: ${login.status()}`)
  const { access_token } = await login.json()
  const clean = () =>
    api.post("admin/pipeline/reset", {
      headers: {
        Authorization: `Bearer ${access_token}`,
        "Idempotency-Key": crypto.randomUUID(),
      },
    })
  // A reset waits for the checks and replay jobs still running (409 JOB_IN_PROGRESS).
  const deadline = Date.now() + 5 * 60_000
  let reset = await clean()
  while (reset.status() === 409 && Date.now() < deadline) {
    console.log("clean slate: waiting for running jobs")
    await new Promise((r) => setTimeout(r, 5000))
    reset = await clean()
  }
  if (!reset.ok())
    throw new Error(`Clean Slate: ${reset.status()} ${await reset.text()}`)
  await api.dispose()
  console.log("clean slate")
}

const browser = await chromium.launch({ headless: !LIVE })
const context = await browser.newContext({
  viewport: SIZE,
  ...(LIVE ? {} : { recordVideo: { dir: OUT, size: SIZE } }),
  locale: "vi-VN",
})
const page = await context.newPage()
const t0 = Date.now()
const now = () => (Date.now() - t0) / 1000

// The cut: [start, speed] from each point on.
const timeline: [number, number][] = [[0, 1]]
const speed = (s: number) => {
  if (timeline[timeline.length - 1][1] !== s) timeline.push([now(), s])
}
let shot = 0
const scene = async (name: string) => {
  shot += 1
  const file = `${String(shot).padStart(2, "0")}-${name}.png`
  if (!LIVE) await page.screenshot({ path: join(OUT, file) })
  console.log(now().toFixed(1).padStart(6), name)
}
const pause = (ms: number) => page.waitForTimeout(ms)
const LONG = { timeout: 240_000 }

/** Open a page with its loading played fast, then hold it at 1x. */
async function visit(url: string, ms: number) {
  speed(FAST)
  await page.goto(url)
  await page.waitForLoadState("networkidle").catch(() => {})
  speed(1)
  await pause(ms)
}

/** Bring a section to the top of the screen, smoothly, and hold it. */
async function show(text: string | RegExp, ms: number) {
  await page
    .getByText(text)
    .first()
    .evaluate((el) => el.scrollIntoView({ behavior: "smooth", block: "start" }))
    .catch(() => {})
  await pause(ms)
}

/** Scroll the main pane (the case or alert detail on the right) smoothly. */
async function scroll(p: Page, px: number, steps = 10) {
  await p.mouse.move(SIZE.width * 0.7, SIZE.height * 0.6)
  for (let i = 0; i < steps; i++) {
    await p.mouse.wheel(0, px / steps)
    await p.waitForTimeout(120)
  }
}

// ---------------------------------------------------------------- 1. customer (fast)
await page.goto(`${APP}/signup`)
speed(KYC)
await pause(600)
await page.getByPlaceholder("Như trên căn cước").fill("Người trình bày")
await page
  .getByPlaceholder("ban@example.com")
  .fill(`trinhbay-${Date.now().toString(36)}@example.com`)
await page.getByPlaceholder("Ít nhất 8 ký tự").fill("pass12345")
await page.getByPlaceholder("Nhập lại mật khẩu").fill("pass12345")
await page.getByTestId("terms-checkbox").click()
await page.getByRole("button", { name: "Tiếp tục" }).click()
await page.getByRole("button", { name: "Dùng hồ sơ mẫu" }).click()
speed(1)
await pause(1500)
await scene("samples")
await page.getByRole("button", { name: /Chạy tự động/ }).click()
speed(KYC)

// captures and checks at KYC speed; a short look at each outcome at 1x
const outcomes: string[] = []
for (;;) {
  const bar = page.getByText(/ca tiếp sau|kết thúc sau/)
  await bar.waitFor(LONG)
  speed(1)
  const welcome = await page
    .getByText("Chào mừng bạn đến với ngân hàng")
    .count()
  const shown = welcome
    ? "Chào mừng · tài khoản đã mở"
    : ((await page.locator("h1").first().textContent()) ?? "")
  outcomes.push(shown)
  await scene(`case-${outcomes.length}`)
  await pause(1800)
  speed(KYC)
  if ((await page.getByText("kết thúc sau").count()) > 0) break
  await bar.waitFor({ state: "detached", timeout: 30_000 })
}
await page.getByText("Đã chạy hết các ca").waitFor({ timeout: 30_000 })
const tokens: string[] = await page.evaluate(
  () =>
    JSON.parse(sessionStorage.getItem("demo-autoplay") ?? "{}").tokens ?? [],
)
const approved = outcomes.findIndex((o) => o.startsWith("Chào mừng"))

// ---------------------------------------------------------------- 2. staff: review (short)
await page.goto(`${STAFF}/login`)
await page.getByPlaceholder("ban@example.com").fill(STAFF_EMAIL)
await page.getByPlaceholder("Mật khẩu").fill(STAFF_PASSWORD)
await page.getByRole("button", { name: "Đăng nhập" }).click()
await page.waitForURL(/dashboard/)
speed(1)
await pause(2000)
await scene("queue")
// the forged card: the case the queue summarises as a suspected forgery
await page
  .getByText(/Nghi ngờ giấy tờ giả/)
  .first()
  .click()
await pause(2500)
await scene("case")
await scroll(page, 900)
await pause(1500)
await page.getByRole("button", { name: /^Từ chối/ }).click()
await page.locator("#reason").fill("Thẻ có dòng bị sửa.")
await page.getByRole("button", { name: "Ghi quyết định" }).click()
await pause(1500)
await scene("case-decided")

// ---------------------------------------------------------------- 3. AML: the day's run
await visit(`${STAFF}/pipeline`, 2500)
await scene("pipeline")
await page
  .getByRole("button", { name: "Nạp & chuẩn hoá dữ liệu giao dịch" })
  .click()
speed(JOB)
await page.getByRole("button", { name: /Nạp lại/ }).waitFor(LONG)
speed(1)
await show(/^Nạp dữ liệu, Gắn động/, 3000)
await scene("bank-loaded")
await page.getByRole("button", { name: "Khởi tạo đồng hồ nghiệp vụ" }).click()
await pause(1200)
await page.getByRole("button", { name: /^Chạy ngày .* qua XGBoost/ }).click()
speed(JOB)
await page.getByRole("link", { name: "Mở cảnh báo" }).first().waitFor(LONG)
speed(1)
await show(/^Chạy toàn bộ giao dịch qua Mô hình/, 3000)
await scene("day-1")
await show(/^Kết quả: Tài khoản eKYC/, 3500)
await scene("flagged")
// days 2-4: each replayed day takes minutes, so the three play at DAYS speed
await show(/^Chạy toàn bộ giao dịch qua Mô hình/, 800)
await page
  .getByRole("button", { name: "Chạy toàn bộ các ngày còn lại" })
  .click()
speed(DAYS)
await page
  .getByRole("button", { name: "Đã chạy xong 4 ngày" })
  .waitFor({ timeout: 20 * 60_000 })
speed(1)
await show(/^Chạy toàn bộ giao dịch qua Mô hình/, 4000)
await scene("days")

// ---------------------------------------------------------------- 4. AML: the network
await visit(`${STAFF}/network`, 3500)
await scene("network")
// the eKYC customer's own node: found in the queue, opened on the map, hovered
await page
  .getByPlaceholder("Tìm chủ tài khoản hoặc số tài khoản")
  .pressSequentially("Khách hàng mẫu", { delay: 30 })
await pause(1200)
await page.locator("tbody tr").first().click()
// with every day's alerts on the map, the panel takes a moment to open
speed(FAST)
await page
  .getByRole("button", { name: "Trợ lý AI tóm tắt" })
  .waitFor({ timeout: 30_000 })
  .catch(async () => {
    await page.locator("tbody tr").first().click()
    await page
      .getByRole("button", { name: "Trợ lý AI tóm tắt" })
      .waitFor({ timeout: 30_000 })
  })
speed(1)
await pause(1200)
await page
  .locator('g[data-node][opacity="1"] circle')
  .first()
  .hover({ force: true })
  .catch(() => {})
await pause(3000)
await scene("node-hover")
await page.mouse.move(SIZE.width - 40, SIZE.height - 40)
await page.getByRole("button", { name: "Trợ lý AI tóm tắt" }).click()
speed(FAST)
await page
  .getByText("Trợ lý AI đang đọc giao dịch…")
  .waitFor({ state: "detached", timeout: 60_000 })
  .catch(() => {})
speed(1)
await pause(4500)
await scene("node-summary")
await show("Dòng tiền", 3000)
await scene("node-flows")

// ---------------------------------------------------------------- 5. AML: the alert in full
await page.getByText("Mở cảnh báo đầy đủ").first().click()
speed(FAST)
await page.getByText("Trợ lý AI · chỉ để tham khảo").first().waitFor(LONG)
speed(1)
await pause(4000)
await scene("alert")
await show("Dòng tiền", 3500)
await scene("alert-flow")
await show("Quy tắc bị chạm", 3500)
await scene("alert-shap")
await show("Các bước xử lý", 3500)
await scene("alert-steps")
const lock = page.getByRole("button", { name: /^Khoá tài khoản/ })
if ((await lock.count()) > 0) {
  await lock.click()
  await page
    .locator("#reason")
    .pressSequentially(
      "Chuyển tiền qua nhiều tài khoản trung gian trong ngày.",
      { delay: 12 },
    )
  await page.getByRole("button", { name: "Ghi quyết định" }).click()
  await pause(2000)
  await scene("alert-decided")
}

// ---------------------------------------------------------------- 6. the rest of the console
await visit(`${STAFF}/accounts`, 2500)
await scene("accounts")
await visit(`${STAFF}/model`, 3500)
await scene("model")
await show("Cách mô hình được dạy", 1000)
for (const step of ["Cửa sổ 3 ngày", "Lý do", "Phát lại"]) {
  await page
    .getByText(step, { exact: true })
    .first()
    .click()
    .catch(() => {})
  await pause(1800)
}
await scene("model-steps")
await visit(`${STAFF}/log`, 2500)
await scene("log")
await visit(`${STAFF}/overview`, 2500)
await scene("overview")

// ---------------------------------------------------------------- 7. customer again
if (approved >= 0 && tokens[approved]) {
  await page.goto(`${APP}/login`)
  await page.evaluate((t) => {
    localStorage.setItem("access_token", t)
    sessionStorage.removeItem("demo-autoplay") // the run is over: no bar on the last scene
  }, tokens[approved])
  await visit(`${APP}/home`, 4000)
  await scene("customer-restricted")
}

console.log("outcomes:", outcomes)
if (LIVE) {
  console.log("Done. The browser stays open for questions; Ctrl+C ends.")
  await new Promise(() => {})
}
await context.close()
await browser.close()

// ---------------------------------------------------------------- the cut
const video = readdirSync(OUT).find(
  (f) => f.endsWith(".webm") && f !== "raw.webm",
)
if (video) renameSync(join(OUT, video), join(OUT, "raw.webm"))
timeline.push([now(), 0])
writeFileSync(join(OUT, "timeline.json"), JSON.stringify(timeline))
await cut(OUT)
