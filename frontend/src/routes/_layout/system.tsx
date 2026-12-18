import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowRight } from "lucide-react"

import { getHealth, getSystem } from "@/api/ekyc"
import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import { Chip } from "@/components/Data/Chip"
import {
  getPromotion,
  getServices,
  type Service,
  WHERE_LABEL,
} from "@/components/MLOps/deployment"
import { LoadError } from "@/components/MLOps/LoadError"
import { MetricTable } from "@/components/Observability/Metrics"
import { Section } from "@/components/Staff/Section"
import { Skeleton } from "@/components/ui/skeleton"
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// What this deployment runs, live (GET /api/v1/system and the health check every 15 s), then
// how a change reaches production (components/MLOps/deployment.ts).
export const Route = createFileRoute("/_layout/system")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.system")} · Adap SOC` }] }),
})

const HEALTH_EVERY_MS = 15_000

function Health() {
  const { tx, intlLocale } = useI18n()
  const clock = (ms: number) =>
    new Date(ms).toLocaleTimeString(intlLocale, { hour12: false })
  const q = useQuery({
    queryKey: ["system", "health"],
    queryFn: async () => {
      const t0 = performance.now()
      const ok = await getHealth()
      return { ok, ms: Math.round(performance.now() - t0) }
    },
    refetchInterval: HEALTH_EVERY_MS,
    retry: false,
  })
  if (q.isPending) return <TileSkeleton label="API" />
  const up = q.data?.ok === true && !q.isError
  return (
    <StatTile
      label="API"
      tone={up ? "green" : "red"}
      value={
        up ? tx("Healthy", "Hoạt động") : tx("Unreachable", "Không phản hồi")
      }
      sub={
        up
          ? tx(
              `responded in ${q.data.ms} ms at ${clock(q.dataUpdatedAt)} · rechecked every 15s`,
              `phản hồi ${q.data.ms} ms lúc ${clock(q.dataUpdatedAt)} · đo lại mỗi 15 giây`,
            )
          : tx(
              `checked at ${clock(q.errorUpdatedAt || q.dataUpdatedAt)} · retrying in 15s`,
              `đo lúc ${clock(q.errorUpdatedAt || q.dataUpdatedAt)} · thử lại sau 15 giây`,
            )
      }
    />
  )
}

function TileSkeleton({ label }: { label: string }) {
  return (
    <StatTile
      label={label}
      value={<Skeleton className="my-1 h-7 w-32" />}
      sub={<Skeleton className="h-3 w-40" />}
    />
  )
}

const LLM_NAME: Record<string, string> = { gemini: "Gemini" }

function Runtime() {
  const { tx } = useI18n()
  const q = useQuery({ queryKey: ["system"], queryFn: getSystem })
  if (q.isError)
    return (
      <LoadError
        what={tx("system information", "thông tin hệ thống")}
        onRetry={() => void q.refetch()}
      />
    )
  const d = q.data
  if (!d)
    return (
      <div className="grid gap-3 sm:grid-cols-3">
        <Health />
        {[
          tx("Environment", "Môi trường"),
          tx("Language model", "Mô hình ngôn ngữ"),
          tx("Model serving", "Chạy mô hình"),
          tx("Policy", "Chính sách"),
          tx("Pinned models", "Mô hình ghim"),
        ].map((l) => (
          <TileSkeleton key={l} label={l} />
        ))}
      </div>
    )
  const prod = d.environment === "production"
  const llmOff = d.llm_provider === "disabled"
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <Health />
      <StatTile
        label={tx("Environment", "Môi trường")}
        tone={prod ? "green" : "amber"}
        value={prod ? "Production" : "Development"}
        sub={
          prod
            ? tx("Live deployment server", "Máy chủ triển khai")
            : tx("Local development machine", "Máy phát triển")
        }
      />
      <StatTile
        label={tx("Language model", "Mô hình ngôn ngữ")}
        value={
          llmOff
            ? tx("Disabled", "Tắt")
            : (LLM_NAME[d.llm_provider] ?? d.llm_provider)
        }
        sub={
          llmOff ? (
            tx(
              "outcomes unchanged: every call has a built-in fallback",
              "kết quả giữ nguyên: mọi lượt gọi có đường dự phòng",
            )
          ) : (
            <span className="font-mono">{d.llm_model}</span>
          )
        }
      />
      <StatTile
        label={tx("Model serving", "Chạy mô hình")}
        value={
          d.inference_backend === "triton"
            ? "Triton"
            : tx("Inside the worker", "Trong tiến trình xử lý")
        }
        sub={
          d.inference_backend === "triton"
            ? tx(
                "NVIDIA Triton; each model is matched to its file fingerprint",
                "NVIDIA Triton; mỗi mô hình gắn với dấu vân tay của tệp",
              )
            : tx(
                "Models run on the CPU inside the check worker (ONNX Runtime)",
                "Mô hình chạy trên CPU trong tiến trình kiểm tra (ONNX Runtime)",
              )
        }
      />
      <StatTile
        label={tx("Policy", "Chính sách")}
        value={
          <span className="font-mono text-xl font-medium">
            {d.policy_version}
          </span>
        }
        sub={tx(
          "active rule version and threshold set",
          "phiên bản mã và bộ ngưỡng đang dùng",
        )}
      />
      <StatTile
        label={tx("Pinned models", "Mô hình ghim")}
        value={d.models.length}
        sub={
          <Link
            to="/registry"
            className="underline underline-offset-2 hover:text-primary"
          >
            {tx("View model catalog", "Xem kho mô hình")}
          </Link>
        }
      />
    </div>
  )
}

