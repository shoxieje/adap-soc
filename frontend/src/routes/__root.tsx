import { createRootRoute, HeadContent, Outlet } from "@tanstack/react-router"
import ErrorComponent from "@/components/Common/ErrorComponent"
import NotFound from "@/components/Common/NotFound"
import { PhoneFrame } from "@/components/Common/PhoneFrame"
import { APP } from "@/lib/role"

export const Route = createRootRoute({
  component: () => (
    <>
      <HeadContent />
      {APP === "applicant" ? (
        <PhoneFrame>
          <Outlet />
        </PhoneFrame>
      ) : (
        <Outlet />
      )}
    </>
  ),
  notFoundComponent: () => <NotFound />,
  errorComponent: ({ error }) => <ErrorComponent error={error} />,
})
