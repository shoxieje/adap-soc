/**
 * End-to-end walk of the demo flow on both hosts (D-037), against the running Docker stack:
 *
 *   staff:     login on admin.localhost → pipeline Clean Slate
 *   applicant: sign up on localhost → pick the "Hồ sơ hợp lệ" sample → front, back, fields,
 *              selfie → outcome on /home
 *   staff:     seed the synthetic cohort → wait for checks →
 *              queue / case review (trace, decision) → populate the bank (N − K) → replay
 *              clock and days → flagged onboarded accounts → alert case + investigator →
 *              overview
 *
 * It resets the operational tables (the pipeline's Clean Slate). Not part of `make check`.
 *   E2E_LABEL     run label, names the screenshot folder and the timings file
 *   E2E_OUT       where screenshots and timings go (default test-results/demo-flow)
 *   E2E_DAYS      replay days to play (default 1, max 4)
 *   E2E_COHORT    cohort size to seed: 8, 16 or all (default 8)
 *   E2E_SKIP_BANK set to skip populate + replay
 */
import fs from "node:fs"
import path from "node:path"
import {
  type APIRequestContext,
  type BrowserContext,
  expect,
  type Page,
  request,
  test,
} from "@playwright/test"
import { firstSuperuser, firstSuperuserPassword } from "./config.ts"

const APPLICANT = "http://localhost:5173"
const STAFF = "http://admin.localhost:5173"
const API = process.env.VITE_API_URL ?? "http://localhost:8000"
const LABEL = process.env.E2E_LABEL ?? "run"
const OUT = path.resolve(process.env.E2E_OUT ?? "test-results/demo-flow", LABEL)
const DAYS = Math.min(4, Number(process.env.E2E_DAYS ?? "1"))
const COHORT = process.env.E2E_COHORT ?? "8"
const SKIP_BANK = !!process.env.E2E_SKIP_BANK

test.use({ storageState: { cookies: [], origins: [] } })
test.describe.configure({ mode: "serial" })
test.setTimeout(60 * 60 * 1000)

type Timing = { step: string; ms: number; ok: boolean; note?: string }
const timings: Timing[] = []
const problems: string[] = []
const facts: Record<string, unknown> = {}

let staffCtx: BrowserContext
let applicantCtx: BrowserContext
let staff: Page
let applicant: Page
let api: APIRequestContext
let applicantEmail = ""

function watch(page: Page, who: string) {
  page.on("console", (m) => {
    if (m.type() === "error") problems.push(`[${who} console] ${m.text()}`)
  })
  page.on("pageerror", (e) => problems.push(`[${who} pageerror] ${e.message}`))
  page.on("requestfailed", (r) =>
    problems.push(
      `[${who} requestfailed] ${r.method()} ${r.url()} ${r.failure()?.errorText}`,
    ),
  )
  page.on("response", (r) => {
    if (r.status() >= 400 && r.url().includes("/api/"))
      problems.push(
        `[${who} http ${r.status()}] ${r.request().method()} ${r.url()}`,
      )
  })
}

async function step<T>(name: string, fn: () => Promise<T>): Promise<T> {
  const t0 = Date.now()
  try {
    const out = await test.step(name, fn)
    timings.push({ step: name, ms: Date.now() - t0, ok: true })
    return out
  } catch (e) {
    timings.push({
      step: name,
      ms: Date.now() - t0,
      ok: false,
      note: String(e).slice(0, 500),
    })
    throw e
  }
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true })
}

async function status(): Promise<any> {
  let r: Awaited<ReturnType<APIRequestContext["get"]>> | undefined
  for (let attempt = 1; !r; attempt++) {
    try {
      r = await api.get("/api/v1/admin/pipeline")
    } catch (e) {
      // a reused keep-alive socket the server already closed; anything else is real
      if (attempt >= 3 || !String(e).includes("ECONNRESET")) throw e
      problems.push(`[api] retried after ${String(e).split("\n")[0]}`)
    }
  }
  expect(r.status(), await r.text()).toBe(200)
  return r.json()
}

