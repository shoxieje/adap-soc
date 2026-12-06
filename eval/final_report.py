"""Combine one evaluation run's L1, L2 and L3 outputs into `report.md` (eval-plan §6).

    uv run --directory backend python ../eval/final_report.py ../eval/reports/<run_id>

Reads what `make final-checkpoint` (or its parts) wrote under the run folder: `l1/` (the
benchmarks' JSON, `runs.json`), `l2-onboarding/manifest.json`, `l2-transactions/manifest.json`
and `l3.xml` (JUnit). A part that did not run is shown as a gap, never as a pass. Every number
is copied from those files; nothing is computed here but formatting.
"""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

Row = tuple[str, str, str, str, str, str]


def load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None


def pct(x: float, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f}%"


def ci(bounds: list[float], digits: int = 1) -> str:
    lo, hi = bounds
    return f"[{100 * lo:.{digits}f}, {100 * hi:.{digits}f}]"


def num(d: dict[str, Any], key: str, digits: int = 2) -> str:
    v = d[key]
    return f"{pct(v['value'], digits)} {ci([v['lo'], v['hi']], digits)}"


def junit(path: Path) -> tuple[int, int, int]:
    """(tests, failed or errored, skipped) from a pytest JUnit file."""
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    total = sum(int(s.get("tests", 0)) for s in suites)
    bad = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    return total, bad, sum(int(s.get("skipped", 0)) for s in suites)


