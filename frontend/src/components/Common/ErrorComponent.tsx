import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"
import { HOME } from "@/lib/role"
import { Wordmark } from "./Wordmark"

// In development the error itself is shown under the text, so a crash can be reported as is.
const ErrorComponent = ({ error }: { error?: unknown }) => {
  const { tx } = useI18n()
  return (
    <div
      className="flex min-h-(--screen-h) flex-col px-4 sm:px-6"
      data-testid="error-component"
    >
      <header className="flex h-14 items-center">
        <Wordmark />
      </header>
      <main className="flex flex-1 flex-col justify-center gap-4 py-12 sm:mx-auto sm:w-full sm:max-w-sm">
        <p className="text-sm text-muted-foreground tabular-nums">
          {tx("Error", "Lỗi")}
        </p>
        <h1 className="text-2xl font-semibold">
          {tx("Something went wrong", "Đã có lỗi")}
        </h1>
        <p className="text-sm text-muted-foreground">
          {tx(
            "Reload the page. If the issue persists, return to the home screen.",
            "Tải lại trang. Nếu vẫn lỗi, quay về trang chủ.",
          )}
        </p>
        {import.meta.env.DEV && error instanceof Error && (
          <pre className="max-h-60 overflow-auto rounded-md bg-muted p-3 font-mono text-xs whitespace-pre-wrap">
            {error.message}
            {"\n"}
            {error.stack?.split("\n").slice(1, 6).join("\n")}
          </pre>
        )}
        <Button asChild className="w-fit">
          <Link to={HOME}>{tx("Return home", "Về trang chủ")}</Link>
        </Button>
      </main>
    </div>
  )
}

export default ErrorComponent
