// How this app is deployed and promoted, as the repo does it. Sources: compose.yml,
// compose.deploy.yml and compose.override.yml (the services), deploy/README.md (the host and
// its URLs), .github/workflows/check.yml (the PR gate), .github/workflows/deploy.yml and
// deploy/ship.sh (the deploy), CONTRIBUTING.md and AGENTS.md (branches, review, squash-merge).

import { localizedRecord, tx } from "@/lib/i18n"

export type Where = "always" | "start" | "production" | "development" | "triton"

export interface Service {
  name: string
  image: string
  job: string
  where: Where
}

export const WHERE_LABEL: Record<Where, string> = localizedRecord<Where>({
  always: ["Always on", "Luôn chạy"],
  start: ["On startup", "Mỗi lần khởi động"],
  production: ["Production only", "Chỉ production"],
  development: ["Local development only", "Chỉ máy phát triển"],
  triton: ["When Triton is enabled", "Khi bật Triton"],
})

const BACKEND_IMAGE = "agentic-ekyc-backend"

export function getServices(): Service[] {
  return [
    {
      name: "db",
      image: "pgvector/pgvector:pg18",
      job: tx("PostgreSQL with pgvector", "Postgres với pgvector"),
      where: "always",
    },
    {
      name: "prestart",
      image: BACKEND_IMAGE,
      job: tx(
        "Updates the database structure, creates the first accounts, then stops",
        "Cập nhật cấu trúc cơ sở dữ liệu, tạo tài khoản ban đầu, rồi dừng",
      ),
      where: "start",
    },
    {
      name: "backend",
      image: BACKEND_IMAGE,
      job: tx(
        "API and built web app on port 8000",
        "API và giao diện đã build, cổng 8000",
      ),
      where: "always",
    },
    {
      name: "worker-checks",
      image: BACKEND_IMAGE,
      job: tx(
        "Runs checks #14 → #13 → #1, then #2–#10 and policy rules",
        "Kiểm tra #14 → #13 → #1, sau đó #2–#10 và chính sách",
      ),
      where: "always",
    },
    {
      name: "worker-monitor",
      image: BACKEND_IMAGE,
      job: tx(
        "Replays AML transactions, one day per job",
        "Phát lại giao dịch AML, mỗi job một ngày",
      ),
      where: "always",
    },
    {
      name: "cloudflared",
      image: "cloudflare/cloudflared:2026.11.2",
      job: tx(
        "Cloudflare Tunnel: Cloudflare handles encryption; the server opens no public ports",
        "Cloudflare Tunnel: Cloudflare mã hoá kết nối; máy chủ không mở cổng công khai",
      ),
      where: "production",
    },
    {
      name: "triton",
      image: "nvcr.io/nvidia/tritonserver:26.10-py3",
      job: tx(
        "Serves the AI models, each locked to an exact version",
        "Phục vụ các mô hình AI, mỗi mô hình khoá đúng một phiên bản",
      ),
      where: "triton",
    },
    {
      name: "proxy",
      image: "traefik:v3.7",
      job: tx("Routes traffic by domain", "Định tuyến theo tên miền"),
      where: "development",
    },
    {
      name: "adminer",
      image: "adminer",
      job: tx("Database viewer", "Xem cơ sở dữ liệu"),
      where: "development",
    },
    {
      name: "mailpit",
      image: "axllent/mailpit",
      job: tx("Local test mailbox", "Hộp thư thử"),
      where: "development",
    },
  ]
}

export const SERVICES: Service[] = getServices()

export interface Step {
  title: string
  lines: string[]
  /** Commands, branch names and hosts, set in mono. */
  code?: string
}

export function getPromotion(): Step[] {
  return [
    {
      title: tx("Development", "Phát triển"),
      lines: [
        tx(
          "One branch per task off main, tested locally with Docker Compose",
          "Mỗi việc một nhánh tách từ main, chạy thử trên máy bằng Docker Compose",
        ),
      ],
    },
    {
      title: tx("Pull request", "Pull request"),
      code: "make check",
      lines: [
        tx(
          "ruff, mypy, ty, unit & safety tests, biome, tsc",
          "ruff, mypy, ty, test đơn vị và an toàn, biome, tsc",
        ),
        tx(
          "Checks commit messages, Docker config, and API tests in Docker",
          "Kiểm tra lời commit, cấu hình Docker và API trong Docker",
        ),
      ],
    },
    {
      title: tx("Team lead review", "Trưởng nhóm duyệt"),
      code: "squash-merge → main",
      lines: [tx("No direct pushes to main", "Không ai đẩy thẳng lên main")],
    },
    {
      title: tx("Deploy", "Triển khai"),
      code: tx(
        "deploy (automatic after checks on main)",
        "deploy (tự động sau check trên main)",
      ),
      lines: [
        "AWS r6g.large · ARM64 · 2 vCPU · 16 GiB",
        tx(
          "Get code → build → update database → health check",
          "Lấy mã → build → cập nhật cơ sở dữ liệu → kiểm tra hoạt động",
        ),
        tx(
          "Rolls back automatically if the health check fails",
          "Kiểm tra không đạt thì tự quay về bản trước",
        ),
      ],
    },
    {
      title: tx("Production", "Production"),
      code: "c5-app-163.adap.vn",
      lines: [
        tx(
          "Customers and staff share one URL via Cloudflare Tunnel",
          "Khách hàng và nhân viên chung một địa chỉ, qua Cloudflare Tunnel",
        ),
      ],
    },
  ]
}

export const PROMOTION: Step[] = getPromotion()