async function until<T>(
  what: string,
  probe: () => Promise<T>,
  done: (v: T) => boolean,
  timeoutMs: number,
  everyMs = 3000,
): Promise<T> {
  const end = Date.now() + timeoutMs
  let last: T = await probe()
  while (!done(last)) {
    if (Date.now() > end)
      throw new Error(
        `timed out waiting for ${what}: ${JSON.stringify(last).slice(0, 800)}`,
      )
    await new Promise((r) => setTimeout(r, everyMs))
    last = await probe()
  }
  return last
}

test.beforeAll(async ({ browser }) => {
  fs.mkdirSync(OUT, { recursive: true })
  const login = await request.newContext({ baseURL: API })
  const tok = await login.post("/api/v1/login/access-token", {
    form: { username: firstSuperuser, password: firstSuperuserPassword },
  })
  expect(tok.status()).toBe(200)
  const { access_token } = await tok.json()
  api = await request.newContext({
    baseURL: API,
    extraHTTPHeaders: {
      Authorization: `Bearer ${access_token}`,
      Connection: "close",
    },
  })
  staffCtx = await browser.newContext({
    baseURL: STAFF,
    viewport: { width: 1440, height: 900 },
  })
  applicantCtx = await browser.newContext({
    baseURL: APPLICANT,
    viewport: { width: 420, height: 900 },
  })
  staff = await staffCtx.newPage()
  applicant = await applicantCtx.newPage()
  watch(staff, "staff")
  watch(applicant, "applicant")
})

test.afterAll(async () => {
  fs.mkdirSync(OUT, { recursive: true })
  fs.writeFileSync(
    path.join(OUT, "timings.json"),
    JSON.stringify({ label: LABEL, timings, facts, problems }, null, 2),
  )
  await staffCtx?.close()
  await applicantCtx?.close()
})

test("staff: login and Clean Slate", async () => {
  await step("staff login", async () => {
    await staff.goto("/login")
    await staff.getByTestId("email-input").fill(firstSuperuser)
    await staff.getByTestId("password-input").fill(firstSuperuserPassword)
    await staff.getByRole("button", { name: "Đăng nhập" }).click()
    await staff.waitForURL(/\/overview/)
    await shot(staff, "01-staff-overview-after-login")
  })

  await step("pipeline page loads", async () => {
    await expect(staff.getByRole("link", { name: "Vận hành" })).toBeVisible()
    await staff.goto("/pipeline")
    await expect(
      staff.getByRole("heading", { name: "Vận hành dữ liệu & Mô hình" }),
    ).toBeVisible({ timeout: 30_000 })
    await shot(staff, "02-pipeline-before-reset")
  })

  await step("Clean Slate", async () => {
    const s = await until(
      "no running jobs before reset",
      status,
      (v) =>
        v.onboarding.checks_jobs_active === 0 &&
        !["queued", "running"].includes(v.bank.ingest_job) &&
        !["queued", "running"].includes(v.replay.job),
      120_000,
    )
    facts.beforeReset = { onboarding: s.onboarding, bank: s.bank }
    await staff.reload()
    await staff.getByRole("button", { name: "Clean Slate" }).click()
    await staff.getByRole("button", { name: "Xác nhận xoá về 0" }).click()
    await expect(
      staff.getByText("Đã đưa hệ thống về trạng thái sạch"),
    ).toBeVisible({
      timeout: 60_000,
    })
    const after = await status()
    facts.afterReset = { onboarding: after.onboarding, bank: after.bank }
    expect(after.onboarding.total).toBe(0)
    expect(after.bank.total_accounts).toBe(0)
    expect(after.bank.transactions_count).toBe(0)
    await shot(staff, "03-pipeline-after-reset")
  })
})

