import {
  createRootRoute,
  HeadContent,
  Outlet,
  useMatches,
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
  "/privacy",
])

function Root() {
  // Keep the visible page's frame while the destination route is still loading.
  const whole = useMatches({
    select: (matches) =>
      WHOLE_WINDOW.has(matches[matches.length - 1]?.routeId ?? "/"),
  })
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
