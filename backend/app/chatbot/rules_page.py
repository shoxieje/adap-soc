"""Self-contained HTML reference page for every AML rule in the system.

Reads directly from `app.chatbot.tools_knowledge` (`list_aml_rules` and
`get_aml_rule_detail`) so the page is always 100% in sync with the live code
and thresholds. Every rule renders with `id="<rule_id>"` and `:target`
highlighting so citation links (`/aml-rules#PASS_THROUGH`) jump straight to
the exact rule section.
"""

from __future__ import annotations

import html
import json
from functools import cache
from typing import Any

from app.chatbot.tools_knowledge import get_aml_rule_detail, list_aml_rules

_CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "policy": (
        "Quy chuẩn chính sách & ngưỡng quyết định (Policy)",
        "Ngưỡng phân tầng cảnh báo và cờ lỗi kiểm tra — mọi quyết định khóa/theo dõi/bỏ qua đều do chuyên viên thẩm định thực hiện (D-008).",
    ),
    "velocity": (
        "Luật tốc độ & cấu trúc giao dịch (Velocity Rules)",
        "Các luật xác định phát hiện hành vi chia nhỏ, gom/tán nhanh và trung chuyển tiền trong cửa sổ thời gian ngắn.",
    ),
    "drift": (
        "Giám sát trôi mô hình (Model Drift)",
        "Chỉ số PSI theo dõi biến động phân phối điểm rủi ro và đặc trưng đầu vào giữa các ngày replay.",
    ),
    "network": (
        "Phân tích mạng lưới tài khoản (AML Network)",
        "Quy tắc gom cụm cảnh báo liên kết theo đồ thị dòng tiền và loại trừ nút trung tâm (hub).",
    ),
    "model_reason": (
        "Nhóm lý do giải thích mô hình (TreeSHAP Reasons)",
        "Các nhóm đặc trưng đóng góp vào điểm rủi ro của mô hình AML #12 để giải thích cho chuyên viên thẩm định.",
    ),
}

_ROLE_LABELS: dict[str, str] = {
    "alert_trigger": "Kích hoạt cảnh báo",
    "reason_code": "Mã lý do giải thích",
    "monitoring_metric": "Chỉ số giám sát",
    "error_flag": "Cờ lỗi kiểm tra",
    "explanation_feature": "Đặc trưng giải thích SHAP",
}


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _render_params(params: dict[str, Any]) -> str:
    if not params:
        return ""
    rows: list[str] = []
    for key, value in params.items():
        if key == "features" and isinstance(value, list) and value:
            feat_items = "".join(
                f"<li><code>{_e(f.get('feature', ''))}</code> — "
                f"<strong>{_e(f.get('label', ''))}</strong>: {_e(f.get('description', ''))}</li>"
                for f in value
                if isinstance(f, dict)
            )
            rows.append(
                f"<tr><th>{_e(key)}</th><td><ul class='feat-list'>{feat_items}</ul></td></tr>"
            )
        elif isinstance(value, dict | list):
            formatted = json.dumps(value, ensure_ascii=False, indent=2)
            rows.append(
                f"<tr><th>{_e(key)}</th><td><pre class='param-json'>{_e(formatted)}</pre></td></tr>"
            )
        else:
            rows.append(f"<tr><th>{_e(key)}</th><td><code>{_e(value)}</code></td></tr>")
    return (
        "<div class='block'>"
        "<div class='block-label'>Tham số & ngưỡng từ mã nguồn</div>"
        f"<table class='param-table'><tbody>{''.join(rows)}</tbody></table>"
        "</div>"
    )


