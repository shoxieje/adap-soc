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
import { type ReactNode, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  advanceReplayClock,
  getAlert,
  getPipelineStatus,
  populateBank,
  resetReplayClock,
  seedOnboarding,
} from "@/api/ekyc"
import type { BankIngestPublic, PipelineStatus } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import { Chip } from "@/components/Data/Chip"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Button } from "@/components/ui/button"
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

/** One stage of the run: a numbered crimson ring on the rail, the stage card beside it. */
function Stage({
  step,
  title,
  status,
  description,
  action,
  last,
  children,
}: {
  step: number
  title: string
  status?: string
  description: string
  action?: ReactNode
  last?: boolean
  children?: ReactNode
}) {
  return (
    <li className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4">
      {!last && (
        <span
          aria-hidden
          className="absolute top-12 -bottom-4 left-4 w-px -translate-x-1/2 bg-border"
        />
      )}
      <span className="relative mt-4 flex size-8 items-center justify-center rounded-full border-[1.5px] border-primary bg-background text-[13px] font-semibold text-primary tabular-nums">
        {step}
      </span>
      <section
        className={cn(
          "flex min-w-0 flex-col gap-5 rounded-lg border bg-card p-5",
          !last && "mb-6",
        )}
      >
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <h2 className="text-base font-medium">{title}</h2>
            <p className="text-[13px] text-muted-foreground">{description}</p>
          </div>
          {(status || action) && (
            <div className="flex shrink-0 items-center gap-2">
              {status && <Chip>{status}</Chip>}
              {action}
            </div>
          )}
        </div>
        {children}
      </section>
    </li>
  )
}

/** A small label over a figure, in a row of figures. */
function Fact({
  label,
  value,
  className,
}: {
  label: string
  value: ReactNode
  className?: string
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className={cn("text-sm font-medium tabular-nums", className)}>
        {value}
      </span>
    </div>
  )
}

const REPLAY_DAYS = ["2022-09-07", "2022-09-08", "2022-09-09", "2022-09-10"]
const QUICK_LINKS = [
  ["/dashboard", "Hàng chờ cảnh báo & SHAP"],
  ["/accounts", "Danh sách tài khoản"],
  ["/overview", "Tổng quan & LLM Traces"],
] as const

function TileFigureSkeleton({ width = "w-16" }: { width?: string }) {
  return (
    <span className="flex h-[35px] items-center">
      <Skeleton className={cn("h-7", width)} />
    </span>
  )
}

function TileSubSkeleton({ width = "w-32" }: { width?: string }) {
  return (
    <span className="flex h-4 items-center">
      <Skeleton className={cn("h-3.5", width)} />
    </span>
  )
}