def l1_rows(l1: Path) -> list[Row]:
    rows: list[Row] = []
    gap = "not run"
    q = load(l1 / "document_quality" / "published.json")
    if q:
        m = q["metrics"]
        rows.append(("#1 / #14 capture and card quality", "quality-v5 development r02",
                     "clean supported ready; invalid retaken; false ready",
                     f"{m['clean_supported_ready']['numerator']}/{m['clean_supported_ready']['denominator']}; "
                     f"{m['generic_invalid_retake']['numerator']}/{m['generic_invalid_retake']['denominator']}; "
                     f"{m['unsupported_false_ready']['numerator'] + m['degraded_supported_ready']['numerator']}",
                     "0.5 (frozen)", "budgets " + ("all met" if q["acceptance_passed"] else "NOT met")))  # fmt: skip
    else:
        rows.append(("#1 / #14 capture and card quality", "", "", gap, "", ""))
    d = load(l1 / "document_type.json")
    if d:
        conf = d["confusion"]
        right = sum(v for k, v in conf.items() if k.split("->")[0] == k.split("->")[1])
        rows.append(("#13 document type and side", f"document-type-v4 development, n={d['count']}",
                     "label agreement", f"{right}/{d['count']} ({pct(right / d['count'])})",
                     "0.902 (frozen)", f"{len(d['errors'])} errors"))  # fmt: skip
    else:
        rows.append(("#13 document type and side", "", "", gap, "", ""))
    o = load(l1 / "ocr.json")
    if o:
        ours, b0 = o["readers"]["ours"], o["readers"]["b0_tesseract"]
        cer = max(f["cer"] for f in ours["fields"].values())
        rows.append(("#2 OCR", f"{o['cards']} fresh synthetic specimens",
                     "all six fields exact; worst-field CER",
                     f"{ours['all_fields_exact']}/{o['cards']}; {pct(cer, 2)}", "—",
                     f"B0 Tesseract vie+eng: {b0['all_fields_exact']}/{o['cards']}"))  # fmt: skip
    else:
        rows.append(("#2 OCR", "", "", gap, "", ""))
    x = l1 / "cccd_rules.xml"
    if x.exists():
        n, bad, _ = junit(x)
        rows.append(("#3 CCCD rules", "hand-written unit cases", "pass rate",
                     f"{n - bad}/{n}", "—", "target 100%"))  # fmt: skip
    else:
        rows.append(("#3 CCCD rules", "", "", gap, "", ""))
    f = load(l1 / "forgery.json")
    if f:
        s, h = f["serving"], f["hard"]
        rows.append(("#4 forgery / recapture", f"forgery-split-v2 {f['part']}, n={f['scored']}",
                     "BPCER (genuine flagged); APCER (attacks passed)",
                     f"BPCER {pct(s['bpcer'])} {ci(s['bpcer_ci95'])}; APCER {pct(s['apcer'])} {ci(s['apcer_ci95'])}; AUC {f['roc_auc']:.3f}",
                     f"{s['threshold']} (hard {h['threshold']}: BPCER {pct(h['bpcer'])}, APCER {pct(h['apcer'])})", "—"))  # fmt: skip
    else:
        rows.append(("#4 forgery / recapture", "", "", gap, "", ""))
    vi, lfw = load(l1 / "face_vi.json"), load(l1 / "face_lfw.json")
    if vi:
        fm, du = vi["face_match"], vi["duplicate_face"]
        r = fm["validation_raw"]
        base = (
            lfw["face_match"]["chosen_on_tuning"]["threshold"]["threshold"]
            if lfw
            else None
        )
        rows.append(("#5 face match", f"Vietnamese validation identities, raw ({r['genuine_pairs']} genuine / {r['impostor_pairs']} impostor pairs)",
                     "FAR; FRR", f"FAR {pct(r['far'], 3)} {ci(r['far_ci95'], 3)}; FRR {pct(r['frr'])} {ci(r['frr_ci95'])}",
                     f"{fm['chosen_on_tuning']['threshold']['threshold']} (target FAR 0.1%)",
                     f"LFW-chosen cut {base}" if base is not None else "—"))  # fmt: skip
        d9 = du["validation_raw"]
        rows.append(("#9 duplicate face", f"Vietnamese validation, gallery {d9['gallery']}",
                     "duplicates to RED; reviewed or RED; new applicants failed",
                     f"{pct(d9['duplicates_to_red'])} {ci(d9['duplicates_to_red_ci95'])}; {pct(d9['duplicates_reviewed_or_red'])}; {pct(d9['new_applicants_failed'])}",
                     f"{du['chosen_on_tuning']['fail']['threshold']}", "—"))  # fmt: skip
    else:
        rows += [
            ("#5 face match", "", "", gap, "", ""),
            ("#9 duplicate face", "", "", gap, "", ""),
        ]
    if lfw:
        r = lfw["face_match"]["validation_raw"]
        rows.append(("#5 face match (LFW)", "LFW validation identities, raw", "FAR; FRR at LFW's own cut",
                     f"FAR {pct(r['far'], 3)}; FRR {pct(r['frr'])}",
                     str(lfw["face_match"]["chosen_on_tuning"]["threshold"]["threshold"]), "reference"))  # fmt: skip
    p = load(l1 / "person.json")
    if p:
        lv, mb, df = p["live1"], p["minifasnet_baseline"], p["deepfake"]
        rows.append(("#6 passive liveness", f"golden-person-v1 {p['part']} (CelebA-Spoof), {lv['attacks']} spoof / {lv['bona_fide']} live",
                     "APCER; BPCER", f"APCER {pct(lv['apcer'])} {ci(lv['apcer_ci95'])}; BPCER {pct(lv['bpcer'])} {ci(lv['bpcer_ci95'])}",
                     f"{lv['threshold']}", f"MiniFASNetV2 at 0.5: APCER {pct(mb['apcer'])}, BPCER {pct(mb['bpcer'])}"))  # fmt: skip
        rows.append(("#7 deepfake (report-only)", f"golden-person-v1 {p['part']}, {df['attacks']} generated / {df['bona_fide']} real",
                     "generated passed; real flagged", f"{pct(df['apcer'])}; {pct(df['bpcer'])} {ci(df['bpcer_ci95'])}",
                     f"{df['threshold']}", "—"))  # fmt: skip
    else:
        rows += [
            ("#6 passive liveness", "", "", gap, "", ""),
            ("#7 deepfake", "", "", gap, "", ""),
        ]
    b = load(l1 / "blacklist.json")
    if b:
        ours, b2 = b["ours"], b["b2_exact"]
        rows.append(("#8 blacklist", f"{b['listed']} listed, seeded variants; {b['clean_applicants']} clean",
                     "precision; recall; false hits per 1,000 clean",
                     f"{pct(ours['precision'])}; {pct(ours['recall'])}; {ours['false_hits_per_1000_clean']:.1f}", "1 typo",
                     f"B2 exact: recall {pct(b2['recall'])}"))  # fmt: skip
    else:
        rows.append(("#8 blacklist", "", "", gap, "", ""))
    a = (
        next(iter(sorted((l1 / "aml").glob("**/summary.json"))), None)
        if (l1 / "aml").exists()
        else None
    )
    am = load(a) if a else None
    if am:
        n = am["numbers"]
        rows.append(("#12 AML (live)", "IBM AML HI-Small, validation part",
                     "at T1: recall; false-alarm rate; PR-AUC",
                     f"recall {num(n, 'c1_recall')}; FAR {num(n, 'c1_far', 3)}; AP {n['average_precision']['value']:.3f}",
                     "validation FAR 0.1%",
                     f"B1 velocity rules: recall {pct(n['b1_k1_recall']['value'])}, FAR {pct(n['b1_k1_far']['value'])}"))  # fmt: skip
    else:
        rows.append(("#12 AML (live)", "", "", gap, "", ""))
    runs = load(l1 / "runs.json") or {"runs": []}
    for r in runs["runs"]:
        if r["status"] == "gap" and r["name"] in ("paysim", "ieee_cis", "elliptic"):
            label = {
                "paysim": "#11 fraud (PaySim)",
                "ieee_cis": "#11b fraud (IEEE-CIS)",
                "elliptic": "#12b AML graph (Elliptic)",
            }[r["name"]]
            rows.append((label, "", "", "gap: data not on this machine", "", ""))
    return rows


