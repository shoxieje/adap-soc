import { createFileRoute } from "@tanstack/react-router"

import { Wordmark } from "@/components/Common/Wordmark"

export const Route = createFileRoute("/privacy")({
  component: Privacy,
  head: () => ({ meta: [{ title: "Quyền riêng tư · Adap SOC" }] }),
})

const SECTIONS: [string, string[]][] = [
  [
    "Đây là bản thử nghiệm",
    [
      "Adap SOC là dự án môn học tại VinUni. Hồ sơ, thẻ căn cước và giao dịch mà nhóm cung cấp để dùng thử là dữ liệu mẫu tổng hợp.",
      "Khi đăng ký và xác minh, vui lòng dùng thông tin mẫu. Không nhập giấy tờ, khuôn mặt hay số căn cước thật của bất kỳ ai.",
    ],
  ],
  [
    "Hệ thống thu thập gì",
    [
      "Họ tên, email và mật khẩu khi tạo tài khoản. Máy chủ chỉ lưu giá trị băm của mật khẩu.",
      "Ảnh hai mặt thẻ căn cước, một ảnh chân dung và một đoạn video khuôn mặt ngắn khi mở tài khoản. Máy chủ tách video thành các khung hình mẫu rồi bỏ tệp video, không lưu tệp video.",
      "Thông tin đọc từ thẻ và dữ liệu đối chiếu khuôn mặt, để xác minh hồ sơ.",
      "Giao dịch dùng để giám sát rửa tiền là giao dịch mô phỏng, không gắn với người thật.",
    ],
  ],
  [
    "Dùng để làm gì",
    [
      "Chỉ để xác minh danh tính, phát hiện gian lận khi mở tài khoản và phát hiện rửa tiền.",
      "Người đăng ký xem được trạng thái hồ sơ của mình. Thẩm định viên đã đăng nhập xem được hồ sơ chi tiết; đường dẫn tới ảnh chỉ có hiệu lực trong một phút.",
      "Hệ thống ghi vào sổ lưu vết các bước kiểm tra, kết luận, việc cấp đường dẫn ảnh và quyết định của thẩm định viên.",
    ],
  ],
  [
    "Lưu trữ và bảo vệ",
    ["Ảnh thẻ, ảnh chân dung và các khung hình mẫu được mã hoá trước khi lưu."],
  ],
  [
    "AI được thấy gì",
    [
      "Khi mở tài khoản, mô hình ngôn ngữ (LLM) chỉ nhận tên bước kiểm tra, trạng thái, điểm và ngưỡng; không nhận ảnh.",
      "Trợ lý AML lọc câu hỏi trước khi gửi tới LLM. Vui lòng không nhập thông tin nhận dạng vào câu hỏi.",
      "AI không tự duyệt, từ chối hay khoá tài khoản. Hồ sơ xanh do bộ quy tắc cố định duyệt; hồ sơ vàng, đỏ và cảnh báo rửa tiền do thẩm định viên quyết định.",
    ],
  ],
  [
    "Giữ trong bao lâu",
    [
      "Mỗi ngày, hệ thống tự xoá dữ liệu nhận dạng của hồ sơ đến hạn: sau 30 ngày với hồ sơ chưa hoàn tất, đang chờ chụp lại hoặc được yêu cầu bổ sung; sau 90 ngày với hồ sơ bị từ chối. Bản ghi hồ sơ được giữ lại, không còn dữ liệu nhận dạng.",
      "Hồ sơ đã được xác minh không bị xoá tự động, vì nghĩa vụ lưu giữ hồ sơ theo Luật Phòng, chống rửa tiền.",
    ],
  ],
  [
    "Quyền của bạn",
    [
      "Bản thử nghiệm chưa có nút yêu cầu xoá trên giao diện. Máy chủ có chức năng xoá theo yêu cầu: xoá dữ liệu nhận dạng và ảnh đã mã hoá của các hồ sơ chưa được xác minh, rồi ghi việc xoá vào sổ lưu vết.",
      "Chức năng này từ chối yêu cầu nếu tài khoản đã có hồ sơ được xác minh, và bỏ qua hồ sơ đang được kiểm tra.",
    ],
  ],
  [
    "Văn bản tham chiếu",
    [
      "Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 và Luật Phòng, chống rửa tiền số 14/2022/QH15.",
    ],
  ],
]

function Privacy() {
  return (
    <div className="min-h-svh bg-background">
      <header className="mx-auto max-w-2xl px-6 py-6">
        <a
          href="/"
          className="inline-flex rounded-md focus-visible:outline-2 focus-visible:outline-ring"
        >
          <Wordmark asLink={false} />
        </a>
      </header>
      <main className="mx-auto max-w-2xl px-6 pt-6 pb-20">
        <h1 className="text-3xl font-semibold tracking-tight">
          Quyền riêng tư
        </h1>
        <p className="mt-3 text-muted-foreground">
          Hệ thống xử lý dữ liệu cá nhân thế nào, giữ bao lâu và bạn có quyền
          gì.
        </p>
        <div className="mt-10 space-y-9">
          {SECTIONS.map(([title, lines]) => (
            <section key={title}>
              <h2 className="text-lg font-semibold">{title}</h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed text-foreground/85">
                {lines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </main>
    </div>
  )
}
