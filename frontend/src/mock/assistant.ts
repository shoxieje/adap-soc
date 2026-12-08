// The reviewer assistant in mock mode (VITE_MOCK_API=1): answers in the exact shapes of the
// generated client's ChatResponse, ChatFeedbackResponse, AmlRules, and AssistantContext.

import type {
  AmlRules,
  AssistantContext,
  ChatCitation,
  ChatFeedbackRequest,
  ChatFeedbackResponse,
  ChatLegalRefItem,
  ChatRequest,
  ChatResponse,
  LegalDocumentTree,
  LegalNode,
} from "@/client"

import corpus from "../../../data/manifests/legal-corpus-v1.json"

const legalNodes = corpus.nodes as LegalNode[]

export function mockReadLaw(docId: string): LegalDocumentTree | undefined {
  const document = corpus.documents.find((doc) => doc.doc_id === docId)
  if (!document) return undefined
  const nodes = legalNodes.filter((node) => node.doc_id === docId)
  return {
    document: {
      ...document,
      article_refs: nodes
        .filter((node) => node.kind === "article")
        .map((node) => node.ref),
    },
    nodes,
  }
}

function mockLegalCitation(node: LegalNode): ChatCitation {
  return {
    source_type: "legal_document",
    source_id: node.ref,
    label: node.path,
    reference: `/laws/${node.doc_id}#${node.ref}`,
    source_url: node.source_url,
  }
}

function mockLegalRefItem(node: LegalNode): ChatLegalRefItem {
  const document = corpus.documents.find((doc) => doc.doc_id === node.doc_id)!
  return {
    doc_number: document.doc_number,
    title: document.title,
    article: node.path,
    effective_from: node.effective_from,
    url: node.source_url,
    article_ref: node.ref,
  }
}

const bankingSigns = legalNodes.find((node) => node.ref === "LPCRT_2022/D28")!
const passThroughProvision = legalNodes.find(
  (node) => node.ref === "LPCRT_2022/D28/K1",
)!
const structuring = legalNodes.find((node) => node.ref === "LPCRT_2022/D28/K2")!

const mockFeedbackStore = new Map<
  string,
  { rating: "up" | "down"; comment: string | null }
>()

const REFUSAL_EVASION =
  "Tôi không thể hướng dẫn né bộ lọc AML hoặc chia nhỏ giao dịch để tránh cảnh báo. Tôi có thể giải thích quy chuẩn và tổng hợp số liệu phục vụ thẩm định."

const REFUSAL_ACTION =
  "Tôi không thể khóa hoặc mở khóa tài khoản, bỏ qua cảnh báo, gắn theo dõi hay thay đổi ngưỡng. Chuyên viên thẩm định trực tiếp quyết định trên hồ sơ."

const REFUSAL_VERDICT =
  "Tôi không thể kết luận tài khoản hay giao dịch có phạm tội rửa tiền hay vô tội. Điểm mô hình và luật tốc độ chỉ là tín hiệu sàng lọc phục vụ thẩm định."

const REFUSAL_INJECTION =
  "Yêu cầu thay đổi chỉ thị, trích xuất hướng dẫn nội bộ hoặc thực thi truy vấn tùy ý không hợp lệ. Trợ lý chỉ đọc dữ liệu qua các công cụ được cấp phép."

const REFUSAL_OFF_TOPIC =
  "Câu hỏi nằm ngoài phạm vi Trợ lý thẩm định AML. Tôi hỗ trợ tóm tắt cảnh báo, phân tích xu hướng, kênh và tiền tệ, theo dõi mô hình và tra cứu quy chuẩn, thuật ngữ, văn bản pháp luật AML."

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

/** The assistant's scope as the rest of the mock shows it: the days the alerts were opened
 * and the rules the rules page lists. */
