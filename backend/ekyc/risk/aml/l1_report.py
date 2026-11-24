"""The L1 #12 report in words: `summary.json` of `risk.aml.l1` as a short Vietnamese markdown file.

Every table says where its numbers come from (the "Nguồn" block of the same file), and every
number carries its 95% interval. Decimals use a comma, as the other documents do.
"""

from collections.abc import Callable
from typing import TypedDict

from ekyc.risk.aml.l1 import Evaluation
from ekyc.risk.aml.l1_boot import Interval


class Bootstrap(TypedDict):
    seed: int
    resamples: int
    level: float
    groups: str


class Sources(TypedDict):
    dataset: str
    csv_bytes: int
    split: str
    manifest_file: str
    manifest_sha256: str
    part: str
    part_range: list[str]
    model: str
    model_sha256: str
    fx_sha256: str
    c1_threshold: float
    c1_config: str  # the config file the model and threshold were read from
    bootstrap: Bootstrap
    git: str


class B1Reference(TypedDict):
    """The experiment-log row the train check is held against (AML-B1/r03)."""

    flagged: int
    caught: int
    recall: float


class B1TrainCheck(TypedDict):
    transactions: int
    laundering: int
    flagged: int
    flagged_share: float
    caught: int
    recall: float
    false_alarm_rate: float
    reference: B1Reference
    matches: bool


class Summary(Evaluation):
    """What `summary.json` holds: `l1.evaluate`'s numbers, `l1_extras`'s (merged into
    `numbers`), and where they come from."""

    run_id: str
    sources: Sources
    b1_train_check: B1TrainCheck | None
    c1_alerts: int
    patterns: dict[str, int]  # laundering rows per pattern, `unpatterned` included


def _n(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}".replace(".", ",")


def _int(x: int) -> str:
    return f"{x:,}".replace(",", ".")


