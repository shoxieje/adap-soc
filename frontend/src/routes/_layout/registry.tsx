import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Check, Copy } from "lucide-react"
import type { ReactNode } from "react"

import { getSystem } from "@/api/ekyc"
import type { PinnedModelInfo } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { Chip } from "@/components/Data/Chip"
import { LoadError } from "@/components/MLOps/LoadError"
import { CHECK_NAME, MODEL_CARD } from "@/components/MLOps/models"
import { MetricTable } from "@/components/Observability/Metrics"
import { Skeleton } from "@/components/ui/skeleton"
import { useCopyToClipboard } from "@/hooks/useCopyToClipboard"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// Every model this deployment pins in backend/ekyc/models.yaml (D-038), read live from
// GET /api/v1/system: what it does, the check it serves, its run, and each file's hash.
export const Route = createFileRoute("/_layout/registry")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Kho mô hình · Agentic KYC/AML" }] }),
})

const SHORT = 12 // as the Triton model name (ekyc/checks/triton.py)

function Hash({ sha }: { sha: string }) {
  const [copied, copy] = useCopyToClipboard()
  const done = copied === sha
  return (
    <button
      type="button"
      title={sha}
      aria-label="Chép SHA-256 đầy đủ"
      onClick={() => void copy(sha)}
      className="group inline-flex items-center gap-1.5 rounded font-mono text-xs text-muted-foreground hover:text-primary"
    >
      {sha.slice(0, SHORT)}…
      {done ? (
        <Check className="size-3 text-outcome-green" />
      ) : (
        <Copy className="size-3 text-muted-foreground opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
      )}
    </button>
  )
}

const Lines = ({ children }: { children: ReactNode }) => (
  <div className="flex flex-col gap-1.5 py-2.5">{children}</div>
)

const STAGE = {
  active: { label: "Đang dùng", dot: "bg-outcome-green" },
  candidate: { label: "Ứng viên", dot: "bg-outcome-amber" },
  baseline: { label: "Mốc so sánh", dot: "bg-muted-foreground" },
} as const

/** A baseline is pinned to be measured against, never served, whatever its stage says. */
function Stage({
  stage,
  baseline,
}: {
  stage: PinnedModelInfo["stage"]
  baseline?: boolean
}) {
  const s =
    STAGE[baseline ? "baseline" : stage === "active" ? "active" : "candidate"]
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={cn("size-1.5 rounded-full", s.dot)} />
      {s.label}
    </span>
  )
}

const threshold = (v: number) =>
  v.toLocaleString("vi-VN", { maximumSignificantDigits: 4 })

function Page() {
  const query = useQuery({ queryKey: ["system"], queryFn: getSystem })
  const d = query.data
  const files = d?.models.reduce((n, m) => n + m.files.length, 0) ?? 0
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Kho mô hình"
        meta={
          d ? (
            <>
              <Chip>
                {d.models.length} mô hình · {files} tệp
              </Chip>
              <span className="text-xs whitespace-nowrap text-muted-foreground">
                Chính sách{" "}
                <span className="font-mono text-foreground">
                  {d.policy_version}
                </span>
              </span>
            </>
          ) : (
            <Skeleton className="h-5 w-28 rounded-full" />
          )
        }
        description="Mỗi tệp trọng số được khoá bằng mã SHA-256. Máy chạy nạp sai phiên bản sẽ báo lỗi, không bao giờ cho kết quả đạt."
      />
      {query.isError ? (
        <LoadError
          what="danh sách mô hình"
          onRetry={() => void query.refetch()}
        />
      ) : (
        <MetricTable
          title="Mô hình đã ghim"
          loading={query.isPending}
          skeletonRows={7}
          rows={d?.models ?? []}
          rowKey={(m) => m.model_id}
          columns={[
            {
              label: "Mô hình",
              cell: (m) => {
                const c = MODEL_CARD[m.model_id]
                return (
                  <Lines>
                    <span className="flex items-center gap-2">
                      <span className="font-medium">
                        {c?.name ?? m.model_id}
                      </span>
                      {c?.note && <Chip>{c.note}</Chip>}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      <span className="font-mono">{m.model_id}</span>
                      {c && ` · ${c.arch}`}
                    </span>
                  </Lines>
                )
              },
            },
            {
              label: "Kiểm tra",
              cell: (m) => (
                <Lines>
                  {(MODEL_CARD[m.model_id]?.checks ?? []).map((n) => (
                    <span key={n}>
                      <span className="text-muted-foreground tabular-nums">
                        {n}
                      </span>{" "}
                      {CHECK_NAME[n]}
                    </span>
                  ))}
                </Lines>
              ),
            },
            {
              label: "Lần chạy",
              cell: (m) => (
                <Lines>
                  <span className="font-mono text-xs">{m.run}</span>
                  {m.c1_threshold != null && (
                    <span className="text-xs text-muted-foreground tabular-nums">
                      Ngưỡng C1 {threshold(m.c1_threshold)}
                    </span>
                  )}
                </Lines>
              ),
            },
            {
              label: "Trạng thái",
              cell: (m) => (
                <Stage
                  stage={m.stage}
                  baseline={MODEL_CARD[m.model_id]?.baseline}
                />
              ),
            },
            {
              label: "Tệp · SHA-256 · tên trên Triton",
              cell: (m) => (
                <Lines>
                  {m.files.map((f) => (
                    <span key={f.name} className="flex flex-col gap-0.5">
                      <span className="flex items-baseline gap-2">
                        <span className="font-mono text-xs">{f.name}</span>
                        <Hash sha={f.sha256} />
                      </span>
                      <span className="font-mono text-xs text-muted-foreground">
                        {f.triton_name}
                      </span>
                    </span>
                  ))}
                </Lines>
              ),
            },
          ]}
        />
      )}
    </div>
  )
}
