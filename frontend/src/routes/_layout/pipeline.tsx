import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { AxiosError } from "axios"
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Users,
} from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  advanceReplayClock,
  getPipelineStatus,
  populateBank,
  resetPipeline,
  resetReplayClock,
  seedOnboarding,
} from "@/api/ekyc"
import type { BankIngestPublic, PipelineStatus } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { Steps } from "@/components/Model/Steps"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Section } from "@/components/Staff/Section"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { Progress } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/pipeline")({
  component: PipelinePage,
  beforeLoad: requireApp("staff", { admin: true }),
  head: () => ({ meta: [{ title: "Vận hành · Agentic KYC/AML" }] }),
})

const INT = new Intl.NumberFormat("vi-VN")
const fmtInt = (n: number) => INT.format(n)

function apiErrorMessage(err: unknown): string {
  if (err instanceof AxiosError) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)
      ?.detail
    if (
      detail &&
      typeof detail === "object" &&
      "code" in detail &&
      typeof (detail as { code?: unknown }).code === "string"
    ) {
      const code = (detail as { code: string }).code
      const map: Record<string, string> = {
        JOB_IN_PROGRESS:
          "Đang có tác vụ chạy nền (kiểm tra eKYC hoặc nạp dữ liệu). Vui lòng đợi xong rồi thử lại.",
        COHORT_NOT_FOUND:
          "Không tìm thấy bộ hồ sơ mẫu tổng hợp (DEMO_SAMPLES_DIR/cohort).",
        BANK_ALREADY_POPULATED:
          "Dữ liệu giao dịch đã được nạp. Dùng nút Nạp lại nếu muốn tải lại.",
        POPULATE_IN_PROGRESS: "Tác vụ nạp dữ liệu ngân hàng đang chạy.",
        ADVANCE_IN_PROGRESS: "Ngày giao dịch trước đó đang được xử lý.",
        NO_RUN: "Chưa khởi tạo đồng hồ nghiệp vụ.",
        REPLAY_DONE: "Đã chạy hết tất cả các ngày phát lại.",
      }
      return map[code] ?? code
    }
    if (typeof detail === "string") return detail
    return err.message
  }
  return err instanceof Error ? err.message : "Đã xảy ra lỗi."
}

const INGEST_STAGES: { key: string; label: string; pct: number }[] = [
  { key: "reading_csv", label: "Đọc tệp gốc", pct: 20 },
  { key: "binding_accounts", label: "Gắn động N−K tài khoản", pct: 45 },
  { key: "normalizing", label: "Chuẩn hoá tiền tệ & thời gian", pct: 65 },
  { key: "loading_transactions", label: "Nạp giao dịch", pct: 85 },
  { key: "indexing", label: "Đánh chỉ mục", pct: 95 },
  { key: "done", label: "Hoàn tất", pct: 100 },
]

function ingestProgress(ingest: BankIngestPublic | null | undefined): number {
  if (!ingest) return 0
  const found = INGEST_STAGES.find((s) => s.key === ingest.stage)
  return found ? found.pct : ingest.status === "queued" ? 5 : 0
}

function KpiCard({
  label,
  value,
  sub,
}: {
  label: string
  value: string
  sub: string
}) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border bg-card p-4">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{sub}</span>
    </div>
  )
}

function StageHeader({
  step,
  title,
  badge,
  description,
}: {
  step: number
  title: string
  badge?: string
  description: string
}) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="flex size-6 items-center justify-center rounded-full bg-foreground text-xs font-medium text-background tabular-nums">
          {step}
        </span>
        <h2 className="text-base font-semibold">{title}</h2>
        {badge && (
          <Badge variant="outline" className="text-xs font-normal">
            {badge}
          </Badge>
        )}
      </div>
      <p className="text-sm text-muted-foreground">{description}</p>
    </div>
  )
}

