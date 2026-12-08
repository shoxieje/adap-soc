import "driver.js/dist/driver.css"

import { useIsFetching } from "@tanstack/react-query"
import { type DriveStep, driver } from "driver.js"
import { useCallback, useEffect } from "react"

import useAuth from "@/hooks/useAuth"

interface TourStop {
  target?: string
  title: string
  body: string
}

/** One standard orientation tour for the Adap SOC staff workspace. Every stop either
 * presents a centered intro card or spotlights a persistent header control, so the tour
 * works identically from any page without changing routes. */
const STOPS: TourStop[] = [
  {
    title: "Chào mừng đến Adap SOC",
    body: "Kiểm tra tự động và quy tắc giúp sàng lọc rủi ro; AI hỗ trợ giải thích và tra cứu; mọi quyết định cuối cùng thuộc về thẩm định viên.",
  },
  {
    target: "nav-work",
    title: "Khu vực thẩm định",
    body: "Theo dõi tổng quan, duyệt hồ sơ mở tài khoản eKYC, xử lý cảnh báo rửa tiền và trao đổi với Trợ lý AML.",
  },
  {
    target: "nav-ops",
    title: "MLOps, giám sát & quản trị",
    body: "Kiểm tra hiệu năng mô hình AML, theo dõi chi phí và nhật ký AI, hoặc vận hành lại dữ liệu mô phỏng.",
  },
  {
    target: "command-k",
    title: "Đi tới trang nhanh với ⌘K",
    body: "Nhấn ⌘K (hoặc Ctrl+K) ở bất kỳ đâu để tìm và chuyển nhanh tới mọi trang nghiệp vụ.",
  },
  {
    target: "user-menu",
    title: "Xem lại hướng dẫn bất cứ lúc nào",
    body: "Bạn có thể mở lại hướng dẫn sử dụng này hoặc cập nhật cài đặt tài khoản ngay trong menu này.",
  },
]

const seenKey = (userId: string) => `tour-seen:staff:v2:${userId}`

/** The first visible element matching `data-tour="<target>"`, if any. */
function shown(target: string): Element | undefined {
  return [...document.querySelectorAll(`[data-tour="${target}"]`)].find(
    (el) => el.getClientRects().length > 0,
  )
}

/** Runs the single standard Adap SOC workspace tour. */
export function useStaffTour() {
  const { user } = useAuth()

  return useCallback(() => {
    if (document.querySelector(".driver-popover")) return
    const steps: DriveStep[] = STOPS.flatMap((s) => {
      if (!s.target) {
        return [{ popover: { title: s.title, description: s.body } }]
      }
      const element = shown(s.target)
      return element
        ? [{ element, popover: { title: s.title, description: s.body } }]
        : []
    })
    if (steps.length === 0) return

    const total = steps.length

    const tour = driver({
      steps,
      animate: true,
      smoothScroll: true,
      overlayColor: "#09090b",
      overlayOpacity: 0.34,
      stagePadding: 6,
      stageRadius: 10,
      popoverOffset: 12,
      popoverClass: "tour-popover",
      showProgress: total > 1,
      progressText: "{{current}} / {{total}}",
      showButtons: ["previous", "next", "close"],
      prevBtnText: "Quay lại",
      nextBtnText: "Tiếp",
      doneBtnText: "Bắt đầu làm việc",
      closeBtnLabel: "Bỏ qua hướng dẫn",
      overlayClickBehavior: "none",
      onPopoverRender: (popover, { state }) => {
        const idx = state.activeIndex ?? 0
        popover.closeButton.textContent = "Bỏ qua"
        if (idx === 0 && total > 1) {
          popover.nextButton.textContent = "Bắt đầu"
        }
        // Render subtle step dots alongside the numeric counter.
        if (total > 1) {
          const dots = document.createElement("div")
          dots.className = "tour-dots"
          dots.setAttribute("aria-hidden", "true")
          for (let i = 0; i < total; i++) {
            const dot = document.createElement("span")
            dot.className =
              i === idx
                ? "tour-dot tour-dot-active"
                : i < idx
                  ? "tour-dot tour-dot-done"
                  : "tour-dot"
            dots.appendChild(dot)
          }
          popover.progress.replaceChildren(dots)
          const label = document.createElement("span")
          label.className = "tour-step-count"
          label.textContent = `${idx + 1}/${total}`
          popover.progress.appendChild(label)
        }
      },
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

/** Shows a new staff member the standard orientation tour once after initial data loads.
 * Automated browsers (e2e tests, screenshot scripts) never trigger it. */
export function useFirstVisitTour() {
  const start = useStaffTour()
  const { user } = useAuth()
  const loading = useIsFetching() > 0
  useEffect(() => {
    if (!user || loading || navigator.webdriver) return
    if (localStorage.getItem(seenKey(user.id))) return
    const frame = requestAnimationFrame(start)
    return () => cancelAnimationFrame(frame)
  }, [user, loading, start])
}
