// How this app is deployed and promoted, as the repo does it. Sources: compose.yml,
// compose.deploy.yml and compose.override.yml (the services), deploy/README.md (the host and
// its URLs), .github/workflows/check.yml (the PR gate), .github/workflows/deploy.yml and
// deploy/ship.sh (the deploy), CONTRIBUTING.md and AGENTS.md (branches, review, squash-merge).

export type Where = "always" | "start" | "production" | "development" | "triton"

export interface Service {
  name: string
  image: string
  job: string
  where: Where
}

export const WHERE_LABEL: Record<Where, string> = {
  always: "Luôn chạy",
  start: "Mỗi lần khởi động",
  production: "Chỉ production",
  development: "Chỉ máy phát triển",
  triton: "Khi bật Triton",
}

const BACKEND_IMAGE = "agentic-ekyc-backend"

export const SERVICES: Service[] = [
  {
    name: "db",
    image: "pgvector/pgvector:pg18",
    job: "Postgres với pgvector",
    where: "always",
  },
  {
    name: "prestart",
    image: BACKEND_IMAGE,
    job: "Chạy migration, tạo tài khoản khởi tạo, rồi dừng",
    where: "start",
  },
  {
    name: "backend",
    image: BACKEND_IMAGE,
    job: "API và giao diện đã build, cổng 8000",
    where: "always",
  },
  {
    name: "worker-checks",
    image: BACKEND_IMAGE,
    job: "Kiểm tra #14 → #13 → #1, sau đó #2–#10 và chính sách",
    where: "always",
  },
  {
    name: "worker-monitor",
    image: BACKEND_IMAGE,
    job: "Phát lại giao dịch AML, mỗi job một ngày",
    where: "always",
  },
  {
    name: "cloudflared",
    image: "cloudflare/cloudflared:2026.11.2",
    job: "Cloudflare Tunnel: TLS ở Cloudflare, máy chủ không mở cổng",
    where: "production",
  },
  {
    name: "triton",
    image: "nvcr.io/nvidia/tritonserver:26.10-py3",
    job: "Phục vụ các mô hình ONNX đã khoá phiên bản",
    where: "triton",
  },
  {
    name: "proxy",
    image: "traefik:v3.7",
    job: "Định tuyến theo tên miền",
    where: "development",
  },
  {
    name: "adminer",
    image: "adminer",
    job: "Xem cơ sở dữ liệu",
    where: "development",
  },
  {
    name: "mailpit",
    image: "axllent/mailpit",
    job: "Hộp thư thử",
    where: "development",
  },
]

export interface Step {
  title: string
  lines: string[]
  /** Commands, branch names and hosts, set in mono. */
  code?: string
}

export const PROMOTION: Step[] = [
  {
    title: "Phát triển",
    lines: [
      "Mỗi việc một nhánh tách từ main, chạy thử trên máy bằng Docker Compose",
    ],
  },
  {
    title: "Pull request",
    code: "make check",
    lines: [
      "ruff, mypy, ty, test đơn vị và an toàn, biome, tsc",
      "Kiểm tra lời commit, cấu hình Docker và API trong Docker",
    ],
  },
  {
    title: "Lead duyệt",
    code: "squash-merge → main",
    lines: ["Không ai đẩy thẳng lên main"],
  },
  {
    title: "Triển khai",
    code: "deploy (tự động sau check trên main)",
    lines: [
      "AWS r6g.large · ARM64 · 2 vCPU · 16 GiB",
      "Cập nhật mã → build → migration → kiểm tra riêng",
      "Kiểm tra không đạt thì tự quay về bản trước",
    ],
  },
  {
    title: "Production",
    code: "c5-app-163.adap.vn",
    lines: ["Khách hàng và nhân viên chung một địa chỉ, qua Cloudflare Tunnel"],
  },
]