function PipelineSkeleton() {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile
          label="Hồ sơ eKYC"
          value={<TileFigureSkeleton width="w-16" />}
          sub={<TileSubSkeleton width="w-36" />}
        />
        <StatTile
          label="Tài khoản ngân hàng"
          value={<TileFigureSkeleton width="w-20" />}
          sub={<TileSubSkeleton width="w-32" />}
        />
        <StatTile
          label="Giao dịch đã nạp"
          value={<TileFigureSkeleton width="w-24" />}
          sub={<TileSubSkeleton width="w-36" />}
        />
        <StatTile
          label="Cảnh báo AML (XGBoost)"
          value={<TileFigureSkeleton width="w-16" />}
          sub={<TileSubSkeleton width="w-28" />}
        />
      </div>

      <ol className="mt-2 flex flex-col">
        <Stage
          step={1}
          title="Định danh eKYC (Dự đoán thật, 0 giao dịch)"
          description="Mỗi hồ sơ đi qua 10 bước kiểm tra (#1–#10), quy tắc R1–R6 và hàng đợi HITL; không gán sẵn kết quả."
        >
          <div className="flex flex-wrap items-center gap-2">
            <Skeleton className="h-8 w-56 rounded-md" />
            <Skeleton className="h-8 w-52 rounded-md" />
          </div>
          <div className="grid gap-4 border-t border-border-subtle pt-4 sm:grid-cols-5">
            <Fact
              label="Đang kiểm tra"
              value={<Skeleton className="my-0.5 h-4 w-8" />}
            />
            <Fact
              label="Tự động Xanh (GREEN)"
              value={<Skeleton className="my-0.5 h-4 w-10" />}
            />
            <Fact
              label="Vào hàng chờ (AMBER/RED)"
              value={<Skeleton className="my-0.5 h-4 w-8" />}
            />
            <Fact
              label="Hồ sơ HITL đang mở"
              value={<Skeleton className="my-0.5 h-4 w-8" />}
            />
            <Fact
              label="HITL đã quyết định"
              value={<Skeleton className="my-0.5 h-4 w-10" />}
            />
          </div>
        </Stage>

        <Stage
          step={2}
          title="Nạp dữ liệu, Gắn động N − K tài khoản & Chuẩn hoá tiền tệ / thời gian"
          description="Đọc HI-Small_Trans.csv, bỏ nhãn rửa tiền, gắn K tài khoản đã duyệt eKYC và điền N − K tài khoản nền."
        >
          <div className="rounded-md bg-muted px-3 py-2">
            <Skeleton className="h-5 w-80 max-w-full" />
          </div>
        </Stage>

        <Stage
          step={3}
          title="Chạy toàn bộ giao dịch qua Mô hình & XGBoost theo từng ngày"
          description="Mỗi ngày qua đặc trưng đồ thị 3 ngày, quy tắc tốc độ, XGBoost r04 (ngưỡng 0,0529 tại FAR 0,1%), TreeSHAP, Agent và PSI."
        >
          <div className="flex flex-wrap items-end gap-2">
            <Skeleton className="h-12 w-44 rounded-md" />
            <Skeleton className="h-8 w-44 rounded-md" />
            <Skeleton className="h-8 w-44 rounded-md" />
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {REPLAY_DAYS.map((fileDay, idx) => (
              <div
                key={fileDay}
                className="flex flex-col gap-2 rounded-md border border-dashed p-3.5 text-xs text-muted-foreground"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-foreground tabular-nums">
                    Ngày {idx + 1} · {fileDay.slice(5)}
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {idx < 2 ? "Kiểm định" : "Kiểm tra"}
                  </span>
                </div>
                <div className="py-3">
                  <Skeleton className="mx-auto h-4 w-16" />
                </div>
              </div>
            ))}
          </div>
        </Stage>

        <Stage
          step={4}
          last
          title="Kết quả: Tài khoản eKYC bị mô hình phát hiện & Hàng đợi thẩm định"
          description="Tài khoản đã duyệt eKYC nhưng có giao dịch rửa tiền khi phát lại; điều tra bằng SHAP & Agent rồi quyết định khoá."
        >
          <div className="rounded-md border border-dashed px-4 py-8">
            <Skeleton className="mx-auto h-4 w-96 max-w-full" />
          </div>
          <div className="flex flex-col gap-2 border-t border-border-subtle pt-4">
            <h3 className="text-xs font-medium text-muted-foreground">
              Chuyển nhanh đến kết quả
            </h3>
            <div className="grid gap-2 sm:grid-cols-3">
              {QUICK_LINKS.map(([to, label]) => (
                <Link
                  key={to}
                  to={to}
                  className="flex items-center justify-between rounded-md border px-3.5 py-2.5 text-[13px] transition-colors hover:bg-accent"
                >
                  <span>{label}</span>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                </Link>
              ))}
            </div>
          </div>
        </Stage>
      </ol>
    </>
  )
}