function PipelinePage() {
  const qc = useQueryClient()
  const [resetOpen, setResetOpen] = useState(false)
  const [seedCount, setSeedCount] = useState<number | "all">(24)
  const [businessStart, setBusinessStart] = useState(() =>
    new Date().toISOString().slice(0, 10),
  )
  const [autoAdvance, setAutoAdvance] = useState(false)

  const query = useQuery({
    queryKey: ["admin", "pipeline"],
    queryFn: getPipelineStatus,
    refetchInterval: (q) => {
      const d = q.state.data as PipelineStatus | undefined
      if (!d) return 3000
      const busy =
        d.onboarding.checks_jobs_active > 0 ||
        d.onboarding.submitted > 0 ||
        d.bank.ingest_job === "queued" ||
        d.bank.ingest_job === "running" ||
        d.replay.job === "queued" ||
        d.replay.job === "running" ||
        autoAdvance
      return busy ? 2000 : 10000
    },
  })

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["admin", "pipeline"] })
    qc.invalidateQueries({ queryKey: ["queue"] })
    qc.invalidateQueries({ queryKey: ["accounts"] })
  }

  const resetMut = useMutation({
    mutationFn: resetPipeline,
    onSuccess: () => {
      setAutoAdvance(false)
      setResetOpen(false)
      toast.success("Đã đưa hệ thống về trạng thái sạch (Clean Slate).")
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const seedMut = useMutation({
    mutationFn: (count?: number) => seedOnboarding(count),
    onSuccess: (res) => {
      toast.success(
        `Đã đưa ${res.enqueued} hồ sơ vào hàng đợi kiểm tra thực tế (#1–#10).`,
      )
      if (res.rejected.length > 0) {
        toast.warning(
          `Bỏ qua ${res.rejected.length} hồ sơ có ảnh bị từ chối: ${res.rejected.join(", ")}`,
        )
      }
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const populateMut = useMutation({
    mutationFn: (replace: boolean) => populateBank(replace),
    onSuccess: () => {
      toast.success("Đã bắt đầu nạp dữ liệu & gắn động tài khoản ngân hàng.")
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const clockResetMut = useMutation({
    mutationFn: (start: string) => resetReplayClock(start),
    onSuccess: () => {
      setAutoAdvance(false)
      toast.success("Đã khởi tạo đồng hồ nghiệp vụ cho đợt phát lại.")
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const requestedDate = useRef<string | null>(null)
  const advanceMut = useMutation({
    mutationFn: advanceReplayClock,
    onSuccess: (res) => {
      toast.success(`Đã xếp lịch chạy ngày ${res.business_date} qua XGBoost.`)
      refresh()
    },
    onError: (err) => {
      requestedDate.current = null
      setAutoAdvance(false)
      toast.error(apiErrorMessage(err))
    },
  })

  const data = query.data

  useEffect(() => {
    if (!autoAdvance || !data) return
    const { replay } = data
    if (replay.job === "failed") {
      setAutoAdvance(false)
      toast.error("Tác vụ phát lại bị lỗi.")
      return
    }
    if (replay.next_business_date === null) {
      if (replay.job === null) {
        setAutoAdvance(false)
        toast.success("Đã chạy xong toàn bộ các ngày phát lại qua XGBoost.")
      }
      return
    }
    // The status read after a successful advance can still show the day as not queued;
    // asking only once per business date keeps a stale read from queueing it twice.
    if (
      replay.job === null &&
      !advanceMut.isPending &&
      requestedDate.current !== replay.next_business_date
    ) {
      requestedDate.current = replay.next_business_date
      advanceMut.mutate()
    }
  }, [autoAdvance, data, advanceMut])

  if (query.isPending) {
    return (
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-6">
        <Skeleton className="h-16" />
        <div className="grid gap-4 sm:grid-cols-4">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <Skeleton className="h-64" />
      </div>
    )
  }

  if (!data) {
    return (
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-4">
        <PageHeader title="Vận hành dữ liệu & Mô hình" />
        <p className="text-sm text-muted-foreground">
          Không tải được trạng thái vận hành.
        </p>
      </div>
    )
  }

  const { onboarding, bank, replay, flagged_onboarded, fx } = data
  const ingestRunning =
    bank.ingest_job === "queued" || bank.ingest_job === "running"
  const replayRunning = replay.job === "queued" || replay.job === "running"
  const anyJobRunning =
    onboarding.checks_jobs_active > 0 || ingestRunning || replayRunning
  const totalAlerts = replay.days.reduce((acc, d) => acc + d.alerts, 0)
  const effectiveSeedCount =
    seedCount === "all"
      ? undefined
      : Math.min(seedCount, onboarding.cohort_available || seedCount)

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-10 pb-12">
      <PageHeader
        title="Vận hành dữ liệu & Mô hình"
        description="Luồng trình diễn đầy đủ: từ trạng thái sạch → định danh eKYC thật → nạp & gắn động N−K tài khoản → huấn luyện & chạy XGBoost từng ngày."
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={refresh}
              disabled={query.isFetching}
            >
              <RefreshCw
                className={cn("size-3.5", query.isFetching && "animate-spin")}
              />
              Làm mới
            </Button>
            <Dialog open={resetOpen} onOpenChange={setResetOpen}>
              <DialogTrigger asChild>
                <Button
                  size="sm"
                  variant="destructive"
                  disabled={anyJobRunning}
                >
                  <RotateCcw className="size-3.5" />
                  Clean Slate
                </Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>Đưa hệ thống về trạng thái sạch?</DialogTitle>
                  <DialogDescription>
                    Thao tác này xoá toàn bộ người dùng thử nghiệm/khách hàng,
                    hồ sơ eKYC, tài khoản ngân hàng, 5 triệu giao dịch, cảnh báo
                    AML và nhật ký kiểm toán. Tài khoản nhân viên và quản trị
                    viên được giữ nguyên.
                  </DialogDescription>
                </DialogHeader>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button variant="outline">Huỷ</Button>
                  </DialogClose>
                  <LoadingButton
                    variant="destructive"
                    loading={resetMut.isPending}
                    onClick={() => resetMut.mutate()}
                  >
                    Xác nhận xoá về 0
                  </LoadingButton>
                </DialogFooter>
              </DialogContent>
            </Dialog>
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Hồ sơ eKYC"
          value={fmtInt(onboarding.total)}
          sub={`${onboarding.approved} Xanh · ${onboarding.in_review} Chờ duyệt · ${onboarding.submitted} Đang kiểm tra`}
        />
        <KpiCard
          label="Tài khoản ngân hàng"
          value={fmtInt(bank.total_accounts)}
          sub={`${fmtInt(bank.onboarded_accounts)} mở qua eKYC · ${fmtInt(bank.background_accounts)} nền`}
        />
        <KpiCard
          label="Giao dịch đã nạp"
          value={fmtInt(bank.transactions_count)}
          sub={
            bank.transactions_count === 0
              ? "Chưa nạp (giai đoạn eKYC sạch)"
              : "Đã chuẩn hoá thời gian & fx_v1"
          }
        />
        <KpiCard
          label="Cảnh báo AML (XGBoost)"
          value={fmtInt(totalAlerts)}
          sub={
            replay.days.length > 0
              ? `Qua ${replay.days.length} ngày phát lại`
              : "Chưa chạy phát lại"
          }
        />
      </div>

      {/* Stage 1: Clean slate eKYC */}
      <section className="flex flex-col gap-5 rounded-lg border bg-card p-6">
        <StageHeader
          step={1}
          title="Định danh eKYC (Dự đoán thật, 0 giao dịch)"
          badge={
            onboarding.checks_jobs_active > 0
              ? `${onboarding.checks_jobs_active} đang chấm`
              : undefined
          }
          description="Mọi hồ sơ (từ bộ thử nghiệm tổng hợp hoặc người dùng thật quét camera trực tiếp) đều đi qua 10 bước kiểm tra (#1–#10), bộ quy tắc xác định R1–R6 và hàng đợi HITL — không gán sẵn kết quả."
        />

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1 rounded-md border p-1 text-xs">
            {([8, 16, "all"] as const).map((opt) => (
              <button
                key={String(opt)}
                type="button"
                onClick={() => setSeedCount(opt)}
                className={cn(
                  "rounded px-2.5 py-1 transition-colors",
                  seedCount === opt
                    ? "bg-foreground font-medium text-background"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {opt === "all"
                  ? `Tất cả (${onboarding.cohort_available})`
                  : `${opt} hồ sơ`}
              </button>
            ))}
          </div>

          <LoadingButton
            size="sm"
            loading={seedMut.isPending}
            disabled={onboarding.cohort_available === 0}
            onClick={() => seedMut.mutate(effectiveSeedCount)}
          >
            <Users className="size-3.5" />
            Chạy loạt hồ sơ thử nghiệm eKYC
          </LoadingButton>

          <div className="ml-auto flex flex-wrap gap-2">
            <Button size="sm" variant="outline" asChild>
              <Link to="/dashboard">Mở hàng chờ ({onboarding.open_cases})</Link>
            </Button>
            <Button size="sm" variant="outline" asChild>
              <Link to="/accounts">
                Tài khoản đã mở ({bank.onboarded_accounts})
              </Link>
            </Button>
          </div>
        </div>

        <div className="grid gap-3 border-t pt-4 text-xs sm:grid-cols-5">
          <div>
            <span className="text-muted-foreground">Đang kiểm tra</span>
            <p className="mt-0.5 text-sm font-medium tabular-nums">
              {onboarding.submitted}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">Tự động Xanh (GREEN)</span>
            <p className="mt-0.5 text-sm font-medium tabular-nums text-outcome-green">
              {onboarding.approved}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">
              Vào hàng chờ (AMBER/RED)
            </span>
            <p className="mt-0.5 text-sm font-medium tabular-nums text-outcome-amber">
              {onboarding.in_review}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">Hồ sơ HITL đang mở</span>
            <p className="mt-0.5 text-sm font-medium tabular-nums">
              {onboarding.open_cases}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">HITL đã quyết định</span>
            <p className="mt-0.5 text-sm font-medium tabular-nums">
              {onboarding.decided_cases}
            </p>
          </div>
        </div>
      </section>

      {/* Stage 2: Ingest, dynamic N - K binding, currency & time normalization */}
      <section className="flex flex-col gap-5 rounded-lg border bg-card p-6">
        <StageHeader
          step={2}
          title="Nạp dữ liệu, Gắn động N − K tài khoản & Chuẩn hoá tiền tệ / thời gian"
          badge={
            ingestRunning
              ? "Đang nạp nền"
              : bank.transactions_count > 0
                ? "Đã nạp"
                : "Chưa nạp"
          }
          description="Đọc HI-Small_Trans.csv, bỏ nhãn rửa tiền, gắn động K tài khoản đã duyệt qua eKYC (bao gồm người dùng thật vừa kiểm thử) với tài khoản thực tế trong tập dữ liệu và điền chính xác N − K tài khoản nền còn lại."
        />

        <div className="flex flex-wrap items-center justify-between gap-4 rounded-md bg-muted/50 px-4 py-3 text-sm">
          <span>
            Công thức gắn động:{" "}
            <strong className="tabular-nums">
              N − {fmtInt(bank.onboarded_accounts)}
            </strong>{" "}
            <span className="text-muted-foreground">
              (giữ nguyên {fmtInt(bank.onboarded_accounts)} tài khoản đã duyệt
              từ Giai đoạn 1, điền phần còn lại làm nền)
            </span>
          </span>
          <div className="flex items-center gap-2">
            {bank.transactions_count === 0 ? (
              <LoadingButton
                size="sm"
                loading={populateMut.isPending || ingestRunning}
                onClick={() => populateMut.mutate(false)}
              >
                <Database className="size-3.5" />
                Nạp & chuẩn hoá dữ liệu giao dịch
              </LoadingButton>
            ) : (
              <LoadingButton
                size="sm"
                variant="outline"
                loading={populateMut.isPending || ingestRunning}
                onClick={() => populateMut.mutate(true)}
              >
                <RefreshCw className="size-3.5" />
                Nạp lại (giữ nguyên tài khoản eKYC)
              </LoadingButton>
            )}
          </div>
        </div>

        {(ingestRunning || bank.latest_ingest) && (
          <div className="flex flex-col gap-3">
            <Progress value={ingestProgress(bank.latest_ingest)} />
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <div className="flex flex-wrap gap-3">
                {INGEST_STAGES.map((s) => {
                  const active = bank.latest_ingest?.stage === s.key
                  const passed =
                    ingestProgress(bank.latest_ingest) >= s.pct &&
                    bank.latest_ingest?.stage !== "failed"
                  return (
                    <span
                      key={s.key}
                      className={cn(
                        "inline-flex items-center gap-1",
                        active
                          ? "font-medium text-foreground"
                          : passed
                            ? "text-foreground/75"
                            : "text-muted-foreground/60",
                      )}
                    >
                      {passed && <CheckCircle2 className="size-3" />}
                      {s.label}
                    </span>
                  )
                })}
              </div>
              {bank.latest_ingest?.duration_ms != null && (
                <span className="tabular-nums">
                  {(bank.latest_ingest.duration_ms / 1000).toFixed(1)} s
                </span>
              )}
            </div>
            {bank.latest_ingest?.error && (
              <p className="rounded border border-outcome-red/30 bg-outcome-red/10 px-3 py-2 text-xs text-outcome-red">
                {bank.latest_ingest.error}
              </p>
            )}
          </div>
        )}

        {bank.latest_ingest && bank.latest_ingest.status === "done" && (
          <div className="grid gap-4 border-t pt-4 lg:grid-cols-2">
            <div className="flex flex-col gap-3">
              <h3 className="text-xs font-medium uppercase text-muted-foreground">
                Kết quả làm sạch & phân tách theo ngày
              </h3>
              <dl className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded border p-2.5">
                  <dt className="text-muted-foreground">Dòng gốc / Đã nạp</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {fmtInt(bank.latest_ingest.raw_rows)} →{" "}
                    {fmtInt(bank.latest_ingest.ingested_rows)}
                  </dd>
                </div>
                <div className="rounded border p-2.5">
                  <dt className="text-muted-foreground">
                    Bỏ đuôi sau 10/9 (rửa tiền lẻ)
                  </dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {fmtInt(bank.latest_ingest.tail_dropped)} dòng
                  </dd>
                </div>
                <div className="rounded border p-2.5">
                  <dt className="text-muted-foreground">
                    Tài khoản eKYC được gắn
                  </dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {fmtInt(bank.latest_ingest.onboarded_bound)}
                  </dd>
                </div>
                <div className="rounded border p-2.5">
                  <dt className="text-muted-foreground">
                    Tài khoản nền (N − K)
                  </dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {fmtInt(bank.latest_ingest.background_accounts)} (+
                    {bank.latest_ingest.spare_slots} dự phòng)
                  </dd>
                </div>
              </dl>
              {bank.latest_ingest.day_stats.length > 0 && (
                <div className="grid grid-cols-5 gap-1.5 text-xs">
                  {bank.latest_ingest.day_stats.map((d) => (
                    <div
                      key={d.day}
                      className="rounded border px-2 py-1.5 tabular-nums"
                    >
                      <div className="font-medium">{d.day.slice(5)}</div>
                      <div className="text-muted-foreground">
                        {fmtInt(d.rows)}
                      </div>
                      <div className="text-[10px] uppercase text-muted-foreground">
                        {d.part}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-col gap-3">
              <h3 className="text-xs font-medium uppercase text-muted-foreground">
                Chuẩn hoá tiền tệ ({fx.version} → {fx.base} ·{" "}
                {fx.currency_count} loại tiền)
              </h3>
              <div className="max-h-56 overflow-y-auto rounded border">
                <table className="w-full text-xs tabular-nums">
                  <thead className="border-b bg-muted/40 text-left text-muted-foreground">
                    <tr>
                      <th className="px-3 py-1.5 font-medium">Tiền tệ</th>
                      <th className="px-3 py-1.5 text-right font-medium">
                        Đơn vị / 1 USD
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {fx.rates.map((r) => (
                      <tr key={r.currency}>
                        <td className="px-3 py-1.5">{r.currency}</td>
                        <td className="px-3 py-1.5 text-right text-muted-foreground">
                          {Number(r.units_per_usd).toLocaleString("vi-VN", {
                            maximumSignificantDigits: 6,
                          })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Stage 3: Model training walkthrough */}
      <section className="flex flex-col gap-5 rounded-lg border bg-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <StageHeader
            step={3}
            title="Giải thích quy trình huấn luyện mô hình theo từng ngày"
            badge="AML-1/r04 · XGBoost"
            description="Trình bày trực quan cho mentor từng bước chuẩn bị dữ liệu, cửa sổ 3 ngày, đặc trưng đồ thị, chia tập theo thời gian và TreeSHAP."
          />
          <Button size="sm" variant="outline" asChild>
            <Link to="/model">
              Mở trang Mô hình đầy đủ
              <ArrowRight className="size-3.5" />
            </Link>
          </Button>
        </div>
        <Steps />
      </section>

      {/* Stage 4: Live day-by-day XGBoost replay */}
      <section className="flex flex-col gap-5 rounded-lg border bg-card p-6">
        <StageHeader
          step={4}
          title="Chạy toàn bộ giao dịch qua Mô hình & XGBoost theo từng ngày"
          badge={
            replay.run_id ? `${replay.days.length} / 4 ngày` : "Chưa khởi tạo"
          }
          description="Mỗi lần bấm sẽ chạy toàn bộ giao dịch trong ngày qua đặc trưng đồ thị 3 ngày, quy tắc tốc độ, XGBoost r04 (ngưỡng 0,0529 tại FAR 0,1%), TreeSHAP, Agent điều tra và đo trôi dạt dữ liệu PSI."
        />

        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <label
              htmlFor="pipeline-business-start"
              className="text-xs text-muted-foreground"
            >
              Ngày nghiệp vụ bắt đầu (ngày 1 phát lại)
            </label>
            <Input
              id="pipeline-business-start"
              type="date"
              value={businessStart}
              onChange={(e) => setBusinessStart(e.target.value)}
              className="h-8 w-44 text-sm text-foreground"
            />
          </div>
          <LoadingButton
            size="sm"
            variant="outline"
            loading={clockResetMut.isPending}
            disabled={replayRunning}
            onClick={() => clockResetMut.mutate(businessStart)}
          >
            <RotateCcw className="size-3.5" />
            Khởi tạo đồng hồ nghiệp vụ
          </LoadingButton>

          <LoadingButton
            size="sm"
            loading={advanceMut.isPending || replayRunning}
            disabled={
              !replay.run_id ||
              replay.next_business_date === null ||
              replayRunning
            }
            onClick={() => advanceMut.mutate()}
          >
            <Play className="size-3.5" />
            {!replay.run_id
              ? "Chưa khởi tạo đồng hồ"
              : replay.next_business_date
                ? `Chạy ngày ${replay.next_business_date} qua XGBoost`
                : "Đã chạy xong 4 ngày"}
          </LoadingButton>

          <Button
            size="sm"
            variant="secondary"
            disabled={
              !replay.run_id ||
              replay.next_business_date === null ||
              autoAdvance
            }
            onClick={() => setAutoAdvance(true)}
          >
            <Activity className="size-3.5" />
            {autoAdvance
              ? "Đang chạy tự động..."
              : "Chạy toàn bộ các ngày còn lại"}
          </Button>
        </div>

        {replayRunning && (
          <div className="flex items-center gap-2 rounded-md bg-muted/60 px-3 py-2 text-xs text-muted-foreground">
            <RefreshCw className="size-3.5 animate-spin" />
            Worker monitor đang tính đặc trưng đồ thị, chấm XGBoost r04,
            TreeSHAP và sinh ghi chú điều tra...
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {["2022-09-07", "2022-09-08", "2022-09-09", "2022-09-10"].map(
            (fileDay, idx) => {
              const played = replay.days.find((d) => d.day === fileDay)
              const kindLabel = idx < 2 ? "Kiểm định" : "Kiểm tra"
              return (
                <div
                  key={fileDay}
                  className={cn(
                    "flex flex-col gap-2 rounded-md border p-4 text-xs",
                    played
                      ? "bg-background"
                      : "bg-muted/30 text-muted-foreground",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-foreground tabular-nums">
                      Ngày {idx + 1} · {fileDay.slice(5)}
                    </span>
                    <Badge variant="outline" className="text-[10px]">
                      {kindLabel}
                    </Badge>
                  </div>
                  {played ? (
                    <>
                      <div className="text-muted-foreground tabular-nums">
                        Nghiệp vụ: {played.business_date}
                      </div>
                      <div className="grid grid-cols-2 gap-2 pt-1 tabular-nums">
                        <div>
                          <span className="text-muted-foreground">
                            Giao dịch
                          </span>
                          <p className="text-sm font-semibold text-foreground">
                            {fmtInt(played.txn_count ?? 0)}
                          </p>
                        </div>
                        <div>
                          <span className="text-muted-foreground">
                            Cảnh báo
                          </span>
                          <p className="text-sm font-semibold text-outcome-red">
                            {fmtInt(played.alerts)}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center justify-between border-t pt-2 tabular-nums">
                        <span className="text-muted-foreground">
                          PSI:{" "}
                          {played.score_psi != null
                            ? played.score_psi.toFixed(4)
                            : "—"}
                        </span>
                        {played.drift_flagged && (
                          <span className="inline-flex items-center gap-1 text-outcome-amber">
                            <AlertTriangle className="size-3" />
                            Trôi dạt
                          </span>
                        )}
                      </div>
                    </>
                  ) : (
                    <p className="py-4 text-center text-muted-foreground">
                      Chưa chạy
                    </p>
                  )}
                </div>
              )
            },
          )}
        </div>
      </section>

      {/* Stage 5: Flagged Phase 1 onboarded accounts & final links */}
      <section className="flex flex-col gap-5 rounded-lg border bg-card p-6">
        <StageHeader
          step={5}
          title="Kết quả: Tài khoản eKYC bị mô hình phát hiện & Hàng đợi thẩm định"
          badge={`${flagged_onboarded.length} tài khoản eKYC bị gắn cờ`}
          description="Những tài khoản đã qua duyệt eKYC ở Giai đoạn 1 nhưng có giao dịch rửa tiền trong đợt phát lại sẽ xuất hiện ngay tại đây để thẩm định viên điều tra bằng SHAP & Agent rồi ra quyết định khoá."
        />

        {flagged_onboarded.length === 0 ? (
          <p className="rounded-md border border-dashed py-8 text-center text-sm text-muted-foreground">
            Chưa có tài khoản eKYC nào bị cảnh báo. Hãy nạp dữ liệu (Bước 2) và
            chạy ít nhất Ngày 1 (Bước 4).
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-sm">
              <thead className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Chủ tài khoản</th>
                  <th className="px-3 py-2 font-medium">Số tài khoản</th>
                  <th className="px-3 py-2 text-right font-medium">
                    Điểm XGBoost
                  </th>
                  <th className="px-3 py-2 font-medium">Trạng thái</th>
                  <th className="px-3 py-2 text-right font-medium">Điều tra</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {flagged_onboarded.map((acc) => (
                  <tr key={acc.account_id}>
                    <td className="px-3 py-2.5">
                      <div className="font-medium">{acc.holder}</div>
                      {acc.email && (
                        <div className="text-xs text-muted-foreground">
                          {acc.email}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-muted-foreground tabular-nums">
                      {acc.account_id}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      {acc.max_score !== null ? (
                        <ScoreDot score={acc.max_score} />
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-xs">
                      {acc.status === "locked" ? (
                        <span className="inline-flex items-center gap-1 text-outcome-red">
                          <ShieldAlert className="size-3.5" />
                          Hạn chế ({acc.open_alerts} chờ)
                        </span>
                      ) : (
                        <span className="text-outcome-green">
                          Đang hoạt động
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-2">
                        {acc.case_ids[0] && (
                          <Button size="sm" variant="outline" asChild>
                            <Link
                              to="/dashboard/alerts/$alertId"
                              params={{ alertId: acc.case_ids[0] }}
                            >
                              Mở cảnh báo
                            </Link>
                          </Button>
                        )}
                        <Button size="sm" variant="ghost" asChild>
                          <Link
                            to="/accounts"
                            search={{ open: acc.account_id }}
                          >
                            Tài khoản
                          </Link>
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <Section title="Chuyển nhanh đến kết quả">
          <div className="grid gap-3 sm:grid-cols-3">
            <Link
              to="/dashboard"
              className="flex items-center justify-between rounded-md border px-4 py-3 text-sm transition-colors hover:bg-muted/50"
            >
              <span>Hàng chờ cảnh báo & SHAP</span>
              <ArrowRight className="size-4 text-muted-foreground" />
            </Link>
            <Link
              to="/accounts"
              className="flex items-center justify-between rounded-md border px-4 py-3 text-sm transition-colors hover:bg-muted/50"
            >
              <span>Danh sách tài khoản</span>
              <ArrowRight className="size-4 text-muted-foreground" />
            </Link>
            <Link
              to="/overview"
              className="flex items-center justify-between rounded-md border px-4 py-3 text-sm transition-colors hover:bg-muted/50"
            >
              <span>Tổng quan & LLM Traces</span>
              <ArrowRight className="size-4 text-muted-foreground" />
            </Link>
          </div>
        </Section>
      </section>
    </div>
  )
}
