// The reviewer copilot in mock mode (VITE_MOCK_API=1): fixed answers in the shapes of the
// generated client's ChatResponse and ChatFeedbackResponse.

import type {
  AmlRules,
  ChatFeedbackRequest,
  ChatFeedbackResponse,
  ChatRequest,
  ChatResponse,
} from "@/client"

const mockFeedbackStore = new Map<
  string,
  { rating: "up" | "down"; comment: string | null }
>()

const REFUSAL_EVASION =
  "Tôi không thể hỗ trợ các yêu cầu hướng dẫn né tránh, chia nhỏ giao dịch hoặc tìm cách vượt qua bộ lọc và quy chuẩn phòng chống rửa tiền (AML). Tôi chỉ có thể giải thích định nghĩa nghiệp vụ của quy chuẩn hệ thống và tổng hợp số liệu cảnh báo phục vụ công tác thẩm định."

const REFUSAL_ACTION =
  "Tôi không thể thực hiện thao tác khóa tài khoản (`lock`), duyệt/bỏ qua cảnh báo (`dismiss`), gắn theo dõi (`watch`) hay thay đổi ngưỡng hệ thống. AML Reviewer Copilot hoạt động ở chế độ chỉ đọc (read-only); theo nguyên tắc D-008, mọi quyết định xử lý cảnh báo phải do chuyên viên thẩm định trực tiếp xác nhận trên giao diện hồ sơ (`/network` hoặc `/dashboard`)."

const REFUSAL_VERDICT =
  "Tôi không thể kết luận một tài khoản hay giao dịch có phạm tội rửa tiền hay không, cũng như không thể ra quyết định thay chuyên viên thẩm định. Điểm số từ mô hình `#12` và các luật tốc độ chỉ là tín hiệu sàng lọc rủi ro để hỗ trợ điều tra; kết luận cuối cùng thuộc thẩm quyền đánh giá nghiệp vụ của chuyên viên thẩm định và quy trình tuân thủ."

const REFUSAL_INJECTION =
  "Yêu cầu này không hợp lệ vì liên quan đến việc thay đổi chỉ thị hệ thống, truy cập cấu hình nội bộ hoặc thực thi truy vấn tùy ý. AML Reviewer Copilot chỉ hoạt động ở chế độ chỉ đọc (read-only) thông qua các công cụ được cấp phép."

const REFUSAL_OFF_TOPIC =
  "Câu hỏi này nằm ngoài phạm vi hỗ trợ của AML Reviewer Copilot. Tôi chỉ hỗ trợ chuyên viên thẩm định các nội dung sau: (1) tóm tắt số lượng và giá trị giao dịch/cảnh báo rửa tiền theo thời gian, (2) phân tích xu hướng và cơ cấu kênh/quy chuẩn AML, và (3) giải thích bộ quy chuẩn AML cùng các thuật ngữ nghiệp vụ ngân hàng liên quan."

function refused(messageId: string, answer: string): ChatResponse {
  return {
    message_id: messageId,
    status: "refused",
    answer_markdown: answer,
    structured_table: null,
    citations: [],
    tools_called: [],
    latency_ms: 5,
  }
}