function PipelinePage() {
  const qc = useQueryClient()
  const [seedCount, setSeedCount] = useState<number | "all">(24)
  const [businessStart, setBusinessStart] = useState(() =>
    new Date().toISOString().slice(0, 10),
  )
  const [autoAdvance, setAutoAdvance] = useState(false)
  const [manualRefresh, setManualRefresh] = useState(false)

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

  const handleManualRefresh = () => {
    setManualRefresh(true)
    refresh()
  }

  useEffect(() => {
    if (!query.isFetching) setManualRefresh(false)
  }, [query.isFetching])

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

  const header = (
    <PageHeader
      title="Vận hành dữ liệu & Mô hình"
      description="eKYC → nạp & gắn N−K tài khoản → chạy XGBoost từng ngày."
      actions={
        <Button
          size="sm"
          variant="outline"
          onClick={handleManualRefresh}
          disabled={manualRefresh || query.isPending}
        >
          <RefreshCw
            className={cn("size-3.5", manualRefresh && "animate-spin")}
          />
          Làm mới
        </Button>
      }
    />
  )

  if (query.isError && !data) {
    return (
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-12">
        {header}
        <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
          <span>Không tải được trạng thái vận hành.</span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void query.refetch()}
          >
            Thử lại
          </Button>
        </div>
      </div>
    )
  }

  if (query.isPending || !data) {
    return (
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-12">
        {header}
        <PipelineSkeleton />
      </div>
    )
  }

  const { onboarding, bank, replay, flagged_onboarded, fx } = data
  const ingestRunning =
    bank.ingest_job === "queued" || bank.ingest_job === "running"
  const replayRunning = replay.job === "queued" || replay.job === "running"
  const totalAlerts = replay.days.reduce((acc, d) => acc + d.alerts, 0)
  const effectiveSeedCount =
    seedCount === "all"
      ? undefined
      : Math.min(seedCount, onboarding.cohort_available || seedCount)

  // The one primary button on the page is the next step of the run.
  const next =
    onboarding.total === 0 ? 1 : bank.transactions_count === 0 ? 2 : 3

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-12">
      {header}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile
          label="Hồ sơ eKYC"
          value={fmtInt(onboarding.total)}
          sub={`${onboarding.approved} Xanh · ${onboarding.in_review} Chờ duyệt · ${onboarding.submitted} Đang kiểm tra`}
        />
        <StatTile
          label="Tài khoản ngân hàng"
          value={fmtInt(bank.total_accounts)}
          sub={`${fmtInt(bank.onboarded_accounts)} mở qua eKYC · ${fmtInt(bank.background_accounts)} nền`}
        />
        <StatTile
          label="Giao dịch đã nạp"
          value={fmtInt(bank.transactions_count)}
          sub={
            bank.transactions_count === 0
              ? "Chưa nạp (giai đoạn eKYC sạch)"
              : "Đã chuẩn hoá thời gian & fx_v1"
          }
        />
        <StatTile
          label="Cảnh báo AML (XGBoost)"
          value={fmtInt(totalAlerts)}
          sub={
            replay.days.length > 0
              ? `Qua ${replay.days.length} ngày phát lại`
              : "Chưa chạy phát lại"
          }
        />
      </div>

      <ol className="mt-2 flex flex-col">
        {/* Stage 1: eKYC */}
        <Stage
          step={1}
          title="Định danh eKYC (Dự đoán thật, 0 giao dịch)"
          status={
            onboarding.checks_jobs_active > 0
              ? `${onboarding.checks_jobs_active} đang chấm`
              : undefined
          }
          description="Mỗi hồ sơ đi qua 10 bước kiểm tra (#1–#10), quy tắc R1–R6 và hàng đợi HITL; không gán sẵn kết quả."
        >
          <div className="flex flex-wrap items-center gap-2">
            <fieldset
              className="inline-flex rounded-md bg-muted p-0.5 text-xs"
              aria-label="Số hồ sơ"
            >
              {([8, 16, "all"] as const).map((opt) => (
                <button
                  key={String(opt)}
                  type="button"
                  onClick={() => setSeedCount(opt)}
                  className={cn(
                    "rounded-[5px] px-2.5 py-1 font-medium transition-colors",
                    seedCount === opt
                      ? "bg-card text-foreground shadow-xs ring-1 ring-border"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {opt === "all"
                    ? `Tất cả (${onboarding.cohort_available})`
                    : `${opt} hồ sơ`}
                </button>
              ))}
            </fieldset>

            <LoadingButton
              size="sm"
              variant={next === 1 ? "default" : "outline"}
              loading={seedMut.isPending}
              disabled={onboarding.cohort_available === 0}
              onClick={() => seedMut.mutate(effectiveSeedCount)}
            >
              <Users className="size-3.5" />
              Chạy loạt hồ sơ thử nghiệm eKYC
            </LoadingButton>

            <div className="ml-auto flex flex-wrap gap-1">
              <Button size="sm" variant="ghost" asChild>
                <Link to="/dashboard">
                  Mở hàng chờ ({onboarding.open_cases})
                </Link>
              </Button>
              <Button size="sm" variant="ghost" asChild>
                <Link to="/accounts">
                  Tài khoản đã mở ({bank.onboarded_accounts})
                </Link>
              </Button>
            </div>
          </div>

          <div className="grid gap-4 border-t border-border-subtle pt-4 sm:grid-cols-5">
            <Fact label="Đang kiểm tra" value={onboarding.submitted} />
            <Fact
              label="Tự động Xanh (GREEN)"
              value={onboarding.approved}
              className="text-outcome-green-fg"
            />
            <Fact
              label="Vào hàng chờ (AMBER/RED)"
              value={onboarding.in_review}
              className="text-outcome-amber-fg"
            />
            <Fact label="Hồ sơ HITL đang mở" value={onboarding.open_cases} />
            <Fact label="HITL đã quyết định" value={onboarding.decided_cases} />
          </div>
        </Stage>

        {/* Stage 2: Ingest, dynamic N - K binding, currency & time normalization */}
        <Stage
          step={2}
          title="Nạp dữ liệu, Gắn động N − K tài khoản & Chuẩn hoá tiền tệ / thời gian"
          status={
            ingestRunning
              ? "Đang nạp nền"
              : bank.transactions_count > 0
                ? "Đã nạp"
                : "Chưa nạp"
          }
          description="Đọc HI-Small_Trans.csv, bỏ nhãn rửa tiền, gắn K tài khoản đã duyệt eKYC và điền N − K tài khoản nền."
          action={
            bank.transactions_count === 0 ? (
              <LoadingButton
                size="sm"
                variant={next === 2 ? "default" : "outline"}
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
            )
          }
        >
          <p className="rounded-md bg-muted px-3 py-2 text-[13px]">
            Công thức gắn động:{" "}
            <strong className="font-semibold tabular-nums">
              N − {fmtInt(bank.onboarded_accounts)}
            </strong>{" "}
            <span className="text-muted-foreground">
              (giữ nguyên {fmtInt(bank.onboarded_accounts)} tài khoản đã duyệt
              từ Giai đoạn 1, điền phần còn lại làm nền)
            </span>
          </p>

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
                <p className="rounded-md bg-outcome-red-bg px-3 py-2 text-xs text-outcome-red-fg">
                  {bank.latest_ingest.error}
                </p>
              )}
            </div>
          )}

          {bank.latest_ingest && bank.latest_ingest.status === "done" && (
            <div className="grid gap-6 border-t border-border-subtle pt-4 lg:grid-cols-2">
              <div className="flex flex-col gap-3">
                <h3 className="text-xs font-medium text-muted-foreground">
                  Kết quả làm sạch & phân tách theo ngày
                </h3>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
                  <Fact
                    label="Dòng gốc / Đã nạp"
                    value={`${fmtInt(bank.latest_ingest.raw_rows)} → ${fmtInt(bank.latest_ingest.ingested_rows)}`}
                  />
                  <Fact
                    label="Bỏ đuôi sau 10/9 (rửa tiền lẻ)"
                    value={`${fmtInt(bank.latest_ingest.tail_dropped)} dòng`}
                  />
                  <Fact
                    label="Tài khoản eKYC được gắn"
                    value={fmtInt(bank.latest_ingest.onboarded_bound)}
                  />
                  <Fact
                    label="Tài khoản nền (N − K)"
                    value={`${fmtInt(bank.latest_ingest.background_accounts)} (+${bank.latest_ingest.spare_slots} dự phòng)`}
                  />
                </dl>
                {bank.latest_ingest.day_stats.length > 0 && (
                  <div className="grid grid-cols-5 gap-1.5 text-xs">
                    {bank.latest_ingest.day_stats.map((d) => (
                      <div
                        key={d.day}
                        className="rounded-md border border-border-subtle px-2 py-1.5 tabular-nums"
                      >
                        <div className="font-medium">{d.day.slice(5)}</div>
                        <div className="text-muted-foreground">
                          {fmtInt(d.rows)}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {d.part}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-col gap-3">
                <h3 className="text-xs font-medium text-muted-foreground">
                  Chuẩn hoá tiền tệ ({fx.version} → {fx.base} ·{" "}
                  {fx.currency_count} loại tiền)
                </h3>
                <div className="max-h-56 overflow-y-auto rounded-md border">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="sticky top-0 border-b bg-muted text-left text-muted-foreground">
                      <tr>
                        <th className="px-3 py-1.5 font-medium">Tiền tệ</th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          Đơn vị / 1 USD
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border-subtle">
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
        </Stage>

        {/* Stage 3: Live day-by-day XGBoost replay */}
        <Stage
          step={3}
          title="Chạy toàn bộ giao dịch qua Mô hình & XGBoost theo từng ngày"
          status={
            replay.run_id ? `${replay.days.length} / 4 ngày` : "Chưa khởi tạo"
          }
          description="Mỗi ngày qua đặc trưng đồ thị 3 ngày, quy tắc tốc độ, XGBoost r04 (ngưỡng 0,0529 tại FAR 0,1%), TreeSHAP, Agent và PSI."
        >
          <div className="flex flex-wrap items-end gap-2">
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
                className="h-8 w-44 text-[13px] text-foreground"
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
              variant={next === 3 ? "default" : "outline"}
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
              variant="ghost"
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
            <div className="flex items-center gap-2 rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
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
                      "flex flex-col gap-2 rounded-md border p-3.5 text-xs",
                      played
                        ? "bg-card"
                        : "border-dashed text-muted-foreground",
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-foreground tabular-nums">
                        Ngày {idx + 1} · {fileDay.slice(5)}
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        {kindLabel}
                      </span>
                    </div>
                    {played ? (
                      <>
                        <div className="text-muted-foreground tabular-nums">
                          Nghiệp vụ: {played.business_date}
                        </div>
                        <div className="grid grid-cols-2 gap-2 pt-1">
                          <Fact
                            label="Giao dịch"
                            value={fmtInt(played.txn_count ?? 0)}
                          />
                          <Fact
                            label="Cảnh báo"
                            value={fmtInt(played.alerts)}
                            className="text-outcome-red-fg"
                          />
                        </div>
                        <div className="flex items-center justify-between border-t border-border-subtle pt-2 tabular-nums">
                          <span className="text-muted-foreground">
                            PSI:{" "}
                            {played.score_psi != null
                              ? played.score_psi.toFixed(4)
                              : "—"}
                          </span>
                          {played.drift_flagged && (
                            <span className="inline-flex items-center gap-1 text-outcome-amber-fg">
                              <AlertTriangle className="size-3" />
                              Trôi dạt
                            </span>
                          )}
                        </div>
                      </>
                    ) : (
                      <p className="py-3 text-center">Chưa chạy</p>
                    )}
                  </div>
                )
              },
            )}
          </div>
        </Stage>

        {/* Stage 4: Flagged Phase 1 onboarded accounts & final links */}
        <Stage
          step={4}
          last
          title="Kết quả: Tài khoản eKYC bị mô hình phát hiện & Hàng đợi thẩm định"
          status={`${flagged_onboarded.length} tài khoản eKYC bị gắn cờ`}
          description="Tài khoản đã duyệt eKYC nhưng có giao dịch rửa tiền khi phát lại; điều tra bằng SHAP & Agent rồi quyết định khoá."
        >
          {flagged_onboarded.length === 0 ? (
            <p className="rounded-md border border-dashed py-8 text-center text-[13px] text-muted-foreground">
              Chưa có tài khoản eKYC nào bị cảnh báo. Hãy nạp dữ liệu (Bước 2)
              và chạy ít nhất Ngày 1 (Bước 3).
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-[13px]">
                <thead className="border-b bg-muted/60 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="h-9 px-3 font-medium">Chủ tài khoản</th>
                    <th className="h-9 px-3 font-medium">Số tài khoản</th>
                    <th className="h-9 px-3 text-right font-medium">
                      Điểm XGBoost
                    </th>
                    <th className="h-9 px-3 font-medium">Trạng thái</th>
                    <th className="h-9 px-3 text-right font-medium">
                      Điều tra
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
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
                      <td className="px-3 py-2.5 font-mono text-xs text-muted-foreground">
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
                          <span className="inline-flex items-center gap-1 text-outcome-red-fg">
                            <ShieldAlert className="size-3.5" />
                            Hạn chế ({acc.open_alerts} chờ)
                          </span>
                        ) : (
                          <span className="text-outcome-green-fg">
                            Đang hoạt động
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          {acc.case_ids[0] && (
                            <Button size="sm" variant="outline" asChild>
                              <Link
                                to="/network/alerts/$alertId"
                                params={{ alertId: acc.case_ids[0] }}
                                onMouseEnter={() =>
                                  void qc.prefetchQuery({
                                    queryKey: ["alert", acc.case_ids[0]],
                                    queryFn: () => getAlert(acc.case_ids[0]),
                                    staleTime: 30_000,
                                  })
                                }
                                onFocus={() =>
                                  void qc.prefetchQuery({
                                    queryKey: ["alert", acc.case_ids[0]],
                                    queryFn: () => getAlert(acc.case_ids[0]),
                                    staleTime: 30_000,
                                  })
                                }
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

          <div className="flex flex-col gap-2 border-t border-border-subtle pt-4">
            <h3 className="text-xs font-medium text-muted-foreground">
              Chuyển nhanh đến kết quả
            </h3>
            <div className="grid gap-2 sm:grid-cols-3">
              {(
                [
                  ["/dashboard", "Hàng chờ cảnh báo & SHAP"],
                  ["/accounts", "Danh sách tài khoản"],
                  ["/overview", "Tổng quan & LLM Traces"],
                ] as const
              ).map(([to, label]) => (
                <Link
                  key={to}
                  to={to}
                  className="flex items-center justify-between rounded-md border px-3.5 py-2.5 text-[13px] transition-colors hover:bg-accent"
                >
                  <span>{label}</span>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                </Link>
              ))}
            </div>
          </div>
        </Stage>
      </ol>
    </div>
  )
}
