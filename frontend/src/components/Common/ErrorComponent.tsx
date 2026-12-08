import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { HOME } from "@/lib/role"
import { Wordmark } from "./Wordmark"

// In development the error itself is shown under the text, so a crash can be reported as is.
const ErrorComponent = ({ error }: { error?: unknown }) => (
  <div
    className="flex min-h-(--screen-h) flex-col px-4 sm:px-6"
    data-testid="error-component"
  >
    <header className="flex h-14 items-center">
      <Wordmark />
    </header>
    <main className="flex flex-1 flex-col justify-center gap-4 py-12 sm:mx-auto sm:w-full sm:max-w-sm">
      <p className="text-sm text-muted-foreground tabular-nums">Lỗi</p>
      <h1 className="text-2xl font-semibold">Đã có lỗi</h1>
      <p className="text-sm text-muted-foreground">
        Tải lại trang. Nếu vẫn lỗi, quay về trang chủ.
      </p>
      {import.meta.env.DEV && error instanceof Error && (
        <pre className="max-h-60 overflow-auto rounded-md bg-muted p-3 font-mono text-xs whitespace-pre-wrap">
          {error.message}
          {"\n"}
          {error.stack?.split("\n").slice(1, 6).join("\n")}
        </pre>
      )}
      <Button asChild className="w-fit">
        <Link to={HOME}>Về trang chủ</Link>
      </Button>
    </main>
  </div>
)

export default ErrorComponent
