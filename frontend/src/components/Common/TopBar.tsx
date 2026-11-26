import { ThemeMenu } from "./ThemeMenu"
import { UserMenu } from "./UserMenu"
import { Wordmark } from "./Wordmark"

export function TopBar() {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-screen-2xl items-center gap-6 px-4 sm:px-6">
        <Wordmark />
        <div className="ml-auto flex items-center gap-1">
          <ThemeMenu />
          <UserMenu />
        </div>
      </div>
    </header>
  )
}
