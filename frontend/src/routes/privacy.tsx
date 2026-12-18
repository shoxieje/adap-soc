import { createFileRoute } from "@tanstack/react-router"

import { LanguageToggle } from "@/components/Common/LanguageToggle"
import { Wordmark } from "@/components/Common/Wordmark"
import { tx as txLocale, useI18n } from "@/lib/i18n"

export const Route = createFileRoute("/privacy")({
  component: Privacy,
  head: () => ({
    meta: [
      { title: txLocale("Privacy · Adap SOC", "Quyền riêng tư · Adap SOC") },
    ],
  }),
})

const SECTIONS: readonly [
  title: readonly [en: string, vi: string],
  lines: readonly (readonly [en: string, vi: string])[],
][] = [
  [
    ["This is a demo environment", "Đây là bản thử nghiệm"],
    [
      [
        "Adap SOC is a course project at VinUni. All applications, ID cards, and transactions provided for testing use sample data.",
        "Adap SOC là dự án môn học tại VinUni. Hồ sơ, thẻ căn cước và giao dịch mà nhóm cung cấp để dùng thử là dữ liệu mẫu tổng hợp.",
      ],
      [
        "When registering and verifying an account, please use sample details only. Do not submit real ID cards, faces, or ID numbers belonging to any person.",
        "Khi đăng ký và xác minh, vui lòng dùng thông tin mẫu. Không nhập giấy tờ, khuôn mặt hay số căn cước thật của bất kỳ ai.",
      ],
    ],
  ],
  [
    ["What we collect", "Hệ thống thu thập gì"],
    [
      [
        "Your full name, email address, and password when you create an account. The server stores only a secure hash of your password.",
        "Họ tên, email và mật khẩu khi tạo tài khoản. Máy chủ chỉ lưu giá trị băm của mật khẩu.",
      ],
      [
        "Photos of both sides of your ID card, a portrait photo, and a short face video during onboarding. The server extracts sample frames and discards the video file—video files are never stored.",
        "Ảnh hai mặt thẻ căn cước, một ảnh chân dung và một đoạn video khuôn mặt ngắn khi mở tài khoản. Máy chủ tách video thành các khung hình mẫu rồi bỏ tệp video, không lưu tệp video.",
      ],
      [
        "Information read from the card and face comparison data used to verify your application.",
        "Thông tin đọc từ thẻ và dữ liệu đối chiếu khuôn mặt, để xác minh hồ sơ.",
      ],
      [
        "Transactions reviewed for AML screening are simulated and not linked to real people.",
        "Giao dịch dùng để giám sát rửa tiền là giao dịch mô phỏng, không gắn với người thật.",
      ],
    ],
  ],
  [
    ["How we use it", "Dùng để làm gì"],
    [
      [
        "Only to verify identity, detect onboarding fraud, and screen for money laundering.",
        "Chỉ để xác minh danh tính, phát hiện gian lận khi mở tài khoản và phát hiện rửa tiền.",
      ],
      [
        "Applicants can view their own application status. Signed-in reviewers can inspect case details; links to stored photos expire after one minute.",
        "Người đăng ký xem được trạng thái hồ sơ của mình. Thẩm định viên đã đăng nhập xem được hồ sơ chi tiết; đường dẫn tới ảnh chỉ có hiệu lực trong một phút.",
      ],
      [
        "The system records verification steps, outcomes, photo link access, and reviewer decisions in an audit log.",
        "Hệ thống ghi vào sổ lưu vết các bước kiểm tra, kết luận, việc cấp đường dẫn ảnh và quyết định của thẩm định viên.",
      ],
    ],
  ],
  [
    ["Storage and protection", "Lưu trữ và bảo vệ"],
    [
      [
        "ID card photos, portrait photos, and extracted face frames are encrypted before being stored.",
        "Ảnh thẻ, ảnh chân dung và các khung hình mẫu được mã hoá trước khi lưu.",
      ],
    ],
  ],
  [
    ["What AI can see", "AI được thấy gì"],
    [
      [
        "During onboarding, the AI model receives only check names, statuses, scores, and thresholds—never photos.",
        "Khi mở tài khoản, mô hình AI chỉ nhận tên bước kiểm tra, trạng thái, điểm và ngưỡng; không nhận ảnh.",
      ],
      [
        "The AML Assistant filters questions before sending them to AI. Please do not enter personal information into questions.",
        "Trợ lý AML lọc câu hỏi trước khi gửi tới AI. Vui lòng không nhập thông tin nhận dạng vào câu hỏi.",
      ],
      [
        "AI never approves, rejects, or locks an account on its own. Green applications are approved by fixed rules; Amber and Red applications and AML alerts are decided by human reviewers.",
        "AI không tự duyệt, từ chối hay khoá tài khoản. Hồ sơ xanh do bộ quy tắc cố định duyệt; hồ sơ vàng, đỏ và cảnh báo rửa tiền do thẩm định viên quyết định.",
      ],
    ],
  ],
  [
    ["How long we keep data", "Giữ trong bao lâu"],
    [
      [
        "Each day, the system automatically deletes personal information from expired applications: after 30 days for incomplete, retake-pending, or document-requested cases; after 90 days for rejected cases. Case records remain without personal information.",
        "Mỗi ngày, hệ thống tự xoá dữ liệu nhận dạng của hồ sơ đến hạn: sau 30 ngày với hồ sơ chưa hoàn tất, đang chờ chụp lại hoặc được yêu cầu bổ sung; sau 90 ngày với hồ sơ bị từ chối. Bản ghi hồ sơ được giữ lại, không còn dữ liệu nhận dạng.",
      ],
      [
        "Verified applications are not deleted automatically due to record-retention requirements under the Anti-Money Laundering Law.",
        "Hồ sơ đã được xác minh không bị xoá tự động, vì nghĩa vụ lưu giữ hồ sơ theo Luật Phòng, chống rửa tiền.",
      ],
    ],
  ],
  [
    ["Your rights", "Quyền của bạn"],
    [
      [
        "This demo does not yet include an in-app deletion button. The server supports on-demand erasure: it deletes personal information and encrypted photos for unverified applications and records the erasure in the audit log.",
        "Bản thử nghiệm chưa có nút yêu cầu xoá trên giao diện. Máy chủ có chức năng xoá theo yêu cầu: xoá dữ liệu nhận dạng và ảnh đã mã hoá của các hồ sơ chưa được xác minh, rồi ghi việc xoá vào sổ lưu vết.",
      ],
      [
        "Erasure requests are declined if the account already has a verified application, and any application currently under review is skipped.",
        "Chức năng này từ chối yêu cầu nếu tài khoản đã có hồ sơ được xác minh, và bỏ qua hồ sơ đang được kiểm tra.",
      ],
    ],
  ],
  [
    ["Legal references", "Văn bản tham chiếu"],
    [
      [
        "Law on Personal Data Protection No. 91/2025/QH15 and Law on Anti-Money Laundering No. 14/2022/QH15.",
        "Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 và Luật Phòng, chống rửa tiền số 14/2022/QH15.",
      ],
    ],
  ],
]

function Privacy() {
  const { tx } = useI18n()
  return (
    <div className="min-h-svh bg-background">
      <header className="mx-auto flex max-w-2xl items-center justify-between px-6 py-6">
        <a
          href="/"
          className="inline-flex rounded-md focus-visible:outline-2 focus-visible:outline-ring"
        >
          <Wordmark asLink={false} />
        </a>
        <LanguageToggle />
      </header>
      <main className="mx-auto max-w-2xl px-6 pt-6 pb-20">
        <h1 className="text-3xl font-semibold tracking-tight">
          {tx("Privacy", "Quyền riêng tư")}
        </h1>
        <p className="mt-3 text-muted-foreground">
          {tx(
            "How we handle personal information, how long we keep it, and what rights you have.",
            "Hệ thống xử lý dữ liệu cá nhân thế nào, giữ bao lâu và bạn có quyền gì.",
          )}
        </p>
        <div className="mt-10 space-y-9">
          {SECTIONS.map(([title, lines], idx) => (
            <section key={idx}>
              <h2 className="text-lg font-semibold">
                {tx(title[0], title[1])}
              </h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed text-foreground/85">
                {lines.map((line, i) => (
                  <li key={i}>{tx(line[0], line[1])}</li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </main>
    </div>
  )
}
