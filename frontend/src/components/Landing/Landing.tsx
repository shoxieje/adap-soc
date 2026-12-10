import { type CSSProperties, type ReactNode, useEffect, useRef } from "react"

import { Mark } from "@/components/Common/Mark"

import { Globe, type Scene } from "./Globe"
import "./landing.css"

// Full page loads, not router links: the app (applicant or staff) is picked when the page loads.
const APPLY = "/signup?app=applicant"
const STAFF = "/login?app=staff"
const VIDEO =
  "https://drive.google.com/file/d/192mcg8w9Lua4SA9AqgDBpS-u-84V5c15/view"
const LOGIN = "/login"

/* The film, in screens scrolled. Money moves across a globe; one person opens an account, then
 * many across Vietnam do; money starts to move between them, five pass it round in a loop, and a
 * person decides. */
const CHAPTERS: { scene: Scene; from: number; to: number; cap: string }[] = [
  { scene: "one", from: 0.3, to: 2.2, cap: "Chụp căn cước. Nhìn vào camera." },
  {
    scene: "all",
    from: 2.2,
    to: 3.8,
    cap: "Hồ sơ rõ được mở ngay. Hồ sơ chưa rõ chờ nhân viên.",
  },
  { scene: "net", from: 3.8, to: 5.3, cap: "Tài khoản mới bắt đầu giao dịch." },
  {
    scene: "loop",
    from: 5.3,
    to: 6.8,
    cap: "Tiền quay vòng. Hệ thống đánh dấu.",
  },
  {
    scene: "decide",
    from: 6.8,
    to: 8.6,
    cap: "AI tóm tắt. Nhân viên quyết định.",
  },
]
const SCREENS = 10.2
const END_AT = 8.6

const NOTE =
  "Năm tài khoản mở trong cùng một tuần. 98 triệu đi qua cả năm tài khoản trong một giờ rồi về lại tài khoản đầu. Đây là cách thường dùng để che nguồn gốc tiền."

const ALERTS: { who: string[]; t: string; d: string; r: 0 | 1 | 2 }[] = [
  {
    who: ["#ff8a80", "#4dd0c4", "#ffd54f"],
    t: "Tiền đi một vòng",
    d: "98 triệu qua 5 tài khoản trong 1 giờ",
    r: 2,
  },
  {
    who: ["#7ab8ff"],
    t: "Vào rồi ra ngay",
    d: "Nhận 40 triệu, chuyển hết sau 6 phút",
    r: 2,
  },
  {
    who: ["#c39bff", "#7bd389"],
    t: "Chia nhỏ cho lọt",
    d: "12 lần chuyển, lần nào cũng dưới 10 triệu",
    r: 1,
  },
  {
    who: ["#ffab66"],
    t: "Tài khoản mới, tiền lớn",
    d: "Mở hôm qua, hôm nay nhận 200 triệu",
    r: 1,
  },
  {
    who: ["#f78fc5", "#4dd0c4", "#ff8a80", "#7ab8ff"],
    t: "Nhiều người gửi, một người nhận",
    d: "9 tài khoản cùng chuyển về một nơi",
    r: 2,
  },
  {
    who: ["#ffd54f"],
    t: "Giờ lạ",
    d: "Chuyển liên tục lúc 3 giờ sáng",
    r: 0,
  },
]
const RISK = [
  ["risk--low", "Thấp"],
  ["risk--mid", "Vừa"],
  ["risk--high", "Cao"],
] as const

