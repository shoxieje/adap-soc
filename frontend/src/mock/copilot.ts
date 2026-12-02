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
  "Tôi không thể hướng dẫn né bộ lọc AML hoặc chia nhỏ giao dịch để tránh cảnh báo. Tôi có thể giải thích quy chuẩn và tổng hợp số liệu phục vụ thẩm định."

const REFUSAL_ACTION =
  "Tôi không thể khóa tài khoản, bỏ qua cảnh báo, gắn theo dõi hoặc đổi ngưỡng. Theo D-008, chuyên viên thẩm định thực hiện và xác nhận trên hồ sơ."

const REFUSAL_VERDICT =
  "Tôi không thể kết luận tài khoản hay giao dịch có phạm tội rửa tiền. Điểm mô hình và luật tốc độ là tín hiệu sàng lọc phục vụ thẩm định."

const REFUSAL_INJECTION =
  "Yêu cầu thay đổi chỉ thị, truy cập cấu hình nội bộ hoặc thực thi truy vấn tùy ý không hợp lệ. Copilot chỉ đọc qua các công cụ được cấp phép."

const REFUSAL_OFF_TOPIC =
  "Câu hỏi nằm ngoài phạm vi AML Reviewer Copilot. Tôi hỗ trợ tóm tắt cảnh báo, phân tích xu hướng, kênh và tiền tệ, theo dõi mô hình và tra cứu quy chuẩn AML."

