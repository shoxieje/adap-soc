import "driver.js/dist/driver.css"

import { useIsFetching } from "@tanstack/react-query"
import { type DriveStep, driver } from "driver.js"
import { useCallback, useEffect } from "react"

import useAuth from "@/hooks/useAuth"
import { tx } from "@/lib/i18n"

interface TourStop {
  target?: string
  title: string
  body: string
}

/** One standard orientation tour for the Adap SOC staff workspace. Every stop either
 * presents a centered intro card or spotlights a persistent header control, so the tour
 * works identically from any page without changing routes. */
function getStops(): TourStop[] {
  return [
    {
      title: tx("Welcome to Adap SOC", "Chào mừng đến Adap SOC"),
      body: tx(
        "Automated checks and policy rules screen for risk; the AI assistant summarizes evidence and looks up references; every final decision belongs to a reviewer.",
        "Kiểm tra tự động và quy tắc giúp sàng lọc rủi ro; AI hỗ trợ giải thích và tra cứu; mọi quyết định cuối cùng thuộc về thẩm định viên.",
      ),
    },
    {
      target: "nav-work",
      title: tx("Review workspace", "Khu vực thẩm định"),
      body: tx(
        "Monitor the overview, review onboarding applications, investigate AML alerts, and consult the AML Assistant.",
        "Theo dõi tổng quan, duyệt hồ sơ mở tài khoản eKYC, xử lý cảnh báo rửa tiền và trao đổi với Trợ lý AML.",
      ),
    },
    {
      target: "nav-ops",
      title: tx("Models, monitoring & admin", "MLOps, giám sát & quản trị"),
      body: tx(
        "Inspect AML model performance, track AI activity and logs, or run simulated operations.",
        "Kiểm tra hiệu năng mô hình AML, theo dõi chi phí và nhật ký AI, hoặc vận hành lại dữ liệu mô phỏng.",
      ),
    },
    {
      target: "command-k",
      title: tx("Jump anywhere with ⌘K", "Đi tới trang nhanh với ⌘K"),
      body: tx(
        "Press ⌘K (or Ctrl+K) from any screen to search and switch straight to any workspace page.",
        "Nhấn ⌘K (hoặc Ctrl+K) ở bất kỳ đâu để tìm và chuyển nhanh tới mọi trang nghiệp vụ.",
      ),
    },
    {
      target: "user-menu",
      title: tx(
        "Replay this guide anytime",
        "Xem lại hướng dẫn bất cứ lúc nào",
      ),
      body: tx(
        "Open this menu anytime to replay the walkthrough, switch language, or update your account settings.",
        "Bạn có thể mở lại hướng dẫn sử dụng này hoặc cập nhật cài đặt tài khoản ngay trong menu này.",
      ),
    },
  ]
}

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
    const steps: DriveStep[] = getStops().flatMap((s) => {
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
      prevBtnText: tx("Back", "Quay lại"),
      nextBtnText: tx("Next", "Tiếp"),
      doneBtnText: tx("Start reviewing", "Bắt đầu làm việc"),
      closeBtnLabel: tx("Skip walkthrough", "Bỏ qua hướng dẫn"),
      overlayClickBehavior: "none",
      onPopoverRender: (popover, { state }) => {
        const idx = state.activeIndex ?? 0
        popover.closeButton.textContent = tx("Skip", "Bỏ qua")
        if (idx === 0 && total > 1) {
          popover.nextButton.textContent = tx("Start", "Bắt đầu")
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
