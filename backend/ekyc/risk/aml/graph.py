"""#12 graph spike (D-042): a directed account graph per window, in NumPy CSR.

A node is an account (the `<bank>/<account>` string of `load_hismall`, used as it is), an
edge `a -> b` says `a` sent to `b` at least once in the window: one edge per ordered pair,
none from an account to itself. Nodes are numbered in sorted account order, so the same
transactions give the same graph whatever their row order. Out- and in-neighbours are kept
as CSR arrays (`*_ptr`, `*_idx`), each neighbour list sorted.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import numpy.typing as npt
import pandas as pd

Ints = npt.NDArray[np.int64]
# The one seed of neighbour sampling, so training and serving sample the same neighbours.
SEED = 20221101


@dataclass(frozen=True)
class Graph:
    accounts: list[str]  # node i is accounts[i], sorted
    out_ptr: Ints
    out_idx: Ints
    in_ptr: Ints
    in_idx: Ints
    # `accounts` as an array, built once: `index` runs per account, rebuilding it is O(n)
    _keys: npt.NDArray[np.object_] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_keys", np.asarray(self.accounts, dtype=object))

    def index(self, account: str) -> int:
        """The node of `account`; `KeyError` when it has no edge in the window."""
        i = int(np.searchsorted(self._keys, account))
        if i == len(self.accounts) or self.accounts[i] != account:
            raise KeyError(account)
        return i

    def out(self, node: int) -> Ints:
        return self.out_idx[self.out_ptr[node] : self.out_ptr[node + 1]]

    def into(self, node: int) -> Ints:
        return self.in_idx[self.in_ptr[node] : self.in_ptr[node + 1]]


def _csr(src: Ints, dst: Ints, n: int) -> tuple[Ints, Ints]:
    order = np.lexsort((dst, src))  # by source, then destination
    ptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(src, minlength=n), out=ptr[1:])
    return ptr, dst[order]


def build_graph(df: pd.DataFrame, *, end: datetime, lookback_days: int) -> Graph:
    """The graph of the transactions in `df` at `[end - lookback_days, end)`.

    Nothing at or after `end` is read, nor the label: built at the close of the window that
    ends at `end`, the graph is the same whatever later rows `df` holds.
    """
    at = df["at"]
    start = pd.Timestamp(end - timedelta(days=lookback_days))
    window = (at >= start) & (at < pd.Timestamp(end))
    rows = df[window & (df["from_account"] != df["to_account"])]
    both = pd.concat([rows["from_account"], rows["to_account"]], ignore_index=True)
    codes, uniques = pd.factorize(both, sort=True)
    pairs = np.unique(
        np.stack([codes[: len(rows)], codes[len(rows) :]], axis=1), axis=0
    )
    src, dst = pairs[:, 0].astype(np.int64), pairs[:, 1].astype(np.int64)
    n = len(uniques)
    out_ptr, out_idx = _csr(src, dst, n)
    in_ptr, in_idx = _csr(dst, src, n)
    return Graph([str(a) for a in uniques], out_ptr, out_idx, in_ptr, in_idx)


def _pick(neighbours: Ints, node: int, cap: int) -> Ints:
    """At most `cap` of `node`'s `neighbours`: a sample drawn from `SEED` and the node, so
    one graph always gives one sample, whatever the order of the calls."""
    if len(neighbours) <= cap:
        return neighbours
    rng = np.random.default_rng([SEED, node])
    return np.sort(rng.choice(neighbours, size=cap, replace=False))


def _sampled(graph: Graph, node: int, cap: int) -> Ints:
    """`node`'s out-neighbours, at most `cap` of them (`_pick`)."""
    return _pick(graph.out(node), node, cap)


def capped_csr(ptr: Ints, idx: Ints, cap: int) -> tuple[Ints, Ints]:
    """The CSR arrays `(ptr, idx)` with each node's list cut to `cap` neighbours by `_pick`,
    the same sample `k_hop` follows; a node within `cap` keeps its list. Only the nodes over
    the cap are visited one by one."""
    deg = np.diff(ptr)
    heavy = np.flatnonzero(deg > cap)
    if len(heavy) == 0:
        return ptr, idx
    kept = np.minimum(deg, cap)
    new_ptr = np.zeros(len(ptr), dtype=np.int64)
    np.cumsum(kept, out=new_ptr[1:])
    new_idx = np.empty(new_ptr[-1], dtype=np.int64)
    new_idx[np.repeat(deg <= cap, kept)] = idx[np.repeat(deg <= cap, deg)]
    for node in heavy.tolist():
        new_idx[new_ptr[node] : new_ptr[node + 1]] = _pick(
            idx[ptr[node] : ptr[node + 1]], node, cap
        )
    return new_ptr, new_idx


def k_hop(graph: Graph, seeds: list[int], *, k: int, cap: int) -> Ints:
    """The nodes within `k` out-edges of `seeds`, the seeds included, sorted. Each node
    adds at most `cap` neighbours, so the result has at most about `cap ** k` per seed."""
    seen = set(seeds)
    frontier = sorted(seen)
    for _ in range(k):
        reached = []
        for node in frontier:
            for j in _sampled(graph, node, cap).tolist():
                if j not in seen:
                    seen.add(j)
                    reached.append(j)
        frontier = reached
    return np.array(sorted(seen), dtype=np.int64)


def on_short_cycle(graph: Graph, node: int, *, k: int, cap: int) -> bool:
    """Whether `node` lies on a directed cycle of at most `k` edges, following the sampled
    out-neighbours of `k_hop` (so a cycle through a node past its cap can be missed)."""
    seen = {node}
    frontier = [node]
    for _ in range(k):
        reached = []
        for here in frontier:
            for j in _sampled(graph, here, cap).tolist():
                if j == node:
                    return True
                if j not in seen:
                    seen.add(j)
                    reached.append(j)
        frontier = reached
    return False
