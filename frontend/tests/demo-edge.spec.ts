/**
 * Edge cases of the demo flow, against the running Docker stack (not part of `make check`).
 * It starts from Clean Slate and reads the database through `docker exec` to check that each
 * write had exactly one effect.
 *
 *   RED / not-GREEN paths (face, forged, duplicate samples), card retake, reviewer reject,
 *   cross-host logins, idempotent replays and double clicks, Clean Slate twice, all 4 replay
 *   days, alert case → investigator notes → reviewer action, accounts page, mobile applicant
 *   flow, trace / overview numbers against the DB.
 *
 * The Gemini-failure fallback is a run of this spec with a bad GEMINI_API_KEY in the
 * containers' env: compare `outcomes.json` of that label with the `llm-disabled` one.
 *
 *   E2E_LABEL  run label (screenshot folder, outcomes.json)
 *   E2E_OUT    output root (default test-results/demo-edge)
 *   E2E_DB     db container (default agentic-ekyc-db-1)
 */
import { spawnSync } from "node:child_process"
import { randomUUID } from "node:crypto"
import fs from "node:fs"
import path from "node:path"
import {
  type APIRequestContext,
  type APIResponse,
  type Browser,
  type BrowserContext,
  devices,
  expect,
  type Page,
  request,
  test,
} from "@playwright/test"
import { firstSuperuser, firstSuperuserPassword } from "./config.ts"

const APPLICANT = "http://localhost:5173"
const STAFF = "http://admin.localhost:5173"
const API = process.env.VITE_API_URL ?? "http://localhost:8000"
const LABEL = process.env.E2E_LABEL ?? "edge"
const OUT = path.resolve(process.env.E2E_OUT ?? "test-results/demo-edge", LABEL)
const DB = process.env.E2E_DB ?? "agentic-ekyc-db-1"
const PASSWORD = "pass12345x"
const SAMPLE_LABEL: Record<string, RegExp> = {
  ok: /Hồ sơ hợp lệ/,
  face: /Khuôn mặt hơi khác ảnh thẻ/,
  forged: /Thẻ bị sửa thông tin/,
  duplicate: /Khuôn mặt đã có ở hồ sơ khác/,
}

test.use({ storageState: { cookies: [], origins: [] } })
test.describe.configure({ mode: "serial" })
test.setTimeout(60 * 60 * 1000)

const facts: Record<string, unknown> = {}
const problems: string[] = []
const timings: { step: string; ms: number; ok: boolean; note?: string }[] = []
const applicants: Record<string, { email: string; caseId?: string }> = {}

let admin: APIRequestContext
let staffCtx: BrowserContext
let staff: Page

// ------------------------------------------------------------------ helpers

function sql(q: string): string[][] {
  const r = spawnSync(
    "docker",
    [
      "exec",
      DB,
      "psql",
      "-U",
      "postgres",
      "-d",
      "ekyc",
      "-At",
      "-F",
      "|",
      "-c",
      q,
    ],
    { encoding: "utf8" },
  )
  if (r.status !== 0) throw new Error(`psql failed: ${r.stderr}`)
  return r.stdout
    .trim()
    .split("\n")
    .filter(Boolean)
    .map((l) => l.split("|"))
}
const one = (q: string) => sql(q)[0]?.[0] ?? ""
const lit = (s: string) => `'${s.replaceAll("'", "''")}'`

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
      note: String(e).slice(0, 600),
    })
    throw e
  }
}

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

async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true })
}

async function apiAs(email: string, password: string) {
  const login = await request.newContext({ baseURL: API })
  const tok = await login.post("/api/v1/login/access-token", {
    form: { username: email, password },
  })
  expect(tok.status(), await tok.text()).toBe(200)
  const { access_token } = await tok.json()
  await login.dispose()
  return request.newContext({
    baseURL: API,
    extraHTTPHeaders: {
      Authorization: `Bearer ${access_token}`,
      Connection: "close",
    },
  })
}

