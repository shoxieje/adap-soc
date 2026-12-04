import { Wordmark } from "./Wordmark"

/** Log in, sign up and password pages: the name above one narrow centred form. Sized by the
 * screen variables, so the applicant's pages fit the drawn phone (PhoneFrame). */
export function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-(--screen-h) flex-col bg-background px-4 pt-(--safe-top) pb-(--safe-bottom) sm:px-6">
      <main className="flex flex-1 items-center justify-center py-16">
        <div className="flex w-full max-w-[22.5rem] flex-col gap-8">
          <Wordmark asLink={false} className="self-center" />
          {children}
        </div>
      </main>
      <footer className="py-6 text-center text-xs text-muted-foreground">
        Xác minh danh tính, có người duyệt khi cần.
      </footer>
    </div>
  )
}
