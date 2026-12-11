"""The open AML alerts as a network: accounts are nodes, the money in each alert's window is
the edges, and alerts whose accounts trade together form one cluster for one decision.

A cluster is a connected component of alert accounts, joined when one alert account paid
another or when both paid (or were paid by) the same counterparty: the shared-entity
resolution graph tools such as Neo4j's AML examples and Quantexa use. A counterparty that more
than `HUB` alert accounts touch (a payroll, a large merchant) joins nobody: it stays a node in
each cluster that touches it, but it is no evidence that those accounts belong together.

`open_network_alerts` reads a run's open alerts; the rest is pure. The holders' names are the
route's to read (`app/api/routes/network.py`): a caller that must not show them passes none.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel
from sqlmodel import Session, col, select

from app.bank import to_usd
from app.models import AlertRow, BusinessClock, ReviewCase
from ekyc.risk.aml.labels import LABELS

HUB = 10
TOP_FEATURES = 3


@dataclass(frozen=True)
class NetworkAlert:
    case_id: str
    account_id: str
    score: float | None
    threshold: float | None
    opened_at: datetime
    rules: list[str]
    features: dict[
        str, float
    ]  # feature -> summed SHAP over the alert's explained transactions
    trace_id: str | None
    transactions: list[dict[str, Any]]  # `AlertRow.transactions`


class NetworkNode(BaseModel):
    id: str
    holder: str
    role: Literal["alert", "counterparty"]
    score: float | None  # an alert account's strongest open alert


class NetworkEdge(BaseModel):
    source: str
    target: str
    amount_usd: float
    count: int


class ClusterAlert(BaseModel):
    case_id: str
    account_id: str
    score: float | None
    threshold: float | None
    opened_at: datetime
    trace_id: str | None


class ClusterReason(BaseModel):
    code: str
    label: str
    count: int  # alerts in the cluster that carry it


class Cluster(BaseModel):
    id: str
    score: float | None
    amount_usd: float
    alerts: list[ClusterAlert]  # strongest first
    nodes: list[NetworkNode]
    edges: list[NetworkEdge]
    reasons: list[ClusterReason]  # most common first


class AmlNetwork(BaseModel):
    alerts: int
    clusters: list[Cluster]  # strongest first, then largest


def _features(explanation: dict[str, Any] | None) -> dict[str, float]:
    total: dict[str, float] = defaultdict(float)
    for item in (explanation or {}).get("items", []):
        for c in item.get("contributions", []):
            total[c["feature"]] += float(c["shap"])
    return dict(total)


def open_network_alerts(session: Session, run: BusinessClock) -> list[NetworkAlert]:
    """The alerts of `run` whose review case is not decided (an alert with no case is not in)."""
    rows = session.exec(
        select(ReviewCase, AlertRow)
        .join(
            AlertRow,
            (col(AlertRow.run_id) == col(ReviewCase.run_id))
            & (col(AlertRow.alert_id) == col(ReviewCase.alert_id)),
        )
        .where(ReviewCase.run_id == run.run_id, ReviewCase.status != "decided")
    ).all()
    return [
        NetworkAlert(
            case_id=c.case_id,
            account_id=a.account_id,
            score=a.score,
            threshold=a.threshold,
            opened_at=a.opened_at,
            rules=list(a.velocity_rule_hits or []),
            features=_features(a.explanation),
            trace_id=a.trace_id,
            transactions=list(a.transactions or []),
        )
        for c, a in rows
    ]


def _amount(t: dict[str, Any]) -> Decimal:
    return to_usd(t.get("amount_paid", "0"), t.get("currency_paid", "US Dollar"))


def _reasons(alerts: list[NetworkAlert]) -> list[ClusterReason]:
    counts: Counter[str] = Counter()
    for a in alerts:
        codes = set(a.rules)
        top = sorted(
            (f for f, v in a.features.items() if v > 0 and f in LABELS),
            key=lambda f: -a.features[f],
        )[:TOP_FEATURES]
        codes.update(LABELS[f].reason_code for f in top)
        counts.update(codes)
    words = {lab.reason_code: lab.label for lab in LABELS.values()}
    words.update({code: lab.label for code, lab in LABELS.items()})
    return [
        ClusterReason(code=code, label=words.get(code, code), count=n)
        for code, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def build_network(
    alerts: list[NetworkAlert], holders: dict[str, str], hub: int = HUB
) -> AmlNetwork:
    accounts = {a.account_id for a in alerts}
    edges: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    touches: dict[str, set[str]] = defaultdict(set)  # counterparty -> alert accounts
    counted: set[str] = set()  # two alerts of one account can list the same transaction
    for a in alerts:
        for t in a.transactions:
            src, dst = t.get("from_account"), t.get("to_account")
            if not src or not dst or src == dst:
                continue
            if (tid := t.get("id")) is not None:
                if tid in counted:
                    continue
                counted.add(tid)
            edges[(src, dst)].append(_amount(t))
            for x, y in ((src, dst), (dst, src)):
                if x in accounts and y not in accounts:
                    touches[y].add(x)

    parent = {acc: acc for acc in accounts}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: str, y: str) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    for src, dst in edges:
        if src in accounts and dst in accounts:
            union(src, dst)
    for linked in touches.values():
        if len(linked) <= hub:
            first, *rest = sorted(linked)
            for other in rest:
                union(first, other)

    groups: dict[str, list[NetworkAlert]] = defaultdict(list)
    for a in alerts:
        groups[find(a.account_id)].append(a)

    best: dict[str, float] = {}
    for a in alerts:
        if a.score is not None:
            best[a.account_id] = max(best.get(a.account_id, a.score), a.score)

    # An edge is a cluster's when every alert account on it is in that cluster: one pass over
    # the edges, not one per cluster (thousands of clusters made that seconds).
    owned: dict[str, dict[tuple[str, str], list[Decimal]]] = defaultdict(dict)
    for (s, d), v in edges.items():
        roots = {find(x) for x in (s, d) if x in accounts}
        if len(roots) == 1:
            owned[roots.pop()][(s, d)] = v

    clusters: list[Cluster] = []
    for root, members in groups.items():
        mine = {a.account_id for a in members}
        own = owned[root]
        node_ids = sorted({x for pair in own for x in pair} | mine)
        members.sort(key=lambda a: (-(a.score or 0), a.case_id))
        scores = [a.score for a in members if a.score is not None]
        clusters.append(
            Cluster(
                id=root,
                score=max(scores) if scores else None,
                amount_usd=float(sum(sum(v) for v in own.values())),
                alerts=[
                    ClusterAlert(
                        case_id=a.case_id,
                        account_id=a.account_id,
                        score=a.score,
                        threshold=a.threshold,
                        opened_at=a.opened_at,
                        trace_id=a.trace_id,
                    )
                    for a in members
                ],
                nodes=[
                    NetworkNode(
                        id=n,
                        holder=holders.get(n, n),
                        role="alert" if n in mine else "counterparty",
                        score=best.get(n),
                    )
                    for n in node_ids
                ],
                edges=[
                    NetworkEdge(
                        source=s, target=d, amount_usd=float(sum(v)), count=len(v)
                    )
                    for (s, d), v in sorted(own.items())
                ],
                reasons=_reasons(members),
            )
        )
    clusters.sort(key=lambda c: (-(c.score or 0), -len(c.alerts), c.id))
    return AmlNetwork(alerts=len(alerts), clusters=clusters)
