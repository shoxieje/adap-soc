import { ThemeMenu } from "./ThemeMenu"
import { Wordmark } from "./Wordmark"

/** Log in, sign up and password pages: the name, the theme switch and one narrow form. */
export function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col px-4 sm:px-6">
      <header className="flex h-14 items-center justify-between">
        <Wordmark asLink={false} />
        <ThemeMenu />
      </header>
      <main className="flex flex-1 items-center justify-center py-12">
        <div className="w-full max-w-sm">{children}</div>
      </main>
      <footer className="py-6 text-center text-xs text-muted-foreground">
        Identity verification with a person in the loop.
      </footer>
    </div>
  )
}
