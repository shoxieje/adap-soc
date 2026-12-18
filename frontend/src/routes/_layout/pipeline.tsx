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
import { Bars } from "@/components/Common/Bars"
import type { DonutSegment } from "@/components/Common/Donut"
import { PageHeader } from "@/components/Common/PageHeader"
import { ShareBar } from "@/components/Common/ShareBar"
import { Chip } from "@/components/Data/Chip"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { Progress } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import { ms, score } from "@/lib/format"
import { intlLocale, t, tx as txStatic, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/pipeline")({
  component: PipelinePage,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.operations")} · Adap SOC` }] }),
})

const fmtInt = (n: number) => n.toLocaleString(intlLocale())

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
        JOB_IN_PROGRESS: txStatic(
          "A background task is already running (eKYC checks or data load). Please wait until it finishes and try again.",
          "Đang có tác vụ chạy nền (kiểm tra eKYC hoặc nạp dữ liệu). Vui lòng đợi xong rồi thử lại.",
        ),
        COHORT_NOT_FOUND: txStatic(
          "Sample onboarding cohort not found on the server.",
          "Không tìm thấy bộ hồ sơ mẫu tổng hợp trên máy chủ.",
        ),
        BANK_ALREADY_POPULATED: txStatic(
          "Transaction data is already loaded. Use Reload if you want to load it again.",
          "Dữ liệu giao dịch đã được nạp. Dùng nút Nạp lại nếu muốn tải lại.",
        ),
        POPULATE_IN_PROGRESS: txStatic(
          "Bank data loading is currently in progress.",
          "Tác vụ nạp dữ liệu ngân hàng đang chạy.",
        ),
        ADVANCE_IN_PROGRESS: txStatic(
          "The previous business day is still being processed.",
          "Ngày giao dịch trước đó đang được xử lý.",
        ),
        NO_RUN: txStatic(
          "The business clock has not been initialized yet.",
          "Chưa khởi tạo đồng hồ nghiệp vụ.",
        ),
        REPLAY_DONE: txStatic(
          "All replay days have already been processed.",
          "Đã chạy hết tất cả các ngày phát lại.",
        ),
      }
      return map[code] ?? code
    }
    if (typeof detail === "string") return detail
    return err.message
  }
  return err instanceof Error
    ? err.message
    : txStatic("An error occurred.", "Đã xảy ra lỗi.")
}

