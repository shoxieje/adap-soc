import { z } from "zod"

import { t } from "./i18n"

export const MAX_EMAIL_LENGTH = 255
export const MAX_LOCAL_LENGTH = 64

// Keep in sync with backend/app/core/email_validation.py
const TEST_DOMAINS = new Set(["example.com", "example.org", "example.net"])

const ALLOWED_TLDS = new Set([
  // Generic TLDs
  "com",
  "org",
  "net",
  "edu",
  "gov",
  "mil",
  "int",
  "info",
  "biz",
  "name",
  "pro",
  "io",
  "co",
  "ai",
  "app",
  "dev",
  "me",
  "tech",
  "cloud",
  "xyz",
  "online",
  "site",
  "store",
  "bank",
  "finance",
  "asia",
  "global",
  "email",
  "digital",
  "solutions",
  "agency",
  "studio",
  "work",
  "id",
  "tv",
  "cc",
  "gg",
  "sh",
  "so",
  "to",
  "fm",
  // Country-code TLDs
  "vn",
  "us",
  "uk",
  "au",
  "ca",
  "de",
  "fr",
  "jp",
  "kr",
  "sg",
  "cn",
  "hk",
  "tw",
  "th",
  "my",
  "ph",
  "nl",
  "ch",
  "se",
  "no",
  "fi",
  "dk",
  "it",
  "es",
  "pt",
  "pl",
  "be",
  "at",
  "ie",
  "nz",
  "in",
  "br",
  "mx",
  "eu",
])

const SECOND_LEVEL_COUNTRY_LABELS = new Set([
  "com",
  "co",
  "edu",
  "gov",
  "org",
  "net",
  "ac",
  "ne",
  "or",
])

const TYPO_DOMAINS = new Set([
  "g.com",
  "g.cam",
  "gamil.com",
  "gmial.com",
  "gmal.com",
  "gmali.com",
  "gmaill.com",
  "gnail.com",
  "gmail.co",
  "gmail.cm",
  "gmail.con",
  "gmail.om",
  "gmail.cmo",
  "gmail.vom",
  "gmail.vn",
  "googlemail.co",
  "yaho.com",
  "yahooo.com",
  "yhoo.com",
  "yahoo.con",
  "yahoo.co",
  "outlok.com",
  "outllok.com",
  "outlook.con",
  "hotmial.com",
  "hotmal.com",
  "hotmail.con",
  "iclod.com",
  "icoud.com",
  "icloud.con",
])

const DISPOSABLE_DOMAINS = new Set([
  "mailinator.com",
  "guerrillamail.com",
  "tempmail.com",
  "10minutemail.com",
  "yopmail.com",
  "trashmail.com",
  "fakeinbox.com",
  "sharklasers.com",
])

const LOCAL_RE = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$/
const DOMAIN_LABEL_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/

export type EmailErrorCode =
  | "invalid_format"
  | "too_long"
  | "typo_domain"
  | "disposable_domain"
  | "invalid_tld"
  | "invalid_domain"

function defaultMessages(): Record<EmailErrorCode, string> {
  return {
    invalid_format: t("validation.email.invalid_format"),
    too_long: t("validation.email.too_long"),
    typo_domain: t("validation.email.typo_domain"),
    disposable_domain: t("validation.email.disposable_domain"),
    invalid_tld: t("validation.email.invalid_tld"),
    invalid_domain: t("validation.email.invalid_domain"),
  }
}

function registrableLabel(labels: string[]): string {
  const tld = labels[labels.length - 1]
  const second = labels[labels.length - 2]
  if (
    labels.length >= 3 &&
    tld.length === 2 &&
    SECOND_LEVEL_COUNTRY_LABELS.has(second)
  ) {
    return labels[labels.length - 3]
  }
  return second
}

export function checkEmail(raw: string): EmailErrorCode | null {
  const value = raw.trim().toLowerCase()
  if (!value) return "invalid_format"
  if (value.length > MAX_EMAIL_LENGTH) return "too_long"

  const at = value.indexOf("@")
  if (at <= 0 || at !== value.lastIndexOf("@")) return "invalid_format"

  const local = value.slice(0, at)
  const domain = value.slice(at + 1)

  if (local.length > MAX_LOCAL_LENGTH) return "too_long"
  if (
    local.startsWith(".") ||
    local.endsWith(".") ||
    local.includes("..") ||
    !LOCAL_RE.test(local)
  ) {
    return "invalid_format"
  }

  const labels = domain.split(".")
  if (labels.length < 2 || labels.some((l) => !DOMAIN_LABEL_RE.test(l))) {
    return "invalid_format"
  }

  if (TEST_DOMAINS.has(domain)) return null
  if (TYPO_DOMAINS.has(domain)) return "typo_domain"
  if (DISPOSABLE_DOMAINS.has(domain)) return "disposable_domain"

  const tld = labels[labels.length - 1]
  if (!ALLOWED_TLDS.has(tld)) return "invalid_tld"
  if (registrableLabel(labels).length < 2) return "invalid_domain"

  return null
}

/** Syntax-only email schema for an existing account (login, recovery): the domain
 * rules apply when an address is assigned, not when its owner signs in. */
export function loginEmailSchema() {
  return z
    .string()
    .trim()
    .toLowerCase()
    .pipe(z.email({ message: defaultMessages().invalid_format }))
}

/** Strict email Zod schema: trims, lowercases, checks syntax, length, TLD and typo domains. */
export function emailSchema(
  messages: Partial<Record<EmailErrorCode, string>> = {},
) {
  return z
    .string()
    .trim()
    .toLowerCase()
    .superRefine((value, ctx) => {
      const err = checkEmail(value)
      if (err) {
        const text = { ...defaultMessages(), ...messages }
        ctx.addIssue({ code: "custom", message: text[err] })
      }
    })
}