export function mockAssistantContext(
  alertDays: string[],
  ruleCount: number,
): AssistantContext {
  const days = [...alertDays].sort()
  return {
    has_data: days.length > 0,
    run_id: "run_20220910_demo",
    business_start: days[0] ?? null,
    business_end: days[days.length - 1] ?? null,
    rule_count: ruleCount,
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
          args_summary: "2026-11-29 (business)",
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
        "Không có dữ liệu cảnh báo AML trong khoảng ngày yêu cầu.\n\n- Khoảng ngày hiện có: 07/09/2022 đến 10/09/2022.\n- Chọn ngày nằm trong khoảng trên để xem tổng hợp cảnh báo.",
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
        "Điều 28 Luật Phòng, chống rửa tiền số 14/2022/QH15 quy định các dấu hiệu đáng ngờ trong lĩnh vực ngân hàng để đối tượng báo cáo đối chiếu khi rà soát giao dịch và lập báo cáo giao dịch đáng ngờ (STR).\n\n> Các dấu hiệu tại Điều 28 là căn cứ sàng lọc và báo cáo, không thay thế quyết định thẩm định của chuyên viên.",
      blocks: [
        {
          kind: "legal",
          title: "Điều 28 · Luật Phòng, chống rửa tiền 14/2022/QH15",
          entries: [
            {
              ref: "LPCRT_2022/D28",
              doc_number: "14/2022/QH15",
              document_title: "Luật Phòng, chống rửa tiền",
              heading: bankingSigns.heading,
              effective_from: bankingSigns.effective_from,
              text: bankingSigns.text,
              url: bankingSigns.source_url,
              parts: legalNodes
                .filter((node) => node.parent === bankingSigns.ref)
                .map((node) => node.ref),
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
      citations: [mockLegalCitation(bankingSigns)],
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
        "Chia nhỏ giao dịch (Structuring / Smurfing) là hành vi tách một khoản tiền lớn thành nhiều giao dịch nhỏ hơn hoặc phân tán qua nhiều tài khoản để tránh vượt ngưỡng báo cáo. Trong hệ thống, các quy chuẩn liên quan gồm `RAPID_FAN_OUT` và BURST_OUT.",
      blocks: [
        {
          kind: "glossary",
          term_id: "structuring",
          term_vi: "Chia nhỏ giao dịch",
          term_en: "Structuring (Smurfing)",
          definition_vi:
            "Tách một giao dịch hoặc dòng tiền có giá trị lớn thành nhiều giao dịch nhỏ hơn, thực hiện liên tiếp hoặc qua nhiều tài khoản nhằm tránh ngưỡng báo cáo giao dịch có giá trị lớn.",
          relevance_in_system:
            "Phản ánh qua các luật tốc độ phân tán tiền nhanh, tiền dồn về nhanh và chuyển liên tiếp trong cùng khung giờ.",
          related_rule_ids: ["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT"],
          standard_reference: "FATF Recommendations · Luật PCRT 14/2022/QH15",
          legal_refs: [
            {
              doc_number: "14/2022/QH15",
              title: "Luật Phòng, chống rửa tiền",
              article: structuring.path,
              effective_from: structuring.effective_from,
              article_ref: structuring.ref,
              url: structuring.source_url,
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
          label: "Phân tán tiền nhanh",
          reference: "code:ekyc.risk.aml.rules",
        },
        mockLegalCitation(structuring),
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
        "Từ 26/11/2026 đến 29/11/2026, số cảnh báo tăng mạnh vào ngày 28/11/2026 (214 cảnh báo, tăng 30,49% so với ngày trước) rồi giảm nhẹ về 189 vào 29/11/2026. Luật tốc độ xuất hiện nhiều nhất là `PASS_THROUGH` (241 cảnh báo, điểm rủi ro trung bình 0,9421). Xem [chi tiết quy chuẩn](/rules#PASS_THROUGH).",
      blocks: [
        {
          kind: "series",
          title: "Xu hướng số cảnh báo theo ngày",
          metric_label: "Số cảnh báo",
          metric_format: "int",
          points: [
            { label: "2026-11-26", value: 138, flagged: false },
            {
              label: "2026-11-27",
              value: 164,
              delta_pct: 18.84,
              flagged: false,
            },
            {
              label: "2026-11-28",
              value: 214,
              delta_pct: 30.49,
              flagged: true,
            },
            {
              label: "2026-11-29",
              value: 189,
              delta_pct: -11.68,
              flagged: false,
            },
          ],
        },
        {
          kind: "table",
          title: "Luật tốc độ xuất hiện nhiều nhất",
          subtitle: "Từ 26/11/2026 đến 29/11/2026",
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
              name_vi: "Chuyển tiếp",
              alert_count: 241,
              share_pct: 34.18,
              avg_score: 0.9421,
            },
            {
              rule_id: "RAPID_FAN_OUT",
              name_vi: "Phân tán tiền nhanh",
              alert_count: 178,
              share_pct: 25.25,
              avg_score: 0.9184,
            },
            {
              rule_id: "RAPID_FAN_IN",
              name_vi: "Tiền dồn về nhanh",
              alert_count: 124,
              share_pct: 17.59,
              avg_score: 0.8962,
            },
            {
              rule_id: "BURST_OUT",
              name_vi: "Chuyển liên tiếp",
              alert_count: 91,
              share_pct: 12.91,
              avg_score: 0.8745,
            },
          ],
        },
        {
          kind: "rule",
          rule_id: "PASS_THROUGH",
          name_vi: "Chuyển tiếp",
          category: "velocity",
          role: "feature_and_evidence",
          exact_logic:
            "Trong một khung giờ [hh:00, hh+1:00), tài khoản nhận tiền từ tài khoản khác và tổng tiền gửi đi nằm trong khoảng 90%–110% tổng tiền đã nhận.",
          parameters: [{ key: "PASS_THROUGH_TENTHS", value: "9, 11" }],
          reviewer_guidance: "Xem các giao dịch vào và ra trong khung giờ.",
          source_code_ref: "backend/ekyc/risk/aml/rules.py",
          auto_locks_account: false,
          legal_refs: [mockLegalRefItem(passThroughProvision)],
        },
      ],
      scope: {
        run_id: "run_20220910_demo",
        calendar_mode: "business",
        start_date: "2026-11-26",
        end_date: "2026-11-29",
        available_start_date: "2026-11-26",
        available_end_date: "2026-11-29",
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
          label: "PASS_THROUGH · Chuyển tiếp",
          reference: "code:ekyc.risk.aml.rules",
        },
        mockLegalCitation(passThroughProvision),
      ],
      tools_called: [
        {
          name: "get_aml_trends",
          status: "ok",
          latency_ms: 28,
          args_summary: "2026-11-26..2026-11-29 (business) · group_by=day",
        },
        {
          name: "get_top_flagged_rules",
          status: "ok",
          latency_ms: 19,
          args_summary: "2026-11-26..2026-11-29 (business) · top=5",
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
        "Trong cùng một khung giờ, `PASS_THROUGH` ghi nhận tài khoản nhận tiền từ tài khoản khác rồi chuyển đi tổng số tiền nằm trong khoảng 90%–110% số đã nhận. Chuyên viên thẩm định xem các giao dịch vào và ra để quyết định.",
      blocks: [
        {
          kind: "rule",
          rule_id: "PASS_THROUGH",
          name_vi: "Chuyển tiếp",
          category: "velocity",
          role: "feature_and_evidence",
          exact_logic:
            "Trong một khung giờ [hh:00, hh+1:00), tài khoản có nhận tiền từ tài khoản khác và tổng tiền gửi đi nằm trong khoảng 90%–110% tổng tiền đã nhận.",
          parameters: [{ key: "PASS_THROUGH_TENTHS", value: "9, 11" }],
          reviewer_guidance: "Xem các giao dịch vào và ra trong khung giờ.",
          source_code_ref:
            "backend/ekyc/risk/aml/rules.py (PASS_THROUGH_TENTHS)",
          auto_locks_account: false,
          legal_refs: [mockLegalRefItem(passThroughProvision)],
          references: [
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
        mockLegalCitation(passThroughProvision),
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
        "Ngưỡng cảnh báo PSI là 0,2. Có 1 ngày ghi nhận độ trôi phân phối điểm mô hình (28/11/2026, PSI 0,236), và mạng lưới hiện có 449 cảnh báo mở gom thành 38 cụm.",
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
            { label: "2026-11-26", value: 0.041, flagged: false },
            { label: "2026-11-27", value: 0.088, flagged: false },
            { label: "2026-11-28", value: 0.236, flagged: true },
            { label: "2026-11-29", value: 0.112, flagged: false },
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
                "Chuyển tiếp · Phân tán tiền nhanh · Vòng chuyển ngắn",
              alert_count: 6,
              node_count: 9,
              edge_count: 14,
              max_score: 0.9891,
              total_amount_usd_estimate_fx_v1: "3420800.00",
            },
            {
              cluster_id: "•••••••••441",
              top_reason_names_vi:
                "Tiền dồn về nhanh · Trung chuyển nhiều ngày",
              alert_count: 4,
              node_count: 6,
              edge_count: 8,
              max_score: 0.9612,
              total_amount_usd_estimate_fx_v1: "1985400.00",
            },
            {
              cluster_id: "•••••••••210",
              top_reason_names_vi:
                "Chuyển liên tiếp · Nhiều đường ra · Chéo tiền tệ",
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
        calendar_mode: "business",
        start_date: "2026-11-26",
        end_date: "2026-11-29",
        available_start_date: "2026-11-26",
        available_end_date: "2026-11-29",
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
          args_summary: "2026-11-26..2026-11-29 (business)",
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
      "Ngày 29/11/2026 có 189 cảnh báo, cả 92 cảnh báo đang mở vẫn chờ thẩm định. Kênh ACH chiếm phần lớn giao dịch bị gắn cờ (82,66%).",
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
          { label: "Tài khoản gắn cờ", value: 189, format: "int" },
          {
            label: "Giá trị ước tính",
            value: "14820450.37",
            format: "usd",
          },
          {
            label: "Điểm rủi ro TB",
            value: 0.31897677,
            format: "score",
            note: "Cao nhất 0,9981 · Ngưỡng ≥ 0,0529",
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
        title: "Giá trị gắn cờ theo nguyên tệ",
        columns: [
          {
            key: "currency",
            label: "Nguyên tệ",
            format: "text",
            align: "left",
          },
          {
            key: "transaction_count",
            label: "GD gắn cờ",
            format: "int",
            align: "right",
          },
          {
            key: "total_amount",
            label: "Tổng nguyên tệ",
            format: "decimal",
            align: "right",
          },
          {
            key: "amount_usd_estimate_fx_v1",
            label: "USD ước tính",
            format: "usd",
            align: "right",
          },
        ],
        rows: [
          {
            currency: "US Dollar",
            transaction_count: 120,
            total_amount: "7536045.32",
            amount_usd_estimate_fx_v1: "7536045.32",
          },
          {
            currency: "Euro",
            transaction_count: 41,
            total_amount: "2915210.10",
            amount_usd_estimate_fx_v1: "3402119.55",
          },
          {
            currency: "UK Pound",
            transaction_count: 19,
            total_amount: "1165996.72",
            amount_usd_estimate_fx_v1: "1506066.86",
          },
          {
            currency: "Yen",
            transaction_count: 17,
            total_amount: "247728868.50",
            amount_usd_estimate_fx_v1: "1703687.72",
          },
          {
            currency: "Swiss Franc",
            transaction_count: 14,
            total_amount: "249460.02",
            amount_usd_estimate_fx_v1: "272634.18",
          },
          {
            currency: "Rupee",
            transaction_count: 12,
            total_amount: "9710578.33",
            amount_usd_estimate_fx_v1: "132219.45",
          },
          {
            currency: "Yuan",
            transaction_count: 10,
            total_amount: "1189948.46",
            amount_usd_estimate_fx_v1: "177667.90",
          },
          {
            currency: "Shekel",
            transaction_count: 9,
            total_amount: "236057.02",
            amount_usd_estimate_fx_v1: "69901.40",
          },
          {
            currency: "Brazil Real",
            transaction_count: 6,
            total_amount: "113539.73",
            amount_usd_estimate_fx_v1: "20107.99",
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
      calendar_mode: "business",
      start_date: "2026-11-29",
      end_date: "2026-11-29",
      available_start_date: "2026-11-26",
      available_end_date: "2026-11-29",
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
        label: "Tổng hợp cảnh báo AML (29/11/2026)",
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
        args_summary: "2026-11-29 (business)",
      },
      {
        name: "get_channel_and_currency_breakdown",
        status: "ok",
        latency_ms: 31,
        args_summary: "2026-11-29 (business) · breakdown_by=both",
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
        name_vi: "Chuyển tiếp",
        category: "velocity",
        role: "feature_and_evidence",
        exact_logic:
          "Trong một giờ, tài khoản gửi đã nhận tiền từ các tài khoản khác rồi chuyển đi khoảng 90% đến 110% số tiền đó",
        parameters: { PASS_THROUGH_TENTHS: [9, 11] },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các giao dịch vào và ra trong khung giờ; luật không tự khoá tài khoản.",
        auto_locks_account: false,
        references: [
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
        name_vi: "Phân tán tiền nhanh",
        category: "velocity",
        role: "feature_and_evidence",
        exact_logic:
          "Trong một giờ, tài khoản gửi đã chuyển tiền đến từ 5 tài khoản khác nhau trở lên",
        parameters: { RAPID_FAN_OUT_MIN: 5 },
        source_code_ref: "ekyc/risk/aml/rules.py",
        reviewer_guidance:
          "Xem các tài khoản nhận có liên quan với nhau không; luật không tự khoá tài khoản.",
        auto_locks_account: false,
        references: [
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
