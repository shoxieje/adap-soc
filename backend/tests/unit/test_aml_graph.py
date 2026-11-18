"""#12 graph spike (D-042): a directed account graph per window, k-hop and short cycles.

Every frame is loaded through `load_hismall`, like the real file. Accounts are synthetic
`<bank>/<account>` ids. The worked example, all on 1 Sep 2022:

    010/A -> 020/B  twice (one edge)
    010/A -> 030/C
    030/C -> 010/A
    010/A -> 10/A   (another account: a leading zero is kept)
    040/D -> 040/D  (to itself: no edge, and D is no node)
"""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.graph import Graph, Ints, build_graph, k_hop, on_short_cycle

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
Tx = tuple[str, str, str]  # at ("HH:MM" on 1 Sep 2022, or "YYYY/MM/DD HH:MM"), from, to
ROWS: list[Tx] = [
    ("08:00", "010/A", "020/B"),
    ("09:00", "010/A", "020/B"),
    ("10:00", "010/A", "030/C"),
    ("11:00", "030/C", "010/A"),
    ("12:00", "010/A", "10/A"),
    ("13:00", "040/D", "040/D"),
]
SEP_2 = datetime(2022, 9, 2)


def _load(rows: list[Tx], labels: list[int] | None = None) -> pd.DataFrame:
    lines = [HEADER]
    for i, (at, src, dst) in enumerate(rows):
        (fb, fa), (tb, ta) = src.split("/"), dst.split("/")
        label = labels[i] if labels else 0
        when = at if "/" in at else f"2022/09/01 {at}"
        lines.append(f"{when},{fb},{fa},{tb},{ta},1.00,Euro,1.00,Euro,Wire,{label}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def _out(g: Graph, account: str) -> list[str]:
    return [g.accounts[j] for j in g.out(g.index(account))]


def _in(g: Graph, account: str) -> list[str]:
    return [g.accounts[j] for j in g.into(g.index(account))]


def test_one_edge_per_pair_no_self_loops_and_leading_zero_banks_kept_apart() -> None:
    g = build_graph(_load(ROWS), end=SEP_2, lookback_days=1)
    assert g.accounts == ["010/A", "020/B", "030/C", "10/A"]  # sorted; D is no node
    assert _out(g, "010/A") == ["020/B", "030/C", "10/A"]
    assert _in(g, "010/A") == ["030/C"]
    assert (_out(g, "020/B"), _in(g, "020/B")) == ([], ["010/A"])
    assert _in(g, "10/A") == ["010/A"]


def test_the_window_is_lookback_days_up_to_end_end_excluded() -> None:
    df = _load(
        [
            ("2022/08/31 23:59", "010/P", "020/Q"),  # before the 2 days: out
            ("2022/09/01 00:00", "010/A", "020/B"),  # first minute: in
            ("2022/09/02 23:59", "020/B", "030/C"),  # last minute: in
            ("2022/09/03 00:00", "030/C", "010/A"),  # at `end`: out
        ]
    )
    g = build_graph(df, end=datetime(2022, 9, 3), lookback_days=2)
    assert g.accounts == ["010/A", "020/B", "030/C"]
    assert (_out(g, "030/C"), _in(g, "010/A")) == ([], [])
    one_day = build_graph(df, end=datetime(2022, 9, 3), lookback_days=1)
    assert one_day.accounts == ["020/B", "030/C"]


def _same(g: Graph, h: Graph) -> bool:
    arrays = ("out_ptr", "out_idx", "in_ptr", "in_idx")
    return g.accounts == h.accounts and all(
        np.array_equal(getattr(g, a), getattr(h, a)) for a in arrays
    )


ACCOUNTS = [f"0{b}/A{i}" for b in (1, 2) for i in range(4)]  # 8 accounts, 2 banks
SEP_3 = datetime(2022, 9, 3)


def _transfers(first: datetime, days: int) -> st.SearchStrategy[list[Tx]]:
    at = st.integers(0, days * 24 * 60 - 1).map(
        lambda m: (first + timedelta(minutes=m)).strftime("%Y/%m/%d %H:%M")
    )
    edge = st.tuples(at, st.sampled_from(ACCOUNTS), st.sampled_from(ACCOUNTS))
    return st.lists(edge, min_size=1, max_size=30)


@settings(max_examples=60, deadline=None)
@given(
    rows=_transfers(datetime(2022, 9, 1), 2),
    later=_transfers(SEP_3, 1),  # from `end` on, the first minute included
    lookback=st.integers(1, 2),
)
def test_later_rows_labels_and_row_order_never_change_the_graph(
    rows: list[Tx], later: list[Tx], lookback: int
) -> None:
    df = _load(rows)
    g = build_graph(df, end=SEP_3, lookback_days=lookback)
    more = _load(rows + later, labels=[1] * (len(rows) + len(later)))
    assert _same(build_graph(more, end=SEP_3, lookback_days=lookback), g)
    shuffled = more.sample(frac=1, random_state=5)
    assert _same(build_graph(shuffled, end=SEP_3, lookback_days=lookback), g)


def _names(g: Graph, nodes: Ints) -> list[str]:
    return [g.accounts[i] for i in nodes]


def test_k_hop_follows_out_edges_and_caps_each_nodes_sample() -> None:
    chain = [("10:00", "010/A", "020/B"), ("10:01", "010/A", "030/C")]
    chain += [("10:02", "020/B", "040/D"), ("10:03", "040/D", "050/E")]
    hub = [(f"11:{m:02}", "060/H", f"070/X{m}") for m in range(10)]
    g = build_graph(_load(chain + hub), end=SEP_2, lookback_days=1)
    a = [g.index("010/A")]
    assert _names(g, k_hop(g, a, k=1, cap=5)) == ["010/A", "020/B", "030/C"]
    assert _names(g, k_hop(g, a, k=2, cap=5)) == ["010/A", "020/B", "030/C", "040/D"]
    h = [g.index("060/H")]
    sample = k_hop(g, h, k=1, cap=3)
    assert len(sample) == 4 and set(sample) <= {h[0], *g.out(h[0])}
    assert np.array_equal(
        k_hop(g, h, k=1, cap=3), sample
    )  # the same SEED, the same nodes
    both = k_hop(g, a + h, k=1, cap=3)
    assert np.array_equal(
        both, k_hop(g, h + a, k=1, cap=3)
    )  # seed order does not matter


def test_a_short_cycle_is_found_within_k_edges_and_not_beyond() -> None:
    triangle = [("10:00", "010/A", "020/B"), ("10:01", "020/B", "030/C")]
    triangle += [("10:02", "030/C", "010/A"), ("10:03", "090/T", "010/A")]
    pair = [("11:00", "040/P", "050/Q"), ("11:01", "050/Q", "040/P")]
    g = build_graph(_load(triangle + pair), end=SEP_2, lookback_days=1)
    a, p, t = g.index("010/A"), g.index("040/P"), g.index("090/T")
    assert on_short_cycle(g, a, k=3, cap=5)
    assert not on_short_cycle(g, a, k=2, cap=5)  # A -> B -> C -> A needs 3 edges
    assert on_short_cycle(g, p, k=2, cap=5)
    assert not on_short_cycle(g, t, k=4, cap=5)  # T only feeds the triangle
