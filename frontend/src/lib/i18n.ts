import { useSyncExternalStore } from "react"

import { MESSAGES, type MessageKey } from "./i18n/messages"

export type Locale = "en" | "vi"
export type { MessageKey }

const STORAGE_KEY = "adap.locale"
const listeners = new Set<() => void>()

function readInitialLocale(): Locale {
  if (typeof window === "undefined") return "en"
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    if (saved === "vi" || saved === "en") return saved
  } catch {
    // Private browsing or unavailable storage: keep English default.
  }
  return "en"
}

let currentLocale: Locale = readInitialLocale()

function syncDocumentLang(locale: Locale) {
  if (typeof document !== "undefined") {
    document.documentElement.lang = locale
  }
}

syncDocumentLang(currentLocale)

export function getLocale(): Locale {
  return currentLocale
}

export function setLocale(next: Locale): void {
  if (next === currentLocale) return
  currentLocale = next
  syncDocumentLang(next)
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, next)
    } catch {
      // Ignore storage write errors.
    }
  }
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useLocale(): Locale {
  return useSyncExternalStore(subscribe, getLocale, () => "en")
}

export function intlLocale(locale: Locale = currentLocale): string {
  return locale === "vi" ? "vi-VN" : "en-US"
}

function interpolate(
  template: string,
  vars?: Record<string, string | number>,
): string {
  if (!vars) return template
  return template.replace(/\{(\w+)\}/g, (_, k: string) =>
    k in vars ? String(vars[k]) : `{${k}}`,
  )
}

/** Look up a shared message key in the active locale. */
export function t(
  key: MessageKey,
  vars?: Record<string, string | number>,
  locale: Locale = currentLocale,
): string {
  const pair = MESSAGES[key]
  const raw = locale === "vi" ? pair[1] : pair[0]
  return interpolate(raw, vars)
}

/** Inline localized string helper for page-specific copy (English default). */
export function tx(
  en: string,
  vi: string,
  locale: Locale = currentLocale,
): string {
  return locale === "vi" ? vi : en
}

/**
 * React hook that subscribes to locale changes and exposes `t`, `tx`,
 * `locale`, `setLocale`, and `intlLocale`.
 */
export function useI18n() {
  const locale = useLocale()
  return {
    locale,
    setLocale,
    intlLocale: intlLocale(locale),
    t: (key: MessageKey, vars?: Record<string, string | number>) =>
      t(key, vars, locale),
    tx: (en: string, vi: string) => tx(en, vi, locale),
  }
}

/**
 * Create a Record<K, string> whose values dynamically reflect the active locale
 * so existing dictionary imports (e.g., FLAG_LABEL[flag]) stay compatible.
 */
export function localizedRecord<K extends string>(
  entries: Record<K, readonly [en: string, vi: string]>,
): Record<K, string> {
  const target = {} as Record<K, string>
  return new Proxy(target, {
    get(_t, prop) {
      if (typeof prop !== "string") return undefined
      const pair = (entries as Record<string, readonly [string, string]>)[prop]
      if (!pair) return undefined
      return currentLocale === "vi" ? pair[1] : pair[0]
    },
    has(_t, prop) {
      return typeof prop === "string" && prop in entries
    },
    ownKeys() {
      return Object.keys(entries)
    },
    getOwnPropertyDescriptor(_t, prop) {
      if (typeof prop === "string" && prop in entries) {
        const pair = (entries as Record<string, readonly [string, string]>)[
          prop
        ]
        return {
          enumerable: true,
          configurable: true,
          value: currentLocale === "vi" ? pair[1] : pair[0],
        }
      }
      return undefined
    },
  })
}
