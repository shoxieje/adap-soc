import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowRight } from "lucide-react"

import { getHealth, getSystem } from "@/api/ekyc"
import { PageHeader } from "@/components/Common/PageHeader"
import { StatTile } from "@/components/Common/StatTile"
import { Chip } from "@/components/Data/Chip"
import {
  PROMOTION,
  SERVICES,
  type Service,
  WHERE_LABEL,
} from "@/components/MLOps/deployment"
import { LoadError } from "@/components/MLOps/LoadError"
import { MetricTable } from "@/components/Observability/Metrics"
import { Section } from "@/components/Staff/Section"
import { Skeleton } from "@/components/ui/skeleton"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// What this deployment runs, live (GET /api/v1/system and the health check every 15 s), then
// how a change reaches production (components/MLOps/deployment.ts).
export const Route = createFileRoute("/_layout/system")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Hệ thống · Agentic KYC/AML" }] }),
})

const HEALTH_EVERY_MS = 15_000

const clock = (t: number) =>
  new Date(t).toLocaleTimeString("vi-VN", { hour12: false })

function Health() {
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
      value={up ? "Hoạt động" : "Không phản hồi"}
      sub={
        up
          ? `phản hồi ${q.data.ms} ms lúc ${clock(q.dataUpdatedAt)} · đo lại mỗi 15 giây`
          : `đo lúc ${clock(q.errorUpdatedAt || q.dataUpdatedAt)} · thử lại sau 15 giây`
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
  const q = useQuery({ queryKey: ["system"], queryFn: getSystem })
  if (q.isError)
    return (
      <LoadError what="thông tin hệ thống" onRetry={() => void q.refetch()} />
    )
  const d = q.data
  if (!d)
    return (
      <div className="grid gap-3 sm:grid-cols-3">
        <Health />
        {[
          "Môi trường",
          "Mô hình ngôn ngữ",
          "Suy luận",
          "Chính sách",
          "Mô hình ghim",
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
        label="Môi trường"
        tone={prod ? "green" : "amber"}
        value={prod ? "Production" : "Development"}
        sub={prod ? "Máy chủ triển khai" : "Máy phát triển"}
      />
      <StatTile
        label="Mô hình ngôn ngữ"
        value={llmOff ? "Tắt" : (LLM_NAME[d.llm_provider] ?? d.llm_provider)}
        sub={
          llmOff ? (
            "kết quả giữ nguyên: mọi lượt gọi có đường dự phòng"
          ) : (
            <span className="font-mono">{d.llm_model}</span>
          )
        }
      />
      <StatTile
        label="Suy luận"
        value={d.inference_backend === "triton" ? "Triton" : "Trong worker"}
        sub={
          d.inference_backend === "triton"
            ? "NVIDIA Triton, mô hình đặt tên theo mã băm"
            : "ONNX Runtime trên CPU, trong worker-checks"
        }
      />
      <StatTile
        label="Chính sách"
        value={
          <span className="font-mono text-xl font-medium">
            {d.policy_version}
          </span>
        }
        sub="phiên bản mã và bộ ngưỡng đang dùng"
      />
      <StatTile
        label="Mô hình ghim"
        value={d.models.length}
        sub={
          <Link
            to="/registry"
            className="underline underline-offset-2 hover:text-primary"
          >
            Xem kho mô hình
          </Link>
        }
      />
    </div>
  )
}

function Promotion({ here }: { here: number | null }) {
  return (
    <ol className="grid gap-3 lg:grid-cols-[repeat(5,minmax(0,1fr))] lg:gap-6">
      {PROMOTION.map((s, i) => (
        <li
          key={s.title}
          className={cn(
            "relative flex flex-col gap-2 rounded-lg border bg-card p-4",
            i === here ? "border-foreground/60" : "border-border",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-2">
              <span className="flex size-5 items-center justify-center rounded-full bg-muted text-[11px] font-medium tabular-nums">
                {i + 1}
              </span>
              <span className="text-sm font-medium">{s.title}</span>
            </span>
            {i === here && <Chip>Đang ở đây</Chip>}
          </div>
          {s.code && (
            <span className="font-mono text-xs break-all">{s.code}</span>
          )}
          {s.lines.map((l) => (
            <span key={l} className="text-xs text-muted-foreground">
              {l}
            </span>
          ))}
          {i < PROMOTION.length - 1 && (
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
  const q = useQuery({ queryKey: ["system"], queryFn: getSystem })
  const env = q.data?.environment
  const here = env === "production" ? PROMOTION.length - 1 : env ? 0 : null
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <PageHeader title="Hệ thống" />
        <Runtime />
      </div>
      <Section title="Từ phát triển đến production" variant="plain">
        <Promotion here={here} />
      </Section>
      <MetricTable<Service>
        title="Dịch vụ"
        rows={SERVICES}
        rowKey={(s) => s.name}
        columns={[
          {
            label: "Dịch vụ",
            cell: (s) => <span className="font-mono text-xs">{s.name}</span>,
          },
          { label: "Việc", cell: (s) => s.job },
          {
            label: "Image",
            cell: (s) => (
              <span className="font-mono text-xs text-muted-foreground">
                {s.image}
              </span>
            ),
          },
          {
            label: "Khi nào",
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