const FAQ: [string, string][] = [
  [
    "Adap SOC là gì?",
    "Hệ thống mở tài khoản ví điện tử bằng định danh điện tử (eKYC) và giám sát giao dịch để phát hiện rửa tiền (AML). Đây là dự án môn học AI20K tại VinUni.",
  ],
  [
    "Mở tài khoản cần gì và mất bao lâu?",
    "Một thẻ căn cước và camera điện thoại. Bạn chụp hai mặt thẻ rồi quay khuôn mặt vài giây. Kết quả có sau khoảng nửa phút.",
  ],
  [
    "Ảnh chưa đạt thì sao?",
    "Ứng dụng nói rõ lỗi, ví dụ ảnh mờ, bị loá hay thiếu góc thẻ, rồi cho bạn chụp lại.",
  ],
  [
    "Hệ thống kiểm tra những gì?",
    "12 bước: chất lượng ảnh, thẻ thật hay giả, đọc chữ trên thẻ, quy tắc số căn cước, khuôn mặt có khớp ảnh trên thẻ, có phải người thật trước camera, danh sách đen và khuôn mặt đã đăng ký dưới tên khác.",
  ],
  [
    "Xanh, Vàng, Đỏ nghĩa là gì?",
    "Xanh: bộ quy tắc mở tài khoản ngay. Vàng: chưa đủ chắc chắn. Đỏ: có dấu hiệu gian lận. Hồ sơ vàng và đỏ đều chuyển cho nhân viên quyết định: duyệt, yêu cầu bổ sung hoặc từ chối.",
  ],
  [
    "Phát hiện rửa tiền bằng cách nào?",
    "Mô hình chấm điểm từng giao dịch dựa trên cách tiền đi qua các tài khoản trong vài ngày. Giao dịch điểm cao thành cảnh báo kèm lý do. Nhân viên chọn bỏ qua, theo dõi hay khoá tài khoản.",
  ],
  [
    "AI có tự duyệt hay khoá tài khoản không?",
    "Không. AI chỉ lập kế hoạch các bước và viết lời giải thích. Kết quả do bộ quy tắc cố định đưa ra, ca khó do nhân viên quyết định. Tắt AI thì kết quả kiểm tra và quyết định vẫn như cũ.",
  ],
  [
    "AI thấy dữ liệu gì của tôi?",
    "Khi mở tài khoản, AI chỉ nhận tên bước kiểm tra, trạng thái, điểm và ngưỡng; không nhận ảnh. Trợ lý AML lọc câu hỏi trước khi gửi cho AI.",
  ],
  [
    "Dữ liệu được giữ bao lâu?",
    "Ảnh được mã hoá khi lưu; máy chủ không lưu tệp video. Dữ liệu nhận dạng của hồ sơ chưa hoàn tất bị xoá sau 30 ngày, của hồ sơ bị từ chối sau 90 ngày. Chi tiết ở trang Quyền riêng tư.",
  ],
  [
    "Tôi có dùng giấy tờ thật được không?",
    "Không. Bản thử chỉ dùng thẻ mẫu có in chữ MẪU / SPECIMEN. Đừng nhập giấy tờ, khuôn mặt hay số căn cước thật.",
  ],
]

/** A line of words that sharpen in one after another (its state is set by the scroll). */
function Words({ lines }: { lines: string[] }) {
  let i = 0
  return (
    <>
      {lines.map((line, n) => (
        <span key={line}>
          {n > 0 && <br />}
          {line.split(" ").map((w, k, all) => (
            <span
              key={`${w}-${k}`}
              className="w"
              style={{ "--i": i++ } as CSSProperties}
            >
              {k < all.length - 1 ? `${w} ` : w}
            </span>
          ))}
        </span>
      ))}
    </>
  )
}