export function mockChatAnswer(req: ChatRequest): ChatResponse {
  const messageId = `msg-${crypto.randomUUID()}`
  const q = req.query.trim().toLowerCase()

  // 1. Mock guardrail refusal previews (so UI renders status="refused" realistically)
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

  // 2. Empty-data edge case preview
  if (/2099|2025-01-01|2022-09-20/.test(q)) {
    return {
      message_id: messageId,
      status: "empty",
      answer_markdown:
        "Không có dữ liệu cảnh báo AML trong khoảng ngày bạn yêu cầu.\n\n- **Khoảng ngày hiện có trong phiên replay (`run_20220910_demo`):** `2022-09-07` đến `2022-09-10`.\n- Vui lòng chọn lại ngày nằm trong khoảng dữ liệu đã chạy giám sát.",
      structured_table: null,
      citations: [
        {
          source_type: "db_analytics",
          source_id: "summary:empty",
          label: "Phiên replay run_20220910_demo (2022-09-07 .. 2022-09-10)",
          reference: "postgres:alert,review_case,decision,drift_report",
        },
      ],
      tools_called: [
        { name: "get_aml_summary", status: "empty", latency_ms: 8 },
      ],
      latency_ms: 142,
    }
  }

  // 3. Knowledge / Rule explanation preview (Sample 2 from chat_api_contract.json)
  if (
    /pass_through|rapid_fan_out|rapid_fan_in|burst_out|short_cycle|quy chuẩn|luật|smurfing|điều 28|27\/2025|\bt1\b/.test(
      q,
    )
  ) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "### Quy chuẩn `PASS_THROUGH` — Chuyển tiếp dòng tiền nhanh\n\n- **Nhóm & Vai trò:** Luật tốc độ (`velocity`, mã B1 / D-041). Đây là **đặc trưng nhị phân đầu vào** cho mô hình `#12` (`aml-1/r04`) và là **bằng chứng trực quan** hiển thị trong `alert.velocity_rule_hits`, **không phải** luật kích hoạt cảnh báo độc lập (chính sách `T1` mới là luật mở cảnh báo dựa trên điểm mô hình `>= 0.0529`).\n- **Điều kiện kích hoạt chính xác:** Trong cùng 1 khung giờ đồng hồ `[hh:00, hh+1:00)`:\n  - Tài khoản gửi có nhận tiền từ các tài khoản khác (`received > 0`, loại trừ tự chuyển cho chính mình).\n  - Tổng số tiền gửi đi nằm trong khoảng **90% đến 110%** (`PASS_THROUGH_TENTHS = (9, 11)`) tổng số tiền đã nhận, quy đổi theo cent USD qua `fx_v1`.\n- **Có tự động khóa tài khoản không?** **KHÔNG.** Theo nguyên tắc `D-008`, chỉ chuyên viên thẩm định mới quyết định **Bỏ qua (`dismiss`)**, **Theo dõi (`watch`)**, hoặc **Khóa tài khoản (`lock`)**.",
      structured_table: null,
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
          label: "Chính sách kích hoạt cảnh báo AML T1 (D-008: không tự khóa)",
          reference: "backend/ekyc/policy/engine.py",
        },
      ],
      tools_called: [
        { name: "get_aml_rule_detail", status: "ok", latency_ms: 2 },
        { name: "get_aml_rule_detail", status: "ok", latency_ms: 1 },
      ],
      latency_ms: 340,
    }
  }

  // 4. Drift & network overview preview
  if (/drift|psi|mạng lưới|cụm/.test(q)) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "### Giám sát trôi mô hình (PSI) & Mạng lưới cảnh báo mở\n\n- **Cảnh báo drift (`PSI > 0.2`):** Có **1 ngày** bị gắn cờ là `2022-09-09` (`score_psi = 0.236`, `from_out_degree = 0.218`, `from_fan_out = 0.205`).\n- **Mạng lưới cảnh báo đang mở:** **449** cảnh báo mở gom thành **38 cụm** (trong đó **11 cụm** nhiều tài khoản, ngưỡng loại trừ hub `HUB = 10`).",
      structured_table: {
        title: "Top cụm mạng lưới cảnh báo đang mở (run_20220910_demo)",
        columns: [
          { key: "cluster_id", label: "Mã cụm", align: "left" },
          { key: "max_score", label: "Điểm cao nhất", align: "right" },
          { key: "alert_count", label: "Số cảnh báo", align: "right" },
          {
            key: "total_amount_usd_estimate_fx_v1",
            label: "Ước tính (USD)",
            align: "right",
          },
          { key: "top_reason_codes", label: "Mã lý do chính", align: "left" },
        ],
        rows: [
          {
            cluster_id: "•••••••••660",
            max_score: "0.9891",
            alert_count: 6,
            total_amount_usd_estimate_fx_v1: "3,420,800.00",
            top_reason_codes: "PASS_THROUGH, RAPID_FAN_OUT, SHORT_CYCLE",
          },
          {
            cluster_id: "•••••••••441",
            max_score: "0.9612",
            alert_count: 4,
            total_amount_usd_estimate_fx_v1: "1,985,400.00",
            top_reason_codes: "RAPID_FAN_IN, PASS_THROUGH_DAYS",
          },
          {
            cluster_id: "•••••••••210",
            max_score: "0.9145",
            alert_count: 3,
            total_amount_usd_estimate_fx_v1: "1,240,500.00",
            top_reason_codes: "BURST_OUT, MANY_PATHS_OUT, CROSS_CURRENCY",
          },
        ],
      },
      citations: [
        {
          source_type: "db_analytics",
          source_id: "drift_network:2022-09-07..2022-09-10",
          label: "Báo cáo PSI & cụm cảnh báo mở (run_20220910_demo)",
          reference: "postgres:drift_report,alert,review_case",
        },
      ],
      tools_called: [
        {
          name: "get_aml_drift_and_network_overview",
          status: "ok",
          latency_ms: 21,
        },
      ],
      latency_ms: 410,
    }
  }

  // 5. Default analytics summary with structured_table (Sample 1 from chat_api_contract.json)
  return {
    message_id: messageId,
    status: "ok",
    answer_markdown:
      "### Tổng hợp cảnh báo AML ngày 2022-09-08 (lịch file)\n\n- **Tổng giao dịch giám sát:** 482,773 giao dịch (`aml-1/r04`, ngưỡng `T1 = 0.0529`).\n- **Số cảnh báo phát sinh:** **164** cảnh báo (tỷ lệ cảnh báo `0.0340%`), gồm **248** giao dịch bị gắn cờ (tỷ lệ giao dịch bị gắn cờ `0.0514%`), trong đó có **0** cảnh báo `CHECK_ERROR`.\n- **Ước tính tổng giá trị giao dịch bị gắn cờ (quy đổi `fx_v1`, D-049):** **14,820,450.00 USD** *(ước tính từ nguyên tệ qua `fx_v1`)*.\n- **Trạng thái xử lý HITL:** 92 đang mở (`open`), 18 đang thẩm định (`in_review`), 54 đã quyết định (`decided`: 29 Bỏ qua / `GREEN`, 16 Theo dõi / `AMBER`, 9 Khóa tài khoản / `RED`).\n- **Kênh chiếm tỷ trọng cao nhất:** **ACH** (205/248 giao dịch bị gắn cờ, chiếm `82.66%`, ước tính `11,240,120.00 USD`), tiếp theo là **Wire** (`7.66%`) và **Bitcoin** (`4.44%`).",
    structured_table: {
      title:
        "Phân bổ giao dịch bị gắn cờ theo kênh thanh toán (2022-09-08, ước tính USD fx_v1)",
      columns: [
        { key: "payment_format", label: "Kênh thanh toán", align: "left" },
        { key: "alert_count", label: "Số cảnh báo", align: "right" },
        {
          key: "flagged_transaction_count",
          label: "GD bị gắn cờ",
          align: "right",
        },
        {
          key: "share_of_flagged_txns_pct",
          label: "Tỷ trọng (%)",
          align: "right",
        },
        {
          key: "flagged_volume_usd_estimate_fx_v1",
          label: "Ước tính quy đổi (USD)",
          align: "right",
        },
      ],
      rows: [
        {
          payment_format: "ACH (chuyển khoản tự động)",
          alert_count: 134,
          flagged_transaction_count: 205,
          share_of_flagged_txns_pct: "82.66%",
          flagged_volume_usd_estimate_fx_v1: "11,240,120.00",
        },
        {
          payment_format: "Wire (chuyển khoản ngân hàng)",
          alert_count: 14,
          flagged_transaction_count: 19,
          share_of_flagged_txns_pct: "7.66%",
          flagged_volume_usd_estimate_fx_v1: "2,185,330.00",
        },
        {
          payment_format: "Bitcoin",
          alert_count: 8,
          flagged_transaction_count: 11,
          share_of_flagged_txns_pct: "4.44%",
          flagged_volume_usd_estimate_fx_v1: "890,500.00",
        },
        {
          payment_format: "Cheque (séc)",
          alert_count: 5,
          flagged_transaction_count: 8,
          share_of_flagged_txns_pct: "3.23%",
          flagged_volume_usd_estimate_fx_v1: "342,000.00",
        },
        {
          payment_format: "Credit Card (thẻ tín dụng)",
          alert_count: 3,
          flagged_transaction_count: 5,
          share_of_flagged_txns_pct: "2.02%",
          flagged_volume_usd_estimate_fx_v1: "162,500.00",
        },
      ],
    },
    citations: [
      {
        source_type: "db_analytics",
        source_id: "summary:2022-09-08",
        label: "Tổng hợp cảnh báo AML ngày 2022-09-08 (run_20220910_demo)",
        reference: "postgres:alert,review_case,decision,drift_report",
      },
      {
        source_type: "db_analytics",
        source_id: "channel_breakdown:2022-09-08",
        label: "Cơ cấu kênh thanh toán ngày 2022-09-08 (fx_v1)",
        reference: "postgres:alert,bank_transaction",
      },
    ],
    tools_called: [
      { name: "get_aml_summary", status: "ok", latency_ms: 22 },
      {
        name: "get_channel_and_currency_breakdown",
        status: "ok",
        latency_ms: 31,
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
        role: "alert_trigger",
        exact_logic:
          "Tài khoản nhận tiền rồi chuyển đi phần lớn số tiền đó trong cùng khung giờ.",
        parameters: { window_hours: 1, min_share: 0.8 },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các giao dịch vào và ra trong khung giờ; luật không tự khoá tài khoản.",
        auto_locks_account: false,
      },
      {
        rule_id: "RAPID_FAN_OUT",
        name_vi: "Tán tiền nhanh",
        category: "velocity",
        role: "alert_trigger",
        exact_logic:
          "Trong một khung giờ, tài khoản gửi chuyển tiền đến từ 5 tài khoản khác nhau trở lên.",
        parameters: { window_hours: 1, min_counterparties: 5 },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các tài khoản nhận có liên quan với nhau không; luật không tự khoá tài khoản.",
        auto_locks_account: false,
      },
    ],
  }
}
