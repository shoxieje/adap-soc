import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { Lock } from "lucide-react"
import { toast } from "sonner"

import { decideAlert, getAlert, getNames } from "@/api/ekyc"
import type { AlertAction, AmlAlert } from "@/api/types"
import {
  DecisionForm,
  type DecisionOption,
  DecisionRecord,
} from "@/components/Staff/DecisionForm"
import { EgoGraph } from "@/components/Staff/EgoGraph"
import { ALERT_ACTION, CHANNEL } from "@/components/Staff/labels"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { AiNote, Section } from "@/components/Staff/Section"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { accountNumber, dateTime, time, vnd } from "@/lib/format"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/dashboard/alerts/$alertId")({
  component: AlertView,
  head: ({ params }) => ({
    meta: [{ title: `${params.alertId} · Agentic KYC/AML` }],
  }),
})

const OPTIONS: DecisionOption<AlertAction>[] = [
  { action: "dismiss", label: "Bỏ qua", hint: "Giao dịch bình thường" },
  {
    action: "watch",
    label: "Theo dõi",
    hint: "Chưa chắc, xem tiếp",
    needsReason: true,
  },
  {
    action: "lock",
    label: "Khoá tài khoản",
    hint: "Khách không giao dịch được",
    destructive: true,
  },
]

function AlertView() {
  const { alertId } = Route.useParams()
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ["alert", alertId],
    queryFn: () => getAlert(alertId),
  })
  const names = useQuery({ queryKey: ["names"], queryFn: getNames })
  const decide = useMutation({
    mutationFn: (b: { action: AlertAction; note: string | null }) =>
      decideAlert(alertId, b),
    onSuccess: (a, b) => {
      queryClient.setQueryData(["alert", alertId], a)
      queryClient.invalidateQueries({ queryKey: ["queue"] })
      toast.success(`Đã ghi: ${ALERT_ACTION[b.action]}`)
    },
  })

  if (query.isPending) return <Skeleton className="h-96" />
  if (query.isError)
    return (
      <p className="text-sm text-muted-foreground">Không tìm thấy cảnh báo.</p>
    )
  const a = query.data
  const who = (id: string | null) =>
    id ? (names.data?.[id]?.holder ?? id) : "Ngân hàng khác"

  return (
    <div className="flex flex-col gap-8">
      <Header a={a} />

      <div className="grid gap-8 xl:grid-cols-[1fr_340px]">
        <div className="flex flex-col gap-8">
          <Section
            title="Dòng tiền"
            note={`${dateTime(a.window.from)} – ${time(a.window.to)}`}
          >
            <div className="rounded-md border p-2">
              <EgoGraph
                center={a.account.id}
                transactions={a.transactions}
                names={names.data ?? {}}
              />
            </div>
          </Section>
          <Section
            title="Giao dịch trong cảnh báo"
            note={`${a.transactions.length} giao dịch`}
          >
            <div className="max-h-80 overflow-y-auto">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Giờ</TableHead>
                    <TableHead>Từ</TableHead>
                    <TableHead>Đến</TableHead>
                    <TableHead>Kênh</TableHead>
                    <TableHead className="text-right">Số tiền</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {a.transactions.map((t) => (
                    <TableRow key={t.id} className="hover:bg-transparent">
                      <TableCell className="tabular-nums text-muted-foreground">
                        {time(t.at)}
                      </TableCell>
                      <TableCell
                        className={cn(t.from === a.account.id && "font-medium")}
                      >
                        {who(t.from)}
                      </TableCell>
                      <TableCell
                        className={cn(t.to === a.account.id && "font-medium")}
                      >
                        {who(t.to)}
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {CHANNEL[t.channel]}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {vnd(t.amount)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Section>
        </div>

        <div className="flex flex-col gap-8">
          <Section title="Quy tắc bị chạm">
            {a.rules.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Không quy tắc nào. Chỉ mô hình báo.
              </p>
            ) : (
              <ul className="flex flex-col divide-y border-y">
                {a.rules.map((r) => (
                  <li key={r.code} className="flex flex-col gap-0.5 py-2">
                    <span className="text-sm font-medium">{r.label}</span>
                    <span className="text-xs text-muted-foreground">
                      {r.detail}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section title="Vì sao mô hình cho điểm này">
            <Shap items={a.shap} />
          </Section>
        </div>
      </div>

      <Section title="Ghi chú điều tra">
        <AiNote text={a.note} />
      </Section>

      <Section
        title="Quyết định"
        note="Quyết định của bạn được dùng làm nhãn để huấn luyện lại mô hình."
      >
        {a.decision ? (
          <DecisionRecord
            label={ALERT_ACTION[a.decision.action]}
            reason={a.decision.note}
            by={a.decision.by}
            at={a.decision.at}
          />
        ) : (
          <DecisionForm
            key={a.id}
            options={OPTIONS}
            pending={decide.isPending}
            onSubmit={(action, note) => decide.mutate({ action, note })}
          />
        )}
      </Section>
    </div>
  )
}

function Header({ a }: { a: AmlAlert }) {
  const pct = Math.min(100, a.score * 100)
  return (
    <div className="flex flex-col gap-4 border-b pb-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">
          {a.account.holder}
        </h1>
        {a.account.status === "locked" && (
          <span className="inline-flex items-center gap-1 rounded-md border border-foreground px-1.5 py-0.5 text-xs font-medium">
            <Lock className="size-3" /> Đã khoá
          </span>
        )}
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <span className="font-mono">{a.id}</span>
        <Link
          to="/accounts"
          search={{ open: a.account.id }}
          className="font-mono hover:text-foreground"
        >
          {accountNumber(a.account.number)}
        </Link>
        <span>Số dư {vnd(a.account.balance)}</span>
        <span>{dateTime(a.opened_at)}</span>
      </p>
      <div className="flex max-w-md flex-col gap-1.5">
        <div className="flex items-baseline justify-between text-sm">
          <span className="text-muted-foreground">Điểm rủi ro</span>
          <ScoreDot score={a.score} threshold={a.threshold} />
        </div>
        <div className="relative h-1.5 rounded-full bg-muted">
          <div
            className="absolute inset-y-0 left-0 rounded-full bg-foreground"
            style={{ width: `${pct}%` }}
          />
          <div
            className="absolute -inset-y-1 w-px bg-destructive"
            style={{ left: `${a.threshold * 100}%` }}
          />
        </div>
        <p className="text-xs text-muted-foreground">
          Vạch đỏ là ngưỡng cảnh báo {a.threshold.toFixed(3)}
        </p>
      </div>
    </div>
  )
}

function Shap({ items }: { items: AmlAlert["shap"] }) {
  const max = Math.max(0.01, ...items.map((s) => Math.abs(s.value)))
  return (
    <ul className="flex flex-col gap-2">
      {items.map((s) => (
        <li
          key={s.feature}
          className="grid grid-cols-[1fr_120px] items-center gap-3 text-xs"
        >
          <span className="truncate" title={s.label}>
            {s.label}
          </span>
          <span className="relative h-2">
            <span
              className={cn(
                "absolute inset-y-0 rounded-sm",
                s.value >= 0
                  ? "left-1/2 bg-foreground"
                  : "right-1/2 bg-muted-foreground/50",
              )}
              style={{ width: `${(Math.abs(s.value) / max) * 50}%` }}
            />
            <span className="absolute inset-y-[-2px] left-1/2 w-px bg-border" />
          </span>
        </li>
      ))}
      <li className="pt-1 text-xs text-muted-foreground">
        Phải: làm tăng điểm. Trái: làm giảm.
      </li>
    </ul>
  )
}
