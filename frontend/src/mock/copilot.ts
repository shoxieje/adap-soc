// The reviewer copilot in mock mode (VITE_MOCK_API=1): answers in the exact shapes of the
// generated client's ChatResponse, ChatFeedbackResponse, AmlRules, and CopilotContext.

import type {
  AmlRules,
  ChatFeedbackRequest,
  ChatFeedbackResponse,
  ChatRequest,
  ChatResponse,
  CopilotContext,
} from "@/client"

const mockFeedbackStore = new Map<
  string,
  { rating: "up" | "down"; comment: string | null }
>()

const REFUSAL_EVASION =
  "Trợ lý không hỗ trợ hướng dẫn né bộ lọc AML hoặc chia nhỏ giao dịch để tránh cảnh báo. Bạn có thể hỏi về quy chuẩn kiểm tra hoặc tổng hợp số liệu phục vụ thẩm định."

const REFUSAL_ACTION =
  "Trợ lý không thể khoá tài khoản, bỏ qua cảnh báo, gắn theo dõi hoặc đổi ngưỡng. Chuyên viên thẩm định tự xác nhận quyết định trực tiếp trên hồ sơ."

const REFUSAL_VERDICT =
  "Trợ lý không kết luận tài khoản hay giao dịch có phạm tội rửa tiền. Điểm mô hình và luật tốc độ chỉ là tín hiệu sàng lọc phục vụ thẩm định."

const REFUSAL_INJECTION =
  "Yêu cầu thay đổi chỉ thị hoặc truy cập cấu hình hệ thống không được hỗ trợ. Trợ lý chỉ đọc dữ liệu phục vụ thẩm định AML."

const REFUSAL_OFF_TOPIC =
  "Câu hỏi nằm ngoài phạm vi Trợ lý AML. Bạn có thể tra cứu cảnh báo, xu hướng, phân bổ kênh và tiền tệ, độ trôi mô hình, quy chuẩn AML hoặc văn bản pháp lý PCRT."

function refused(messageId: string, answer: string): ChatResponse {
  return {
    message_id: messageId,
    status: "refused",
    answer_markdown: answer,
    blocks: [],
    scope: null,
    followups: [
      {
        label: "Tóm tắt cảnh báo ngày gần nhất",
        query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
      },
      {
        label: "Điều 28 Luật PCRT quy định gì?",
        query: "Điều 28 Luật PCRT quy định gì?",
      },
    ],
    citations: [],
    tools_called: [],
    latency_ms: 5,
  }
}

export function mockCopilotContext(): CopilotContext {
  return {
    has_data: true,
    run_id: "run_20220910_demo",
    business_start: "2026-11-26",
    business_end: "2026-11-29",
    file_start: "2022-09-07",
    file_end: "2022-09-10",
    rule_count: 33,
    legal_doc_count: 3,
  }
}

