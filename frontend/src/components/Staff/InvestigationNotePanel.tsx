/// <reference lib="es2023.intl" />

import type {
  InvestigationAmount,
  InvestigationNote,
  InvestigationReason,
} from "@/client"
import { RefText, RuleRef } from "@/components/References/RefText"
import type { References } from "@/components/References/references"
import { useI18n } from "@/lib/i18n"
import { AiNote, Section } from "./Section"

function Totals({
  label,
  totals,
}: {
  label: string
  totals: InvestigationAmount[]
}) {
  const { tx, intlLocale } = useI18n()
  const amounts = new Intl.NumberFormat(intlLocale, {
    maximumFractionDigits: 20,
  })
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-sm tabular-nums">
        {totals.length > 0 ? (
          <ul>
            {totals.map(({ amount, currency }) => (
              <li key={currency}>
                {amounts.format(amount as `${number}`)} {currency}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-muted-foreground">
            {tx("No transactions", "Không có giao dịch")}
          </span>
        )}
      </dd>
    </div>
  )
}

function Reason({
  reason,
  refs,
}: {
  reason: InvestigationReason
  refs?: References
}) {
  const { tx, intlLocale } = useI18n()
  const numbers = new Intl.NumberFormat(intlLocale)
  const rule = refs?.citedRules?.get(reason.reason_code)
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className="text-sm font-medium">
          {rule ? <RuleRef rule={rule} label={reason.label} /> : reason.label}
        </span>
        {reason.value !== null && (
          <span className="rounded-full bg-muted px-1.5 py-0.5 text-xs tabular-nums">
            {reason.value}
          </span>
        )}
        {reason.merged > 1 && (
          <span className="text-xs text-muted-foreground">
            {tx(
              `combined ${numbers.format(reason.merged)} factors`,
              `gộp ${numbers.format(reason.merged)} yếu tố`,
            )}
          </span>
        )}
      </div>
      <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
        <RefText text={reason.description} refs={refs} />
      </p>
    </li>
  )
}

export function InvestigationNotePanel({
  note,
  refs,
  subject,
}: {
  note: InvestigationNote
  refs?: References
  subject?: string
}) {
  const { tx, intlLocale } = useI18n()
  const numbers = new Intl.NumberFormat(intlLocale)
  const { facts, reasons, summary } = note
  const groups = [
    {
      direction: null,
      heading: tx("Triggered rules", "Quy tắc được kích hoạt"),
    },
    {
      direction: "increase",
      heading: tx(
        "Factors increasing risk score",
        "Yếu tố làm tăng điểm rủi ro",
      ),
    },
    {
      direction: "decrease",
      heading: tx(
        "Factors decreasing risk score",
        "Yếu tố làm giảm điểm rủi ro",
      ),
    },
  ] as const
  const counts = [
    [tx("Outgoing transactions", "Giao dịch gửi"), facts.sent_count],
    [tx("Incoming transactions", "Giao dịch nhận"), facts.received_count],
    [
      tx("Direct counterparties", "Đối tác trực tiếp"),
      facts.counterparty_count,
    ],
  ] as const

  return (
    <Section
      title={tx("Investigation note", "Ghi chú điều tra")}
      note={subject}
    >
      {summary && <AiNote text={summary} refs={refs} />}
      <p className="break-all font-mono text-xs text-muted-foreground">
        {facts.account_id}
      </p>
      <dl className="grid grid-cols-3 gap-x-3 border-b pb-3">
        {counts.map(([label, count]) => (
          <div key={label}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 text-sm font-medium tabular-nums">
              {numbers.format(count)}
            </dd>
          </div>
        ))}
      </dl>
      <dl className="grid grid-cols-2 gap-3">
        <Totals
          label={tx("Total sent", "Tổng tiền gửi")}
          totals={facts.sent_totals}
        />
        <Totals
          label={tx("Total received", "Tổng tiền nhận")}
          totals={facts.received_totals}
        />
        <div className="col-span-full">
          <dt className="text-xs text-muted-foreground">
            {tx("Related accounts", "Tài khoản liên quan")}
          </dt>
          <dd className="mt-1 text-xs">
            {facts.related_accounts.length > 0 ? (
              <ul className="flex flex-wrap gap-x-3 gap-y-1 font-mono">
                {facts.related_accounts.map((id) => (
                  <li key={id} className="max-w-full break-all">
                    {id}
                  </li>
                ))}
              </ul>
            ) : (
              <span className="text-muted-foreground">
                {tx("No data", "Không có dữ liệu")}
              </span>
            )}
            {facts.related_total_paths !== null && (
              <p className="mt-1 text-muted-foreground">
                {tx(
                  `Shortened list · ${numbers.format(facts.related_total_paths)} related paths`,
                  `Danh sách rút gọn · ${numbers.format(facts.related_total_paths)} đường liên quan`,
                )}
              </p>
            )}
          </dd>
        </div>
      </dl>
      {groups.map(({ direction, heading }) => {
        const items = reasons.filter((reason) => reason.direction === direction)
        return (
          items.length > 0 && (
            <section key={heading} className="border-t pt-3">
              <h3 className="text-sm font-medium">{heading}</h3>
              <ul className="divide-y">
                {items.map((reason) => (
                  <Reason
                    key={reason.reason_code}
                    reason={reason}
                    refs={refs}
                  />
                ))}
              </ul>
            </section>
          )
        )
      })}
      {reasons.length === 0 && (
        <p className="border-t pt-3 text-xs text-muted-foreground">
          {tx(
            "No model risk factors at the time of review.",
            "Không có lý do từ mô hình tại mốc xem xét.",
          )}
        </p>
      )}
    </Section>
  )
}
