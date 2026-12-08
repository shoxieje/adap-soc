import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { HOME } from "@/lib/role"
import { Wordmark } from "./Wordmark"

const NotFound = () => (
  <div
    className="flex min-h-(--screen-h) flex-col px-4 sm:px-6"
    data-testid="not-found"
  >
    <header className="flex h-14 items-center">
      <Wordmark />
    </header>
    <main className="flex flex-1 flex-col justify-center gap-4 py-12 sm:mx-auto sm:w-full sm:max-w-sm">
      <p className="text-sm text-muted-foreground tabular-nums">404</p>
      <h1 className="text-2xl font-semibold">This page does not exist</h1>
      <p className="text-sm text-muted-foreground">
        The link may be old, or the address mistyped.
      </p>
      <Button asChild className="w-fit">
        <Link to={HOME}>Go to your home page</Link>
      </Button>
    </main>
  </div>
)

export default NotFound
