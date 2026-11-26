"""The AML network view: open alerts grouped into clusters of accounts that trade together."""

from datetime import datetime

from app.aml_network import NetworkAlert, build_network

AT = datetime(2022, 9, 7, 3, 0)


def alert(
    case_id: str,
    account: str,
    score: float,
    pays: list[tuple[str, str, str]],
    rules: list[str] | None = None,
) -> NetworkAlert:
    return NetworkAlert(
        case_id=case_id,
        account_id=account,
        score=score,
        threshold=0.05,
        opened_at=AT,
        rules=rules or [],
        features={},
        trace_id=None,
        transactions=[
            {
                "from_account": a,
                "to_account": b,
                "amount_paid": amount,
                "currency_paid": "US Dollar",
                "at": AT.isoformat(),
            }
            for a, b, amount in pays
        ],
    )


def test_alerts_sharing_a_counterparty_form_one_cluster() -> None:
    net = build_network(
        [
            alert("c1", "A", 0.2, [("A", "X", "100")]),
            alert("c2", "B", 0.4, [("B", "X", "50")]),
            alert("c3", "C", 0.1, [("C", "Y", "10")]),
        ],
        holders={"A": "Nguyễn A"},
    )

    assert [sorted(a.case_id for a in c.alerts) for c in net.clusters] == [
        ["c1", "c2"],
        ["c3"],
    ]
    top = net.clusters[0]
    assert top.score == 0.4  # the strongest alert in it
    assert {n.id: n.role for n in top.nodes} == {
        "A": "alert",
        "B": "alert",
        "X": "counterparty",
    }
    assert next(n for n in top.nodes if n.id == "A").holder == "Nguyễn A"
    assert {(e.source, e.target, e.amount_usd) for e in top.edges} == {
        ("A", "X", 100.0),
        ("B", "X", 50.0),
    }


def test_a_busy_counterparty_does_not_merge_unrelated_alerts() -> None:
    # A counterparty that half the queue pays (a payroll or a big merchant) says nothing about
    # the accounts paying it: it stays a node in each cluster but joins none of them.
    alerts = [alert(f"c{i}", f"A{i}", 0.1, [(f"A{i}", "HUB", "5")]) for i in range(12)]
    net = build_network(alerts, holders={}, hub=10)

    assert len(net.clusters) == 12
    assert all(
        {n.id for n in c.nodes} == {c.alerts[0].account_id, "HUB"} for c in net.clusters
    )


def test_two_alert_accounts_paying_each_other_merge_and_amounts_add_up() -> None:
    net = build_network(
        [
            alert("c1", "A", 0.3, [("A", "B", "10"), ("A", "B", "5")]),
            alert("c2", "B", 0.2, [("B", "A", "7")]),
        ],
        holders={},
    )

    (cluster,) = net.clusters
    assert {(e.source, e.target, e.amount_usd, e.count) for e in cluster.edges} == {
        ("A", "B", 15.0, 2),
        ("B", "A", 7.0, 1),
    }
    assert cluster.amount_usd == 22.0


def test_reasons_count_the_alerts_that_carry_each_rule() -> None:
    net = build_network(
        [
            alert("c1", "A", 0.3, [("A", "X", "1")], rules=["RAPID_FAN_IN"]),
            alert("c2", "B", 0.2, [("B", "X", "1")], rules=["RAPID_FAN_IN"]),
        ],
        holders={},
    )

    (cluster,) = net.clusters
    assert [(r.code, r.count) for r in cluster.reasons][0] == ("RAPID_FAN_IN", 2)
    assert cluster.reasons[0].label  # the reviewer's words, never the bare code


def test_clusters_come_strongest_first_then_largest() -> None:
    net = build_network(
        [
            alert("c1", "A", 0.2, [("A", "X", "1")]),
            alert("c2", "B", 0.9, [("B", "Y", "1")]),
            alert("c3", "C", 0.2, [("C", "Z", "1")]),
            alert("c4", "D", 0.2, [("D", "Z", "1")]),
        ],
        holders={},
    )

    assert [c.score for c in net.clusters] == [0.9, 0.2, 0.2]
    assert len(net.clusters[1].alerts) == 2
    assert net.alerts == 4
