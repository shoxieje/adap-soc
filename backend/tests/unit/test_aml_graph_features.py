"""#12 graph features (D-042): two-edge reach and paths, short cycles, no look-ahead.

Synthetic accounts with answers known in advance, and a brute-force oracle on random graphs.
"""

import random

import numpy as np
import pandas as pd
import pytest

from ekyc.risk.aml import graph_features as gf
from ekyc.risk.aml.graph import SEED, build_graph, capped_csr
from ekyc.risk.aml.graph_features import GRAPH_FEATURES, graph_features
from tests.unit.test_aml_graph import Tx, _load

DAY1 = "2022/09/01"
DAY2 = "2022/09/02"


def _rows(pairs: list[tuple[str, str]], day: str = DAY1) -> list[Tx]:
    return [(f"{day} 10:{i % 60:02}", a, b) for i, (a, b) in enumerate(pairs)]


def _features(rows: list[Tx]) -> pd.DataFrame:
    return graph_features(_load(rows))


def test_a_scatter_gather_is_seen_from_both_ends() -> None:
    # A pays M1..M3, which all pay B
    pairs = [("0/A", f"0/M{i}") for i in range(3)] + [
        (f"0/M{i}", "0/B") for i in range(3)
    ]
    f = _features(_rows(pairs))

    first = f.iloc[0]  # A -> M0
    assert (first["from_via_out"], first["from_reach_out2"]) == (3, 4)
    assert (first["to_reach_in2"], first["to_reach_out2"], first["to_via_out"]) == (
        1,
        1,
        0,
    )
    last = f.iloc[-1]  # M2 -> B
    assert (last["to_via_in"], last["to_reach_in2"]) == (3, 4)
    assert last["from_reach_in2"] == 1 and last["from_via_in"] == 0


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_the_shortest_cycle_through_a_transaction_is_its_length_up_to_four(
    n: int,
) -> None:
    ring = [f"0/N{i}" for i in range(n)]
    f = _features(_rows([(ring[i], ring[(i + 1) % n]) for i in range(n)]))

    assert set(f["cycle_len"]) == ({n} if n <= 4 else {0})


def test_a_chord_shortens_the_cycle_for_the_edges_it_closes() -> None:
    # a 4-ring A->B->C->D->A, plus C->A: the 3-cycle A->B->C->A closes three edges
    ring = [
        ("0/A", "0/B"),
        ("0/B", "0/C"),
        ("0/C", "0/D"),
        ("0/D", "0/A"),
        ("0/C", "0/A"),
    ]
    f = _features(_rows(ring))

    assert list(f["cycle_len"]) == [
        3,
        3,
        4,
        4,
        3,
    ]  # C->D and D->A lie only on the 4-ring


def test_a_transfer_to_oneself_and_a_repeated_pair_are_not_cycles() -> None:
    f = _features(_rows([("0/S", "0/S"), ("0/P", "0/Q"), ("0/P", "0/Q")]))

    assert list(f["cycle_len"]) == [0, 0, 0]
    assert f.loc[f.index[0], "from_reach_out2"] == 0  # S is no node of the graph


def _oracle(pairs: list[tuple[str, str]]) -> pd.DataFrame:
    edges = {(a, b) for a, b in pairs if a != b}
    out: dict[str, set[str]] = {}
    into: dict[str, set[str]] = {}
    for a, b in edges:
        out.setdefault(a, set()).add(b)
        into.setdefault(b, set()).add(a)

    def reach(adj: dict[str, set[str]], x: str) -> tuple[int, int]:
        paths: dict[str, int] = {}
        for m in adj.get(x, ()):
            for d in adj.get(m, ()):
                if d != x:
                    paths[d] = paths.get(d, 0) + 1
        return len(set(adj.get(x, ())) | set(paths)), max(paths.values(), default=0)

    def cycle(s: str, r: str) -> int:
        if s == r or (s, r) not in edges:
            return 0
        seen, frontier = {r}, {r}
        for dist in range(1, 4):
            frontier = {j for i in frontier for j in out.get(i, ())} - seen
            if s in frontier:
                return dist + 1
            seen |= frontier
        return 0

    rows = []
    for s, r in pairs:
        row = {}
        for side, x in (("from", s), ("to", r)):
            row[f"{side}_reach_in2"], row[f"{side}_via_in"] = reach(into, x)
            row[f"{side}_reach_out2"], row[f"{side}_via_out"] = reach(out, x)
        row["cycle_len"] = cycle(s, r)
        rows.append(row)
    return pd.DataFrame(rows)[list(GRAPH_FEATURES)]


@pytest.mark.parametrize("seed", range(5))
def test_random_graphs_match_a_brute_force_oracle(seed: int) -> None:
    rng = random.Random(seed)
    names = [f"0/N{i}" for i in range(14)]
    pairs = [(rng.choice(names), rng.choice(names)) for _ in range(45)]

    got = _features(_rows(pairs)).reset_index(drop=True)

    pd.testing.assert_frame_equal(got, _oracle(pairs).astype("int64"))


