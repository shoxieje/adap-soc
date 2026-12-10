export const MIN_ACCOUNT_DIGITS = 10
export const MAX_ACCOUNT_DIGITS = 20
export const MAX_ACCOUNT_INPUT_LENGTH = 24
// 15 digits is strictly below Number.MAX_SAFE_INTEGER (9,007,199,254,740,991),
// preventing floating-point rounding when pasting huge amounts.
export const MAX_AMOUNT_DIGITS = 15
export const MAX_TRANSFER_AMOUNT = 999_999_999_999_999
export const MAX_NOTE_LENGTH = 80
export const PAYEE_DEBOUNCE_MS = 350

export interface ParsedAmount {
  value: number
  digits: string
  overflow: boolean
}

export function normalizeAccountDigits(raw: string): string {
  return raw.replace(/\D/g, "").slice(0, MAX_ACCOUNT_DIGITS)
}

export function isSelfAccount(toDigits: string, fromAccount: string): boolean {
  const fromDigits = fromAccount.replace(/\D/g, "")
  return toDigits.length > 0 && toDigits === fromDigits
}

export function parseTransferAmount(raw: string): ParsedAmount {
  const digits = raw.replace(/\D/g, "").replace(/^0+/, "")
  if (!digits) {
    return { value: 0, digits: "", overflow: false }
  }
  if (
    digits.length > MAX_AMOUNT_DIGITS ||
    BigInt(digits) > BigInt(MAX_TRANSFER_AMOUNT)
  ) {
    return { value: MAX_TRANSFER_AMOUNT, digits, overflow: true }
  }
  const value = Number(digits)
  return {
    value,
    digits,
    overflow: !Number.isSafeInteger(value),
  }
}

export function canSubmitAmount(
  parsed: ParsedAmount,
  balance: number,
): boolean {
  return (
    !parsed.overflow &&
    parsed.value > 0 &&
    Number.isSafeInteger(parsed.value) &&
    parsed.value <= balance
  )
}
