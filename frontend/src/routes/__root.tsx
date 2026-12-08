import {
  createRootRoute,
  HeadContent,
  Outlet,
  useLocation,
} from "@tanstack/react-router"
import ErrorComponent from "@/components/Common/ErrorComponent"
import NotFound from "@/components/Common/NotFound"
import { PhoneFrame } from "@/components/Common/PhoneFrame"
import { APP } from "@/lib/role"

export const Route = createRootRoute({
  component: Root,
  notFoundComponent: () => <NotFound />,
  errorComponent: ({ error }) => <ErrorComponent error={error} />,
})

const WHOLE_WINDOW = new Set([
  "/",
  "/login",
  "/signup",
  "/recover-password",
  "/reset-password",
])

function Root() {
  // The landing page and the log-in, sign-up and password pages are the whole window in
  // either app, never inside the phone.
  const whole = useLocation({ select: (l) => WHOLE_WINDOW.has(l.pathname) })
  return (
    <>
      <HeadContent />
      {APP === "applicant" && !whole ? (
        <PhoneFrame>
          <Outlet />
        </PhoneFrame>
      ) : (
        <Outlet />
      )}
    </>
  )
}