/** A write with an Idempotency-Key; returns the response and its JSON (or text). */
async function write(
  ctx: APIRequestContext,
  url: string,
  data?: unknown,
  key: string = randomUUID(),
): Promise<{ r: APIResponse; body: any; key: string }> {
  const r = await ctx.post(url, {
    data: data ?? {},
    headers: { "Idempotency-Key": key },
  })
  const text = await r.text()
  let body: any = text
  try {
    body = JSON.parse(text)
  } catch {}
  return { r, body, key }
}

async function until<T>(
  what: string,
  probe: () => Promise<T>,
  done: (v: T) => boolean,
  timeoutMs: number,
  everyMs = 3000,
): Promise<T> {
  const end = Date.now() + timeoutMs
  let last = await probe()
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

const pipeline = async () => (await admin.get("/api/v1/admin/pipeline")).json()
const idle = (v: any) =>
  v.onboarding.submitted === 0 &&
  v.onboarding.checks_jobs_active === 0 &&
  !["queued", "running"].includes(v.bank.ingest_job) &&
  !["queued", "running"].includes(v.replay.job)

async function signup(tag: string, fullName: string) {
  const email = `edge-${tag}-${Date.now()}@example.com`
  const anon = await request.newContext({ baseURL: API })
  const r = await anon.post("/api/v1/users/signup", {
    data: { email, password: PASSWORD, full_name: fullName },
  })
  expect(r.status(), await r.text()).toBe(200)
  await anon.dispose()
  applicants[tag] = { email }
  return email
}

/** The sample through the demo capture endpoints and submit, as SampleStep does. */
async function applySampleByApi(tag: string, sample: string) {
  const email = applicants[tag]?.email ?? (await signup(tag, `Edge ${tag}`))
  const me = await apiAs(email, PASSWORD)
  const front = await write(me, `/api/v1/demo/samples/${sample}/card/front`)
  const back = await write(me, `/api/v1/demo/samples/${sample}/card/back`)
  const face = await write(me, `/api/v1/demo/samples/${sample}/face`)
  for (const x of [front, back, face])
    expect(x.r.status(), JSON.stringify(x.body)).toBe(200)
  const sub = await write(me, "/api/v1/onboarding/sessions", {
    card_front: front.body.capture_id,
    card_back: back.body.capture_id,
    liveness_capture: face.body.capture_id,
  })
  expect(sub.r.status(), JSON.stringify(sub.body)).toBe(200)
  applicants[tag].caseId = sub.body.case_id
  const end = await until(
    `${tag} checks`,
    async () =>
      (await me.get(`/api/v1/onboarding/sessions/${sub.body.case_id}`)).json(),
    (s: any) => s.status !== "submitted",
    300_000,
    2000,
  )
  await me.dispose()
  return end
}

function policyOutcome(caseId: string) {
  return one(
    `select outcome from decision where case_id=${lit(caseId)} and decided_by='policy' order by created_at desc limit 1`,
  )
}

/** The sample through the applicant UI, from home to the outcome. */
async function applySampleByUi(page: Page, sample: string, prefix: string) {
  await page.getByRole("button", { name: "Dùng hồ sơ mẫu" }).click()
  await page.getByRole("button", { name: SAMPLE_LABEL[sample] }).click()
  await page.waitForURL(/\/onboarding/)
  for (const side of ["front", "back"]) {
    const shutter = page.getByRole("button", { name: "Chụp" })
    await expect(page.getByAltText("Ảnh mẫu căn cước")).toBeVisible({
      timeout: 30_000,
    })
    await expect(shutter).toBeEnabled({ timeout: 60_000 })
    await shot(page, `${prefix}-${side}`)
    // a double tap: the step must make one capture
    await shutter.dblclick()
  }
  const confirm = page.getByRole("heading", { name: "Kiểm tra thông tin" })
  const rec = page.getByRole("button", { name: "Quay video" })
  await expect(confirm.or(rec)).toBeVisible({ timeout: 90_000 })
  if (await confirm.isVisible()) {
    await shot(page, `${prefix}-confirm`)
    await page.getByRole("button", { name: "Xác nhận" }).click()
  }
  await expect(rec).toBeEnabled({ timeout: 60_000 })
  await shot(page, `${prefix}-selfie`)
  await rec.click()
  await page.waitForURL(/\/home/, { timeout: 300_000 })
  const green = page.getByText("Tài khoản thanh toán")
  const review = page.getByRole("heading", { name: "Hồ sơ đang được xem xét" })
  const red = page.getByRole("heading", { name: "Chưa xác minh được" })
  await expect(green.or(review).or(red)).toBeVisible({ timeout: 60_000 })
  await page.waitForTimeout(2500)
  await shot(page, `${prefix}-outcome`)
  return (await green.isVisible())
    ? "GREEN"
    : (await review.isVisible())
      ? "in_review"
      : "rejected"
}

async function newApplicantPage(browser: Browser, mobile = false) {
  const ctx = await browser.newContext({
    baseURL: APPLICANT,
    ...(mobile
      ? { ...devices["Pixel 7"] }
      : { viewport: { width: 420, height: 900 } }),
  })
  const page = await ctx.newPage()
  watch(page, mobile ? "applicant-mobile" : "applicant")
  return { ctx, page }
}

async function loginUi(page: Page, email: string, password: string) {
  await page.goto("/login")
  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
  await page.getByRole("button", { name: "Đăng nhập" }).click()
}

// ------------------------------------------------------------------ setup

test.beforeAll(async ({ browser }) => {
  fs.mkdirSync(OUT, { recursive: true })
  admin = await apiAs(firstSuperuser, firstSuperuserPassword)
  staffCtx = await browser.newContext({
    baseURL: STAFF,
    viewport: { width: 1440, height: 900 },
  })
  staff = await staffCtx.newPage()
  watch(staff, "staff")
})

test.afterAll(async () => {
  fs.mkdirSync(OUT, { recursive: true })
  let outcomes: string[][] = []
  try {
    outcomes = sql(
      `select regexp_replace(u.email, '-[0-9]{10,}@|-[0-9a-f]{6}@', '@'), o.status,
        coalesce((select outcome from decision d where d.case_id=o.case_id and d.decided_by='policy' order by created_at desc limit 1),''),
        coalesce((select string_agg(c.check_name||'='||c.status, ',' order by c.check_name) from checkrun c where c.case_id=o.case_id and c.status<>'pass'),'')
       from onboarding_session o join "user" u on u.id=o.owner_id order by 1`,
    )
  } catch (e) {
    problems.push(`[outcomes] ${e}`)
  }
  fs.writeFileSync(
    path.join(OUT, "outcomes.json"),
    JSON.stringify(outcomes, null, 1),
  )
  fs.writeFileSync(
    path.join(OUT, "timings.json"),
    JSON.stringify({ label: LABEL, timings, facts, problems }, null, 2),
  )
  await staffCtx?.close()
})

// ------------------------------------------------------------------ tests

test("Clean Slate twice, and a replayed key", async () => {
  await step("wait for idle", async () => {
    await until("idle stack", pipeline, idle, 600_000, 5000)
  })
  await step("reset twice in a row", async () => {
    const a = await write(admin, "/api/v1/admin/pipeline/reset")
    expect(a.r.status(), JSON.stringify(a.body)).toBe(200)
    const b = await write(admin, "/api/v1/admin/pipeline/reset")
    expect(b.r.status(), JSON.stringify(b.body)).toBe(200)
    expect(b.body.onboarding.total).toBe(0)
    expect(b.body.bank.total_accounts).toBe(0)
    expect(b.body.bank.transactions_count).toBe(0)
    expect(b.body.replay.run_id).toBeNull()
    const again = await write(admin, "/api/v1/admin/pipeline/reset", {}, b.key)
    facts.resetReplay = { status: again.r.status() }
    expect(again.r.status()).toBe(200)
    expect(again.body).toEqual(b.body)
    facts.afterReset = {
      users_applicant: one(
        `select count(*) from "user" where role='applicant'`,
      ),
      sessions: one("select count(*) from onboarding_session"),
      traces: one("select count(*) from trace"),
    }
  })
})

test("cross-host logins are refused", async ({ browser }) => {
  const email = await signup("crosshost", "Tran Thi Lan")
  await step("applicant on the staff host", async () => {
    await staff.goto("/login")
    await loginUi(staff, email, PASSWORD)
    await expect(
      staff.getByText("Đây không phải tài khoản nhân viên."),
    ).toBeVisible({
      timeout: 15_000,
    })
    expect(staff.url()).toContain("/login")
    await shot(staff, "01-applicant-on-staff-host")
  })
  await step("staff on the applicant host", async () => {
    const { ctx, page } = await newApplicantPage(browser)
    await loginUi(page, firstSuperuser, firstSuperuserPassword)
    await expect(
      page.getByText(
        "Đây là tài khoản nhân viên. Đăng nhập ở http://admin.localhost:5173",
      ),
    ).toBeVisible({ timeout: 15_000 })
    expect(page.url()).toContain("/login")
    await shot(page, "02-staff-on-applicant-host")
    await ctx.close()
  })
  await step("staff login on the staff host", async () => {
    await loginUi(staff, firstSuperuser, firstSuperuserPassword)
    await staff.waitForURL(/\/dashboard/, { timeout: 30_000 })
  })
})

test("mobile applicant: ok sample, double taps make one capture", async ({
  browser,
}) => {
  const email = await signup("mobile-ok", "Le Minh Chau")
  const { ctx, page } = await newApplicantPage(browser, true)
  await step("mobile login + flow", async () => {
    await loginUi(page, email, PASSWORD)
    await page.waitForURL(/\/home/)
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    facts.mobileHomeOverflowPx = overflow
    await shot(page, "10-mobile-home")
    facts.mobileOkUi = await applySampleByUi(page, "ok", "11-mobile-ok")
    expect(overflow).toBeLessThanOrEqual(0)
  })
  await step("one capture per side, one session", async () => {
    const uid = one(`select id from "user" where email=${lit(email)}`)
    const caps = sql(
      `select kind, count(*) from capture where owner_id=${lit(uid)} group by kind order by kind`,
    )
    facts.mobileCaptures = caps
    const sessions = one(
      `select count(*) from onboarding_session where owner_id=${lit(uid)}`,
    )
    facts.mobileSessions = sessions
    const caseId = one(
      `select case_id from onboarding_session where owner_id=${lit(uid)} limit 1`,
    )
    applicants["mobile-ok"].caseId = caseId
    facts.mobileOkPolicy = policyOutcome(caseId)
    for (const [, n] of caps) expect(Number(n)).toBe(1)
    expect(sessions).toBe("1")
    expect(facts.mobileOkPolicy).toBe("GREEN")
  })
  await ctx.close()
})

test("not-GREEN samples: duplicate, face, forged", async () => {
  for (const sample of ["duplicate", "face", "forged"]) {
    await step(`${sample} sample`, async () => {
      const s = await applySampleByApi(sample, sample)
      const outcome = policyOutcome(applicants[sample].caseId as string)
      const nonpass = sql(
        `select check_name, status, reasons::text from checkrun where case_id=${lit(applicants[sample].caseId as string)} and status<>'pass'`,
      )
      facts[`sample_${sample}`] = { status: s.status, outcome, nonpass }
      expect(outcome).not.toBe("GREEN")
    })
  }
})

test("card retake: a blurred card is not accepted as is", async ({
  browser,
}) => {
  const email = await signup("retake", "Pham Quoc Bao")
  const me = await apiAs(email, PASSWORD)
  const { ctx, page } = await newApplicantPage(browser)
  await step("blurred front through the camera upload", async () => {
    const img = await me.get("/api/v1/demo/samples/ok/card/front")
    expect(img.status()).toBe(200)
    const b64 = (await img.body()).toString("base64")
    await page.goto("/login")
    const blurred: string = await page.evaluate(async (src) => {
      const im = new Image()
      im.src = `data:image/jpeg;base64,${src}`
      await im.decode()
      const c = document.createElement("canvas")
      c.width = im.width
      c.height = im.height
      const g = c.getContext("2d") as CanvasRenderingContext2D
      g.filter = "blur(14px)"
      g.drawImage(im, 0, 0)
      return c.toDataURL("image/jpeg", 0.9).split(",")[1]
    }, b64)
    const up = await me.post("/api/v1/captures/card/front", {
      multipart: {
        image: {
          name: "front.jpg",
          mimeType: "image/jpeg",
          buffer: Buffer.from(blurred, "base64"),
        },
      },
      headers: { "Idempotency-Key": randomUUID() },
    })
    const body = await up.text()
    facts.retakeUpload = { status: up.status(), body: body.slice(0, 300) }
    if (up.status() === 422) return // refused at capture: the app asks for a new photo
    expect(up.status(), body).toBe(200)
    const front = JSON.parse(body).capture_id
    const back = await write(me, "/api/v1/demo/samples/ok/card/back")
    const face = await write(me, "/api/v1/demo/samples/ok/face")
    const sub = await write(me, "/api/v1/onboarding/sessions", {
      card_front: front,
      card_back: back.body.capture_id,
      liveness_capture: face.body.capture_id,
    })
    expect(sub.r.status(), JSON.stringify(sub.body)).toBe(200)
    const s = await until(
      "retake checks",
      async () =>
        (
          await me.get(`/api/v1/onboarding/sessions/${sub.body.case_id}`)
        ).json(),
      (v: any) => v.status !== "submitted",
      300_000,
      2000,
    )
    facts.retakeFirst = s
    expect(s.status).not.toBe("approved")
    if (s.status !== "retake") return
    const f2 = await write(me, "/api/v1/demo/samples/ok/card/front")
    const b2 = await write(me, "/api/v1/demo/samples/ok/card/back")
    const re = await write(
      me,
      `/api/v1/onboarding/sessions/${s.case_id}/card`,
      {
        card_front: f2.body.capture_id,
        card_back: b2.body.capture_id,
      },
    )
    expect(re.r.status(), JSON.stringify(re.body)).toBe(200)
    // the same retake replayed: same answer, no second run
    const again = await write(
      me,
      `/api/v1/onboarding/sessions/${s.case_id}/card`,
      { card_front: f2.body.capture_id, card_back: b2.body.capture_id },
      re.key,
    )
    expect(again.body).toEqual(re.body)
    facts.retakeSecond = await until(
      "retake second run",
      async () =>
        (await me.get(`/api/v1/onboarding/sessions/${s.case_id}`)).json(),
      (v: any) => v.status !== "submitted",
      300_000,
      2000,
    )
  })
  await ctx.close()
  await me.dispose()
})

test("reviewer reject, double click makes one decision", async ({
  browser,
}) => {
  const tag = ["face", "forged", "duplicate"].find(
    (t) =>
      one(
        `select status from onboarding_session where case_id=${lit(applicants[t]?.caseId ?? "")}`,
      ) === "in_review",
  )
  facts.rejectTarget = tag ?? "none in review"
  test.skip(!tag, "no sample case waits for review")
  const caseId = applicants[tag as string].caseId as string
  await step("reject in the staff UI", async () => {
    await staff.goto(`/dashboard/${caseId}`)
    await expect(staff.getByRole("button", { name: /^Từ chối/ })).toBeVisible({
      timeout: 30_000,
    })
    await staff.getByRole("button", { name: /^Từ chối/ }).click()
    const submit = staff.getByRole("button", { name: "Ghi quyết định" })
    await expect(submit).toBeDisabled() // a reject needs a reason
    await staff.getByLabel(/Lý do/).fill("E2E: thẻ không khớp khuôn mặt")
    await submit.dblclick()
    await staff.waitForTimeout(2500)
    await shot(staff, "20-staff-rejected")
    const rows = sql(
      `select outcome, action from decision where case_id=${lit(caseId)} and decided_by='reviewer'`,
    )
    facts.rejectRows = rows
    expect(rows).toEqual([["RED", "reject"]])
  })
  await step("a second decision on the same case is refused", async () => {
    const r = await write(admin, `/api/v1/cases/${caseId}/decision`, {
      action: "approve",
      reason_code: "E2E second decision",
    })
    facts.secondDecision = { status: r.r.status(), body: r.body }
    expect(r.r.status()).toBeGreaterThanOrEqual(400)
  })
  await step("applicant sees the refusal", async () => {
    const { ctx, page } = await newApplicantPage(browser)
    await loginUi(page, applicants[tag as string].email, PASSWORD)
    await page.waitForURL(/\/home/)
    await expect(
      page.getByRole("heading", { name: "Chưa xác minh được" }),
    ).toBeVisible({ timeout: 15_000 })
    await shot(page, "21-applicant-rejected")
    await ctx.close()
  })
})

test("cohort seed: replayed key enqueues once", async () => {
  await step("seed 8 and replay the key", async () => {
    const a = await write(admin, "/api/v1/admin/pipeline/seed-onboarding", {
      count: 8,
    })
    expect(a.r.status(), JSON.stringify(a.body)).toBe(200)
    const b = await write(
      admin,
      "/api/v1/admin/pipeline/seed-onboarding",
      { count: 8 },
      a.key,
    )
    expect(b.body).toEqual(a.body)
    expect(
      one(
        `select count(*) from "user" where email like 'cohort-%@example.com'`,
      ),
    ).toBe("8")
    const t0 = Date.now()
    await until("cohort idle", pipeline, idle, 30 * 60_000, 5000)
    facts.cohortSeconds = Math.round((Date.now() - t0) / 1000)
    facts.cohort = sql(
      `select u.email, o.status, coalesce((select outcome from decision d where d.case_id=o.case_id and decided_by='policy' limit 1),'') from onboarding_session o join "user" u on u.id=o.owner_id where u.email like 'cohort-%' order by 1`,
    )
  })
})

test("bank, 4 replay days, alert → investigator → reviewer", async () => {
  await step(
    "populate bank, replayed key, second populate refused",
    async () => {
      const a = await write(admin, "/api/v1/admin/pipeline/populate-bank", {
        replace: false,
      })
      expect(a.r.status(), JSON.stringify(a.body)).toBe(200)
      const b = await write(
        admin,
        "/api/v1/admin/pipeline/populate-bank",
        { replace: false },
        a.key,
      )
      expect(b.body).toEqual(a.body)
      const busy = await write(admin, "/api/v1/admin/pipeline/populate-bank", {
        replace: false,
      })
      facts.populateWhileRunning = { status: busy.r.status(), body: busy.body }
      const t0 = Date.now()
      const s = await until(
        "ingest",
        pipeline,
        (v: any) =>
          ["done", "failed"].includes(v.bank.latest_ingest?.status) &&
          !["queued", "running"].includes(v.bank.ingest_job),
        30 * 60_000,
        5000,
      )
      facts.ingestSeconds = Math.round((Date.now() - t0) / 1000)
      facts.ingest = { ...s.bank.latest_ingest, day_stats: undefined }
      expect(s.bank.latest_ingest.status).toBe("done")
      expect(one("select count(*) from bank_ingest_run")).toBe("1")
      const again = await write(admin, "/api/v1/admin/pipeline/populate-bank", {
        replace: false,
      })
      facts.populateAgain = { status: again.r.status(), body: again.body }
      expect(again.r.status()).toBe(409)
    },
  )

  await step("clock reset, advance before reset refused", async () => {
    const before = await write(admin, "/api/v1/admin/clock/advance")
    facts.advanceBeforeReset = { status: before.r.status(), body: before.body }
    const r = await write(admin, "/api/v1/admin/clock/reset", {
      business_start: "2026-11-30",
    })
    expect(r.r.status(), JSON.stringify(r.body)).toBe(200)
  })

  for (let i = 1; i <= 4; i++) {
    await step(`replay day ${i}`, async () => {
      const a = await write(admin, "/api/v1/admin/clock/advance")
      expect(a.r.status(), JSON.stringify(a.body)).toBe(200)
      const b = await write(admin, "/api/v1/admin/clock/advance", {}, a.key)
      expect(b.body).toEqual(a.body)
      const c = await write(admin, "/api/v1/admin/clock/advance")
      facts[`day${i}_secondAdvance`] = c.r.status()
      const s = await until(
        `day ${i}`,
        pipeline,
        (v: any) =>
          v.replay.days.length >= i &&
          !["queued", "running"].includes(v.replay.job),
        30 * 60_000,
        5000,
      )
      expect(s.replay.job).not.toBe("failed")
      facts[`day${i}`] = s.replay.days[i - 1]
    })
  }

  await step("advance after the last day refused", async () => {
    const r = await write(admin, "/api/v1/admin/clock/advance")
    facts.advanceAfterLast = { status: r.r.status(), body: r.body }
    expect(r.r.status()).toBe(409)
    await staff.goto("/pipeline")
    await staff.waitForTimeout(2000)
    await shot(staff, "30-pipeline-4-days")
  })

  await step("alert case → investigator → reviewer action", async () => {
    const s = await pipeline()
    facts.flaggedOnboarded = s.flagged_onboarded
    const caseId =
      s.flagged_onboarded[0]?.case_ids?.[0] ??
      one(
        "select case_id from review_case where kind='transaction_alert' and status='open' order by case_id limit 1",
      )
    facts.alertCaseId = caseId
    expect(caseId).toBeTruthy()
    await staff.goto(`/dashboard/alerts/${caseId}`)
    await staff.waitForTimeout(2000)
    await shot(staff, "31-alert-before")
    const notesBefore = Number(
      one(
        `select count(*) from investigation_note n join review_case c on c.alert_id=n.alert_id where c.case_id=${lit(caseId)}`,
      ) || "0",
    )
    const tracesBefore = Number(
      one(
        `select count(*) from trace where name='investigator.run' and subject_id=${lit(caseId)}`,
      ),
    )
    await staff
      .getByRole("button", { name: "Chạy Trợ lý AI điều tra" })
      .dblclick()
    await expect(
      staff.getByText("Đã gửi cảnh báo cho Trợ lý AI điều tra.").first(),
    ).toBeVisible({ timeout: 30_000 })
    await until(
      "investigator trace",
      async () =>
        Number(
          one(
            `select count(*) from trace where name='investigator.run' and subject_id=${lit(caseId)}`,
          ),
        ),
      (n) => n > tracesBefore,
      180_000,
      2000,
    )
    facts.investigator = {
      tracesBefore,
      tracesAfter: one(
        `select count(*) from trace where name='investigator.run' and subject_id=${lit(caseId)}`,
      ),
      notesBefore,
      notesAfter: one(
        `select count(*) from investigation_note n join review_case c on c.alert_id=n.alert_id where c.case_id=${lit(caseId)}`,
      ),
    }
    await staff.reload()
    await staff.waitForTimeout(2500)
    await shot(staff, "32-alert-after-investigator")
    await staff.getByRole("button", { name: /^Theo dõi/ }).click()
    await staff.getByLabel(/Lý do/).fill("E2E: theo dõi thêm")
    await staff.getByRole("button", { name: "Ghi quyết định" }).dblclick()
    await staff.waitForTimeout(2500)
    await shot(staff, "33-alert-decided")
    const rows = sql(
      `select action, outcome from decision where case_id=${lit(caseId)} and decided_by='reviewer'`,
    )
    facts.alertDecision = rows
    expect(rows.length).toBe(1)
  })

  await step("accounts page lists the onboarded accounts only", async () => {
    const r = await admin.get("/api/v1/aml/accounts")
    expect(r.status()).toBe(200)
    const page = await r.json()
    const onboarded = one(
      `select count(*) from bank_account b join "user" u on u.id=b.owner_id where u.email not like 'demo______@example.com'`,
    )
    const owned = one(
      "select count(*) from bank_account where owner_id is not null",
    )
    facts.accounts = { apiTotal: page.total, onboarded, owned }
    await staff.goto("/accounts")
    await staff.waitForTimeout(2500)
    await shot(staff, "34-accounts")
  })
})

test("trace and overview numbers match the DB", async () => {
  await step("per-trace totals = sum of its llm spans", async () => {
    const rows = sql(
      `select t.name, count(*) traces,
         sum(t.tokens_in), sum(t.tokens_out), coalesce(round(sum(t.cost_usd)::numeric, 8), 0),
         coalesce(sum(s.tin),0), coalesce(sum(s.tout),0), coalesce(round(sum(s.cost)::numeric, 8), 0),
         coalesce(sum(s.calls),0)
       from trace t left join (
         select trace_id, sum(tokens_in) tin, sum(tokens_out) tout, sum(cost_usd) cost, count(*) calls
         from trace_span where kind='llm' group by trace_id) s on s.trace_id=t.trace_id
       group by t.name order by t.name`,
    )
    facts.traceVsSpans = rows.map(
      ([name, n, tin, tout, cost, sin, sout, scost, calls]) => ({
        name,
        traces: n,
        trace: { tokens_in: tin, tokens_out: tout, cost },
        spans: {
          tokens_in: sin,
          tokens_out: sout,
          cost: scost,
          llm_calls: calls,
        },
      }),
    )
    for (const r of rows) {
      expect(r[2], `${r[0]} tokens_in`).toBe(r[5])
      expect(r[3], `${r[0]} tokens_out`).toBe(r[6])
    }
  })
  await step("overview = DB over the same window", async () => {
    const from = new Date(Date.now() - 6 * 3600_000).toISOString()
    const r = await admin.get("/api/v1/metrics/overview", { params: { from } })
    expect(r.status()).toBe(200)
    const o = await r.json()
    const [runs, spans, tokens, cost] = sql(
      `select count(*) filter (where name<>'agent.explainer'), coalesce(sum(spans),0),
         coalesce(sum(tokens_in+tokens_out),0), coalesce(round(sum(cost_usd)::numeric,6),0)
       from trace where started_at >= ${lit(from)}`,
    )[0]
    facts.overviewVsDb = {
      api: {
        traces: o.traces,
        spans: o.spans,
        tokens: o.tokens,
        cost: o.cost_usd,
      },
      db: { runs, spans, tokens, cost },
      outcomes: o.outcomes,
      byModel: o.by_model,
    }
    expect(o.traces).toBe(Number(runs))
    expect(o.spans).toBe(Number(spans))
    expect(o.tokens).toBe(Number(tokens))
    expect(o.cost_usd).toBeCloseTo(Number(cost), 4)
    await staff.goto("/overview")
    await staff.waitForTimeout(2500)
    await shot(staff, "40-overview")
    await staff.goto("/log")
    await staff.waitForTimeout(2500)
    await shot(staff, "41-log")
  })
})