def _pct(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else _n(x * 100, digits) + "%"


def _ci(n: Interval, fmt: Callable[[float | None, int], str], digits: int) -> str:
    """`value [lo; hi]`; a value with too few defined resamples for an interval says so; no
    value is one `n/a`, never `n/a [n/a; n/a]`."""
    if n["value"] is None:
        return "n/a"
    if n["lo"] is None or n["hi"] is None:
        return (
            f"{fmt(n['value'], digits)} [không đủ mẫu: {n['valid']}/{n['resamples']}]"
        )
    return f"{fmt(n['value'], digits)} [{fmt(n['lo'], digits)}; {fmt(n['hi'], digits)}]"


def pct_ci(n: Interval, digits: int = 2) -> str:
    return _ci(n, _pct, digits)


def num_ci(n: Interval, digits: int = 2) -> str:
    return _ci(n, _n, digits)


def _ratio(n: Interval) -> str:
    """A ratio over a zero model FAR is undefined. With no value on the whole part there is
    nothing to report (an interval over the few resamples that have one would mislead); with a
    value, say on how many resamples the interval stands."""
    if n["value"] is None or n["lo"] is None or n["hi"] is None:
        return "không xác định (FAR của mô hình bằng 0)"
    return f"{num_ci(n, 1)}, trên {n['valid']}/{n['resamples']} lần lấy mẫu có giá trị"


def markdown(s: Summary) -> str:
    src, boot, cnt, nums = (
        s["sources"],
        s["sources"]["bootstrap"],
        s["counts"],
        s["numbers"],
    )
    part = src["part"]
    model, threshold = src["model"], _n(src["c1_threshold"], 4)
    official = part == "test"
    lines = [
        f"# L1 #12 (bộ phát hiện rửa tiền): mô hình so với B1 trên tập {part}",
        "",
        f"> Lần chạy `{s['run_id']}`. Tạo bằng `eval/l1/aml.py`; không ai sửa tay.",
        (
            "> **Đây là số chính thức trên tập test**, đọc một lần (kế hoạch đánh giá §1.1)."
            if official
            else f"> **Đây là số trên tập `{part}`, không phải số chính thức.** "
            f"Tập này đã được dùng để dừng sớm, chọn `{model}` và chọn ngưỡng C1 {threshold} (D-038), "
            "nên số của mô hình ở đây lạc quan hơn số trên test. Số chính thức là số trên test, "
            "đọc một lần ở lần chạy cuối (kế hoạch đánh giá §1.1)."
        ),
        "",
        "## Nguồn",
        "",
        "| Mục | Giá trị |",
        "|---|---|",
        f"| Dữ liệu | {src['dataset']}, {_int(src['csv_bytes'])} byte |",
        f"| Cách chia | `{src['split']}` (`{src['manifest_file']}`, sha256 `{src['manifest_sha256'][:16]}…`) |",
        f"| Phần dùng | {part}: {src['part_range'][0]} đến {src['part_range'][1]} (không gồm), "
        f"{_int(cnt['transactions'])} giao dịch, {_int(cnt['laundering'])} rửa tiền, {_int(cnt['groups'])} tài khoản gửi |",
        f"| Mô hình | `{src['model']}`, sha256 `{src['model_sha256'][:16]}…`, bảng tỷ giá `fx_v1` sha256 `{src['fx_sha256'][:16]}…` |",
        f"| Ngưỡng C1 | {threshold} (chọn trên val, `{src['c1_config']}`) |",
        f"| Khoảng tin cậy | bootstrap {_int(boot['resamples'])} lần, {_pct(boot['level'], 0)}, lấy mẫu theo nhóm {boot['groups']} (tài khoản gửi), seed {boot['seed']} |",
        f"| Phiên bản mã | `{src['git']}` |",
        "",
        "Đơn vị là giao dịch. Một giao dịch bị gắn cờ khi điểm ≥ ngưỡng. FAR (tỷ lệ báo động giả) là số giao dịch hợp lệ bị gắn cờ chia cho số giao dịch hợp lệ. Mọi con số dưới đây lấy từ nguồn trên, dạng `giá trị [KTC 95%]`.",
        "",
        "## 1. Mô hình",
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
        f"| PR-AUC (độ chính xác trung bình, không phải `aucpr` của XGBoost) | {num_ci(nums['average_precision'], 4)} |",
        f"| Tại ngưỡng C1: recall | {pct_ci(nums['c1_recall'])} |",
        f"| Tại ngưỡng C1: FAR | {pct_ci(nums['c1_far'], 3)} |",
        f"| Tại ngưỡng C1: precision | {pct_ci(nums['c1_precision'])} |",
        f"| Tại ngưỡng C1: F1 của lớp rửa tiền | {pct_ci(nums['c1_f1'])} |",
        f"| Tại ngưỡng C1: cảnh báo trên 10.000 giao dịch (một cảnh báo = các giao dịch bị gắn cờ của một tài khoản gửi trong một ngày; {_int(s['c1_alerts'])} cảnh báo) "
        f"| {num_ci(nums['c1_alerts_per_10k'], 1)} |",
        f"| Tại ngưỡng C1: giao dịch bị gắn cờ trên 10.000 giao dịch ({_int(cnt['c1_flagged'])} giao dịch) "
        f"| {num_ci(nums['c1_flagged_per_10k_txns'], 1)} |",
        f"| Recall tại FAR 0,1% | {pct_ci(nums['recall_at_far_0.001'])} |",
        f"| Recall tại FAR 1% | {pct_ci(nums['recall_at_far_0.01'])} |",
        f"| FAR tại recall 80% | {pct_ci(nums['far_at_recall_80'])} |",
        "",
        'Ngưỡng ở hai dòng "recall tại FAR" và "FAR tại recall" được chọn lại trong từng lần lấy mẫu, nên khoảng tin cậy gồm cả độ bất định của việc chọn ngưỡng. Còn các dòng "tại ngưỡng C1" dùng đúng ngưỡng cố định.',
        "",
        "## 2. B1 (bốn luật tần suất, D-041)",
        "",
        '### (a) Luật nhị phân "bất kỳ luật nào kích hoạt"',
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
        f"| Recall | {pct_ci(nums['b1_k1_recall'])} |",
        f"| FAR | {pct_ci(nums['b1_k1_far'])} |",
        f"| Precision | {pct_ci(nums['b1_k1_precision'], 3)} |",
        "",
        f"B1 nhị phân chỉ có một điểm vận hành. **Không đạt recall 80%: tối đa {_pct(nums['b1_k1_recall']['value'])}** (số luật ≥ 1).",
        "",
        "### (b) Số luật kích hoạt (0 đến 4) làm điểm xếp hạng",
        "",
        "| Gắn cờ khi số luật ≥ | Recall | FAR | Số rửa tiền bắt được |",
        "|---|---|---|---|",
    ]
    for k in (1, 2, 3, 4):
        lines.append(
            f"| {k} | {pct_ci(nums[f'b1_k{k}_recall'])} | {pct_ci(nums[f'b1_k{k}_far'], 3)} | {cnt['b1']['caught'][f'k{k}']} |"
        )
    lines += [
        "",
        f"Để đạt recall 80%, B1 xếp hạng phải gắn cờ mọi giao dịch: FAR tại recall 80% = {pct_ci(nums['b1_rank_far_at_recall_80'])}. "
        "Vì phần lớn giao dịch rửa tiền không kích hoạt luật nào, B1 không có điểm nào gần ngưỡng T1.",
        "",
        "### Kiểm lại B1 trên train",
        "",
    ]
    check = s.get("b1_train_check")
    if check:
        ref = check["reference"]
        lines += [
            "| | Train (kiểm lại) | Nhật ký AML-B1/r03 |",
            "|---|---|---|",
            f"| Số giao dịch bị gắn cờ | {_int(check['flagged'])} ({_pct(check['flagged_share'])}) | {_int(ref['flagged'])} |",
            f"| Rửa tiền bắt được | {_int(check['caught'])} | {_int(ref['caught'])} |",
            f"| Recall | {_pct(check['recall'])} | {_pct(ref['recall'])} |",
            f"| Khớp nhật ký | {'có' if check['matches'] else '**không**'} | |",
            "",
            "Con số train là phép đếm một lần để kiểm lại, không có khoảng tin cậy. Với val, recall của B1 nhị phân là "
            f"{pct_ci(nums['b1_k1_recall'])} (hàng 1 ở bảng trên).",
        ]
    else:
        lines.append("Không chạy lại trên train (`--skip-train-b1`).")
    lines += [
        "",
        "## 3. So sánh công bằng: mô hình tại đúng recall mà B1 đạt được",
        "",
        "Recall 80% không phải điểm B1 có, nên không dùng làm phép so. Cách so trực tiếp có nghĩa: chọn ngưỡng cao nhất của mô hình đạt recall của B1 (trong từng lần lấy mẫu), rồi so FAR. Khi điểm số bằng nhau, recall của mô hình tại đó có thể cao hơn recall của B1, nên được ghi riêng. Khoảng tin cậy là khoảng ghép cặp, mô hình và B1 trên cùng một lần lấy mẫu.",
        "",
        "| B1 gắn cờ khi số luật ≥ | Recall của B1 | FAR của B1 | Recall của mô hình tại điểm đó | FAR của mô hình tại điểm đó | Hiệu (B1 − mô hình) | Tỷ số (B1 / mô hình) |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in (1, 2):
        if not s["compared_b1_points"][f"k{k}"]:
            lines.append(f"| {k} | bắt được quá ít rửa tiền để so | | | | | |")
            continue
        lines.append(
            f"| {k} | {pct_ci(nums[f'b1_k{k}_recall'])} | {pct_ci(nums[f'b1_k{k}_far'], 3)} "
            f"| {pct_ci(nums[f'model_recall_at_b1_k{k}_recall'])} "
            f"| {pct_ci(nums[f'model_far_at_b1_k{k}_recall'], 3)} | {pct_ci(nums[f'far_gap_k{k}'], 3)} "
            f"| {_ratio(nums[f'far_ratio_k{k}'])} |"
        )
    lines += [
        "",
        'Các điểm B1 với số luật ≥ 3 và ≥ 4 bắt được quá ít giao dịch rửa tiền (cột "Số rửa tiền bắt được" ở trên) nên không so.',
        "",
        "## 4. Recall theo kiểu rửa tiền (tại ngưỡng C1)",
        "",
        "Kiểu lấy từ `HI-Small_Patterns.txt`; dòng rửa tiền không có trong tệp đó nằm ở nhóm `unpatterned`.",
        "",
        "| Kiểu | Số giao dịch rửa tiền | Recall |",
        "|---|---|---|",
    ]
    for kind, rows in s["patterns"].items():
        lines.append(f"| `{kind}` | {_int(rows)} | {pct_ci(nums[f'recall_{kind}'])} |")
    lines += [
        "",
        "Khoảng tin cậy của mỗi con số chỉ tính trên các lần lấy mẫu có giá trị. Một con số không xác định trong một lần lấy mẫu (precision khi không gắn cờ gì, tỷ số khi FAR bằng 0, recall của một kiểu không có dòng nào trong mẫu) bị bỏ khỏi lần đó; số lần có giá trị là `valid` trong `summary.json`. Dưới 40 lần có giá trị thì không có khoảng (`không đủ mẫu`). Kiểu có ít giao dịch thì khoảng rất rộng.",
        "",
        "## 5. Hạn chế",
        "",
    ]
    if not official:
        lines.append(
            f'- **{part} không phải tập đánh giá.** `{model}`, việc dừng sớm và ngưỡng {threshold} đều chọn trên val; recall của mô hình tại ngưỡng, và các số "tại FAR", lạc quan hơn trên test. FAR tại ngưỡng C1 gần 0,1% vì ngưỡng được chọn để như vậy trên chính val.'
        )
    lines += [
        '- **B1 vừa là mốc so sánh vừa là đặc trưng của mô hình.** Bốn luật nằm trong các đầu vào của mô hình (`MODEL_INPUTS`), nên mô hình có sẵn thông tin của B1; việc mô hình thắng B1 không nói rằng nó tìm ra tín hiệu ngoài B1. Chưa có thí nghiệm bỏ bốn luật khỏi đầu vào (eval-plan ghi "bỏ đặc trưng đồ thị" là phần bỏ thử duy nhất).',
        "- **`payment_format` ACH có thể làm số đo cao ảo.** Trong dữ liệu sinh, ACH chứa khoảng 85% giao dịch rửa tiền (nhật ký AML-FEAT/r01), và cờ ACH là đặc trưng có SHAP lớn nhất. Một phần hiệu năng có thể đến từ cách bộ sinh dữ liệu gán nhãn, không phải từ hành vi rửa tiền thật.",
        "- **Từng in số nhãn theo `payment_format` của val và test.** Khi kiểm từ vựng (AML-FEAT/r01) đã in một lần số giao dịch rửa tiền theo từng hình thức của val và test. Không quyết định nào về đặc trưng, mô hình hay ngưỡng dựa trên các số đó, nhưng đây là một lần nhìn nhãn, cần nêu ở báo cáo cuối.",
        "- **Nhóm theo tài khoản gửi.** Các giao dịch của một mẫu rửa tiền trải trên nhiều tài khoản, nên khoảng tin cậy có thể vẫn hẹp hơn thực tế; chưa nhóm theo mẫu rửa tiền (nhãn mẫu không có trong tệp).",
        "- **PR-AUC ở đây là độ chính xác trung bình**, không phải `aucpr` mà XGBoost báo khi huấn luyện; hai số gần nhau nhưng không so trực tiếp được.",
        "- Không so với một mô hình khác, không thử ngưỡng khác: harness không chọn gì.",
        "",
    ]
    return "\n".join(lines)
