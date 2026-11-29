import { useSyncExternalStore } from "react"

import { chooseSample, type Sample } from "@/api/ekyc"
import { LoginService, UsersService } from "@/client"
import { TOKEN } from "@/lib/role"

/**
 * Demo only: the prepared applicants played one after another, each as a new applicant, so a
 * presenter shows every case without signing up or tapping. Each case still goes through the
 * real captures, checks, policy and review queue; the run only presses the buttons and waits.
 * Kept in sessionStorage, so a reload carries on where it was.
 */
export interface Autoplay {
  cases: Sample[]
  at: number // the case on screen
  paused: boolean
  done: boolean
  // Each case's login: its customer's screens can be opened again later (the recording
  // returns to the approved customer's bank after the AML replay).
  tokens: string[]
}

/** How long each picture stays up before the run presses its button, and how long an
 * outcome stays up before the next case: long enough to read, short enough for 3 minutes. */
export const HOLD_MS = 1200
export const OUTCOME_MS = 6000
/** The face video plays at this rate while the run is on (the frames sent are the same). */
export const AUTO_FPS = 20

const KEY = "demo-autoplay"
const listeners = new Set<() => void>()

function read(): Autoplay | null {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Autoplay | null
  } catch {
    return null
  }
}
let current = read()

function write(next: Autoplay | null) {
  current = next
  if (next) sessionStorage.setItem(KEY, JSON.stringify(next))
  else sessionStorage.removeItem(KEY)
  for (const l of listeners) l()
}

export function useAutoplay(): Autoplay | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => current,
  )
}

/** Whether the run presses the buttons right now. */
export const isRunning = (a: Autoplay | null) => !!a && !a.paused && !a.done

export const setPaused = (paused: boolean) =>
  current && write({ ...current, paused })
export const stopAutoplay = () => write(null)

export function startAutoplay(cases: Sample[]) {
  write({ cases, at: 0, paused: false, done: false, tokens: [] })
  return openCase(0)
}

/** The next case, or the end of the run after the last. */
export function nextCase() {
  if (!current) return
  if (current.at + 1 >= current.cases.length)
    return write({ ...current, done: true })
  write({ ...current, at: current.at + 1, paused: false })
  return openCase(current.at)
}

/** A new applicant for case `i` (synthetic email and name), logged in, with the case's sample
 * chosen; a full page load starts the wizard with nothing cached from the last applicant. */
async function openCase(i: number) {
  const n = Date.now().toString(36)
  const email = `demo-${n}@example.com`
  const password = crypto.randomUUID()
  await UsersService.registerUser({
    body: { email, password, full_name: `Khách hàng mẫu ${n.slice(-4)}` },
  })
  const token = await LoginService.loginAccessToken({
    body: { username: email, password },
  })
  localStorage.setItem(TOKEN, token.data.access_token)
  if (current) {
    const tokens = [...current.tokens]
    tokens[i] = token.data.access_token
    write({ ...current, tokens })
  }
  chooseSample(current?.cases[i].id ?? "")
  window.location.assign("/onboarding")
}
