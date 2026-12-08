import "driver.js/dist/driver.css"

import { useIsFetching } from "@tanstack/react-query"
import { type DriveStep, driver } from "driver.js"
import { useCallback, useEffect } from "react"

import useAuth from "@/hooks/useAuth"

/** What the tour can point at, in the order it shows them. Each is a `data-tour` element;
 * a tour shows only those on the current page. */
const STOPS: { target: string; title: string; body: string }[] = [
  {
    target: "nav",
    title: "Các mục chính",
    body: "Mỗi mục là một phần việc. ⌘K để tìm nhanh một trang.",
  },
  {
    target: "table-toolbar",
    title: "Tìm, lọc, sắp xếp",
    body: "Thu hẹp danh sách. Xoá lọc để xem lại tất cả.",
  },
  {
    target: "kyc-queue",
    title: "Hồ sơ chờ duyệt",
    body: "Mỗi dòng: lý do, số kiểm tra đạt, mức rủi ro.",
  },
  {
    target: "case-decision",
    title: "Quyết định hồ sơ",
    body: "Xem kết quả kiểm tra, rồi quyết định tại đây.",
  },
  {
    target: "aml-panel",
    title: "Cảnh báo rửa tiền",
    body: "Chọn một nhóm tài khoản; xử lý cảnh báo ở khung này.",
  },
  {
    target: "assistant",
    title: "Trợ lý AML",
    body: "Hỏi về cảnh báo, tài khoản hay quy định.",
  },
  {
    target: "pipeline",
    title: "Vận hành",
    body: "Số hồ sơ, tài khoản, giao dịch và cảnh báo của lần chạy.",
  },
  {
    target: "user-menu",
    title: "Xem lại hướng dẫn",
    body: "Mở lại hướng dẫn của trang này tại đây.",
  },
]

const seenKey = (userId: string) => `tour-seen:staff:${userId}`

/** The first element of `target` that is on screen, if any. */
function shown(target: string): Element | undefined {
  return [...document.querySelectorAll(`[data-tour="${target}"]`)].find(
    (el) => el.getClientRects().length > 0,
  )
}

/** The tour of the page the person is on: a spotlight and a small popover per element it
 * finds there. It never changes page, so it never points at something still loading. */
export function useStaffTour() {
  const { user } = useAuth()

  return useCallback(() => {
    if (document.querySelector(".driver-popover")) return
    const steps: DriveStep[] = STOPS.flatMap((s) => {
      const element = shown(s.target)
      return element
        ? [{ element, popover: { title: s.title, description: s.body } }]
        : []
    })
    if (steps.length === 0) return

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
      showProgress: steps.length > 1,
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
      // A page may focus its own field (the assistant's composer); the keys belong to the
      // tour while it runs.
      onHighlighted: (_el, _step, { state }) => {
        requestAnimationFrame(() => state.popover?.nextButton.focus())
      },
      onDestroyed: () => {
        if (user) localStorage.setItem(seenKey(user.id), "1")
      },
    })
    tour.drive()
  }, [user])
}

/** Shows a new person the tour of the page they land on, once, after the page has loaded
 * its data. Automated browsers (the e2e tests, the demo recorder) never get it, so it cannot
 * stand in front of their clicks. */
export function useFirstVisitTour() {
  const start = useStaffTour()
  const { user } = useAuth()
  const loading = useIsFetching() > 0
  useEffect(() => {
    if (!user || loading || navigator.webdriver) return
    if (localStorage.getItem(seenKey(user.id))) return
    // one frame for the loaded data to be drawn
    const frame = requestAnimationFrame(start)
    return () => cancelAnimationFrame(frame)
  }, [user, loading, start])
}