def _render_rule_card(detail: dict[str, Any]) -> str:
    rule_id = str(detail["rule_id"])
    name_vi = str(detail["name_vi"])
    role = _ROLE_LABELS.get(str(detail.get("role", "")), str(detail.get("role", "")))
    exact_logic = str(detail.get("exact_logic", ""))
    guidance = str(detail.get("reviewer_guidance", ""))
    source_ref = str(detail.get("source_code_ref", ""))
    params = detail.get("parameters")
    params_html = _render_params(params) if isinstance(params, dict) else ""

    search_text = f"{rule_id} {name_vi} {exact_logic} {guidance}".lower()
    return f"""
    <article id="{_e(rule_id)}" class="rule-card" data-search="{_e(search_text)}">
      <div class="rule-head">
        <div class="rule-title-wrap">
          <a class="rule-id" href="#{_e(rule_id)}" title="Liên kết trực tiếp tới quy chuẩn {_e(rule_id)}">{_e(rule_id)}</a>
          <h3 class="rule-name">{_e(name_vi)}</h3>
        </div>
        <span class="role-badge">{_e(role)}</span>
      </div>
      <div class="block">
        <div class="block-label">Logic & điều kiện kích hoạt</div>
        <p class="logic-text">{_e(exact_logic)}</p>
      </div>
      {params_html}
      <div class="block guidance-box">
        <div class="block-label">Hướng dẫn chuyên viên thẩm định (HITL D-008)</div>
        <p>{_e(guidance)}</p>
      </div>
      <div class="rule-footer">
        <span>Nguồn mã nguồn: <code>{_e(source_ref)}</code></span>
        <span class="hitl-pill">Không tự động khóa tài khoản</span>
      </div>
    </article>
    """


