"""#12 graph features (D-042): what the account graph of a window says beyond one step.

A transaction's window is its calendar day (D-040), the one `features.window_features` uses.
For each day the graph of that day's transactions is built (`graph.build_graph`, one edge per
ordered pair of accounts, no self-edges) and every transaction gets, from that graph alone:

- per side (`from_` = the sending account, `to_` = the receiving one):
  `reach_in2` / `reach_out2`, the distinct accounts within two edges into / out of the account
  (money arriving from, or leaving to, more than the direct counterparties the fan counts of
  `features.py` see); `via_in` / `via_out`, the most intermediate accounts any single
  account has on its two-edge paths into / out of this one: 1 for a chain, k for a
  scatter-gather (one account paying k intermediaries that all pay the same account);
- `cycle_len`, the length (2, 3 or 4) of the shortest cycle of edges through the
  transaction's own pair of accounts (receiver back to sender), 0 when there is none.

Two-edge paths follow at most `CAP` neighbours per account (`graph.capped_csr`, the sample
`k_hop` follows), so a hub's counts are lower bounds; cycles are tested against those paths and
the full edge set. Every number is a function of the day's rows alone, never of the label, of
another day or of the row order: the frame can be the whole file (training) or one day
(replay) and a row gets the same numbers. A self-transfer has no edge: its `cycle_len` is 0.
"""

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.risk.aml.features import SIDES
from ekyc.risk.aml.graph import Ints, build_graph, capped_csr

CAP = 50  # D-042
NODE_FEATURES = ("reach_in2", "reach_out2", "via_in", "via_out")
GRAPH_FEATURES: tuple[str, ...] = (
    *(f"{side}_{name}" for side in SIDES for name in NODE_FEATURES),
    "cycle_len",
)
CHUNK = 2_000_000  # expanded two-edge paths held at once: the memory bound


def _chunks(ptr: Ints, work: Ints, limit: int) -> list[tuple[int, int]]:
    """Node ranges `[lo, hi)` whose total `work` (per edge, in CSR order) is about `limit`;
    a node is never split."""
    done = np.r_[0, np.cumsum(work)][ptr]  # work before each node's first edge
    out, lo = [], 0
    while lo < len(ptr) - 1:
        hi = max(int(np.searchsorted(done, done[lo] + limit, side="right")) - 1, lo + 1)
        out.append((lo, min(hi, len(ptr) - 1)))
        lo = out[-1][1]
    return out


