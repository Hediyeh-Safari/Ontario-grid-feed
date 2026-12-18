"""Nested optimization tree: 3-day set -> 1-day sets -> 8-hour blocks -> 2-hour blocks -> 1-hour slots.

Each node carries the same four model slots. Only the tree structure and the
price statistics are computed here; the model solvers are attached later and
report status "not_computed" until then.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import pandas as pd

MODELS = (
    "model_1_activation_revenue",
    "model_2_contributor_selection",
    "model_3_dispatch_split",
    "model_4_risk_commitment",
)

LEVELS = (
    ("window_3d", 72),
    ("day", 24),
    ("block_8h", 8),
    ("block_2h", 2),
    ("hour", 1),
)


@dataclass
class Node:
    level: str
    label: str
    hours: list[tuple[str, int]]          # (date, hour ending) pairs covered by this node
    mean_price: float
    min_price: float
    max_price: float
    models: dict[str, str] = field(default_factory=lambda: {m: "not_computed" for m in MODELS})
    children: list["Node"] = field(default_factory=list)

    def count(self) -> int:
        return 1 + sum(c.count() for c in self.children)


def _stats(prices: Iterable[float]) -> tuple[float, float, float]:
    vals = list(prices)
    return sum(vals) / len(vals), min(vals), max(vals)


def _make(level: str, label: str, rows: pd.DataFrame) -> Node:
    mean, lo, hi = _stats(rows["price"])
    hours = list(zip(rows["date"].astype(str), rows["he"].astype(int)))
    return Node(level, label, hours, round(mean, 2), round(lo, 2), round(hi, 2))


def build_tree(prices: pd.DataFrame, days: list[str]) -> Node:
    """Build the tree for the given consecutive days (YYYY-MM-DD), 24 hours each."""
    frame = prices[prices["date"].astype(str).isin(days)].sort_values(["date", "he"])
    if frame["date"].nunique() != len(days) or (frame.groupby("date").size() != 24).any():
        raise ValueError("every day must have 24 hourly prices")
    root = _make("window_3d", f"{days[0]} to {days[-1]}", frame)
    for day in days:
        day_rows = frame[frame["date"].astype(str) == day]
        day_node = _make("day", day, day_rows)
        root.children.append(day_node)
        for start in range(0, 24, 8):
            blk8 = day_rows[(day_rows["he"] > start) & (day_rows["he"] <= start + 8)]
            node8 = _make("block_8h", f"{day} HE{start + 1}-{start + 8}", blk8)
            day_node.children.append(node8)
            for s2 in range(start, start + 8, 2):
                blk2 = blk8[(blk8["he"] > s2) & (blk8["he"] <= s2 + 2)]
                node2 = _make("block_2h", f"{day} HE{s2 + 1}-{s2 + 2}", blk2)
                node8.children.append(node2)
                for h in range(s2 + 1, s2 + 3):
                    row = blk2[blk2["he"] == h]
                    node2.children.append(_make("hour", f"{day} HE{h}", row))
    return root


def count_by_level(root: Node) -> dict[str, int]:
    counts: dict[str, int] = {}

    def walk(n: Node) -> None:
        counts[n.level] = counts.get(n.level, 0) + 1
        for c in n.children:
            walk(c)

    walk(root)
    return counts