test("applicant: onboarding with the demo sample", async () => {
  applicantEmail = `e2e-${LABEL}-${Date.now()}@example.com`

  await step("applicant sign up", async () => {
    await applicant.goto("/signup")
    await applicant.getByTestId("full-name-input").fill("Nguyen Van Thu")
    await applicant.getByTestId("email-input").fill(applicantEmail)
    await applicant.getByTestId("password-input").fill("pass12345x")
    await applicant.getByTestId("confirm-password-input").fill("pass12345x")
    await applicant.getByTestId("terms-checkbox").click()
    await applicant.getByRole("button", { name: "Tiếp tục" }).click()
    await applicant.waitForURL(/\/home/)
    await expect(
      applicant.getByRole("heading", { name: "Xác minh danh tính" }),
    ).toBeVisible()
    await shot(applicant, "10-applicant-home")
  })

  await step("pick sample profile", async () => {
    await applicant.getByRole("button", { name: "Dùng hồ sơ mẫu" }).click()
    await expect(applicant.getByRole("dialog")).toBeVisible()
    await shot(applicant, "11-applicant-sample-picker")
    await applicant.getByRole("button", { name: /Hồ sơ hợp lệ/ }).click()
    await applicant.waitForURL(/\/onboarding/)
  })

  await step("card front", async () => {
    await expect(applicant.getByAltText("Ảnh mẫu căn cước")).toBeVisible({
      timeout: 30_000,
    })
    await shot(applicant, "12-applicant-front")
    await applicant.getByRole("button", { name: "Chụp" }).click()
  })

  await step("card back", async () => {
    await expect(applicant.getByAltText("Ảnh mẫu căn cước")).toBeVisible({
      timeout: 60_000,
    })
    await expect(applicant.getByRole("button", { name: "Chụp" })).toBeEnabled({
      timeout: 60_000,
    })
    await shot(applicant, "13-applicant-back")
    await applicant.getByRole("button", { name: "Chụp" }).click()
  })

  await step("confirm fields (shown only when OCR read fields)", async () => {
    const confirm = applicant.getByRole("heading", {
      name: "Kiểm tra thông tin",
    })
    const selfie = applicant.getByRole("button", { name: "Quay video" })
    await expect(confirm.or(selfie)).toBeVisible({ timeout: 90_000 })
    facts.confirmFieldsShown = await confirm.isVisible()
    if (facts.confirmFieldsShown) {
      await shot(applicant, "14-applicant-confirm-fields")
      await applicant.getByRole("button", { name: "Xác nhận" }).click()
    }
  })

  await step("selfie video", async () => {
    const rec = applicant.getByRole("button", { name: "Quay video" })
    await expect(rec).toBeEnabled({ timeout: 60_000 })
    await shot(applicant, "15-applicant-selfie")
    await rec.click()
  })

  await step("checking → outcome", async () => {
    await expect(
      applicant.getByRole("heading", { name: "Đang kiểm tra hồ sơ" }),
    ).toBeVisible({ timeout: 60_000 })
    await shot(applicant, "16-applicant-checking")
    await applicant.waitForURL(/\/home/, { timeout: 300_000 })
    const green = applicant.getByText("Tài khoản thanh toán")
    const review = applicant.getByRole("heading", {
      name: "Hồ sơ đang được xem xét",
    })
    const red = applicant.getByRole("heading", { name: "Chưa xác minh được" })
    await expect(green.or(review).or(red)).toBeVisible({ timeout: 60_000 })
    facts.applicantOutcome = (await green.isVisible())
      ? "GREEN (account opened)"
      : (await review.isVisible())
        ? "in review"
        : "rejected"
    await applicant.waitForTimeout(3000)
    await shot(applicant, "18-applicant-outcome")
  })
})

