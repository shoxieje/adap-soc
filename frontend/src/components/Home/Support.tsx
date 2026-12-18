import { ChevronRight, Headset, Mail } from "lucide-react"
import type { ReactNode } from "react"

import { useI18n } from "@/lib/i18n"

// Placeholder contact details until the bank's own are known.
export const HOTLINE = "1900 1234"
export const HOTLINE_HREF = `tel:${HOTLINE.replace(/\s/g, "")}`

/** The two ways to reach the bank, each a row that calls or writes. */
export function ContactList() {
  const { tx } = useI18n()
  const supportEmail = tx("support@example.com", "hotro@example.com")
  return (
    <ul className="flex flex-col divide-y rounded-lg border">
      <ContactRow
        href={HOTLINE_HREF}
        icon={<Headset className="size-5" />}
        label={tx("Support line", "Tổng đài")}
        value={HOTLINE}
      />
      <ContactRow
        href={`mailto:${supportEmail}`}
        icon={<Mail className="size-5" />}
        label="Email"
        value={supportEmail}
      />
    </ul>
  )
}

function ContactRow({
  href,
  icon,
  label,
  value,
}: {
  href: string
  icon: ReactNode
  label: string
  value: string
}) {
  return (
    <li>
      <a
        href={href}
        className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-muted"
      >
        <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-crimson-50 text-crimson-700">
          {icon}
        </span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="text-xs text-muted-foreground">{label}</span>
          <span className="truncate font-medium">{value}</span>
        </span>
        <ChevronRight className="size-4 text-muted-foreground" />
      </a>
    </li>
  )
}