def _same_rows(a: pd.DataFrame, b: pd.DataFrame) -> None:
    """The same numbers for the same transactions, whichever the ids and the order."""
    assert list(a.columns) == list(b.columns)
    assert np.array_equal(a.sort_index().to_numpy(), b.sort_index().to_numpy())


def test_a_later_day_never_changes_an_earlier_days_features() -> None:
    day1 = _rows([("0/A", "0/B"), ("0/B", "0/C")], DAY1)
    day2 = _rows([("0/C", "0/A"), ("0/B", "0/A"), ("0/A", "0/C")], DAY2)

    alone = _features(day1)
    together = _features(day1 + day2)

    _same_rows(together.iloc[: len(day1)], alone)
    assert list(alone["cycle_len"]) == [
        0,
        0,
    ]  # day 2 would close A->B->C->A, not yet seen
    assert together.iloc[len(day1) :]["cycle_len"].max() > 0


def test_a_day_alone_and_inside_the_whole_file_give_the_same_numbers() -> None:
    rng = random.Random(3)
    names = [f"0/N{i}" for i in range(10)]
    days = [
        _rows([(rng.choice(names), rng.choice(names)) for _ in range(20)], day)
        for day in (DAY1, DAY2)
    ]
    whole = _features(days[0] + days[1])

    assert np.array_equal(whole.iloc[:20].to_numpy(), _features(days[0]).to_numpy())
    assert np.array_equal(whole.iloc[20:].to_numpy(), _features(days[1]).to_numpy())


def test_the_labels_and_the_row_order_change_nothing() -> None:
    rows = _rows([("0/A", "0/B"), ("0/B", "0/C"), ("0/C", "0/A"), ("0/A", "0/D")])
    plain = graph_features(_load(rows))
    labelled = graph_features(_load(rows, labels=[1, 0, 1, 1]))
    shuffled = graph_features(_load(rows).iloc[[3, 1, 0, 2]])

    _same_rows(plain, labelled)
    _same_rows(plain, shuffled)


def test_a_hub_is_cut_to_the_cap_by_the_same_sample_k_hop_follows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pairs = [("0/H", f"0/L{i:02}") for i in range(12)] + [
        (f"0/L{i:02}", f"0/Z{i}") for i in range(12)
    ]
    g = build_graph(
        _load(_rows(pairs)), end=pd.Timestamp(DAY2).to_pydatetime(), lookback_days=1
    )
    ptr, idx = capped_csr(g.out_ptr, g.out_idx, 5)
    hub = g.index("0/H")
    expected = np.sort(
        np.random.default_rng([SEED, hub]).choice(g.out(hub), 5, replace=False)
    )

    assert np.array_equal(idx[ptr[hub] : ptr[hub + 1]], expected)
    assert np.array_equal(np.diff(ptr)[hub : hub + 1], [5])
    other = g.index("0/L00")
    assert np.array_equal(
        idx[ptr[other] : ptr[other + 1]], g.out(other)
    )  # within the cap

    monkeypatch.setattr(gf, "CAP", 5)
    f = _features(_rows(pairs))
    assert (
        f.iloc[0]["from_reach_out2"] == 5 + 5
    )  # five leaves, and the five Z behind them


def test_a_day_of_only_self_transfers_has_no_graph_and_all_zeros() -> None:
    f = _features(_rows([("0/S", "0/S"), ("0/T", "0/T")]))

    assert f.shape == (2, len(GRAPH_FEATURES))
    assert not f.to_numpy().any()


def test_an_empty_frame_gives_an_empty_result() -> None:
    f = graph_features(_load(_rows([("0/A", "0/B")])).iloc[:0])

    assert f.shape == (0, len(GRAPH_FEATURES))


@pytest.mark.parametrize("chunk", [1, 5, 40])
def test_small_chunks_give_the_same_numbers_as_one(
    monkeypatch: pytest.MonkeyPatch, chunk: int
) -> None:
    rng = random.Random(7)
    names = [f"0/N{i}" for i in range(14)]
    pairs = [(rng.choice(names), rng.choice(names)) for _ in range(45)]
    monkeypatch.setattr(gf, "CHUNK", chunk)

    got = _features(_rows(pairs)).reset_index(drop=True)

    pd.testing.assert_frame_equal(got, _oracle(pairs).astype("int64"))


def test_an_in_hub_is_cut_to_the_cap_too(monkeypatch: pytest.MonkeyPatch) -> None:
    # 12 senders pay H, each paid by one Z: past the cap of 5, H sees 5 senders and 5 Z
    pairs = [(f"0/L{i:02}", "0/H") for i in range(12)] + [
        (f"0/Z{i}", f"0/L{i:02}") for i in range(12)
    ]
    monkeypatch.setattr(gf, "CAP", 5)

    f = _features(_rows(pairs))

    assert f.iloc[0]["to_reach_in2"] == 5 + 5
    assert f.iloc[0]["to_via_in"] == 1