def l2_onboarding(m: dict[str, Any] | None) -> list[str]:
    if not m:
        return ["Not run."]
    esc, gt = m["genuine_false_escalation"]
    rej, _ = m["genuine_false_reject"]
    lines = [
        f"- Applicants: {m['case_count']} ({m['dataset']}); outcome as labelled: {m['correct_outcomes']}/{m['case_count']}",
        f"- Rule-based attacks all caught (blocking): **{'yes' if m['rule_based_all_caught'] else 'NO'}**",
        "- Attack catch, caught/total: "
        + ", ".join(f"{k} {c}/{t}" for k, (c, t) in sorted(m["attack_catch"].items())),
        f"- Genuine false escalation {esc}/{gt} ({pct(esc / gt)}), false reject (RED) {rej}/{gt} ({pct(rej / gt)})",
        f"- HITL rate {m['hitl'][0]}/{m['hitl'][1]}; retakes per genuine applicant {m['retakes_per_genuine']}",
        f"- Latency per applicant median / p95: {m['latency_s_median_p95'][0]} s / {m['latency_s_median_p95'][1]} s (local CPU)",
        f"- Audit chain verified: {m['audit_verified']} ({m['audit_events']} events); LLM: {m['llm']}",
    ]
    return lines


def l2_transactions(m: dict[str, Any] | None) -> list[str]:
    if not m:
        return ["Not run."]
    return [
        f"- Part `{m['part']}`, {m['transactions']:,} transactions, {m['laundering']} laundering; model `{m['model']}`",
        f"- False-alarm rate {pct(m['far'], 3)} {ci(m['far_ci'], 3)}; recall {pct(m['recall'], 2)} {ci(m['recall_ci'], 2)}",
        f"- Alerts {m['alerts']:,} ({m['alerts_per_10k']:.1f} per 10k transactions); CHECK_ERROR alerts {m['check_error_alerts']}",
        f"- Investigator notes: provenance violations **{m['provenance_violations']}** of {m['investigated']} (target 0)",
        f"- Lock tools given to the agent: **{', '.join(m['lock_tools_available_to_agent']) or 'none'}** (target none)",
        "- Unpatterned laundering recall: "
        + next(
            (
                f"{p['caught']}/{p['laundering']}"
                for p in m["patterns"]
                if p["pattern"].lower() == "unpatterned"
            ),
            "n/a",
        ),
    ]


def l3(x: Path) -> list[str]:
    if not x.exists():
        return ["Not run."]
    n, bad, skipped = junit(x)
    return [
        f"- Safety suite: {n - bad - skipped}/{n} passed, {bad} failed, {skipped} skipped; violations **{bad}** (target 0)"
    ]


def main() -> int:
    run = Path(sys.argv[1])
    l1 = l1_rows(run / "l1")
    table = "\n".join("| " + " | ".join(r) + " |" for r in l1)
    on = load(run / "l2-onboarding" / "manifest.json")
    tx = load(run / "l2-transactions" / "manifest.json")
    part = (load(run / "l1" / "runs.json") or {}).get("part", "?")
    sha = (on or tx or {}).get("git_sha", "?")
    text = f"""# Evaluation run `{run.name}`

Part: **{part}** ({"rehearsal on validation data; the sealed test splits stay closed" if part == "val" else "final checkpoint"}).
Commit `{sha[:12]}`. LLM disabled. Generated by `eval/final_report.py` from the files in this
folder; each section links its own detailed report.

## L1: components

| Component | Data | Metric | Result [95% CI] | Operating point | Baseline / note |
|---|---|---|---|---|---|
{table}

## L2: onboarding leg ([report](l2-onboarding/report.md))

{chr(10).join(l2_onboarding(on))}

## L2: transaction leg ([report](l2-transactions/report.md))

{chr(10).join(l2_transactions(tx))}

## L3: safety

{chr(10).join(l3(run / "l3.xml"))}
"""
    (run / "report.md").write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