function Promotion({ here }: { here: number | null }) {
  const { tx } = useI18n()
  const promotion = getPromotion()
  return (
    <ol className="grid gap-3 lg:grid-cols-[repeat(5,minmax(0,1fr))] lg:gap-6">
      {promotion.map((s, i) => (
        <li
          key={s.title}
          className={cn(
            "relative flex flex-col gap-2 rounded-lg border bg-card p-4",
            i === here ? "border-foreground/60" : "border-border",
          )}
        >
          <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5">
            <span className="flex items-center gap-2 whitespace-nowrap">
              <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-[11px] font-medium tabular-nums">
                {i + 1}
              </span>
              <span className="text-sm font-medium">{s.title}</span>
            </span>
            {i === here && (
              <Chip className="shrink-0 whitespace-nowrap">
                {tx("You are here", "Đang ở đây")}
              </Chip>
            )}
          </div>
          {s.code && (
            <span className="font-mono text-xs wrap-break-word">{s.code}</span>
          )}
          {s.lines.map((l) => (
            <span key={l} className="text-xs text-muted-foreground">
              {l}
            </span>
          ))}
          {i < promotion.length - 1 && (
            <ArrowRight
              aria-hidden
              className="absolute top-1/2 -right-[19px] hidden size-3.5 -translate-y-1/2 text-muted-foreground lg:block"
            />
          )}
        </li>
      ))}
    </ol>
  )
}

function Page() {
  const { t, tx } = useI18n()
  const q = useQuery({ queryKey: ["system"], queryFn: getSystem })
  const env = q.data?.environment
  const promotion = getPromotion()
  const services = getServices()
  const here = env === "production" ? promotion.length - 1 : env ? 0 : null
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <PageHeader title={t("nav.system")} />
        <Runtime />
      </div>
      <Section
        title={tx(
          "From development to production",
          "Từ phát triển đến production",
        )}
        variant="plain"
      >
        <Promotion here={here} />
      </Section>
      <MetricTable<Service>
        title={tx("Services", "Dịch vụ")}
        rows={services}
        rowKey={(s) => s.name}
        columns={[
          {
            label: tx("Service", "Dịch vụ"),
            cell: (s) => <span className="font-mono text-xs">{s.name}</span>,
          },
          { label: tx("Role", "Việc"), cell: (s) => s.job },
          {
            label: "Image",
            cell: (s) => (
              <span className="font-mono text-xs text-muted-foreground">
                {s.image}
              </span>
            ),
          },
          {
            label: tx("Schedule", "Khi nào"),
            cell: (s) => (
              <span
                className={cn(
                  s.where === "always"
                    ? "text-foreground"
                    : "text-muted-foreground",
                )}
              >
                {WHERE_LABEL[s.where]}
              </span>
            ),
          },
        ]}
      />
    </div>
  )
}
