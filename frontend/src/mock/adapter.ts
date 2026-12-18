// The mock backend, plugged in under axios (VITE_MOCK_API=1). Every call the app makes, generated
// client or api/ekyc.ts, lands here instead of the network, so turning the flag off sends the
// same requests to the real API with no page changes.

import {
  type AxiosAdapter,
  AxiosError,
  AxiosHeaders,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios"
import type {
  AccountSummary,
  AmlAlert,
  AmlNetwork,
  Cluster,
  MyApplication,
  MyTransaction,
  QueueItem,
  ReviewCase,
  TraceDetail,
  TraceQuery,
  Transaction,
} from "@/api/types"
import type { PipelineStatus } from "@/client"
import { DEMO_FLASH } from "@/components/Onboarding/camera/liveness"
import { t, tx } from "@/lib/i18n"
import {
  mockAssistantContext,
  mockChatAnswer,
  mockChatFeedback,
} from "./assistant"
import {
  mockDeleteConversation,
  mockListConversations,
  mockReadConversation,
  mockRecordFeedback,
  mockRecordTurn,
  mockRenameConversation,
} from "./assistantHistory"
import {
  mockLawReader,
  mockRuleLegalRefs,
  mockRules,
  mockShapCodes,
} from "./references"
import { specimen } from "./specimen"
import { mockSystem } from "./system"
import {
  buildOverview,
  investigatorTrace,
  queryAiCalls,
  queryTraces,
  queryTraceUsers,
  replayDayTrace,
  summarizeTrace,
} from "./trace"
import {
  appFor,
  appTrace,
  captured,
  decideAlert,
  decideApp,
  evaluate,
  getImage,
  log,
  type MockAccount,
  type MockAlert,
  type MockApp,
  type MockState,
  type MockTxn,
  type MockUser,
  maskId,
  mutate,
  nextId,
  pushTxn,
  putImage,
  SAMPLES,
  settle,
  settleDue,
  startApp,
  submit,
  THRESHOLD,
  tick,
  world,
} from "./world"

type Req = {
  method: string
  path: string
  params: Record<string, string>
  query: Record<string, string>
  queryList: Record<string, string[]>
  body: unknown
  user: MockUser | null
}
type Handler = (req: Req) => unknown | Promise<unknown>

class HttpError extends Error {
  constructor(
    readonly status: number,
    readonly detail: unknown,
  ) {
    super(typeof detail === "string" ? detail : "error")
  }
}
const fail = (status: number, detail: unknown): never => {
  throw new HttpError(status, detail)
}

const iso = (t: number) => new Date(t).toISOString()
const needUser = (r: Req) => r.user ?? fail(401, "Not authenticated")
const needStaff = (r: Req) => {
  const u = needUser(r)
  if (u.role !== "reviewer") fail(403, "Not a staff account")
  return u
}

// ------------------------------------------------------------------ shapes

const publicUser = (u: MockUser) => ({ ...u, is_active: true })

function myApplication(a: MockApp | null): MyApplication | null {
  if (!a) return null
  return {
    id: a.id,
    status: a.status,
    captured: {
      front: !!a.images.front,
      back: !!a.images.back,
      selfie: !!a.images.selfie,
    },
    fields: a.fields,
    submitted_at: a.submitted_at ? iso(a.submitted_at) : null,
    message: a.message,
  }
}

const txn = (t: MockTxn): Transaction => ({ ...t, at: iso(t.at) })

function summary(s: MockState, a: MockAccount): AccountSummary {
  return {
    id: a.id,
    number: a.number,
    holder: a.holder,
    balance: a.balance,
    status: a.status,
    opened_at: iso(a.opened_at),
    max_score: a.max_score,
    open_alerts: s.alerts.filter(
      (x) => x.account === a.id && x.status === "open",
    ).length,
    txn_count: s.txns.filter((x) => x.from === a.id || x.to === a.id).length,
  }
}

function reviewCase(s: MockState, a: MockApp): ReviewCase {
  const u = s.users.find((x) => x.id === a.user_id)
  if (!a.decision) fail(404, "Not submitted")
  return {
    id: a.id,
    applicant: {
      id: a.user_id,
      full_name: u?.full_name ?? "",
      email: u?.email ?? "",
      masked_id: maskId(a.id_number),
    },
    status: a.status,
    opened_at: iso(a.submitted_at ?? a.opened_at),
    images: [
      {
        label: t("api.card_front"),
        src:
          getImage(a.images.front) ??
          specimen(`${a.id}-f`, "front", a.fields ?? []),
      },
      {
        label: t("api.card_back"),
        src:
          getImage(a.images.back) ??
          specimen(`${a.id}-b`, "back", a.fields ?? []),
      },
      {
        label: t("api.face_photo"),
        src: getImage(a.images.selfie) ?? specimen(`${a.id}-s`, "selfie", []),
      },
    ],
    fields: a.fields ?? [],
    results: a.results,
    decision: {
      ...(a.decision as NonNullable<MockApp["decision"]>),
      trace_id: `tr-${a.id}`,
    },
    explanation: a.explanation,
    trace: appTrace(a),
    reviewer_decision: a.reviewer,
  }
}

/** The second step of the money: what the alert's payees paid on, up to six hours after it. */
function onward(s: MockState, a: MockAlert) {
  const paid = new Set(
    s.txns
      .filter((x) => a.txns.includes(x.id) && x.from === a.account && x.to)
      .map((x) => x.to),
  )
  return s.txns.filter(
    (x) => paid.has(x.from) && x.at >= a.from && x.at <= a.to + 6 * 3_600_000,
  )
}

function amlAlert(s: MockState, a: MockAlert): AmlAlert {
  const acc = s.accounts.find((x) => x.id === a.account) as MockAccount
  return {
    id: a.id,
    account: summary(s, acc),
    score: a.score,
    threshold: THRESHOLD,
    opened_at: iso(a.opened_at),
    window: { from: iso(a.from), to: iso(a.to) },
    rules: a.rules.map((rule) => ({
      ...rule,
      legal_refs: mockRuleLegalRefs(rule.code),
    })),
    shap: a.shap.map((item) => ({
      ...item,
      code: mockShapCodes[item.feature] ?? null,
    })),
    transactions: s.txns.filter((x) => a.txns.includes(x.id)).map(txn),
    onward: onward(s, a).map(txn),
    note: a.note,
    trace_id: `tr-day-${iso(a.opened_at).slice(0, 10)}`,
    trace: investigatorTrace(
      a.id,
      a.score,
      THRESHOLD,
      a.rules.map((r) => r.label),
      a.txns.length,
    ),
    status: a.status,
    decision: a.decision ? { ...a.decision, at: iso(a.decision.at) } : null,
  }
}

/** The open alerts as clusters, grouped as `app/aml_network.py` groups them. */
const HUB = 10

function network(s: MockState): AmlNetwork {
  const open = s.alerts.filter((a) => a.status === "open")
  const mine = new Set(open.map((a) => a.account))
  const parent = new Map([...mine].map((id) => [id, id]))
  const find = (id: string): string => {
    let x = id
    while (parent.get(x) !== x) x = parent.get(x) as string
    return x
  }
  const union = (x: string, y: string) => {
    const [a, b] = [find(x), find(y)].sort()
    parent.set(b, a)
  }
  const txnsOf = (a: MockAlert) => s.txns.filter((t) => a.txns.includes(t.id))
  const touches = new Map<string, Set<string>>()
  for (const a of open)
    for (const t of txnsOf(a))
      for (const other of [t.from, t.to]) {
        if (!other || other === a.account) continue
        if (mine.has(other)) union(a.account, other)
        else
          touches.set(other, (touches.get(other) ?? new Set()).add(a.account))
      }
  // A counterparty more than HUB alert accounts touch joins nobody (see the Python).
  for (const members of touches.values())
    if (members.size <= HUB) {
      const [first, ...rest] = members
      for (const other of rest) union(first, other)
    }
  const groups = new Map<string, MockAlert[]>()
  for (const a of open)
    groups.set(find(a.account), [...(groups.get(find(a.account)) ?? []), a])
  const holder = (id: string) =>
    s.accounts.find((x) => x.id === id)?.holder ?? id
  const clusters: Cluster[] = [...groups].map(([root, members]) => {
    members.sort((a, b) => b.score - a.score)
    const accounts = new Set(members.map((a) => a.account))
    const edges = new Map<string, Cluster["edges"][number]>()
    for (const t of new Set(members.flatMap(txnsOf))) {
      if (!t.from || !t.to) continue
      const k = `${t.from}|${t.to}`
      const e = edges.get(k) ?? {
        source: t.from,
        target: t.to,
        amount_usd: 0,
        count: 0,
      }
      e.amount_usd += t.amount
      e.count += 1
      edges.set(k, e)
    }
    const ids = new Set([
      ...accounts,
      ...[...edges.values()].flatMap((e) => [e.source, e.target]),
    ])
    const reasons = new Map<
      string,
      { code: string; label: string; count: number }
    >()
    for (const a of members)
      for (const r of a.rules) {
        const x = reasons.get(r.code) ?? {
          code: r.code,
          label: r.label,
          count: 0,
        }
        x.count += 1
        reasons.set(r.code, x)
      }
    return {
      id: root,
      score: members[0].score,
      amount_usd: [...edges.values()].reduce((n, e) => n + e.amount_usd, 0),
      currency: "VND",
      alerts: members.map((a) => ({
        case_id: a.id,
        account_id: a.account,
        score: a.score,
        threshold: THRESHOLD,
        opened_at: iso(a.opened_at),
        trace_id: `tr-day-${iso(a.opened_at).slice(0, 10)}`,
      })),
      nodes: [...ids].sort().map((id) => ({
        id,
        holder: holder(id),
        role: accounts.has(id) ? ("alert" as const) : ("counterparty" as const),
        score: members.find((a) => a.account === id)?.score ?? null,
      })),
      edges: [...edges.values()],
      reasons: [...reasons.values()].sort((a, b) => b.count - a.count),
    }
  })
  clusters.sort(
    (a, b) =>
      (b.score ?? 0) - (a.score ?? 0) || b.alerts.length - a.alerts.length,
  )
  return { alerts: open.length, clusters }
}

/** The four IBM AML file days the pipeline page lays the replay out on. */
const REPLAY_FILE_DAYS = [
  "2022-09-07",
  "2022-09-08",
  "2022-09-09",
  "2022-09-10",
]

/** The pipeline page's figures, read off the mock world: the world's last four calendar days
 * stand in for the four replay days (anything older counts on day 1), so the page's counts are
 * the same people, accounts, transactions and alerts every other page shows. */
function pipelineStatus(s: MockState): PipelineStatus {
  const count = (status: MockApp["status"]) =>
    s.apps.filter((a) => a.status === status).length
  // As on the real API, a case the policy sends to a reviewer stays "in review" once decided.
  const reviewed = s.apps.filter(
    (a) =>
      a.status === "in_review" ||
      a.status === "rejected" ||
      (a.status === "verified" && a.reviewer),
  ).length
  const onboarded = s.accounts.filter((a) => a.user_id)
  const day = (t: number) => new Date(t).toLocaleDateString("sv-SE")
  const last = new Date(s.clock)
  const dates = REPLAY_FILE_DAYS.map((_, i) =>
    day(new Date(last).setDate(last.getDate() - 3 + i)),
  )
  const slot = (t: number) => Math.max(dates.indexOf(day(t)), 0)
  const txns = [0, 0, 0, 0]
  const alerts = [0, 0, 0, 0]
  for (const t of s.txns) txns[slot(t.at)] += 1
  for (const a of s.alerts) alerts[slot(a.opened_at)] += 1
  const currencies = new Set(s.txns.map((t) => t.currency ?? "VND"))
  const flagged = onboarded.flatMap((acc) => {
    const mine = s.alerts.filter((x) => x.account === acc.id)
    if (mine.length === 0) return []
    const u = s.users.find((x) => x.id === acc.user_id)
    const open = mine.filter((x) => x.status === "open")
    return [
      {
        account_id: acc.id,
        holder: acc.holder,
        email: u?.email ?? null,
        status: acc.status,
        max_score: Math.max(...mine.map((x) => x.score)),
        open_alerts: open.length,
        case_ids: [...open, ...mine.filter((x) => x.status !== "open")].map(
          (x) => x.id,
        ),
      },
    ]
  })
  flagged.sort((a, b) => b.max_score - a.max_score)
  return {
    onboarding: {
      total: s.apps.length,
      submitted: count("checking"),
      approved: s.apps.filter((a) => a.status === "verified" && !a.reviewer)
        .length,
      in_review: reviewed,
      retake: 0,
      open_cases: count("in_review"),
      decided_cases: s.apps.filter((a) => a.reviewer).length,
      cohort_available: 0,
      checks_jobs_active: count("checking"),
    },
    bank: {
      total_accounts: s.accounts.length,
      onboarded_accounts: onboarded.length,
      background_accounts: s.accounts.length - onboarded.length,
      spare_slots: 0,
      transactions_count: s.txns.length,
      ingest_job: null,
      latest_ingest: {
        run_id: "mock",
        status: "done",
        stage: "done",
        source_name: "mock",
        raw_rows: s.txns.length,
        ingested_rows: s.txns.length,
        tail_dropped: 0,
        total_accounts: s.accounts.length,
        onboarded_bound: onboarded.length,
        background_accounts: s.accounts.length - onboarded.length,
        spare_slots: 0,
        currencies: currencies.size,
        fx_version: "fx_v1",
        fx_base: "USD",
        day_stats: dates.map((d, i) => ({
          day: d,
          rows: txns[i],
          part: i < 2 ? "validation" : "test",
        })),
        duration_ms: null,
        error: null,
        started_at: iso(s.clock),
        finished_at: iso(s.clock),
      },
    },
    replay: {
      run_id: "mock",
      business_date: dates[3],
      next_business_date: null,
      next_kind: null,
      job: null,
      days: REPLAY_FILE_DAYS.map((d, i) => ({
        day: d,
        business_date: dates[i],
        kind: i < 2 ? ("validation" as const) : ("test" as const),
        alerts: alerts[i],
        check_error_alerts: 0,
        txn_count: txns[i],
        score_psi: null,
        drift_flagged: false,
      })),
    },
    flagged_onboarded: flagged,
    // The mock has no exchange-rate table: the page leaves the rates out.
    fx: {
      version: "fx_v1",
      base: "USD",
      currency_count: currencies.size,
      rates: [],
    },
  }
}

/** A photo from the camera, shrunk so the reviewer's tab (another tab, same storage) can show it. */
async function thumbnail(blob: Blob): Promise<string | null> {
  try {
    const bmp = await createImageBitmap(blob)
    const scale = Math.min(1, 720 / Math.max(bmp.width, bmp.height))
    const c = document.createElement("canvas")
    c.width = Math.round(bmp.width * scale)
    c.height = Math.round(bmp.height * scale)
    c.getContext("2d")?.drawImage(bmp, 0, 0, c.width, c.height)
    return c.toDataURL("image/jpeg", 0.72)
  } catch {
    return null
  }
}

const formFile = (body: unknown, name: string) =>
  body instanceof FormData ? (body.get(name) as Blob | null) : null

function allTraces(s: MockState): TraceDetail[] {
  const apps: TraceDetail[] = s.apps
    .filter((a) => a.submitted_at !== null && a.decision !== null)
    .map((a) => {
      const spans = appTrace(a)
      const u = s.users.find((x) => x.id === a.user_id)
      return {
        trace: {
          trace_id: `tr-${a.id}`,
          name: "onboarding.run",
          subject_id: a.id,
          user_id: a.user_id,
          user_name: u?.full_name ?? null,
          started_at: iso(a.submitted_at as number),
          outcome: a.decision?.outcome ?? null,
          ...summarizeTrace(spans),
        },
        spans,
      }
    })
  const byDay = new Map<string, MockAlert[]>()
  for (const a of s.alerts) {
    const day = iso(a.opened_at).slice(0, 10)
    const list = byDay.get(day) ?? []
    list.push(a)
    byDay.set(day, list)
  }
  const days: TraceDetail[] = [...byDay].map(([day, list]) => {
    const ordered = [...list].sort((a, b) => a.opened_at - b.opened_at)
    const spans = replayDayTrace(
      day,
      ordered.map((a) => ({
        id: a.id,
        score: a.score,
        threshold: THRESHOLD,
        rules: a.rules.map((r) => r.label),
        txns: a.txns.length,
      })),
    )
    return {
      trace: {
        trace_id: `tr-day-${day}`,
        name: "replay.day",
        subject_id: day,
        user_id: null,
        user_name: null,
        started_at: iso(ordered[0].opened_at),
        outcome: null,
        ...summarizeTrace(spans),
      },
      spans,
    }
  })
  return [...apps, ...days]
}

// ------------------------------------------------------------------ routes

const routes: [string, string, Handler][] = [
  // auth (generated client)
  [
    "POST",
    "/api/v1/login/access-token",
    ({ body }) => {
      const form =
        body instanceof URLSearchParams
          ? body
          : new URLSearchParams(String(body))
      const email = (form.get("username") ?? "").trim().toLowerCase()
      const u =
        world().users.find((x) => x.email === email) ??
        fail(400, "Incorrect email or password")
      return { access_token: `mock:${u.id}`, token_type: "bearer" }
    },
  ],
  ["POST", "/api/v1/login/test-token", (r) => publicUser(needUser(r))],
  ["GET", "/api/v1/users/me", (r) => publicUser(needUser(r))],
  [
    "PATCH",
    "/api/v1/users/me",
    (r) =>
      mutate((s) => {
        const body = (r.body ?? {}) as Record<string, unknown>
        const forbidden = Object.keys(body).filter((k) => k !== "full_name")
        if (forbidden.length > 0)
          fail(422, "Only full_name can be updated on /users/me")
        const u = s.users.find((x) => x.id === needUser(r).id) as MockUser
        if (typeof body.full_name === "string") {
          u.full_name = body.full_name
        }
        return publicUser(u)
      }),
  ],
  [
    "PATCH",
    "/api/v1/users/me/password",
    () => ({ message: "Password updated successfully" }),
  ],
  [
    "POST",
    "/api/v1/users/signup",
    ({ body }) =>
      mutate((s) => {
        const b = body as { email: string; full_name?: string }
        const email = b.email.trim().toLowerCase()
        if (s.users.some((x) => x.email === email))
          fail(400, "The user with this email already exists in the system")
        const u: MockUser = {
          id: nextId(s, "u-", 3),
          email,
          full_name: b.full_name ?? "",
          role: "applicant",
          created_at: iso(tick(s)),
        }
        s.users.push(u)
        log(
          s,
          "applicant",
          tx(
            `${u.full_name || email} created an account and accepted the terms.`,
            `${u.full_name || email} tạo tài khoản và đồng ý điều khoản.`,
          ),
        )
        return publicUser(u)
      }),
  ],
  [
    "GET",
    "/api/v1/users/",
    (r) => {
      needStaff(r)
      const data = world().users.map(publicUser)
      return { data, count: data.length }
    },
  ],

  // captures (generated client)
  [
    "POST",
    "/api/v1/captures/card/:side",
    async (r) => {
      const u = needUser(r)
      const img = formFile(r.body, "image")
      const thumb = img ? await thumbnail(img) : null
      return mutate((s) => {
        const app = appFor(s, u.id)
        const a = app && app.status === "collecting" ? app : startApp(s, u)
        const key = `${a.id}-${r.params.side}`
        if (thumb) putImage(key, thumb)
        a.images[r.params.side as "front" | "back"] = key
        captured(s, a)
        return { capture_id: `cap-${key}`, kind: `card_${r.params.side}` }
      })
    },
  ],
  [
    "POST",
    "/api/v1/captures/liveness/sessions",
    (r) =>
      mutate((s) => {
        const u = needUser(r)
        const nonce = crypto.randomUUID()
        s.sessions[nonce] = u.id
        const pool = ["turn_left", "turn_right", "look_up"]
        const challenge = pool
          .sort(() => Math.random() - 0.5)
          .map((action) => ({ action, gap_ms: 400 }))
        return { nonce, challenge, flash: DEMO_FLASH, cap_ms: 20_000 }
      }),
  ],
  [
    "POST",
    "/api/v1/captures/liveness/sessions/:nonce",
    async (r) => {
      const u = needUser(r)
      const still = formFile(r.body, "still")
      const thumb = still ? await thumbnail(still) : null
      return mutate((s) => {
        if (s.sessions[r.params.nonce] !== u.id)
          fail(400, { code: "LIVENESS_SESSION_INVALID" })
        delete s.sessions[r.params.nonce]
        const a = appFor(s, u.id) ?? startApp(s, u)
        const key = `${a.id}-selfie`
        if (thumb) putImage(key, thumb)
        a.images.selfie = key
        return { capture_id: `cap-${key}`, kind: "liveness" }
      })
    },
  ],

  // the applicant (api/ekyc.ts)
  [
    "GET",
    "/api/v1/onboarding/me",
    (r) => myApplication(appFor(world(), needUser(r).id)),
  ],
  [
    "PATCH",
    "/api/v1/onboarding/me/fields",
    (r) =>
      mutate((s) => {
        const a = appFor(s, needUser(r).id) ?? fail(404, "No application")
        const edits = (r.body as { fields: { key: string; value: string }[] })
          .fields
        for (const e of edits) {
          const f = a.fields?.find((x) => x.key === e.key)
          if (f) f.value = e.value.trim()
        }
        return myApplication(a)
      }),
  ],
  [
    "POST",
    "/api/v1/onboarding/me/submit",
    (r) =>
      mutate((s) => {
        const a = appFor(s, needUser(r).id) ?? fail(404, "No application")
        if (a.status !== "collecting") return myApplication(a)
        if (!a.images.front || !a.images.back || !a.images.selfie)
          fail(409, "Captures missing")
        submit(s, a)
        return myApplication(a)
      }),
  ],
  // prepared applicants for a demo: the same checks, no camera
  [
    "GET",
    "/api/v1/demo/samples",
    (r) => {
      needUser(r)
      return SAMPLES.map(({ id, label, hint }) => ({ id, label, hint }))
    },
  ],
  [
    "POST",
    "/api/v1/demo/samples/:id",
    (r) =>
      mutate((s) => {
        const u = needUser(r)
        const sample =
          SAMPLES.find((x) => x.id === r.params.id) ??
          fail(404, "No such sample")
        const open = appFor(s, u.id)
        const a = open && open.status === "collecting" ? open : startApp(s, u)
        // The card fields come from the captures, so name the images first, then draw them.
        for (const kind of ["front", "back", "selfie"] as const)
          a.images[kind] = `${a.id}-${kind}`
        captured(s, a)
        for (const kind of ["front", "back", "selfie"] as const) {
          const url = specimen(`${a.id}-${kind}`, kind, a.fields ?? [])
          if (url) putImage(`${a.id}-${kind}`, url)
        }
        submit(s, a, sample)
        return myApplication(a)
      }),
  ],
  [
    "POST",
    "/api/v1/onboarding/me/restart",
    (r) =>
      mutate((s) => {
        const a = startApp(s, needUser(r))
        return myApplication(a)
      }),
  ],
  [
    "GET",
    "/api/v1/me/account",
    (r) => {
      const s = world()
      const a = s.accounts.find((x) => x.user_id === needUser(r).id)
      return a
        ? {
            id: a.id,
            number: a.number,
            holder: a.holder,
            balance: a.balance,
            status: a.status,
            opened_at: iso(a.opened_at),
          }
        : null
    },
  ],
  [
    "GET",
    "/api/v1/me/transactions",
    (r) => {
      const s = world()
      const a = s.accounts.find((x) => x.user_id === needUser(r).id)
      if (!a) return []
      return s.txns
        .filter((x) => x.from === a.id || x.to === a.id)
        .reverse()
        .slice(0, 100)
        .map((x): MyTransaction => {
          const inbound = x.to === a.id
          const other = s.accounts.find(
            (o) => o.id === (inbound ? x.from : x.to),
          )
          return {
            ...txn(x),
            direction: inbound ? "in" : "out",
            counterparty:
              other?.holder ??
              (inbound
                ? tx("Deposit from external bank", "Nạp từ ngân hàng khác")
                : tx("Transfer to external bank", "Chuyển ra ngân hàng khác")),
          }
        })
    },
  ],
  [
    "GET",
    "/api/v1/me/payees",
    (r) => {
      const a = world().accounts.find(
        (x) => x.number === r.query.number?.replace(/\s/g, ""),
      )
      return a ? { number: a.number, holder: a.holder } : null
    },
  ],
  [
    "POST",
    "/api/v1/me/transfers",
    (r) =>
      mutate((s) => {
        const me =
          s.accounts.find((x) => x.user_id === needUser(r).id) ??
          fail(404, "No account")
        if (me.status === "locked") fail(403, { code: "ACCOUNT_LOCKED" })
        const b = r.body as { to: string; amount: number; note: string }
        const to =
          s.accounts.find((x) => x.number === b.to.replace(/\s/g, "")) ??
          fail(404, { code: "PAYEE_NOT_FOUND" })
        if (to.id === me.id) fail(400, { code: "SELF_TRANSFER" })
        if (
          !Number.isSafeInteger(b.amount) ||
          b.amount <= 0 ||
          b.amount > 999_999_999_999_999
        )
          fail(422, { code: "INVALID_AMOUNT" })
        if (b.amount > me.balance) fail(400, { code: "INSUFFICIENT_FUNDS" })
        const t = pushTxn(s, {
          at: tick(s),
          from: me.id,
          to: to.id,
          amount: b.amount,
          channel: "transfer",
          note: (b.note ?? "").trim().slice(0, 80),
        })
        evaluate(s, t.at - 60 * 60_000, t.at + 1, me.id)
        return { ...txn(t), direction: "out", counterparty: to.holder }
      }),
  ],

  // staff
  [
    "GET",
    "/api/v1/review/queue",
    (r) => {
      needStaff(r)
      const s = world()
      const kyc: QueueItem[] = s.apps
        .filter((a) => a.decision && (a.status === "in_review" || a.reviewer))
        .map((a) => {
          const u = s.users.find((x) => x.id === a.user_id)
          return {
            kind: "kyc",
            id: a.id,
            title: u?.full_name ?? a.id,
            subtitle: a.decision?.label ?? t("api.onboarding"),
            outcome: a.decision?.outcome ?? null,
            decided_by: a.reviewer ? "reviewer" : "policy",
            reasons: a.decision?.flags.length ?? 0,
            checks: {
              passed: a.results.filter((c) => c.status === "pass").length,
              total: a.results.length,
            },
            score: null,
            threshold: null,
            opened_at: iso(a.submitted_at ?? a.opened_at),
            status: a.status === "in_review" ? "open" : "decided",
          }
        })
      const aml: QueueItem[] = s.alerts.map((a) => {
        const acc = s.accounts.find((x) => x.id === a.account)
        return {
          kind: "aml",
          id: a.id,
          title: acc?.holder ?? a.account,
          subtitle: t("api.aml_alert"),
          outcome: null,
          decided_by: null,
          reasons: 0,
          checks: null,
          score: a.score,
          threshold: null,
          opened_at: iso(a.opened_at),
          status: a.status,
        }
      })
      return [...kyc, ...aml].sort((a, b) =>
        b.opened_at.localeCompare(a.opened_at),
      )
    },
  ],
  [
    "GET",
    "/api/v1/review/cases/:id",
    (r) => {
      needStaff(r)
      const s = world()
      return reviewCase(
        s,
        s.apps.find((a) => a.id === r.params.id) ?? fail(404, "Case not found"),
      )
    },
  ],
  [
    "POST",
    "/api/v1/review/cases/:id/decision",
    (r) =>
      mutate((s) => {
        const u = needStaff(r)
        const a =
          s.apps.find((x) => x.id === r.params.id) ??
          fail(404, "Case not found")
        if (a.status !== "in_review") fail(409, "Already decided")
        const b = r.body as {
          action: "approve" | "reject" | "request_documents"
          reason: string | null
        }
        decideApp(s, a, b.action, b.reason, u.full_name)
        return reviewCase(s, a)
      }),
  ],
  [
    "GET",
    "/api/v1/aml/alerts/:id",
    (r) => {
      needStaff(r)
      const s = world()
      return amlAlert(
        s,
        s.alerts.find((a) => a.id === r.params.id) ??
          fail(404, "Alert not found"),
      )
    },
  ],
  [
    "POST",
    "/api/v1/aml/alerts/:id/decision",
    (r) =>
      mutate((s) => {
        const u = needStaff(r)
        const a =
          s.alerts.find((x) => x.id === r.params.id) ??
          fail(404, "Alert not found")
        if (a.status !== "open") fail(409, "Already decided")
        const b = r.body as {
          action: "dismiss" | "watch" | "lock"
          note: string | null
        }
        decideAlert(s, a, b.action, b.note, u.full_name)
        return amlAlert(s, a)
      }),
  ],
  [
    "GET",
    "/api/v1/aml/network",
    (r) => {
      needStaff(r)
      return network(world())
    },
  ],
  [
    "GET",
    "/api/v1/aml/accounts/names",
    (r) => {
      needStaff(r)
      return Object.fromEntries(
        world().accounts.map((a) => [
          a.id,
          { holder: a.holder, number: a.number },
        ]),
      )
    },
  ],
  [
    "GET",
    "/api/v1/aml/accounts",
    (r) => {
      needStaff(r)
      const s = world()
      const q = (r.query.q ?? "").toLowerCase().trim()
      const st = r.query.status ?? "all"
      let items = s.accounts.map((a) => summary(s, a))
      if (q)
        items = items.filter(
          (a) =>
            a.holder.toLowerCase().includes(q) ||
            a.number.includes(q.replace(/\s/g, "")),
        )
      if (st === "active" || st === "locked")
        items = items.filter((a) => a.status === st)
      if (st === "alert") items = items.filter((a) => a.open_alerts > 0)
      const key = (r.query.sort ?? "max_score") as keyof AccountSummary
      const dir = r.query.dir === "asc" ? 1 : -1
      items.sort((a, b) => {
        const x = a[key] ?? -1
        const y = b[key] ?? -1
        return (x > y ? 1 : x < y ? -1 : 0) * dir
      })
      const total = items.length
      const offset = Number(r.query.offset ?? 0)
      const limit = Number(r.query.limit ?? 50)
      return { items: items.slice(offset, offset + limit), total }
    },
  ],
  [
    "GET",
    "/api/v1/aml/accounts/:id",
    (r) => {
      needStaff(r)
      const s = world()
      const a =
        s.accounts.find((x) => x.id === r.params.id) ??
        fail(404, "Account not found")
      return {
        account: summary(s, a),
        transactions: s.txns
          .filter((x) => x.from === a.id || x.to === a.id)
          .reverse()
          .slice(0, 60)
          .map(txn),
        alerts: s.alerts.filter((x) => x.account === a.id).map((x) => x.id),
      }
    },
  ],
  [
    "POST",
    "/api/v1/aml/accounts/:id/unlock",
    (r) =>
      mutate((s) => {
        needStaff(r)
        const a =
          s.accounts.find((x) => x.id === r.params.id) ??
          fail(404, "Account not found")
        a.status = "active"
        log(
          s,
          "reviewer",
          tx(`Unlocked account ${a.number}.`, `Mở khoá tài khoản ${a.number}.`),
          {
            kind: "account",
            id: a.id,
          },
        )
        return summary(s, a)
      }),
  ],
  [
    "GET",
    "/api/v1/aml/transactions",
    (r) => {
      needStaff(r)
      const s = world()
      const inAlert = new Map<string, string>()
      for (const a of s.alerts) for (const t of a.txns) inAlert.set(t, a.id)
      const q = (r.query.q ?? "").toLowerCase().trim()
      const holder = (id: string | null) =>
        (id
          ? (s.accounts.find((a) => a.id === id)?.holder ?? "")
          : tx("external bank", "ngân hàng khác")
        ).toLowerCase()
      let items = s.txns.map((t) => ({
        ...txn(t),
        alert: inAlert.get(t.id) ?? null,
      }))
      if (r.query.flagged === "true") items = items.filter((t) => t.alert)
      if (r.query.channel)
        items = items.filter((t) => t.channel === r.query.channel)
      if (r.query.min)
        items = items.filter((t) => t.amount >= Number(r.query.min))
      if (r.query.account)
        items = items.filter(
          (t) => t.from === r.query.account || t.to === r.query.account,
        )
      if (q)
        items = items.filter(
          (t) =>
            t.id.toLowerCase().includes(q) ||
            t.note.toLowerCase().includes(q) ||
            holder(t.from).includes(q) ||
            holder(t.to).includes(q),
        )
      const dir = r.query.dir === "asc" ? 1 : -1
      items.sort(
        (a, b) =>
          (r.query.sort === "amount"
            ? a.amount - b.amount
            : a.at.localeCompare(b.at)) * dir,
      )
      const total = items.length
      return { items: items.slice(0, Number(r.query.limit ?? 200)), total }
    },
  ],
  [
    "GET",
    "/api/v1/audit/log",
    (r) => {
      needStaff(r)
      const q = (r.query.q ?? "").toLowerCase()
      return world()
        .log.filter(
          (l) =>
            (!r.query.actor || l.actor === r.query.actor) &&
            (!q || l.text.toLowerCase().includes(q)),
        )
        .slice(-400)
        .reverse()
        .map((l) => ({ ...l, at: iso(l.at) }))
    },
  ],
  [
    "GET",
    "/api/v1/traces",
    (r) => {
      needStaff(r)
      return queryTraces(allTraces(world()), {
        q: r.query.q,
        name: r.queryList.name ?? r.queryList["name[]"],
        outcome: r.queryList.outcome ?? r.queryList["outcome[]"],
        user_id: r.query.user_id,
        sort: r.query.sort as TraceQuery["sort"],
        dir: r.query.dir as TraceQuery["dir"],
        offset: r.query.offset ? Number(r.query.offset) : undefined,
        limit: r.query.limit ? Number(r.query.limit) : undefined,
      })
    },
  ],
  [
    "GET",
    "/api/v1/traces/:id",
    (r) => {
      needStaff(r)
      return (
        allTraces(world()).find((t) => t.trace.trace_id === r.params.id) ??
        fail(404, "Trace not found")
      )
    },
  ],
  [
    "GET",
    "/api/v1/trace-users",
    (r) => {
      needStaff(r)
      return queryTraceUsers(allTraces(world()), {
        q: r.query.q,
        sort: r.query.sort as "cost_usd" | "traces" | "last_at" | undefined,
        dir: r.query.dir as "asc" | "desc" | undefined,
        offset: r.query.offset ? Number(r.query.offset) : undefined,
        limit: r.query.limit ? Number(r.query.limit) : undefined,
      })
    },
  ],
  [
    "GET",
    "/api/v1/ai-calls",
    (r) => {
      needStaff(r)
      const list = (k: string) => r.queryList[k] ?? r.queryList[`${k}[]`]
      return queryAiCalls(allTraces(world()), {
        q: r.query.q,
        prompt_id: list("prompt_id"),
        outcome: list("outcome"),
        model: list("model"),
        offset: r.query.offset ? Number(r.query.offset) : undefined,
        limit: r.query.limit ? Number(r.query.limit) : undefined,
      })
    },
  ],
  [
    "GET",
    "/api/v1/metrics/overview",
    (r) => {
      needStaff(r)
      return buildOverview(allTraces(world()), {
        from: r.query.from,
        to: r.query.to,
      })
    },
  ],
  [
    "GET",
    "/api/v1/system",
    (r) => {
      needStaff(r)
      return mockSystem()
    },
  ],
  [
    "GET",
    "/api/v1/admin/pipeline",
    (r) => {
      needStaff(r)
      return pipelineStatus(world())
    },
  ],
  ["GET", "/api/v1/utils/health-check/", () => true],
  [
    "GET",
    "/api/v1/aml/model",
    () => ({
      name: "AML-1",
      version: "r02",
      threshold: THRESHOLD,
      pr_auc: 0.517,
      recall: 0.542,
      false_alarm_rate: 0.001,
    }),
  ],
  [
    "GET",
    "/api/v1/aml-rules",
    (r) => {
      needStaff(r)
      return mockRules()
    },
  ],
  [
    "GET",
    "/api/v1/laws/:doc_id",
    (r) => {
      needStaff(r)
      return (
        mockLawReader(r.params.doc_id) ??
        fail(
          404,
          tx("Legal document not found.", "Không tìm thấy văn bản pháp luật."),
        )
      )
    },
  ],
  [
    "GET",
    "/api/v1/assistant/context",
    (r) => {
      needStaff(r)
      return mockAssistantContext(
        world().alerts.map((a) => iso(a.opened_at).slice(0, 10)),
        mockRules().rules.length,
      )
    },
  ],
  [
    "POST",
    "/api/v1/chat",
    async (r) => {
      const user = needStaff(r)
      const body = r.body as { session_id?: string; query?: string } | null
      const sessionId = body?.session_id?.trim()
      const query = body?.query?.trim()
      if (!sessionId || !query) {
        return fail(422, "session_id and query are required")
      }
      await new Promise((resolve) => setTimeout(resolve, 650))
      const req = { session_id: sessionId, query }
      const answer = mockChatAnswer(req)
      mockRecordTurn(user.id, req, answer)
      return answer
    },
  ],
  [
    "POST",
    "/api/v1/feedback",
    (r) => {
      needStaff(r)
      const body = r.body as {
        message_id?: string
        rating?: "up" | "down"
        comment?: string | null
      } | null
      const messageId = body?.message_id?.trim()
      const rating = body?.rating
      if (!messageId || (rating !== "up" && rating !== "down")) {
        return fail(422, "message_id and rating ('up' | 'down') are required")
      }
      const req = {
        message_id: messageId,
        rating,
        comment: body?.comment ?? null,
      }
      mockRecordFeedback(needStaff(r).id, req)
      return mockChatFeedback(req)
    },
  ],
  [
    "GET",
    "/api/v1/assistant/conversations",
    (r) => mockListConversations(needStaff(r).id),
  ],
  [
    "GET",
    "/api/v1/assistant/conversations/:id",
    (r) =>
      mockReadConversation(needStaff(r).id, r.params.id) ??
      fail(404, { code: "CONVERSATION_NOT_FOUND" }),
  ],
  [
    "PATCH",
    "/api/v1/assistant/conversations/:id",
    (r) => {
      const title = String((r.body as { title?: unknown } | null)?.title ?? "")
      if (!title.trim()) return fail(422, { code: "INVALID_TITLE" })
      return (
        mockRenameConversation(needStaff(r).id, r.params.id, title) ??
        fail(404, { code: "CONVERSATION_NOT_FOUND" })
      )
    },
  ],
  [
    "DELETE",
    "/api/v1/assistant/conversations/:id",
    (r) =>
      mockDeleteConversation(needStaff(r).id, r.params.id)
        ? { id: r.params.id }
        : fail(404, { code: "CONVERSATION_NOT_FOUND" }),
  ],
]

const compiled = routes.map(([method, pattern, handler]) => {
  const keys: string[] = []
  const re = new RegExp(
    `^${pattern.replace(/:(\w+)/g, (_, k) => {
      keys.push(k)
      return "([^/]+)"
    })}/?$`,
  )
  return { method, re, keys, handler }
})

function currentUser(config: InternalAxiosRequestConfig) {
  const h = AxiosHeaders.from(config.headers)
  const token = String(h.get("Authorization") ?? "").replace(/^Bearer /, "")
  return token.startsWith("mock:")
    ? (world().users.find((u) => `mock:${u.id}` === token) ?? null)
    : null
}

export const mockAdapter: AxiosAdapter = async (config) => {
  const url = new URL(config.url ?? "", "http://mock")
  const method = (config.method ?? "get").toUpperCase()
  const query: Record<string, string> = {}
  const queryList: Record<string, string[]> = {}
  for (const [k, v] of url.searchParams.entries()) {
    if (v === "") continue
    query[k] = v
    const list = queryList[k] ?? []
    list.push(v)
    queryList[k] = list
  }
  for (const [k, v] of Object.entries(config.params ?? {})) {
    if (v === undefined || v === null || v === "") continue
    const arr = (Array.isArray(v) ? v : [v])
      .filter((x) => x !== undefined && x !== null && x !== "")
      .map(String)
    if (arr.length === 0) continue
    query[k] = arr[arr.length - 1]
    queryList[k] = arr
  }
  let body = config.data
  if (typeof body === "string") {
    try {
      body = JSON.parse(body)
    } catch {
      // form-encoded: leave as text
    }
  }
  // localStorage "mock-latency" (ms) slows every answer, to look at loading states.
  const slow = Number(localStorage.getItem("mock-latency")) || 0
  await new Promise((r) => setTimeout(r, slow || 120 + Math.random() * 180))
  if (settleDue(world())) mutate(settle)
  const respond = (status: number, data: unknown): AxiosResponse => ({
    data,
    status,
    statusText: String(status),
    headers: {},
    config,
  })
  for (const route of compiled) {
    if (route.method !== method) continue
    const m = url.pathname.match(route.re)
    if (!m) continue
    const params = Object.fromEntries(
      route.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])]),
    )
    try {
      const data = await route.handler({
        method,
        path: url.pathname,
        params,
        query,
        queryList,
        body,
        user: currentUser(config),
      })
      return respond(200, data ?? null)
    } catch (err) {
      if (!(err instanceof HttpError)) throw err
      const res = respond(err.status, { detail: err.detail })
      throw new AxiosError(
        `Request failed with status code ${err.status}`,
        String(err.status),
        config,
        null,
        res,
      )
    }
  }
  const res = respond(404, {
    detail: `Mock: no route for ${method} ${url.pathname}`,
  })
  throw new AxiosError("Not found", "404", config, null, res)
}