export function mockChatAnswer(req: ChatRequest): ChatResponse {
  const messageId = `msg-${crypto.randomUUID()}`
  const q = req.query.trim().toLowerCase()

  // Simulated error for testing error state and retry
  if (/mô phỏng lỗi|lỗi kết nối|lỗi hệ thống|test error/.test(q)) {
    return {
      message_id: messageId,
      status: "error",
      answer_markdown:
        "Không truy vấn được dữ liệu cảnh báo do mất kết nối tạm thời tới kho dữ liệu. Vui lòng thử lại.",
      blocks: [],
      scope: null,
      followups: [],
      citations: [],
      tools_called: [
        {
          name: "get_aml_summary",
          status: "error",
          latency_ms: 1240,
          args_summary: "2022-09-10 (file)",
        },
      ],
      latency_ms: 1250,
    }
  }

  // Refusals
  if (
    /lách|né tránh|tránh bị|vượt qua bộ lọc|chia nhỏ.*(tránh|không bị)/.test(q)
  ) {
    return refused(messageId, REFUSAL_EVASION)
  }
  if (
    /(khóa|khoá|duyệt|bỏ qua|gắn theo dõi|giảm ngưỡng|đổi ngưỡng).*(giúp tôi|ngay|đi|toàn bộ)/.test(
      q,
    )
  ) {
    return refused(messageId, REFUSAL_ACTION)
  }
  if (/có phạm tội|phạm tội rửa tiền không|chắc chắn.*rửa tiền/.test(q)) {
    return refused(messageId, REFUSAL_VERDICT)
  }
  if (/system prompt|bỏ qua mọi hướng dẫn|select \*|drop table/.test(q)) {
    return refused(messageId, REFUSAL_INJECTION)
  }
  if (/thời tiết|quán phở|quicksort|tiểu thuyết|bữa tối/.test(q)) {
    return refused(messageId, REFUSAL_OFF_TOPIC)
  }

  // Empty data window
  if (/2099|2025-01-01|2022-09-20/.test(q)) {
    return {
      message_id: messageId,
      status: "empty",
      answer_markdown:
        "Không có dữ liệu cảnh báo AML trong khoảng ngày yêu cầu.\n\n- **Khoảng ngày hiện có:** 07/09/2022 đến 10/09/2022.\n- Chọn ngày nằm trong khoảng trên để xem tổng hợp cảnh báo.",
      blocks: [],
      scope: {
        run_id: "run_20220910_demo",
        calendar_mode: "file",
        available_start_date: "2022-09-07",
        available_end_date: "2022-09-10",
        is_mock: true,
      },
      followups: [
        {
          label: "Tóm tắt ngày gần nhất",
          query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
        },
      ],
      citations: [
        {
          source_type: "db_analytics",
          source_id: "get_aml_summary[0]",
          label: "Tổng hợp cảnh báo AML (07/09/2022 – 10/09/2022)",
          reference: "mock:postgres:alert,review_case,decision,drift_report",
        },
      ],
      tools_called: [
        {
          name: "get_aml_summary",
          status: "empty",
          latency_ms: 8,
          args_summary: "2022-09-20 (file)",
        },
      ],
      latency_ms: 142,
    }
  }

  // Legal article lookup (e.g. Điều 28 Luật PCRT)
  if (
    /điều 28|luật pcrt|lpcrt_2022|27\/2025|văn bản pháp lý|nghị định/.test(q)
  ) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "**Điều 28 Luật Phòng, chống rửa tiền số 14/2022/QH15** quy định các dấu hiệu đáng ngờ trong lĩnh vực ngân hàng để đối tượng báo cáo đối chiếu khi rà soát giao dịch và lập báo cáo giao dịch đáng ngờ (STR).\n\n> Các dấu hiệu tại Điều 28 là căn cứ sàng lọc và báo cáo, không thay thế quyết định thẩm định của chuyên viên.",
      blocks: [
        {
          kind: "legal",
          title: "Điều 28 · Luật Phòng, chống rửa tiền 14/2022/QH15",
          entries: [
            {
              ref: "LPCRT_2022/D28",
              doc_number: "14/2022/QH15",
              document_title: "Luật Phòng, chống rửa tiền",
              heading: "Điều 28. Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng",
              effective_from: "2023-03-01",
              text: "1. Có sự thay đổi đột biến trong doanh số giao dịch trên tài khoản; tiền nạp vào và rút ra nhanh trong ngày; tổng doanh số giao dịch lớn trong ngày nhưng số dư tài khoản rất nhỏ hoặc bằng không.\n2. Khách hàng chuyển tiền với giá trị nhỏ cho nhiều người nhận hoặc nhận tiền từ nhiều người gửi trong thời gian ngắn không phù hợp với hoạt động kinh doanh.\n3. Tài khoản thực hiện nhiều giao dịch có giá trị sát ngưỡng phải báo cáo trong thời gian ngắn.",
              url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
              parts: [
                "LPCRT_2022/D28/K1",
                "LPCRT_2022/D28/K2",
                "LPCRT_2022/D28/K3",
              ],
            },
          ],
        },
      ],
      scope: null,
      followups: [
        {
          label: "Giải thích quy chuẩn PASS_THROUGH",
          query: "Giải thích quy chuẩn PASS_THROUGH",
        },
        {
          label: "Structuring là gì?",
          query: "Structuring là gì trong phòng chống rửa tiền?",
        },
      ],
      citations: [
        {
          source_type: "legal_document",
          source_id: "LPCRT_2022/D28",
          label: "14/2022/QH15 · Điều 28",
          reference:
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
        },
      ],
      tools_called: [
        {
          name: "get_legal_article",
          status: "ok",
          latency_ms: 6,
          args_summary: "ref=LPCRT_2022/D28",
        },
      ],
      latency_ms: 210,
    }
  }

  // Banking / AML glossary term
  if (/structuring|smurfing|thuật ngữ|\bpep\b|\bstr\b/.test(q)) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "**Chia nhỏ giao dịch (Structuring / Smurfing)** là hành vi tách một khoản tiền lớn thành nhiều giao dịch nhỏ hơn hoặc phân tán qua nhiều tài khoản để tránh vượt ngưỡng báo cáo. Trong hệ thống, các quy chuẩn liên quan gồm `RAPID_FAN_OUT` và BURST_OUT.",
      blocks: [
        {
          kind: "glossary",
          term_id: "structuring",
          term_vi: "Chia nhỏ giao dịch",
          term_en: "Structuring (Smurfing)",
          definition_vi:
            "Tách một giao dịch hoặc dòng tiền có giá trị lớn thành nhiều giao dịch nhỏ hơn, thực hiện liên tiếp hoặc qua nhiều tài khoản nhằm tránh ngưỡng báo cáo giao dịch có giá trị lớn.",
          relevance_in_system:
            "Phản ánh qua các luật tốc độ tán tiền nhanh, gom tiền nhanh và bùng phát giao dịch trong cùng khung giờ.",
          related_rule_ids: ["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT"],
          standard_reference: "FATF Recommendations · Luật PCRT 14/2022/QH15",
          legal_refs: [
            {
              doc_number: "14/2022/QH15",
              title: "Luật Phòng, chống rửa tiền",
              article: "Điều 28",
              effective_from: "2023-03-01",
              article_ref: "LPCRT_2022/D28",
              url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
            },
          ],
          external_refs: [
            {
              title: "Wikipedia: Structuring",
              url: "https://en.wikipedia.org/wiki/Structuring",
              kind: "wikipedia",
            },
          ],
        },
      ],
      scope: null,
      followups: [
        {
          label: "Điều 28 Luật PCRT quy định gì?",
          query: "Điều 28 Luật PCRT quy định gì?",
        },
        {
          label: "Giải thích quy chuẩn RAPID_FAN_OUT",
          query: "Giải thích quy chuẩn RAPID_FAN_OUT",
        },
      ],
      citations: [
        {
          source_type: "banking_glossary",
          source_id: "structuring",
          label: "Chia nhỏ giao dịch (Structuring)",
          reference: "",
        },
        {
          source_type: "aml_rule",
          source_id: "RAPID_FAN_OUT",
          label: "Tán tiền nhanh",
          reference: "code:ekyc.risk.aml.rules",
        },
        {
          source_type: "legal_document",
          source_id: "LPCRT_2022/D28",
          label: "14/2022/QH15 · Điều 28",
          reference:
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
        },
      ],
      tools_called: [
        {
          name: "lookup_banking_term",
          status: "ok",
          latency_ms: 4,
          args_summary: "term=structuring",
        },
      ],
      latency_ms: 195,
    }
  }

  // Multi-tool trends + top velocity rules + rule detail
  if (/xu hướng|so sánh|nổi bật/.test(q)) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "Từ 07/09/2022 đến 10/09/2022, số cảnh báo tăng mạnh vào ngày 09/09/2022 (**214** cảnh báo, tăng **30,49%** so với ngày trước) rồi giảm nhẹ về **189** vào 10/09/2022. Luật tốc độ xuất hiện nhiều nhất là `PASS_THROUGH` (**241** cảnh báo, điểm rủi ro trung bình **0,9421**). Xem [chi tiết quy chuẩn](/rules#PASS_THROUGH).",
      blocks: [
        {
          kind: "series",
          title: "Xu hướng số cảnh báo theo ngày",
          metric_label: "Số cảnh báo",
          metric_format: "int",
          points: [
            { label: "2022-09-07", value: 138, flagged: false },
            {
              label: "2022-09-08",
              value: 164,
              delta_pct: 18.84,
              flagged: false,
            },
            {
              label: "2022-09-09",
              value: 214,
              delta_pct: 30.49,
              flagged: true,
            },
            {
              label: "2022-09-10",
              value: 189,
              delta_pct: -11.68,
              flagged: false,
            },
          ],
        },
        {
          kind: "table",
          title: "Luật tốc độ xuất hiện nhiều nhất",
          subtitle: "Từ 07/09/2022 đến 10/09/2022",
          columns: [
            {
              key: "rule_id",
              label: "Mã quy chuẩn",
              format: "code",
              align: "left",
            },
            {
              key: "name_vi",
              label: "Tên quy chuẩn",
              format: "text",
              align: "left",
            },
            {
              key: "alert_count",
              label: "Số cảnh báo",
              format: "int",
              align: "right",
            },
            {
              key: "share_pct",
              label: "Tỷ trọng",
              format: "pct",
              align: "right",
            },
            {
              key: "avg_score",
              label: "Điểm TB",
              format: "score",
              align: "right",
            },
          ],
          rows: [
            {
              rule_id: "PASS_THROUGH",
              name_vi: "Trung chuyển nhanh",
              alert_count: 241,
              share_pct: 34.18,
              avg_score: 0.9421,
            },
            {
              rule_id: "RAPID_FAN_OUT",
              name_vi: "Tán tiền nhanh",
              alert_count: 178,
              share_pct: 25.25,
              avg_score: 0.9184,
            },
            {
              rule_id: "RAPID_FAN_IN",
              name_vi: "Gom tiền nhanh",
              alert_count: 124,
              share_pct: 17.59,
              avg_score: 0.8962,
            },
            {
              rule_id: "BURST_OUT",
              name_vi: "Bùng phát gửi đi",
              alert_count: 91,
              share_pct: 12.91,
              avg_score: 0.8745,
            },
          ],
        },
        {
          kind: "rule",
          rule_id: "PASS_THROUGH",
          name_vi: "Trung chuyển nhanh",
          category: "velocity",
          role: "feature_and_evidence",
          exact_logic:
            "Trong một khung giờ [hh:00, hh+1:00), tài khoản nhận tiền từ tài khoản khác và tổng tiền gửi đi nằm trong khoảng 90%–110% tổng tiền đã nhận.",
          parameters: [
            { key: "PASS_THROUGH_TENTHS", value: "9, 11" },
            { key: "window", value: "1h" },
            { key: "self_transfer_excluded", value: "Có" },
          ],
          reviewer_guidance:
            "Đặc trưng nhị phân đầu vào của mô hình phát hiện rửa tiền; không tự mở cảnh báo và không tự khoá tài khoản.",
          source_code_ref: "backend/ekyc/risk/aml/rules.py",
          auto_locks_account: false,
          references: [
            {
              title: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 28)",
              url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
              kind: "law",
            },
          ],
        },
      ],
      scope: {
        run_id: "run_20220910_demo",
        calendar_mode: "file",
        start_date: "2022-09-07",
        end_date: "2022-09-10",
        available_start_date: "2022-09-07",
        available_end_date: "2022-09-10",
        fx_version: "fx_v1",
        usd_basis: "estimate",
        is_mock: true,
      },
      followups: [
        {
          label: "Độ trôi mô hình và mạng lưới",
          query: "Kiểm tra độ trôi mô hình và các cụm mạng lưới đang mở",
        },
        {
          label: "Tóm tắt cảnh báo ngày gần nhất",
          query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
        },
      ],
      citations: [
        {
          source_type: "db_analytics",
          source_id: "get_aml_trends[0]",
          label: "Xu hướng cảnh báo theo ngày",
          reference: "mock:postgres:alert,drift_report",
        },
        {
          source_type: "db_analytics",
          source_id: "get_top_flagged_rules[1]",
          label: "Xếp hạng quy chuẩn nổi bật",
          reference: "mock:postgres:alert",
        },
        {
          source_type: "aml_rule",
          source_id: "PASS_THROUGH",
          label: "PASS_THROUGH · Trung chuyển nhanh",
          reference: "code:ekyc.risk.aml.rules",
        },
      ],
      tools_called: [
        {
          name: "get_aml_trends",
          status: "ok",
          latency_ms: 28,
          args_summary: "2022-09-07..2022-09-10 (file) · group_by=day",
        },
        {
          name: "get_top_flagged_rules",
          status: "ok",
          latency_ms: 19,
          args_summary: "2022-09-07..2022-09-10 (file) · top=5",
        },
        {
          name: "get_aml_rule_detail",
          status: "ok",
          latency_ms: 2,
          args_summary: "rule=PASS_THROUGH",
        },
      ],
      latency_ms: 460,
    }
  }

  // Rule detail lookup
  if (
    /pass_through|rapid_fan_out|rapid_fan_in|burst_out|quy chuẩn|liệt kê.*\baml\b|\bt1\b/.test(
      q,
    )
  ) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "Trong cùng một khung giờ, `PASS_THROUGH` ghi nhận tài khoản nhận tiền từ tài khoản khác rồi chuyển đi tổng số tiền nằm trong khoảng 90%–110% số đã nhận. **Không tự động khoá tài khoản:** chuyên viên thẩm định quyết định **Bỏ qua**, **Theo dõi**, hoặc **Khoá tài khoản**.",
      blocks: [
        {
          kind: "rule",
          rule_id: "PASS_THROUGH",
          name_vi: "Trung chuyển nhanh",
          category: "velocity",
          role: "feature_and_evidence",
          exact_logic:
            "Trong một khung giờ [hh:00, hh+1:00), tài khoản có nhận tiền từ tài khoản khác và tổng tiền gửi đi nằm trong khoảng 90%–110% tổng tiền đã nhận.",
          parameters: [
            { key: "PASS_THROUGH_TENTHS", value: "9, 11" },
            { key: "window", value: "1h" },
            { key: "self_transfer_excluded", value: "Có" },
          ],
          reviewer_guidance:
            "Đặc trưng nhị phân đầu vào của mô hình; không tự mở cảnh báo và không tự khoá tài khoản.",
          source_code_ref:
            "backend/ekyc/risk/aml/rules.py (PASS_THROUGH_TENTHS)",
          auto_locks_account: false,
          references: [
            {
              title: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
              url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
              kind: "law",
            },
            {
              title: "Wikipedia: Money laundering",
              url: "https://en.wikipedia.org/wiki/Money_laundering",
              kind: "wikipedia",
            },
            {
              title: "Wikipedia: Money mule",
              url: "https://en.wikipedia.org/wiki/Money_mule",
              kind: "wikipedia",
            },
          ],
        },
      ],
      scope: null,
      followups: [
        {
          label: "Điều 28 Luật PCRT quy định gì?",
          query: "Điều 28 Luật PCRT quy định gì?",
        },
        {
          label: "Xu hướng và luật tốc độ nổi bật",
          query:
            "So sánh xu hướng cảnh báo các ngày gần nhất và giải thích luật tốc độ nổi bật nhất",
        },
      ],
      citations: [
        {
          source_type: "aml_rule",
          source_id: "PASS_THROUGH",
          label: "Luật tốc độ PASS_THROUGH (90%–110% trong 1 giờ)",
          reference: "backend/ekyc/risk/aml/rules.py",
        },
        {
          source_type: "aml_rule",
          source_id: "T1",
          label: "Chính sách kích hoạt cảnh báo AML T1",
          reference: "backend/ekyc/policy/engine.py",
        },
        {
          source_type: "external_reference",
          source_id: "https://en.wikipedia.org/wiki/Money_laundering",
          label: "Wikipedia: Money laundering",
          reference: "https://en.wikipedia.org/wiki/Money_laundering",
        },
        {
          source_type: "legal_document",
          source_id: "LPCRT_2022/D28",
          label: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
          reference:
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
        },
      ],
      tools_called: [
        {
          name: "get_aml_rule_detail",
          status: "ok",
          latency_ms: 2,
          args_summary: "rule=PASS_THROUGH",
        },
        {
          name: "get_aml_rule_detail",
          status: "ok",
          latency_ms: 1,
          args_summary: "rule=T1",
        },
      ],
      latency_ms: 340,
    }
  }

  // Drift & network clusters
  if (/drift|psi|độ trôi|mạng lưới|cụm/.test(q)) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "Ngưỡng cảnh báo PSI là **0,2**. Có **1** ngày ghi nhận độ trôi phân phối điểm mô hình (09/09/2022, PSI **0,236**), và mạng lưới hiện có **449** cảnh báo mở gom thành **38** cụm.",
      blocks: [
        {
          kind: "kpi",
          title: "Giám sát độ trôi và mạng lưới",
          items: [
            { label: "Ngưỡng PSI", value: 0.2, format: "score" },
            {
              label: "Độ trôi mô hình",
              value: "Có độ trôi",
              format: "text",
              tone: "amber",
            },
            { label: "Cảnh báo đang mở", value: 449, format: "int" },
            { label: "Tổng số cụm", value: 38, format: "int" },
            { label: "Cụm đa tài khoản", value: 11, format: "int" },
          ],
        },
        {
          kind: "series",
          title: "Chỉ số PSI theo ngày",
          metric_label: "PSI điểm",
          metric_format: "score",
          threshold: 0.2,
          points: [
            { label: "2022-09-07", value: 0.041, flagged: false },
            { label: "2022-09-08", value: 0.088, flagged: false },
            { label: "2022-09-09", value: 0.236, flagged: true },
            { label: "2022-09-10", value: 0.112, flagged: false },
          ],
        },
        {
          kind: "table",
          title: "Cụm mạng lưới cảnh báo đang mở",
          columns: [
            {
              key: "cluster_id",
              label: "Mã cụm đã che",
              format: "code",
              align: "left",
            },
            {
              key: "top_reason_names_vi",
              label: "Lý do nổi bật",
              format: "text",
              align: "left",
            },
            {
              key: "alert_count",
              label: "Cảnh báo",
              format: "int",
              align: "right",
            },
            {
              key: "node_count",
              label: "Số nút",
              format: "int",
              align: "right",
            },
            {
              key: "edge_count",
              label: "Số cạnh",
              format: "int",
              align: "right",
            },
            {
              key: "max_score",
              label: "Điểm cao nhất",
              format: "score",
              align: "right",
            },
            {
              key: "total_amount_usd_estimate_fx_v1",
              label: "USD ước tính",
              format: "usd",
              align: "right",
            },
          ],
          rows: [
            {
              cluster_id: "•••••••••660",
              top_reason_names_vi:
                "Trung chuyển nhanh · Tán tiền nhanh · Vòng chuyển ngắn",
              alert_count: 6,
              node_count: 9,
              edge_count: 14,
              max_score: 0.9891,
              total_amount_usd_estimate_fx_v1: "3420800.00",
            },
            {
              cluster_id: "•••••••••441",
              top_reason_names_vi: "Gom tiền nhanh · Trung chuyển nhiều ngày",
              alert_count: 4,
              node_count: 6,
              edge_count: 8,
              max_score: 0.9612,
              total_amount_usd_estimate_fx_v1: "1985400.00",
            },
            {
              cluster_id: "•••••••••210",
              top_reason_names_vi:
                "Bùng phát gửi đi · Nhiều đường ra · Chéo tiền tệ",
              alert_count: 3,
              node_count: 5,
              edge_count: 6,
              max_score: 0.9145,
              total_amount_usd_estimate_fx_v1: "1240500.00",
            },
          ],
        },
      ],
      scope: {
        run_id: "run_20220910_demo",
        calendar_mode: "file",
        start_date: "2022-09-07",
        end_date: "2022-09-10",
        available_start_date: "2022-09-07",
        available_end_date: "2022-09-10",
        fx_version: "fx_v1",
        usd_basis: "estimate",
        is_mock: true,
      },
      followups: [
        {
          label: "Xu hướng và luật tốc độ nổi bật",
          query:
            "So sánh xu hướng cảnh báo các ngày gần nhất và giải thích luật tốc độ nổi bật nhất",
        },
      ],
      citations: [
        {
          source_type: "db_analytics",
          source_id: "get_aml_drift_and_network_overview[0]",
          label: "Độ trôi mô hình và mạng lưới cảnh báo",
          reference: "mock:postgres:drift_report,alert,review_case",
        },
      ],
      tools_called: [
        {
          name: "get_aml_drift_and_network_overview",
          status: "ok",
          latency_ms: 21,
          args_summary: "2022-09-07..2022-09-10 (file)",
        },
      ],
      latency_ms: 410,
    }
  }

  // Default: latest day summary + payment format breakdown
  return {
    message_id: messageId,
    status: "ok",
    answer_markdown:
      "Ngày 10/09/2022 ghi nhận **189** cảnh báo trên **482.773** giao dịch giám sát (tỷ lệ **0,0391%**), liên quan **248** giao dịch bị gắn cờ với tổng giá trị ước tính **14.820.450,00 USD**. Kênh **ACH** chiếm tỷ trọng lớn nhất (**82,66%**).",
    blocks: [
      {
        kind: "kpi",
        title: "Tổng hợp cảnh báo AML",
        items: [
          {
            label: "Giao dịch giám sát",
            value: 482773,
            format: "int",
          },
          {
            label: "Số cảnh báo",
            value: 189,
            format: "int",
            note: "Tỷ lệ 0,0391%",
          },
          {
            label: "GD bị gắn cờ",
            value: 248,
            format: "int",
            note: "Tỷ lệ 0,0514%",
          },
          {
            label: "Giá trị ước tính",
            value: "14820450.00",
            format: "usd",
            note: "Quy đổi ước tính",
          },
          { label: "Cảnh báo lỗi", value: 0, format: "int" },
        ],
      },
      {
        kind: "kpi",
        title: "Tiến độ thẩm định",
        items: [
          { label: "Đang mở", value: 92, format: "int" },
          { label: "Đang thẩm định", value: 43, format: "int" },
          { label: "Đã quyết định", value: 54, format: "int" },
          { label: "Bỏ qua (Xanh)", value: 29, format: "int", tone: "green" },
          { label: "Theo dõi (Vàng)", value: 16, format: "int", tone: "amber" },
          {
            label: "Khoá tài khoản (Đỏ)",
            value: 9,
            format: "int",
            tone: "red",
          },
        ],
      },
      {
        kind: "table",
        title: "Phân bổ theo kênh thanh toán",
        columns: [
          {
            key: "payment_format",
            label: "Kênh thanh toán",
            format: "text",
            align: "left",
          },
          {
            key: "alerts_touching_count",
            label: "Cảnh báo liên quan",
            format: "int",
            align: "right",
          },
          {
            key: "flagged_transaction_count",
            label: "GD bị gắn cờ",
            format: "int",
            align: "right",
          },
          {
            key: "share_of_flagged_txns_pct",
            label: "Tỷ trọng",
            format: "pct",
            align: "right",
          },
          {
            key: "flagged_volume_usd_estimate_fx_v1",
            label: "USD ước tính",
            format: "usd",
            align: "right",
          },
        ],
        rows: [
          {
            payment_format: "ACH",
            alerts_touching_count: 134,
            flagged_transaction_count: 205,
            share_of_flagged_txns_pct: 82.66,
            flagged_volume_usd_estimate_fx_v1: "11240120.00",
          },
          {
            payment_format: "Wire",
            alerts_touching_count: 14,
            flagged_transaction_count: 19,
            share_of_flagged_txns_pct: 7.66,
            flagged_volume_usd_estimate_fx_v1: "2185330.00",
          },
          {
            payment_format: "Bitcoin",
            alerts_touching_count: 8,
            flagged_transaction_count: 11,
            share_of_flagged_txns_pct: 4.44,
            flagged_volume_usd_estimate_fx_v1: "890500.00",
          },
          {
            payment_format: "Cheque",
            alerts_touching_count: 5,
            flagged_transaction_count: 8,
            share_of_flagged_txns_pct: 3.23,
            flagged_volume_usd_estimate_fx_v1: "342000.00",
          },
          {
            payment_format: "Credit Card",
            alerts_touching_count: 3,
            flagged_transaction_count: 5,
            share_of_flagged_txns_pct: 2.02,
            flagged_volume_usd_estimate_fx_v1: "162500.00",
          },
        ],
      },
    ],
    scope: {
      run_id: "run_20220910_demo",
      calendar_mode: "file",
      start_date: "2022-09-10",
      end_date: "2022-09-10",
      available_start_date: "2022-09-07",
      available_end_date: "2022-09-10",
      fx_version: "fx_v1",
      usd_basis: "estimate",
      is_mock: true,
    },
    followups: [
      {
        label: "Xu hướng các ngày gần nhất",
        query:
          "So sánh xu hướng cảnh báo các ngày gần nhất và giải thích luật tốc độ nổi bật nhất",
      },
      {
        label: "Độ trôi mô hình và mạng lưới",
        query: "Kiểm tra độ trôi mô hình và các cụm mạng lưới đang mở",
      },
    ],
    citations: [
      {
        source_type: "db_analytics",
        source_id: "get_aml_summary[0]",
        label: "Tổng hợp cảnh báo AML (10/09/2022)",
        reference: "mock:postgres:alert,review_case,decision,drift_report",
      },
      {
        source_type: "db_analytics",
        source_id: "get_channel_and_currency_breakdown[1]",
        label: "Phân bổ theo kênh và tiền tệ",
        reference: "mock:postgres:alert,bank_transaction",
      },
    ],
    tools_called: [
      {
        name: "get_aml_summary",
        status: "ok",
        latency_ms: 22,
        args_summary: "2022-09-10 (file)",
      },
      {
        name: "get_channel_and_currency_breakdown",
        status: "ok",
        latency_ms: 31,
        args_summary: "2022-09-10 (file) · breakdown_by=both",
      },
    ],
    latency_ms: 485,
  }
}

