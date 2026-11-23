import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query"
import { createRouter, RouterProvider } from "@tanstack/react-router"
import { AxiosError } from "axios"
import { type ReactNode, StrictMode } from "react"
import ReactDOM from "react-dom/client"
import { client } from "./client/client.gen"
import { ThemeProvider } from "./components/theme-provider"
import { Toaster } from "./components/ui/sonner"
import "./index.css"
import { MOCK } from "./lib/role"
import { routeTree } from "./routeTree.gen"

client.setConfig({
  baseURL: import.meta.env.VITE_API_URL ?? "",
  auth: () => localStorage.getItem("access_token") || "",
})
// The hand-written calls (src/api) use the same instance without the generated `auth` step.
client.instance.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token")
  if (token && !config.headers.Authorization)
    config.headers.Authorization = `Bearer ${token}`
  return config
})

const handleApiError = (error: Error) => {
  if (
    error instanceof AxiosError &&
    [401, 403].includes(error.response?.status ?? 0)
  ) {
    localStorage.removeItem("access_token")
    window.location.href = "/login"
  }
}
const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: handleApiError,
  }),
  mutationCache: new MutationCache({
    onError: handleApiError,
  }),
})

const router = createRouter({ routeTree })
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router
  }
}

async function start() {
  let MockBar: (() => ReactNode) | null = null
  if (MOCK) {
    const mock = await import("./mock")
    mock.installMock(client, queryClient)
    MockBar = (await import("./mock/MockBar")).MockBar
  }
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <ThemeProvider defaultTheme="light" storageKey="vite-ui-theme">
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
          {MockBar && <MockBar />}
          <Toaster closeButton position="top-center" />
        </QueryClientProvider>
      </ThemeProvider>
    </StrictMode>,
  )
}
start()
