import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { Wordmark } from "./Wordmark"

const ErrorComponent = () => (
  <div
    className="flex min-h-svh flex-col px-4 sm:px-6"
    data-testid="error-component"
  >
    <header className="flex h-14 items-center">
      <Wordmark />
    </header>
    <main className="flex flex-1 flex-col justify-center gap-4 py-12 sm:mx-auto sm:w-full sm:max-w-sm">
      <p className="font-mono text-sm text-muted-foreground">Error</p>
      <h1 className="text-2xl font-semibold tracking-tight">
        Something went wrong
      </h1>
      <p className="text-sm text-muted-foreground">
        Reload the page. If it happens again, go back to your home page.
      </p>
      <Button asChild className="w-fit">
        <Link to="/">Go to your home page</Link>
      </Button>
    </main>
  </div>
)

export default ErrorComponent