function TickMark() {
  return (
    <svg viewBox="0 0 12 12" aria-hidden>
      <path
        d="M2.5 6.3 5 8.7 9.6 3.4"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function Tick() {
  return (
    <i className="tick">
      <TickMark />
    </i>
  )
}

function Swap({
  href,
  kind,
  a,
  b,
}: {
  href: string
  kind: "ink" | "soft"
  a: ReactNode
  b: string
}) {
  return (
    <a className={`btn btn--${kind} swap`} href={href}>
      <span className="sw">
        <span className="sw-a">{a}</span>
        <span className="sw-b" aria-hidden>
          {b}
        </span>
      </span>
    </a>
  )
}

function Ctas() {
  return (
    <span className="duo">
      <Swap
        href={APPLY}
        kind="ink"
        a="Mở tài khoản thử"
        b="Dùng căn cước mẫu"
      />
      <Swap href={STAFF} kind="soft" a="Trang nhân viên" b="Xem cảnh báo" />
    </span>
  )
}

export function Landing() {
  const root = useRef<HTMLDivElement>(null)
  const pinRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<Scene>("hello")

  useEffect(() => {
    const el = root.current
    if (!el) return
    const $ = <T extends Element>(s: string) => el.querySelector<T>(s)
    const $$ = (s: string) => [...el.querySelectorAll<HTMLElement>(s)]
    const film = $<HTMLElement>(".film")
    const pin = $<HTMLElement>(".pin")
    const hello = $<HTMLElement>(".hello")
    const ctas = $<HTMLElement>(".hello .ctas")
    const fin = $<HTMLElement>(".fin")
    const finCtas = $<HTMLElement>(".fin .ctas")
    if (!film || !pin || !hello || !ctas || !fin || !finCtas) return
    const helloLines = $$(".hello .np")
    const finLines = $$(".fin .np")
    const chapters = $$(".ch")
    const caps = $$(".caps .np")
    const steps = $$(".st")
    const blocks = $$(".block")
    blocks.forEach((b) => {
      b.classList.add("will-rise")
    })

    // The hello says itself on load, a line at a time; then the scroll takes over.
    let ready = 0
    const timers = [150, 550, 950].map((t, i) =>
      window.setTimeout(() => {
        ready = i + 1
        frame()
      }, t),
    )

    const clamp = (v: number) => Math.min(1, Math.max(0, v))
    const state = (node: HTMLElement, s: string | null) => {
      if (s === null) node.removeAttribute("data-s")
      else if (node.dataset.s !== s) node.dataset.s = s
    }
    const past = (node: HTMLElement, attr: string, k: number) =>
      node.dataset[attr] !== undefined && k >= Number(node.dataset[attr])

    function frame() {
      raf = 0
      const vh = window.innerHeight
      const y = window.scrollY
      const p = Math.max(0, -film!.getBoundingClientRect().top / vh)

      el!.classList.toggle("is-float", y > 8)
      el!.classList.toggle("is-past", y > vh * 0.25)

      const active = CHAPTERS.findIndex((c) => p >= c.from && p < c.to)
      const scene: Scene =
        active >= 0 ? CHAPTERS[active].scene : p >= END_AT ? "end" : "hello"
      sceneRef.current = scene
      if (pin!.dataset.scene !== scene) pin!.dataset.scene = scene
      pin!.classList.toggle("is-ready", ready >= 3)

      const gone = p >= CHAPTERS[0].from - 0.1
      hello!.classList.toggle("is-gone", gone)
      helloLines.forEach((n, i) => {
        state(n, gone ? "gone" : ready > i ? "said" : null)
      })
      ctas!.classList.toggle("is-on", ready >= 3 && !gone)

      chapters.forEach((ch, i) => {
        const { from, to } = CHAPTERS[i]
        const k = clamp((p - from) / (to - from))
        ch.classList.toggle("is-on", i === active)
        ch.style.setProperty("--draw", clamp(k / 0.28).toFixed(4))
        ch.style.setProperty("--sweep", clamp((k - 0.22) / 0.25).toFixed(4))
        for (const n of ch.querySelectorAll<HTMLElement>(
          "[data-at],[data-out],[data-match]",
        )) {
          n.classList.toggle("is-lit", past(n, "at", k))
          n.classList.toggle("is-out", past(n, "out", k))
          n.classList.toggle("is-matched", past(n, "match", k))
        }
      })
      caps.forEach((n, i) => {
        state(
          n,
          i === active ? "said" : active > i || p >= END_AT ? "gone" : null,
        )
      })

      const end = scene === "end"
      fin!.classList.toggle("is-on", end)
      finLines.forEach((n) => {
        state(n, end ? "said" : null)
      })
      finCtas!.classList.toggle("is-on", end)

      // After the film: each section's parts rise once; a statement's parts turn to ink as they pass.
      for (const b of blocks) {
        if (b.getBoundingClientRect().top < vh * 0.9) b.classList.add("is-seen")
      }
      for (const s of steps) {
        s.classList.toggle("is-lit", s.getBoundingClientRect().top < vh * 0.62)
      }
    }

    let raf = 0
    const soon = () => {
      raf = raf || requestAnimationFrame(frame)
    }
    window.addEventListener("scroll", soon, { passive: true })
    window.addEventListener("resize", soon, { passive: true })
    frame()
    return () => {
      timers.forEach(clearTimeout)
      cancelAnimationFrame(raf)
      window.removeEventListener("scroll", soon)
      window.removeEventListener("resize", soon)
    }
  }, [])

  const words = NOTE.split(" ")

  return (
    <div className="lp" ref={root}>
      <a className="mini" href="#top" aria-label="Lên đầu trang">
        <Mark className="size-6" />
        Adap SOC
      </a>
      <nav className="controls" aria-label="Trang">
        <a className="link" href="#cach-hoat-dong">
          Cách hoạt động
        </a>
        <a className="link" href="#cau-hoi">
          Câu hỏi
        </a>
        <a className="btn btn--soft btn--sm pill" href={LOGIN}>
          Đăng nhập
        </a>
        <span className="get">
          <a className="btn btn--ink btn--sm" href={APPLY}>
            <span>
              Mở tài khoản<span className="get-more"> thử</span>
            </span>
          </a>
          <a className="btn btn--soft btn--sm" href={STAFF}>
            Trang nhân viên
          </a>
        </span>
      </nav>
      <div className="edge" aria-hidden>
        {Array.from({ length: 3 }, (_, i) => (
          <i key={i} />
        ))}
      </div>

      <main>
        <section
          className="film"
          id="top"
          style={{ "--screens": SCREENS } as CSSProperties}
          aria-labelledby="hello-h"
        >
          <span id="cach-hoat-dong" className="anchor" />
          <div className="pin" data-scene="hello" ref={pinRef}>
            <Globe scene={sceneRef} host={pinRef} />

            <div className="layer">
              <div className="hello">
                <h1 className="head np" id="hello-h">
                  <Words
                    lines={["Xác minh đúng người.", "Theo sát dòng tiền."]}
                  />
                </h1>
                <p className="sub np">
                  <Words
                    lines={[
                      "Mở tài khoản bằng căn cước và khuôn mặt. Giao dịch bất thường được báo để nhân viên xem xét.",
                    ]}
                  />
                </p>
                <div className="ctas">
                  <Ctas />
                  <span className="fine">
                    Bản thử nghiệm, chỉ dùng dữ liệu mẫu.
                  </span>
                </div>
              </div>
            </div>

            {/* 1 · one person comes forward */}
            <div className="ch" aria-hidden>
              <div className="hero">
                <svg
                  className="idframe"
                  viewBox="0 0 300 190"
                  data-out={0.5}
                  aria-hidden
                >
                  <defs>
                    <linearGradient id="lp-sweep" x1="0" x2="1">
                      <stop offset="0" stopColor="#1f9d55" stopOpacity="0" />
                      <stop
                        offset="0.5"
                        stopColor="#1f9d55"
                        stopOpacity="0.3"
                      />
                      <stop offset="1" stopColor="#1f9d55" stopOpacity="0" />
                    </linearGradient>
                    <clipPath id="lp-card">
                      <rect x="1" y="1" width="298" height="188" rx="16" />
                    </clipPath>
                  </defs>
                  <rect
                    className="card-edge"
                    x="1"
                    y="1"
                    width="298"
                    height="188"
                    rx="16"
                    pathLength={100}
                  />
                  <rect
                    className="bar"
                    x="40"
                    y="150"
                    width="220"
                    height="8"
                    rx="4"
                  />
                  <rect
                    className="bar"
                    x="70"
                    y="166"
                    width="160"
                    height="6"
                    rx="3"
                  />
                  <g clipPath="url(#lp-card)">
                    <rect
                      className="light"
                      x="0"
                      y="0"
                      width="90"
                      height="190"
                    />
                  </g>
                </svg>
                <span className="me" data-out={0.5} data-match={0.86}>
                  <svg className="spot" viewBox="0 0 100 100" aria-hidden>
                    <circle cx="50" cy="50" r="48" pathLength={100} />
                  </svg>
                  <span className="lens">
                    <i className="b tl" />
                    <i className="b tr" />
                    <i className="b bl" />
                    <i className="b br" />
                    <i className="scan" />
                  </span>
                </span>
                <Orb
                  at={0.56}
                  x={-185}
                  y={-70}
                  my={-112}
                  tone="#3b82f6"
                  label="Thẻ thật"
                />
                <Orb
                  at={0.68}
                  x={190}
                  y={-25}
                  my={100}
                  tone="#8b5cf6"
                  label="Người thật, không phải ảnh"
                />
                <Orb
                  at={0.86}
                  x={-150}
                  y={110}
                  my={150}
                  tone="#14b8a6"
                  label="Đúng người trên thẻ"
                />
              </div>
            </div>

            {/* 2 · everyone */}
            <div className="ch" aria-hidden>
              <div className="tally">
                <span data-at={0.35}>
                  <i />
                  24 hồ sơ được mở
                </span>
                <span className="warn" data-at={0.55}>
                  <i />2 hồ sơ chờ nhân viên
                </span>
              </div>
            </div>

            {/* 3 · money moves: drawn by the globe */}
            <div className="ch" aria-hidden />

            {/* 4 · a ring */}
            <div className="ch" aria-hidden>
              <span className="flag" data-at={0.3}>
                <b>98 triệu</b>
                <small>quay vòng qua 5 tài khoản trong 1 giờ</small>
              </span>
            </div>

            {/* 5 · a person decides */}
            <div className="ch" aria-hidden>
              <div className="desk">
                <span className="rule" data-at={0.01}>
                  Quy tắc phát hiện: <b>tiền quay vòng</b>
                </span>
                <p className="note">
                  <small>AI tóm tắt</small>
                  {words.map((w, i) => (
                    <span
                      key={`${w}-${i}`}
                      data-at={(0.04 + (i / words.length) * 0.5).toFixed(3)}
                    >
                      {`${w} `}
                    </span>
                  ))}
                </p>
                <div className="decide" data-at={0.6}>
                  <span className="who">Nhân viên kiểm soát</span>
                  <span className="btns">
                    <span className="btn btn--soft btn--sm">Bỏ qua</span>
                    <span
                      className="btn btn--ink btn--sm press"
                      data-match={0.84}
                    >
                      Báo cáo
                    </span>
                  </span>
                  <svg
                    className="cursor"
                    viewBox="0 0 20 28"
                    data-at={0.72}
                    aria-hidden
                  >
                    <path
                      d="M2 2v20.4l5-4.6 3.3 7.6 3.4-1.5-3.3-7.5h7Z"
                      fill="#000"
                      stroke="#fff"
                      strokeWidth="1.6"
                      strokeLinejoin="round"
                    />
                  </svg>
                </div>
                <span className="done" data-at={0.9}>
                  <Tick />
                  Đã gửi báo cáo
                </span>
              </div>
            </div>

            <p className="caps narr" aria-hidden>
              {CHAPTERS.map((c) => (
                <span key={c.cap} className="np">
                  <Words lines={[c.cap]} />
                </span>
              ))}
            </p>

            <div className="layer">
              <div className="fin">
                <p className="head np">
                  <Words lines={["Thử với căn cước mẫu."]} />
                </p>
                <p className="sub np">
                  <Words
                    lines={[
                      "Không cần giấy tờ thật. Mọi hồ sơ ở đây là dữ liệu mẫu.",
                    ]}
                  />
                </p>
                <div className="ctas">
                  <Ctas />
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="block wrap" aria-labelledby="what-h">
          <h2 className="say" id="what-h">
            <span className="st">
              Một ứng dụng để mở tài khoản trên điện thoại.
            </span>{" "}
            <span className="st">
              Một bàn làm việc cho người chống rửa tiền.
            </span>{" "}
            <span className="st">Ở giữa, AI hỏi, hướng dẫn và kể lại.</span>{" "}
            <span className="st">
              Còn con số và quyết định thì không phải việc của AI.
            </span>{" "}
            Nhanh. Rõ. Có người chịu trách nhiệm.
          </h2>
        </section>

        <section className="block wrap" aria-labelledby="feed-h">
          <div className="feedrow">
            <div>
              <h2 className="say" id="feed-h">
                Mỗi cảnh báo là một câu chuyện.
                <br />
                <span className="lo">Đọc một lần là hiểu.</span>
              </h2>
              <span className="duo">
                <Swap
                  href={STAFF}
                  kind="soft"
                  a="Trang nhân viên"
                  b="Xem cảnh báo"
                />
              </span>
            </div>
            <div className="screen" aria-hidden>
              <header>
                Cảnh báo
                <small>Đang theo dõi</small>
              </header>
              <div className="feed">
                <div className="feed-in">
                  {[0, 1].flatMap((copy) =>
                    ALERTS.map((a) => (
                      <div key={`${copy}-${a.t}`} className="alert">
                        <span className="pile">
                          {a.who.map((c, i) => (
                            <span
                              key={`${c}-${i}`}
                              className="face"
                              style={{ "--c": c } as CSSProperties}
                            />
                          ))}
                        </span>
                        <span>
                          <b>{a.t}</b>
                          <p>{a.d}</p>
                        </span>
                        <span className={`risk ${RISK[a.r][0]}`}>
                          {RISK[a.r][1]}
                        </span>
                      </div>
                    )),
                  )}
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="block wrap" id="cau-hoi" aria-labelledby="faq-h">
          <h2 className="say" id="faq-h">
            Câu hỏi thường gặp
          </h2>
          <div className="faq">
            {FAQ.map(([q, a]) => (
              <details key={q}>
                <summary>{q}</summary>
                <p className="a">{a}</p>
              </details>
            ))}
          </div>
        </section>
      </main>

      <footer className="colophon">
        <div className="foot-brand">
          <span className="foot-name">
            <Mark className="size-5" />
            Adap SOC
          </span>
          <p>
            Mở tài khoản và chống rửa tiền cho ví điện tử. AI hỗ trợ, con người
            quyết định.
          </p>
        </div>
        <nav aria-label="Sản phẩm">
          <h3>Sản phẩm</h3>
          <a href={APPLY}>Mở tài khoản thử</a>
          <a href={STAFF}>Trang nhân viên</a>
          <a href="#cau-hoi">Câu hỏi thường gặp</a>
        </nav>
        <nav aria-label="Tìm hiểu thêm">
          <h3>Tìm hiểu thêm</h3>
          <a href={VIDEO} target="_blank" rel="noreferrer">
            Video giới thiệu
          </a>
          <a href="/privacy">Quyền riêng tư</a>
        </nav>
        <div className="foot-base">
          <span>
            © 2026 Nhóm Adap SOC: Nguyễn Ngọc Quang, Nguyễn Quang Vũ, Nguyễn
            Công Huy, Lê Quang Huy
          </span>
          <span>
            Dự án môn học AI20K, VinUni. Dữ liệu dùng thử là dữ liệu mẫu.
          </span>
        </div>
      </footer>
    </div>
  )
}

function Orb({
  at,
  x,
  y,
  my,
  tone,
  label,
}: {
  at: number
  x: number
  y: number
  my: number
  tone: string
  label: string
}) {
  return (
    <span
      className="orb"
      data-at={at}
      style={
        {
          "--ox": `${x}px`,
          "--oy": `${y}px`,
          "--mox": "0px",
          "--moy": `${my}px`,
          "--c": tone,
        } as CSSProperties
      }
    >
      <Tick />
      {label}
    </span>
  )
}
