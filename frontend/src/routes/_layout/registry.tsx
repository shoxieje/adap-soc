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
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

// Every model this deployment pins in backend/ekyc/models.yaml (D-038), read live from
// GET /api/v1/system: what it does, the check it serves, its run, and each file's hash.
export const Route = createFileRoute("/_layout/registry")({
  component: Page,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: `${t("nav.model_catalog")} · Adap SOC` }] }),
})

const SHORT = 12 // as the Triton model name (ekyc/checks/triton.py)

function Hash({ sha }: { sha: string }) {
  const { tx } = useI18n()
  const [copied, copy] = useCopyToClipboard()
  const done = copied === sha
  return (
    <button
      type="button"
      title={sha}
      aria-label={tx("Copy full SHA-256", "Chép SHA-256 đầy đủ")}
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

/** A baseline is pinned to be measured against, never served, whatever its stage says. */
function Stage({
  stage,
  baseline,
}: {
  stage: PinnedModelInfo["stage"]
  baseline?: boolean
}) {
  const { tx } = useI18n()
  const stages = {
    active: { label: tx("Active", "Đang dùng"), dot: "bg-outcome-green" },
    candidate: { label: tx("Candidate", "Ứng viên"), dot: "bg-outcome-amber" },
    baseline: {
      label: tx("Baseline", "Mốc so sánh"),
      dot: "bg-muted-foreground",
    },
  } as const
  const s =
    stages[baseline ? "baseline" : stage === "active" ? "active" : "candidate"]
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={cn("size-1.5 rounded-full", s.dot)} />
      {s.label}
    </span>
  )
}

function Page() {
  const { t, tx, intlLocale } = useI18n()
  const query = useQuery({ queryKey: ["system"], queryFn: getSystem })
  const d = query.data
  const files = d?.models.reduce((n, m) => n + m.files.length, 0) ?? 0
  const threshold = (v: number) =>
    v.toLocaleString(intlLocale, { maximumSignificantDigits: 4 })

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("nav.model_catalog")}
        meta={
          d ? (
            <>
              <Chip>
                {tx(
                  `${d.models.length} models · ${files} files`,
                  `${d.models.length} mô hình · ${files} tệp`,
                )}
              </Chip>
              <span className="text-xs whitespace-nowrap text-muted-foreground">
                {tx("Policy", "Chính sách")}{" "}
                <span className="font-mono text-foreground">
                  {d.policy_version}
                </span>
              </span>
            </>
          ) : (
            <Skeleton className="h-5 w-28 rounded-full" />
          )
        }
        description={tx(
          "Every model file is locked to its SHA-256 fingerprint. If a different file is loaded, the check stops with an error and never passes.",
          "Mỗi tệp mô hình được khoá bằng dấu vân tay SHA-256. Nếu nạp sai tệp, bước kiểm tra dừng với lỗi và không bao giờ cho kết quả đạt.",
        )}
      />
      {query.isError ? (
        <LoadError
          what={tx("model catalog", "danh sách mô hình")}
          onRetry={() => void query.refetch()}
        />
      ) : (
        <MetricTable
          title={tx("Pinned models", "Mô hình đã ghim")}
          loading={query.isPending}
          skeletonRows={7}
          rows={d?.models ?? []}
          rowKey={(m) => m.model_id}
          columns={[
            {
              label: tx("Model", "Mô hình"),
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
              label: tx("Check", "Kiểm tra"),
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
              label: tx("Run", "Lần chạy"),
              cell: (m) => (
                <Lines>
                  <span className="font-mono text-xs">{m.run}</span>
                  {m.c1_threshold != null && (
                    <span className="text-xs text-muted-foreground tabular-nums">
                      {tx("C1 threshold", "Ngưỡng C1")}{" "}
                      {threshold(m.c1_threshold)}
                    </span>
                  )}
                </Lines>
              ),
            },
            {
              label: tx("Status", "Trạng thái"),
              cell: (m) => (
                <Stage
                  stage={m.stage}
                  baseline={MODEL_CARD[m.model_id]?.baseline}
                />
              ),
            },
            {
              label: tx(
                "File · SHA-256 · Triton name",
                "Tệp · SHA-256 · tên trên Triton",
              ),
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