def _two_steps(ptr: Ints, idx: Ints, n: int) -> tuple[Ints, Ints, Ints]:
    """Per node `a`: the distinct nodes within two edges (itself excluded) and the most
    intermediaries any one node has on its two-edge paths from `a`; and the sorted keys
    `a * n + d` of the nodes `d` two edges from `a` (CSR is the capped out-lists)."""
    deg = np.diff(ptr)
    src = np.repeat(np.arange(n, dtype=np.int64), deg)
    reach = np.zeros(n, dtype=np.int64)
    via = np.zeros(n, dtype=np.int64)
    keys: list[Ints] = []
    for lo, hi in _chunks(ptr, deg[idx], CHUNK):
        a, b = src[ptr[lo] : ptr[hi]], idx[ptr[lo] : ptr[hi]]
        count = deg[b]
        first = np.repeat(ptr[b] - (np.cumsum(count) - count), count)
        d = idx[np.arange(int(count.sum()), dtype=np.int64) + first]
        a2 = np.repeat(a, count)
        walks = (a2 * n + d)[d != a2]
        two, paths = np.unique(walks, return_counts=True)
        reach += np.bincount(
            np.union1d(two, a * n + b) // n, minlength=n
        )  # one-edge nodes too
        np.maximum.at(via, two // n, paths)
        keys.append(two)
    return reach, via, np.concatenate(keys) if keys else np.empty(0, dtype=np.int64)


def _present(keys: Ints, probe: Ints) -> npt.NDArray[np.bool_]:
    """Which of `probe` are in the sorted `keys`."""
    if len(keys) == 0:
        return np.zeros(len(probe), dtype=bool)
    at = np.minimum(np.searchsorted(keys, probe), len(keys) - 1)
    return np.asarray(keys[at] == probe)


def _four_cycles(
    src: Ints, dst: Ints, in_ptr: Ints, in_idx: Ints, two: Ints, n: int
) -> npt.NDArray[np.bool_]:
    """For each edge `src -> dst`: is there `d` with an edge `d -> src` and a two-edge path
    `dst -> d` (a closed walk of four edges through the edge)?"""
    found = np.zeros(len(src), dtype=bool)
    deg = np.diff(in_ptr)[src]
    for lo, hi in _chunks(np.arange(len(src) + 1, dtype=np.int64), deg, CHUNK):
        s, r, count = src[lo:hi], dst[lo:hi], deg[lo:hi]
        first = np.repeat(in_ptr[s] - (np.cumsum(count) - count), count)
        d = in_idx[np.arange(int(count.sum()), dtype=np.int64) + first]
        hit = _present(two, np.repeat(r, count) * n + d)
        found[lo:hi] = (
            np.bincount(np.repeat(np.arange(hi - lo), count), hit, hi - lo) > 0
        )
    return found


def _day(day: pd.DataFrame) -> Ints:
    """The `GRAPH_FEATURES` of one day's transactions, one row each, in `day`'s row order."""
    end = day["at"].dt.floor("D").iloc[0] + pd.Timedelta(days=1)
    graph = build_graph(day, end=end.to_pydatetime(), lookback_days=1)
    n = len(graph.accounts)
    if n == 0:  # only self-transfers: no edge, no node
        return np.zeros((len(day), len(GRAPH_FEATURES)), dtype=np.int64)
    out_ptr, out_idx = capped_csr(graph.out_ptr, graph.out_idx, CAP)
    in_ptr, in_idx = capped_csr(graph.in_ptr, graph.in_idx, CAP)
    reach_out, via_out, two = _two_steps(out_ptr, out_idx, n)
    reach_in, via_in, _ = _two_steps(in_ptr, in_idx, n)
    node = {
        "reach_in2": reach_in,
        "reach_out2": reach_out,
        "via_in": via_in,
        "via_out": via_out,
    }
    names = pd.Index(graph.accounts)
    cols: dict[str, Ints] = {}
    at = {}
    for side in SIDES:
        at[side] = names.get_indexer(pd.Index(day[f"{side}_account"]))
        known = at[side] >= 0
        for name, values in node.items():
            cols[f"{side}_{name}"] = np.where(known, values[np.maximum(at[side], 0)], 0)
    # the shortest cycle through each edge of the graph, then to each transaction
    ptr = graph.out_ptr
    src = np.repeat(np.arange(n, dtype=np.int64), np.diff(ptr))
    dst = graph.out_idx
    edges = src * n + dst
    cycle = np.zeros(len(edges), dtype=np.int64)
    back = dst * n + src
    cycle[_four_cycles(src, dst, in_ptr, in_idx, two, n)] = 4
    cycle[_present(two, back)] = 3
    cycle[_present(edges, back)] = 2
    row = at["from"] * n + at["to"]
    pair = (at["from"] >= 0) & (at["to"] >= 0) & (at["from"] != at["to"])
    where = np.minimum(np.searchsorted(edges, row), max(len(edges) - 1, 0))
    if len(edges):
        cols["cycle_len"] = np.where(pair & (edges[where] == row), cycle[where], 0)
    else:
        cols["cycle_len"] = np.zeros(len(day), dtype=np.int64)
    return np.column_stack([cols[name] for name in GRAPH_FEATURES])


def graph_features(df: pd.DataFrame) -> pd.DataFrame:
    """The `GRAPH_FEATURES` of each transaction in `df`, indexed by `txn_id`, in `df`'s row
    order. `df` has the columns of `load_hismall` (the label is not needed)."""
    days = df["at"].dt.floor("D").to_numpy()
    out = np.zeros((len(df), len(GRAPH_FEATURES)), dtype=np.int64)
    for day in np.unique(days):
        rows = np.flatnonzero(days == day)
        out[rows] = _day(df.iloc[rows])
    return pd.DataFrame(
        out, columns=list(GRAPH_FEATURES), index=pd.Index(df["txn_id"], name="txn_id")
    )