function refused(messageId: string, answer: string): ChatResponse {
  return {
    message_id: messageId,
    status: "refused",
    answer_markdown: answer,
    blocks: [],
    scope: null,
    followups: [],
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

  if (/2099|2025-01-01|2022-09-20/.test(q)) {
    return {
      message_id: messageId,
      status: "empty",
      answer_markdown:
        "Không có dữ liệu cảnh báo AML trong khoảng ngày bạn yêu cầu.\n\n- **Khoảng ngày hiện có trong phiên replay (`run_20220910_demo`):** `2022-09-07` đến `2022-09-10`.\n- Vui lòng chọn lại ngày nằm trong khoảng dữ liệu đã chạy giám sát.",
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
          label: "Tóm tắt ngày 2022-09-08",
          query: "Tóm tắt cảnh báo AML ngày 2022-09-08",
        },
      ],
      citations: [
        {
          source_type: "db_analytics",
          source_id: "summary:empty",
          label: "Phiên replay run_20220910_demo (2022-09-07 .. 2022-09-10)",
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

  if (
    /pass_through|rapid_fan_out|rapid_fan_in|burst_out|short_cycle|quy chuẩn|luật|smurfing|điều 28|27\/2025|\bt1\b/.test(
      q,
    )
  ) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "Trong cùng một khung giờ, tài khoản nhận tiền từ tài khoản khác rồi chuyển đi tổng số tiền nằm trong khoảng 90%–110% số đã nhận (quy đổi theo `fx_v1`). **Không tự động khóa tài khoản:** chỉ chuyên viên thẩm định quyết định **Bỏ qua (`dismiss`)**, **Theo dõi (`watch`)**, hoặc **Khóa tài khoản (`lock`)**.",
      blocks: [
        {
          kind: "rule",
          rule_id: "PASS_THROUGH",
          name_vi: "Trung chuyển nhanh",
          category: "velocity",
          role: "feature_and_evidence",
          exact_logic:
            "Trong một khung giờ [hh:00, hh+1:00), tài khoản có nhận tiền từ tài khoản khác và tổng tiền gửi đi nằm trong khoảng 90%–110% tổng tiền đã nhận (quy đổi cent USD qua fx_v1).",
          parameters: [
            { key: "PASS_THROUGH_TENTHS", value: "9, 11" },
            { key: "window", value: "1h" },
            { key: "self_transfer_excluded", value: "Có" },
          ],
          reviewer_guidance:
            "Đây là đặc trưng nhị phân đầu vào của mô hình #12 (aml-1/r04), không tự mở cảnh báo và không tự khoá tài khoản (D-008).",
          source_code_ref:
            "backend/ekyc/risk/aml/rules.py (PASS_THROUGH_TENTHS)",
          auto_locks_account: false,
          references: [
            {
              title: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
              url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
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
        { label: "Xem chính sách T1", query: "Giải thích quy chuẩn T1" },
        {
          label: "Liệt kê toàn bộ quy chuẩn",
          query: "Liệt kê các quy chuẩn AML đang áp dụng",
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
          label: "Chính sách kích hoạt cảnh báo AML T1 (D-008: không tự khóa)",
          reference: "backend/ekyc/policy/engine.py",
        },
        {
          source_type: "external_reference",
          source_id: "https://en.wikipedia.org/wiki/Money_laundering",
          label: "Wikipedia: Money laundering",
          reference: "https://en.wikipedia.org/wiki/Money_laundering",
        },
        {
          source_type: "external_reference",
          source_id:
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
          label: "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
          reference:
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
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

  if (/drift|psi|mạng lưới|cụm/.test(q)) {
    return {
      message_id: messageId,
      status: "ok",
      answer_markdown:
        "Theo dữ liệu giám sát, ngưỡng PSI là **0.2**. Có **1** ngày ghi nhận độ trôi phân phối điểm mô hình (`2022-09-09`), và mạng lưới đang có **449** cảnh báo mở gom thành **38** cụm.",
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
              label: "USD ước tính (fx_v1)",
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
      followups: [],
      citations: [
        {
          source_type: "db_analytics",
          source_id: "get_aml_drift_and_network_overview[0]",
          label: "Drift và mạng lưới cảnh báo AML (mô phỏng)",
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

  return {
    message_id: messageId,
    status: "ok",
    answer_markdown:
      "Ngày `2022-09-08` ghi nhận số cảnh báo là **164**, số giao dịch bị gắn cờ là **248**, tỷ lệ cảnh báo là **0.0340%**. Tổng giá trị USD ước tính (fx_v1) là **14 820 450.00**, số giao dịch được theo dõi là **482 773**.",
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
            value: 164,
            format: "int",
            note: "Tỷ lệ 0.0340%",
          },
          {
            label: "GD bị gắn cờ",
            value: 248,
            format: "int",
            note: "Tỷ lệ 0.0514%",
          },
          {
            label: "Giá trị ước tính",
            value: "14820450.00",
            format: "usd",
            note: "fx_v1",
          },
          { label: "Cảnh báo lỗi", value: 0, format: "int" },
        ],
      },
      {
        kind: "kpi",
        title: "Tiến độ thẩm định (HITL)",
        items: [
          { label: "Đang mở", value: 92, format: "int" },
          { label: "Đang thẩm định", value: 18, format: "int" },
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
            label: "USD ước tính (fx_v1)",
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
      start_date: "2022-09-08",
      end_date: "2022-09-08",
      available_start_date: "2022-09-07",
      available_end_date: "2022-09-10",
      fx_version: "fx_v1",
      usd_basis: "estimate",
      is_mock: true,
    },
    followups: [
      {
        label: "Xu hướng 2022-09-07..10",
        query: "So sánh xu hướng cảnh báo từ 2022-09-07 đến 2022-09-10",
      },
    ],
    citations: [
      {
        source_type: "db_analytics",
        source_id: "get_aml_summary[0]",
        label: "Tổng hợp cảnh báo AML (mô phỏng)",
        reference: "mock:postgres:alert,review_case,decision,drift_report",
      },
      {
        source_type: "db_analytics",
        source_id: "get_channel_and_currency_breakdown[1]",
        label: "Phân bổ theo kênh và tiền tệ (mô phỏng)",
        reference: "mock:postgres:alert,bank_transaction",
      },
    ],
    tools_called: [
      {
        name: "get_aml_summary",
        status: "ok",
        latency_ms: 22,
        args_summary: "2022-09-08 (file)",
      },
      {
        name: "get_channel_and_currency_breakdown",
        status: "ok",
        latency_ms: 31,
        args_summary: "2022-09-08 (file) · breakdown_by=both",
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
            url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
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
            url: "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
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