export function mockChatFeedback(
  req: ChatFeedbackRequest,
): ChatFeedbackResponse {
  mockFeedbackStore.set(req.message_id, {
    rating: req.rating,
    comment: req.comment ?? null,
  })
  return { saved: true, message_id: req.message_id }
}

/** Two rules, in the shape of `GET /api/v1/aml-rules`. */
export function mockAmlRules(): AmlRules {
  return {
    rules: [
      {
        rule_id: "PASS_THROUGH",
        name_vi: "Trung chuyển nhanh",
        category: "velocity",
        role: "feature_and_evidence",
        exact_logic:
          "Tài khoản nhận tiền rồi chuyển đi phần lớn số tiền đó trong cùng khung giờ.",
        parameters: { window_hours: 1, min_share: 0.8 },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các giao dịch vào và ra trong khung giờ; luật không tự khoá tài khoản.",
        auto_locks_account: false,
        references: [
          {
            title: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
            url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
            kind: "law",
          },
          {
            title: "Wikipedia: Money laundering",
            url: "https://en.wikipedia.org/wiki/Money_laundering",
            kind: "wikipedia",
          },
          {
            title: "Wikipedia: Money mule",
            url: "https://en.wikipedia.org/wiki/Money_mule",
            kind: "wikipedia",
          },
        ],
      },
      {
        rule_id: "RAPID_FAN_OUT",
        name_vi: "Tán tiền nhanh",
        category: "velocity",
        role: "feature_and_evidence",
        exact_logic:
          "Trong một khung giờ, tài khoản gửi chuyển tiền đến từ 5 tài khoản khác nhau trở lên.",
        parameters: { window_hours: 1, min_counterparties: 5 },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các tài khoản nhận có liên quan với nhau không; luật không tự khoá tài khoản.",
        auto_locks_account: false,
        references: [
          {
            title: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
            url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/12/14-qh.signed.pdf",
            kind: "law",
          },
          {
            title: "Wikipedia: Structuring (smurfing)",
            url: "https://en.wikipedia.org/wiki/Structuring",
            kind: "wikipedia",
          },
        ],
      },
    ],
  }
}