const INGEST_STAGES: { key: string; en: string; vi: string; pct: number }[] = [
  { key: "reading_csv", en: "Reading source file", vi: "Đọc tệp gốc", pct: 20 },
  {
    key: "binding_accounts",
    en: "Linking accounts",
    vi: "Gắn tài khoản",
    pct: 45,
  },
  {
    key: "normalizing",
    en: "Normalizing currency & time",
    vi: "Chuẩn hoá tiền tệ & thời gian",
    pct: 65,
  },
  {
    key: "loading_transactions",
    en: "Loading transactions",
    vi: "Nạp giao dịch",
    pct: 85,
  },
  { key: "indexing", en: "Indexing", vi: "Đánh chỉ mục", pct: 95 },
  { key: "done", en: "Complete", vi: "Hoàn tất", pct: 100 },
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
          <div className="flex min-w-0 flex-1 basis-72 flex-col gap-1">
            <h2 className="text-base font-medium">{title}</h2>
            <p className="text-[13px] text-muted-foreground">{description}</p>
          </div>
          {(status || action) && (
            <div className="flex max-w-full flex-wrap items-center gap-2">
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

/** A figure over its chart: what the number is made of, or how it spreads over the days. */
function Tile({
  label,
  value,
  children,
}: {
  label: string
  value: ReactNode
  children: ReactNode
}) {
  return (
    <section className="flex min-w-0 flex-col gap-3 rounded-lg border bg-card px-5 py-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-xs font-medium text-muted-foreground">{label}</h2>
        <span className="text-[28px] leading-tight font-semibold tracking-tight tabular-nums">
          {value}
        </span>
      </div>
      <div className="min-h-18">{children}</div>
    </section>
  )
}

function TileEmpty({ children }: { children: ReactNode }) {
  return (
    <p className="flex h-18 items-center justify-center rounded-md border border-dashed text-xs text-muted-foreground">
      {children}
    </p>
  )
}

/** Every onboarding session by where it stands; sessions in no named state are still filling
 * in the form. */
function onboardingSegments(o: PipelineStatus["onboarding"]): DonutSegment[] {
  const named = o.approved + o.in_review + o.submitted + o.retake
  const segments: DonutSegment[] = [
    {
      id: "approved",
      name: txStatic("Green", "Xanh"),
      value: o.approved,
      color: "var(--outcome-green)",
    },
    {
      id: "in_review",
      name: txStatic("Sent for staff review", "Chuyển nhân viên duyệt"),
      value: o.in_review,
      color: "var(--outcome-amber)",
    },
    {
      id: "submitted",
      name: txStatic("Checking", "Đang kiểm tra"),
      value: o.submitted,
      color: "var(--data-1)",
    },
    {
      id: "retake",
      name: txStatic("Retake ID photo", "Chụp lại thẻ"),
      value: o.retake,
      color: "var(--data-other)",
    },
  ]
  return o.total > named
    ? [
        ...segments,
        {
          id: "in_progress",
          name: txStatic("In progress", "Đang nộp"),
          value: o.total - named,
          color: "var(--data-2)",
        },
      ]
    : segments
}

const dayMonth = (day: string) => {
  const [, m, d] = day.split("-").map(Number)
  return `${d}/${m}`
}

const REPLAY_DAYS = ["2022-09-07", "2022-09-08", "2022-09-09", "2022-09-10"]
/** The onboarding checks every case runs (backend `ekyc/checks/registry.py`). */
const CHECK_COUNT = 12

function getQuickLinks(txFn: (en: string, vi: string) => string) {
  return [
    ["/network", txFn("AML Alerts", "Cảnh báo rửa tiền")],
    ["/accounts", txFn("Account list", "Danh sách tài khoản")],
    ["/overview", txFn("Overview", "Tổng quan")],
  ] as const
}

function getStageText(txFn: (en: string, vi: string) => string) {
  return {
    1: {
      title: txFn(
        "eKYC onboarding (live checks, before transactions)",
        "Mở tài khoản eKYC (kiểm tra thật, chưa có giao dịch)",
      ),
      description: txFn(
        `Each application runs through ${CHECK_COUNT} automated checks and policy rules; borderline cases go to staff review. Outcomes are never pre-assigned.`,
        `Mỗi hồ sơ qua ${CHECK_COUNT} bước kiểm tra tự động và các quy tắc quyết định; hồ sơ chưa rõ chuyển cho nhân viên duyệt. Không gán sẵn kết quả.`,
      ),
    },
    2: {
      title: txFn(
        "Load transactions, link accounts & normalize currency and time",
        "Nạp giao dịch, gắn tài khoản & chuẩn hoá tiền tệ, thời gian",
      ),
      description: txFn(
        "Reads the IBM AML sample transaction dataset, strips ground-truth labels, binds accounts opened via eKYC, and fills the rest with background accounts.",
        "Đọc bộ giao dịch mẫu IBM AML, bỏ nhãn rửa tiền, giữ các tài khoản vừa mở qua eKYC và điền phần còn lại bằng tài khoản nền.",
      ),
    },
    3: {
      title: txFn(
        "Daily AML risk scoring",
        "Mô hình chấm điểm rửa tiền từng ngày giao dịch",
      ),
      description: txFn(
        "Each day, the model scores accounts using their 3-day transfer network and transaction velocity, keeping false alarms under 0.1%. Every alert includes risk factors and an investigation note.",
        "Mỗi ngày, mô hình chấm từng tài khoản theo mạng lưới chuyển tiền 3 ngày gần nhất và tốc độ giao dịch; báo động nhầm dưới 0,1%. Mỗi cảnh báo kèm lý do và ghi chú điều tra.",
      ),
    },
    4: {
      title: txFn(
        "Results: eKYC accounts flagged by the AML model",
        "Kết quả: tài khoản eKYC bị mô hình gắn cờ",
      ),
      description: txFn(
        "Accounts that passed eKYC but later showed suspicious transactions; staff review risk factors and investigation notes before deciding whether to lock.",
        "Tài khoản đã qua eKYC nhưng có giao dịch đáng ngờ; nhân viên xem lý do, ghi chú điều tra rồi quyết định khoá.",
      ),
    },
  } as const
}

function TileFigureSkeleton({ width = "w-16" }: { width?: string }) {
  return (
    <span className="flex h-[35px] items-center">
      <Skeleton className={cn("h-7", width)} />
    </span>
  )
}

function getTileLabels(txFn: (en: string, vi: string) => string) {
  return [
    txFn("eKYC applications", "Hồ sơ eKYC"),
    txFn("Bank accounts", "Tài khoản ngân hàng"),
    txFn("Loaded transactions", "Giao dịch đã nạp"),
    txFn("AML alerts", "Cảnh báo AML"),
  ] as const
}

function PipelineSkeleton() {
  const { tx } = useI18n()
  const tileLabels = getTileLabels(tx)
  const stageText = getStageText(tx)
  const quickLinks = getQuickLinks(tx)
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {tileLabels.map((label) => (
          <Tile
            key={label}
            label={label}
            value={<TileFigureSkeleton width="w-20" />}
          >
            <Skeleton className="h-18 w-full" />
          </Tile>
        ))}
      </div>

      <ol className="mt-2 flex flex-col">
        <Stage
          step={1}
          title={stageText[1].title}
          description={stageText[1].description}
        >
          <div className="flex flex-wrap items-center gap-2">
            <Skeleton className="h-8 w-56 rounded-md" />
            <Skeleton className="h-8 w-52 rounded-md" />
          </div>
          <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
            <h3 className="text-xs font-medium text-muted-foreground">
              {tx(
                "Applications sent for staff review",
                "Hồ sơ chuyển nhân viên duyệt",
              )}
            </h3>
            <Skeleton className="h-2 w-full rounded-full" />
            <Skeleton className="h-4 w-56" />
          </div>
        </Stage>

        <Stage
          step={2}
          title={stageText[2].title}
          description={stageText[2].description}
        >
          <div className="rounded-md bg-muted px-3 py-2">
            <Skeleton className="h-5 w-80 max-w-full" />
          </div>
        </Stage>

        <Stage
          step={3}
          title={stageText[3].title}
          description={stageText[3].description}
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
                    {tx(
                      `Day ${idx + 1} · ${fileDay.slice(5)}`,
                      `Ngày ${idx + 1} · ${fileDay.slice(5)}`,
                    )}
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {idx < 2
                      ? tx("Validation", "Kiểm định")
                      : tx("Test", "Kiểm tra")}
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
          title={stageText[4].title}
          description={stageText[4].description}
        >
          <div className="rounded-md border border-dashed px-4 py-8">
            <Skeleton className="mx-auto h-4 w-96 max-w-full" />
          </div>
          <div className="flex flex-col gap-2 border-t border-border-subtle pt-4">
            <h3 className="text-xs font-medium text-muted-foreground">
              {tx("Jump to results", "Chuyển nhanh đến kết quả")}
            </h3>
            <div className="grid gap-2 sm:grid-cols-3">
              {quickLinks.map(([to, label]) => (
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

/** A background job (checks, ingest, replay) is still writing cases or alerts. */
const jobsBusy = (d: PipelineStatus) =>
  d.onboarding.checks_jobs_active > 0 ||
  d.onboarding.submitted > 0 ||
  d.bank.ingest_job === "queued" ||
  d.bank.ingest_job === "running" ||
  d.replay.job === "queued" ||
  d.replay.job === "running"

function PipelinePage() {
  const { tx, t, intlLocale: localeTag } = useI18n()
  const tileLabels = getTileLabels(tx)
  const stageText = getStageText(tx)
  const quickLinks = getQuickLinks(tx)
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
      return jobsBusy(d) || autoAdvance ? 2000 : 10000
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
        tx(
          `Queued ${res.enqueued} applications for verification.`,
          `Đã đưa ${res.enqueued} hồ sơ vào hàng đợi kiểm tra.`,
        ),
      )
      if (res.rejected.length > 0) {
        toast.warning(
          tx(
            `Skipped ${res.rejected.length} applications with rejected photos: ${res.rejected.join(", ")}`,
            `Bỏ qua ${res.rejected.length} hồ sơ có ảnh bị từ chối: ${res.rejected.join(", ")}`,
          ),
        )
      }
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const populateMut = useMutation({
    mutationFn: (replace: boolean) => populateBank(replace),
    onSuccess: () => {
      toast.success(
        tx(
          "Started loading bank data and linking accounts.",
          "Đã bắt đầu nạp dữ liệu & gắn tài khoản ngân hàng.",
        ),
      )
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const clockResetMut = useMutation({
    mutationFn: (start: string) => resetReplayClock(start),
    onSuccess: () => {
      setAutoAdvance(false)
      toast.success(
        tx("Set the replay start date.", "Đã đặt ngày bắt đầu phát lại."),
      )
      refresh()
    },
    onError: (err) => toast.error(apiErrorMessage(err)),
  })

  const requestedDate = useRef<string | null>(null)
  const advanceMut = useMutation({
    mutationFn: advanceReplayClock,
    onSuccess: (res) => {
      toast.success(
        tx(
          `Scheduled scoring for ${res.business_date}.`,
          `Đã xếp lịch chấm ngày ${res.business_date}.`,
        ),
      )
      refresh()
    },
    onError: (err) => {
      requestedDate.current = null
      setAutoAdvance(false)
      toast.error(apiErrorMessage(err))
    },
  })

  const data = query.data

  // The jobs write after the click's own refresh: refresh the queue (and the menu's counts)
  // again when they finish.
  const wasBusy = useRef(false)
  useEffect(() => {
    if (!data) return
    const busy = jobsBusy(data)
    if (wasBusy.current && !busy) {
      qc.invalidateQueries({ queryKey: ["queue"] })
      qc.invalidateQueries({ queryKey: ["accounts"] })
    }
    wasBusy.current = busy
  }, [data, qc])

  useEffect(() => {
    if (!autoAdvance || !data) return
    const { replay } = data
    if (replay.job === "failed") {
      setAutoAdvance(false)
      toast.error(txStatic("Replay task failed.", "Tác vụ phát lại bị lỗi."))
      return
    }
    if (replay.next_business_date === null) {
      if (replay.job === null) {
        setAutoAdvance(false)
        toast.success(
          txStatic(
            "Finished scoring all days.",
            "Đã chấm xong toàn bộ các ngày.",
          ),
        )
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
      title={tx("Data & Model Operations", "Vận hành dữ liệu & mô hình")}
      description={tx(
        "eKYC onboarding → load bank transactions → daily AML risk scoring.",
        "Mở tài khoản eKYC → nạp giao dịch ngân hàng → mô hình chấm rửa tiền từng ngày.",
      )}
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
          {tx("Refresh", "Làm mới")}
        </Button>
      }
    />
  )

  if (query.isError && !data) {
    return (
      <div className="flex flex-col gap-6 pb-12">
        {header}
        <div className="flex items-center gap-3 rounded-lg border bg-card px-5 py-4 text-sm text-muted-foreground">
          <span>
            {tx(
              "Could not load operations status.",
              "Không tải được trạng thái vận hành.",
            )}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void query.refetch()}
          >
            {t("common.retry")}
          </Button>
        </div>
      </div>
    )
  }

  if (query.isPending || !data) {
    return (
      <div className="flex flex-col gap-6 pb-12">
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
  const dayStats =
    bank.latest_ingest?.status === "done" ? bank.latest_ingest.day_stats : []
  const effectiveSeedCount =
    seedCount === "all"
      ? undefined
      : Math.min(seedCount, onboarding.cohort_available || seedCount)

  // The one primary button on the page is the next step of the run.
  const next =
    onboarding.total === 0 ? 1 : bank.transactions_count === 0 ? 2 : 3

  return (
    <div className="flex flex-col gap-6 pb-12">
      {header}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label={tileLabels[0]} value={fmtInt(onboarding.total)}>
          <ShareBar
            label={tx(
              "eKYC applications by status",
              "Hồ sơ eKYC theo trạng thái",
            )}
            segments={onboardingSegments(onboarding)}
            format={fmtInt}
          />
        </Tile>
        <Tile label={tileLabels[1]} value={fmtInt(bank.total_accounts)}>
          <ShareBar
            label={tx(
              "Bank accounts by source",
              "Tài khoản ngân hàng theo nguồn",
            )}
            format={fmtInt}
            segments={[
              {
                id: "onboarded",
                name: tx("Opened via eKYC", "Mở qua eKYC"),
                value: bank.onboarded_accounts,
                color: "var(--data-1)",
              },
              {
                id: "background",
                name: tx("Background", "Nền"),
                value: bank.background_accounts,
                color: "var(--data-other)",
              },
            ]}
          />
        </Tile>
        <Tile label={tileLabels[2]} value={fmtInt(bank.transactions_count)}>
          {dayStats.length > 0 ? (
            <Bars
              label={tx(
                "Loaded transactions by day",
                "Giao dịch đã nạp theo ngày",
              )}
              className="h-18"
              bars={dayStats.map((d) => ({
                key: d.day,
                label: dayMonth(d.day),
                value: d.rows,
                shown: `${fmtInt(d.rows)} · ${
                  d.part === "validation"
                    ? tx("Validation", "Kiểm định")
                    : tx("Test", "Kiểm tra")
                }`,
              }))}
            />
          ) : (
            <TileEmpty>{tx("Not loaded", "Chưa nạp")}</TileEmpty>
          )}
        </Tile>
        <Tile label={tileLabels[3]} value={fmtInt(totalAlerts)}>
          {replay.days.length > 0 ? (
            <Bars
              label={tx("Alerts by replay day", "Cảnh báo theo ngày phát lại")}
              className="h-18"
              color="bg-outcome-amber"
              bars={REPLAY_DAYS.map((fileDay) => {
                const played = replay.days.find((d) => d.day === fileDay)
                return {
                  key: fileDay,
                  label: dayMonth(fileDay),
                  value: played?.alerts ?? 0,
                  shown: played
                    ? fmtInt(played.alerts)
                    : tx("Not run", "Chưa chạy"),
                }
              })}
            />
          ) : (
            <TileEmpty>
              {tx("Replay not started", "Chưa chạy phát lại")}
            </TileEmpty>
          )}
        </Tile>
      </div>

      <ol className="mt-2 flex flex-col">
        {/* Stage 1: eKYC */}
        <Stage
          step={1}
          title={stageText[1].title}
          status={
            onboarding.checks_jobs_active > 0
              ? tx(
                  `${onboarding.checks_jobs_active} checking`,
                  `${onboarding.checks_jobs_active} đang chấm`,
                )
              : undefined
          }
          description={stageText[1].description}
        >
          <div className="flex flex-wrap items-center gap-2">
            <fieldset
              className="inline-flex rounded-md bg-muted p-0.5 text-xs"
              aria-label={tx("Number of applications", "Số hồ sơ")}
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
                    ? tx(
                        `All (${onboarding.cohort_available})`,
                        `Tất cả (${onboarding.cohort_available})`,
                      )
                    : tx(`${opt} cases`, `${opt} hồ sơ`)}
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
              {tx("Run sample eKYC batch", "Chạy loạt hồ sơ thử nghiệm eKYC")}
            </LoadingButton>

            <div className="ml-auto flex flex-wrap gap-1">
              <Button size="sm" variant="ghost" asChild>
                <Link to="/dashboard">
                  {tx(
                    `Open queue (${onboarding.open_cases})`,
                    `Mở hàng chờ (${onboarding.open_cases})`,
                  )}
                </Link>
              </Button>
              <Button size="sm" variant="ghost" asChild>
                <Link to="/accounts">
                  {tx(
                    `Opened accounts (${bank.onboarded_accounts})`,
                    `Tài khoản đã mở (${bank.onboarded_accounts})`,
                  )}
                </Link>
              </Button>
            </div>
          </div>

          <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
            <h3 className="text-xs font-medium text-muted-foreground">
              {tx(
                "Applications sent for staff review",
                "Hồ sơ chuyển nhân viên duyệt",
              )}
            </h3>
            <ShareBar
              label={tx(
                "Applications sent for staff review",
                "Hồ sơ chuyển nhân viên duyệt",
              )}
              format={fmtInt}
              segments={[
                {
                  id: "open",
                  name: tx("Open", "Đang mở"),
                  value: onboarding.open_cases,
                  color: "var(--outcome-amber)",
                },
                {
                  id: "decided",
                  name: tx("Decided", "Đã quyết định"),
                  value: onboarding.decided_cases,
                  color: "var(--data-other)",
                },
              ]}
            />
          </div>
        </Stage>

        {/* Stage 2: Ingest, dynamic N - K binding, currency & time normalization */}
        <Stage
          step={2}
          title={stageText[2].title}
          status={
            ingestRunning
              ? tx("Loading in background", "Đang nạp nền")
              : bank.transactions_count > 0
                ? tx("Loaded", "Đã nạp")
                : tx("Not loaded", "Chưa nạp")
          }
          description={stageText[2].description}
          action={
            bank.transactions_count === 0 ? (
              <LoadingButton
                size="sm"
                variant={next === 2 ? "default" : "outline"}
                loading={populateMut.isPending || ingestRunning}
                onClick={() => populateMut.mutate(false)}
              >
                <Database className="size-3.5" />
                {tx(
                  "Load & clean transactions",
                  "Nạp & làm sạch dữ liệu giao dịch",
                )}
              </LoadingButton>
            ) : (
              <LoadingButton
                size="sm"
                variant="outline"
                loading={populateMut.isPending || ingestRunning}
                onClick={() => populateMut.mutate(true)}
              >
                <RefreshCw className="size-3.5" />
                {tx(
                  "Reload (keep eKYC accounts)",
                  "Nạp lại (giữ nguyên tài khoản eKYC)",
                )}
              </LoadingButton>
            )
          }
        >
          <p className="rounded-md bg-muted px-3 py-2 text-[13px]">
            <strong className="font-semibold tabular-nums">
              {tx(
                `Keeping ${fmtInt(bank.onboarded_accounts)} eKYC accounts`,
                `Giữ nguyên ${fmtInt(bank.onboarded_accounts)} tài khoản eKYC`,
              )}
            </strong>{" "}
            <span className="text-muted-foreground">
              {tx(
                "from Step 1; all remaining accounts in the dataset are background accounts.",
                "từ Bước 1; các tài khoản còn lại trong dữ liệu là tài khoản nền.",
              )}
            </span>
          </p>

          {(ingestRunning || bank.latest_ingest) && (
            <div className="flex flex-col gap-3">
              <Progress
                value={ingestProgress(bank.latest_ingest)}
                className="bg-muted *:data-[slot=progress-indicator]:bg-data-1"
              />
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
                        {tx(s.en, s.vi)}
                      </span>
                    )
                  })}
                </div>
                {bank.latest_ingest?.duration_ms != null && (
                  <span className="tabular-nums">
                    {ms(bank.latest_ingest.duration_ms)}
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
                  {tx("Cleaning summary", "Kết quả làm sạch")}
                </h3>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
                  <Fact
                    label={tx("Raw / Loaded rows", "Dòng gốc / Đã nạp")}
                    value={`${fmtInt(bank.latest_ingest.raw_rows)} → ${fmtInt(bank.latest_ingest.ingested_rows)}`}
                  />
                  <Fact
                    label={tx(
                      "Rows after Sep 10 removed",
                      "Đã bỏ các dòng sau 10/9",
                    )}
                    value={tx(
                      `${fmtInt(bank.latest_ingest.tail_dropped)} rows`,
                      `${fmtInt(bank.latest_ingest.tail_dropped)} dòng`,
                    )}
                  />
                  <Fact
                    label={tx(
                      "Linked eKYC accounts",
                      "Tài khoản eKYC được gắn",
                    )}
                    value={fmtInt(bank.latest_ingest.onboarded_bound)}
                  />
                  <Fact
                    label={tx("Background accounts", "Tài khoản nền")}
                    value={tx(
                      `${fmtInt(bank.latest_ingest.background_accounts)} (+${bank.latest_ingest.spare_slots} reserve)`,
                      `${fmtInt(bank.latest_ingest.background_accounts)} (+${bank.latest_ingest.spare_slots} dự phòng)`,
                    )}
                  />
                </dl>
              </div>

              {fx.rates.length > 0 && (
                <div className="flex flex-col gap-3">
                  <h3 className="text-xs font-medium text-muted-foreground">
                    {tx(
                      `Converted to ${fx.base} (${fx.currency_count} currencies)`,
                      `Quy đổi về ${fx.base} (${fx.currency_count} loại tiền)`,
                    )}
                  </h3>
                  <div className="max-h-56 overflow-y-auto rounded-md border">
                    <table className="w-full text-xs tabular-nums">
                      <thead className="sticky top-0 border-b bg-muted text-left text-muted-foreground">
                        <tr>
                          <th className="px-3 py-1.5 font-medium">
                            {tx("Currency", "Tiền tệ")}
                          </th>
                          <th className="px-3 py-1.5 text-right font-medium">
                            {tx("Rate per 1 USD", "Tỷ giá trên 1 USD")}
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border-subtle">
                        {fx.rates.map((r) => (
                          <tr key={r.currency}>
                            <td className="px-3 py-1.5">{r.currency}</td>
                            <td className="px-3 py-1.5 text-right text-muted-foreground">
                              {Number(r.units_per_usd).toLocaleString(
                                localeTag,
                                {
                                  maximumSignificantDigits: 6,
                                },
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </Stage>

        {/* Stage 3: Live day-by-day XGBoost replay */}
        <Stage
          step={3}
          title={stageText[3].title}
          status={
            replay.run_id
              ? tx(
                  `${replay.days.length} / 4 days`,
                  `${replay.days.length} / 4 ngày`,
                )
              : tx("Not set", "Chưa đặt")
          }
          description={stageText[3].description}
        >
          <div className="flex flex-wrap items-end gap-2">
            <div className="flex flex-col gap-1">
              <label
                htmlFor="pipeline-business-start"
                className="text-xs text-muted-foreground"
              >
                {tx(
                  "Starting business date (replay day 1)",
                  "Ngày nghiệp vụ bắt đầu (ngày 1 phát lại)",
                )}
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
              {tx("Set start date", "Đặt ngày bắt đầu")}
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
                ? tx("Start date not set", "Chưa đặt ngày bắt đầu")
                : replay.next_business_date
                  ? tx(
                      `Score ${replay.next_business_date}`,
                      `Chấm ngày ${replay.next_business_date}`,
                    )
                  : tx("All 4 days completed", "Đã chạy xong 4 ngày")}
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
                ? tx("Auto-running…", "Đang chạy tự động...")
                : tx("Run all remaining days", "Chạy toàn bộ các ngày còn lại")}
            </Button>
          </div>

          {replayRunning && (
            <div className="flex items-center gap-2 rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
              <RefreshCw className="size-3.5 animate-spin" />
              {tx(
                "Building transfer network, scoring accounts, and drafting investigation notes…",
                "Đang dựng mạng lưới chuyển tiền, chấm điểm và viết ghi chú điều tra...",
              )}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {REPLAY_DAYS.map((fileDay, idx) => {
              const played = replay.days.find((d) => d.day === fileDay)
              const kindLabel =
                idx < 2 ? tx("Validation", "Kiểm định") : tx("Test", "Kiểm tra")
              return (
                <div
                  key={fileDay}
                  className={cn(
                    "flex flex-col gap-2 rounded-md border p-3.5 text-xs",
                    played ? "bg-card" : "border-dashed text-muted-foreground",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-foreground tabular-nums">
                      {tx(
                        `Day ${idx + 1} · ${fileDay.slice(5)}`,
                        `Ngày ${idx + 1} · ${fileDay.slice(5)}`,
                      )}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {kindLabel}
                    </span>
                  </div>
                  {played ? (
                    <>
                      <div className="text-muted-foreground tabular-nums">
                        {tx(
                          `Business date: ${played.business_date}`,
                          `Nghiệp vụ: ${played.business_date}`,
                        )}
                      </div>
                      <div className="grid grid-cols-2 gap-2 pt-1">
                        <Fact
                          label={tx("Transactions", "Giao dịch")}
                          value={fmtInt(played.txn_count ?? 0)}
                        />
                        <Fact
                          label={tx("Alerts", "Cảnh báo")}
                          value={fmtInt(played.alerts)}
                          className="text-outcome-red-fg"
                        />
                      </div>
                      <div className="flex items-center justify-between border-t border-border-subtle pt-2 tabular-nums">
                        <span className="text-muted-foreground">
                          {tx(
                            `Data shift: ${score(played.score_psi, 4)}`,
                            `Độ lệch dữ liệu: ${score(played.score_psi, 4)}`,
                          )}
                        </span>
                        {played.drift_flagged && (
                          <span className="inline-flex items-center gap-1 text-outcome-amber-fg">
                            <AlertTriangle className="size-3" />
                            {tx("Shift detected", "Dữ liệu lệch")}
                          </span>
                        )}
                      </div>
                    </>
                  ) : (
                    <p className="py-3 text-center">
                      {tx("Not run", "Chưa chạy")}
                    </p>
                  )}
                </div>
              )
            })}
          </div>
        </Stage>

        {/* Stage 4: Flagged Phase 1 onboarded accounts & final links */}
        <Stage
          step={4}
          last
          title={stageText[4].title}
          status={tx(
            `${flagged_onboarded.length} flagged eKYC accounts`,
            `${flagged_onboarded.length} tài khoản eKYC bị gắn cờ`,
          )}
          description={stageText[4].description}
        >
          {flagged_onboarded.length === 0 ? (
            <p className="rounded-md border border-dashed py-8 text-center text-[13px] text-muted-foreground">
              {tx(
                "No eKYC accounts have been flagged yet. Load data (Step 2) and run at least Day 1 (Step 3).",
                "Chưa có tài khoản eKYC nào bị cảnh báo. Hãy nạp dữ liệu (Bước 2) và chạy ít nhất Ngày 1 (Bước 3).",
              )}
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-[13px]">
                <thead className="border-b bg-muted/60 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="h-9 px-3 font-medium">
                      {tx("Account holder", "Chủ tài khoản")}
                    </th>
                    <th className="h-9 px-3 font-medium">
                      {tx("Account number", "Số tài khoản")}
                    </th>
                    <th className="h-9 px-3 text-right font-medium">
                      {tx("Risk score", "Điểm rủi ro")}
                    </th>
                    <th className="h-9 px-3 font-medium">
                      {tx("Status", "Trạng thái")}
                    </th>
                    <th className="h-9 px-3 text-right font-medium">
                      {tx("Investigate", "Điều tra")}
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
                          <ScoreDot
                            score={acc.max_score}
                            alerted={acc.open_alerts > 0}
                          />
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-xs">
                        {acc.status === "locked" ? (
                          <span className="inline-flex items-center gap-1 text-outcome-red-fg">
                            <ShieldAlert className="size-3.5" />
                            {tx(
                              `Restricted (${acc.open_alerts} open)`,
                              `Hạn chế (${acc.open_alerts} chờ)`,
                            )}
                          </span>
                        ) : (
                          <span className="text-outcome-green-fg">
                            {tx("Active", "Đang hoạt động")}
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
                                {tx("Open alert", "Mở cảnh báo")}
                              </Link>
                            </Button>
                          )}
                          <Button size="sm" variant="ghost" asChild>
                            <Link
                              to="/accounts"
                              search={{ open: acc.account_id }}
                            >
                              {tx("Account", "Tài khoản")}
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
              {tx("Jump to results", "Chuyển nhanh đến kết quả")}
            </h3>
            <div className="grid gap-2 sm:grid-cols-3">
              {quickLinks.map(([to, label]) => (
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
