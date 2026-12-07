import "driver.js/dist/driver.css"

import { useQueryClient } from "@tanstack/react-query"
import { useNavigate, useRouter } from "@tanstack/react-router"
import { type DriveStep, driver } from "driver.js"
import { useCallback, useEffect } from "react"

import { getQueue } from "@/api/ekyc"
import useAuth from "@/hooks/useAuth"

/** One stop of the staff tour: the page it is on (none: wherever the person is) and the
 * `data-tour` element it points at. */
interface Stop {
  target: string
  title: string
  body: string
  path?:
    | "/dashboard"
    | "/dashboard/$caseId"
    | "/network"
    | "/copilot"
    | "/pipeline"
}

const STOPS: Stop[] = [
  {
    target: "nav",
    title: "Các mục chính",
    body: "Mỗi mục là một phần việc. ⌘K để tìm nhanh một trang.",
  },
  {
    target: "kyc-queue",
    path: "/dashboard",
    title: "Hồ sơ mở tài khoản",
    body: "Hồ sơ chờ duyệt. Mở một hồ sơ để xem.",
  },
  {
    target: "case-decision",
    path: "/dashboard/$caseId",
    title: "Quyết định hồ sơ",
    body: "Xem ảnh và kết quả kiểm tra, rồi quyết định tại đây.",
  },
  {
    target: "aml-panel",
    path: "/network",
    title: "Cảnh báo rửa tiền",
    body: "Chọn một nhóm tài khoản; xử lý cảnh báo ở khung này.",
  },
  {
    target: "copilot",
    path: "/copilot",
    title: "Trợ lý AML",
    body: "Hỏi về cảnh báo, tài khoản hay quy định.",
  },
  {
    target: "pipeline",
    path: "/pipeline",
    title: "Vận hành",
    body: "Số hồ sơ, tài khoản, giao dịch và cảnh báo của lần chạy.",
  },
  {
    target: "user-menu",
    title: "Xem lại hướng dẫn",
    body: "Mở lại hướng dẫn này từ menu tài khoản.",
  },
]

const seenKey = (userId: string) => `tour-seen:staff:${userId}`

/** One tour at a time, also while the first one is still fetching the queue. */
let running = false

/** The staff app's product tour: a spotlight and a small popover per stop, across pages.
 * Returns `start`; the tour moves the person page by page and brings them back at the end. */
export function useStaffTour() {
  const navigate = useNavigate()
  const router = useRouter()
  const queryClient = useQueryClient()
  const { user } = useAuth()

  return useCallback(async () => {
    if (running) return
    running = true
    // The case stop opens the first open case; with no case at all it is left out.
    const queue = await queryClient
      .fetchQuery({ queryKey: ["queue"], queryFn: getQueue })
      .catch(() => [])
    const kyc = queue.filter((q) => q.kind === "kyc")
    const caseId = (kyc.find((q) => q.status === "open") ?? kyc[0])?.id
    const stops = STOPS.filter((s) => s.target !== "case-decision" || caseId)
    const from = router.state.location.href

    const go = (index: number) => {
      const { path } = stops[index]
      if (path === "/dashboard/$caseId") {
        if (caseId) void navigate({ to: path, params: { caseId } })
      } else if (path) void navigate({ to: path })
      tour.moveTo(index)
    }
    const finish = () => tour.destroy()

    const steps: DriveStep[] = stops.map((s) => ({
      element: `[data-tour="${s.target}"]`,
      popover: { title: s.title, description: s.body },
    }))

    const tour = driver({
      steps,
      animate: true,
      smoothScroll: true,
      overlayColor: "#000",
      overlayOpacity: 0.45,
      stagePadding: 6,
      stageRadius: 8,
      popoverOffset: 12,
      popoverClass: "tour-popover",
      // A stop on another page waits for that page to draw its element.
      waitForElement: 6000,
      showProgress: true,
      progressText: "{{current}} / {{total}}",
      showButtons: ["previous", "next", "close"],
      prevBtnText: "Quay lại",
      nextBtnText: "Tiếp",
      doneBtnText: "Xong",
      closeBtnLabel: "Bỏ qua hướng dẫn",
      // Only Skip and Esc end the tour early; a stray click on the page does not.
      overlayClickBehavior: "none",
      onPopoverRender: (popover) => {
        popover.closeButton.textContent = "Bỏ qua"
      },
      // A page may focus its own field on arrival (the copilot's composer); the keys belong
      // to the tour while it runs.
      onHighlighted: (_el, _step, { state }) => {
        requestAnimationFrame(() => state.popover?.nextButton.focus())
      },
      onNextClick: () => {
        const i = tour.getActiveIndex() ?? 0
        if (i >= stops.length - 1) finish()
        else go(i + 1)
      },
      onPrevClick: () => {
        const i = tour.getActiveIndex() ?? 0
        if (i > 0) go(i - 1)
      },
      onDestroyed: () => {
        running = false
        if (user) localStorage.setItem(seenKey(user.id), "1")
        if (router.state.location.href !== from) router.history.push(from)
      },
    })
    tour.drive()
  }, [navigate, router, queryClient, user])
}

/** Starts the tour once for a person who has not seen it. Automated browsers (the e2e tests,
 * the demo recorder) never get it, so it cannot stand in front of their clicks. */
export function useFirstVisitTour() {
  const start = useStaffTour()
  const { user } = useAuth()
  useEffect(() => {
    if (!user || navigator.webdriver) return
    if (localStorage.getItem(seenKey(user.id))) return
    void start()
  }, [user, start])
}