test("staff: cohort, queue and case review", async () => {
  await step(`seed cohort (${COHORT})`, async () => {
    await staff.goto("/pipeline")
    const opt =
      COHORT === "all"
        ? staff.getByRole("button", { name: /^Tất cả/ })
        : staff.getByRole("button", { name: `${COHORT} hồ sơ` })
    await opt.click()
    await staff
      .getByRole("button", { name: "Chạy loạt hồ sơ thử nghiệm eKYC" })
      .click()
    await expect(staff.getByText(/hồ sơ vào hàng đợi kiểm tra/)).toBeVisible({
      timeout: 60_000,
    })
    await shot(staff, "21-pipeline-seeding")
  })

  await step("cohort checks finish", async () => {
    const t0 = Date.now()
    const s = await until(
      "cohort checks to finish",
      () => status(),
      (v) =>
        v.onboarding.submitted === 0 && v.onboarding.checks_jobs_active === 0,
      30 * 60_000,
      5000,
    )
    facts.cohortSeconds = Math.round((Date.now() - t0) / 1000)
    facts.afterCohort = s.onboarding
    await staff.reload()
    await staff.waitForTimeout(1000)
    await shot(staff, "23-pipeline-after-cohort")
  })

  await step("queue opens a case with checks and trace", async () => {
    await staff.goto("/dashboard")
    await staff
      .locator('a[href^="/dashboard/"]')
      .first()
      .click({ timeout: 30_000 })
    await staff.waitForURL(/\/dashboard\/.+/, { timeout: 30_000 })
    await expect(staff.getByText("Kiểm tra").first()).toBeVisible()
    await staff.waitForTimeout(1500)
    facts.caseHasTrace = await staff.getByText("Các bước xử lý").isVisible()
    facts.firstCaseUrl = staff.url()
    await shot(staff, "24-staff-queue-case")
  })

  await step("reviewer approves the open case", async () => {
    const form = staff.getByRole("button", { name: "Ghi quyết định" })
    if (!(await form.isVisible())) {
      facts.decision = "no open decision form on the first case"
      return
    }
    await staff.getByRole("button", { name: /^Duyệt/ }).click()
    await staff.getByLabel(/Lý do/).fill("E2E: kiểm tra thủ công, khớp")
    await form.click()
    await staff.waitForTimeout(2000)
    facts.decision = (await staff.getByText("Quyết định").first().isVisible())
      ? "recorded"
      : "unknown"
    await shot(staff, "25-staff-case-decided")
  })
})