@cache
def render_aml_rules_html() -> str:
    """Build the full static HTML page of all AML rules in the system."""
    listing = list_aml_rules("all")
    summaries = listing.get("data", {}).get("rules", [])

    grouped: dict[str, list[dict[str, Any]]] = {cat: [] for cat in _CATEGORY_LABELS}
    for row in summaries:
        rule_id = row["rule_id"]
        detail_resp = get_aml_rule_detail(rule_id)
        if detail_resp.get("status") != "ok":
            continue
        detail = detail_resp["data"]
        cat = str(detail.get("category", "policy"))
        grouped.setdefault(cat, []).append(detail)

    total_rules = sum(len(items) for items in grouped.values())

    nav_pills = "".join(
        f'<a class="nav-pill" href="#cat-{_e(cat)}">{_e(_CATEGORY_LABELS[cat][0].split("(")[0].strip())} '
        f"<span>({len(grouped.get(cat, []))})</span></a>"
        for cat in _CATEGORY_LABELS
        if grouped.get(cat)
    )

    sections_html: list[str] = []
    for cat, (title, subtitle) in _CATEGORY_LABELS.items():
        items = grouped.get(cat, [])
        if not items:
            continue
        cards = "".join(_render_rule_card(detail) for detail in items)
        sections_html.append(
            f"""
            <section id="cat-{_e(cat)}" class="cat-section">
              <div class="cat-header">
                <h2>{_e(title)}</h2>
                <p>{_e(subtitle)}</p>
              </div>
              <div class="card-grid">{cards}</div>
            </section>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Danh mục Quy chuẩn & Luật AML hệ thống — Agentic eKYC</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #475569;
      --accent: #2563eb;
      --accent-soft: #eff6ff;
      --emerald: #047857;
      --emerald-soft: #ecfdf5;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
    }}
    header {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(255, 255, 255, 0.94);
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border);
    }}
    .header-inner {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 14px 20px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .brand h1 {{
      margin: 0;
      font-size: 18px;
      letter-spacing: -0.01em;
    }}
    .brand p {{
      margin: 2px 0 0;
      font-size: 12.5px;
      color: var(--muted);
    }}
    .search-box {{
      width: 280px;
      max-width: 100%;
      padding: 8px 12px;
      border-radius: 10px;
      border: 1px solid var(--border);
      font-size: 13px;
      background: var(--bg);
      color: var(--text);
    }}
    .search-box:focus {{
      outline: 2px solid var(--accent);
      background: var(--surface);
    }}
    main {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 20px 20px 64px;
    }}
    .nav-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 24px;
    }}
    .nav-pill {{
      text-decoration: none;
      font-size: 12.5px;
      font-weight: 500;
      color: var(--text);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 12px;
      transition: all 0.15s ease;
    }}
    .nav-pill span {{ color: var(--muted); font-weight: 400; }}
    .nav-pill:hover {{
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-soft);
    }}
    .cat-section {{
      margin-bottom: 36px;
      scroll-margin-top: 86px;
    }}
    .cat-header h2 {{
      margin: 0 0 4px;
      font-size: 17px;
      letter-spacing: -0.01em;
    }}
    .cat-header p {{
      margin: 0 0 14px;
      font-size: 13px;
      color: var(--muted);
    }}
    .card-grid {{
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}
    .rule-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 20px;
      scroll-margin-top: 96px;
      transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
    }}
    .rule-card:target {{
      border-color: var(--accent);
      background: var(--accent-soft);
      box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.16);
    }}
    .rule-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 12px;
    }}
    .rule-title-wrap {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }}
    .rule-id {{
      display: inline-block;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      font-weight: 700;
      color: var(--accent);
      background: var(--accent-soft);
      border: 1px solid #bfdbfe;
      border-radius: 6px;
      padding: 2px 8px;
      text-decoration: none;
    }}
    .rule-id:hover {{ text-decoration: underline; }}
    .rule-name {{
      margin: 0;
      font-size: 15px;
      font-weight: 600;
    }}
    .role-badge {{
      font-size: 11.5px;
      font-weight: 500;
      color: var(--muted);
      background: #f1f5f9;
      border-radius: 999px;
      padding: 3px 10px;
    }}
    .block {{ margin-top: 12px; }}
    .block-label {{
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      margin-bottom: 4px;
    }}
    .logic-text {{ margin: 0; font-size: 13.5px; }}
    .param-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
      margin-top: 4px;
      background: #f8fafc;
      border-radius: 8px;
      overflow: hidden;
    }}
    .param-table th, .param-table td {{
      text-align: left;
      padding: 7px 10px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }}
    .param-table th {{
      width: 220px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 600;
      color: var(--muted);
    }}
    .param-json {{
      margin: 0;
      font-size: 12px;
      white-space: pre-wrap;
      word-break: break-word;
    }}
    .feat-list {{
      margin: 0;
      padding-left: 18px;
    }}
    .feat-list li {{ margin-bottom: 4px; }}
    .guidance-box {{
      background: #f8fafc;
      border-left: 3px solid var(--accent);
      padding: 10px 12px;
      border-radius: 0 8px 8px 0;
    }}
    .guidance-box p {{ margin: 0; font-size: 13px; }}
    .rule-footer {{
      margin-top: 14px;
      padding-top: 10px;
      border-top: 1px dashed var(--border);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 12px;
      color: var(--muted);
    }}
    .rule-footer code {{
      font-size: 11.5px;
      background: #f1f5f9;
      padding: 2px 6px;
      border-radius: 4px;
      color: var(--text);
    }}
    .hitl-pill {{
      font-size: 11.5px;
      font-weight: 600;
      color: var(--emerald);
      background: var(--emerald-soft);
      border-radius: 999px;
      padding: 2px 10px;
    }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div class="brand">
        <h1>Danh mục Quy chuẩn & Luật AML hệ thống</h1>
        <p>{total_rules} quy chuẩn trích xuất trực tiếp từ mã nguồn Agentic eKYC (chỉ đọc · HITL D-008)</p>
      </div>
      <input
        id="rule-search"
        class="search-box"
        type="search"
        placeholder="Tìm mã luật, tên hoặc điều kiện (vd: PASS_THROUGH)..."
        aria-label="Tìm quy chuẩn AML"
      />
    </div>
  </header>
  <main>
    <nav class="nav-bar" aria-label="Nhóm quy chuẩn">{nav_pills}</nav>
    {"".join(sections_html)}
  </main>
  <script>
    (function () {{
      const input = document.getElementById("rule-search");
      const cards = Array.from(document.querySelectorAll(".rule-card"));
      if (input) {{
        input.addEventListener("input", function () {{
          const q = input.value.trim().toLowerCase();
          for (const card of cards) {{
            const hay = card.getAttribute("data-search") || "";
            card.classList.toggle("hidden", q.length > 0 && !hay.includes(q));
          }}
        }});
      }}
      if (window.location.hash) {{
        const target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
        if (target) {{
          target.scrollIntoView({{ behavior: "smooth", block: "start" }});
        }}
      }}
    }})();
  </script>
</body>
</html>
"""