test("staff: bank populate, replay, alerts, overview", async () => {
  test.skip(SKIP_BANK, "E2E_SKIP_BANK set")

  await step("populate bank (N − K)", async () => {
    await staff.goto("/pipeline")
    await staff
      .getByRole("button", { name: "Nạp & chuẩn hoá dữ liệu giao dịch" })
      .click()
    await expect(staff.getByText("Đã bắt đầu nạp dữ liệu")).toBeVisible({
      timeout: 60_000,
    })
    const t0 = Date.now()
    let mid = false
    const s = await until(
      "bank ingest to finish",
      async () => {
        const v = await status()
        if (!mid && v.bank.latest_ingest?.status === "running") {
          mid = true
          await staff.waitForTimeout(500)
          await shot(staff, "30-pipeline-ingest-running")
        }
        return v
      },
      (v) =>
        ["done", "failed"].includes(v.bank.latest_ingest?.status) &&
        !["queued", "running"].includes(v.bank.ingest_job),
      30 * 60_000,
      5000,
    )
    facts.ingestSeconds = Math.round((Date.now() - t0) / 1000)
    facts.ingest = { ...s.bank.latest_ingest, day_stats: undefined }
    facts.bank = { ...s.bank, latest_ingest: undefined }
    await staff.reload()
    await staff.waitForTimeout(1000)
    await shot(staff, "31-pipeline-after-ingest")
    expect(s.bank.latest_ingest.status, s.bank.latest_ingest.error).toBe("done")
  })

  await step("replay clock init", async () => {
    await staff
      .getByRole("button", { name: "Khởi tạo đồng hồ nghiệp vụ" })
      .click()
    await expect(staff.getByText("Đã khởi tạo đồng hồ nghiệp vụ")).toBeVisible({
      timeout: 60_000,
    })
    const s = await status()
    expect(s.replay.run_id).toBeTruthy()
    facts.clock = s.replay
  })

  for (let i = 1; i <= DAYS; i++) {
    await step(`replay day ${i}`, async () => {
      await staff.reload()
      const btn = staff.getByRole("button", {
        name: /^Chạy ngày .* qua XGBoost$/,
      })
      await expect(btn).toBeEnabled({ timeout: 60_000 })
      await btn.click()
      await expect(staff.getByText(/Đã xếp lịch chạy ngày/)).toBeVisible({
        timeout: 60_000,
      })
      const s = await until(
        `replay day ${i}`,
        status,
        (v) =>
          v.replay.days.length >= i &&
          !["queued", "running"].includes(v.replay.job),
        30 * 60_000,
        5000,
      )
      expect(s.replay.job).not.toBe("failed")
      facts[`day${i}`] = s.replay.days[i - 1]
      await staff.reload()
      await staff.waitForTimeout(1000)
      await shot(staff, `32-pipeline-after-day-${i}`)
    })
  }

  await step("flagged onboarded + alert case", async () => {
    const s = await status()
    facts.flaggedOnboarded = s.flagged_onboarded
    // Alerts are decided on Rửa tiền: the strongest cluster's first account opens its alert.
    await staff.goto("/network")
    await staff.waitForTimeout(2000)
    await shot(staff, "33-network")
    const top = staff.locator("tbody tr").first()
    if ((await top.count()) === 0) {
      facts.alertCase = "no cluster on Rửa tiền"
      return
    }
    await top.click()
    const alertLink = staff.locator('a[href*="/network/alerts/"]').first()
    await expect(alertLink).toBeVisible({ timeout: 10_000 })
    await alertLink.click()
    await staff.waitForURL(/\/dashboard\/alerts\//)
    await staff.waitForTimeout(2000)
    facts.alertUrl = staff.url()
    await shot(staff, "33-alert-case")
    const run = staff.getByRole("button", { name: "Chạy Trợ lý AI điều tra" })
    await run.click()
    await expect(
      staff.getByText("Đã gửi cảnh báo cho Trợ lý AI điều tra."),
    ).toBeVisible({ timeout: 30_000 })
    await staff.waitForTimeout(8000)
    await shot(staff, "34-alert-after-investigator")
  })

  await step("accounts page", async () => {
    await staff.goto("/accounts")
    await staff.waitForTimeout(2000)
    await shot(staff, "35-accounts")
  })
})

async function llmUsage(name: string) {
  const r = await api.get("/api/v1/traces", {
    params: { name, limit: "5", sort: "started_at", dir: "desc" },
  })
  expect(r.status(), await r.text()).toBe(200)
  const page = await r.json()
  const out = []
  for (const t of page.items.slice(0, 3)) {
    const d = await (await api.get(`/api/v1/traces/${t.trace_id}`)).json()
    const llm = d.spans.filter((s: any) => s.kind === "llm")
    out.push({
      trace_id: t.trace_id,
      subject: t.subject_id,
      trace_totals: {
        tokens_in: t.tokens_in,
        tokens_out: t.tokens_out,
        cost_usd: t.cost_usd,
        unpriced: t.unpriced,
        llm_ms: t.llm_ms,
      },
      llm_spans: llm.length,
      llm_span_tokens_in: llm.reduce((a: number, s: any) => a + s.tokens_in, 0),
      llm_span_tokens_out: llm.reduce(
        (a: number, s: any) => a + s.tokens_out,
        0,
      ),
      llm_span_cost: llm.reduce(
        (a: number, s: any) => a + (s.cost_usd ?? 0),
        0,
      ),
      models: [...new Set(llm.map((s: any) => s.model))],
    })
  }
  return { total: page.total, traces: out }
}

test("staff: overview and log", async () => {
  await step("LLM usage on traces (API)", async () => {
    facts.llmUsage = {
      onboarding: await llmUsage("onboarding.run"),
      explainer: await llmUsage("agent.explainer"),
      replayDay: await llmUsage("replay.day"),
      investigator: await llmUsage("investigator.run"),
    }
  })
  await step("overview", async () => {
    await staff.goto("/overview")
    await staff.waitForTimeout(2500)
    await shot(staff, "40-overview")
  })
  await step("log", async () => {
    await staff.goto("/log")
    await staff.waitForTimeout(2500)
    await shot(staff, "41-log")
  })
  await step("pipeline final", async () => {
    await staff.goto("/pipeline")
    await staff.waitForTimeout(2000)
    await shot(staff, "42-pipeline-final")
  })
})
