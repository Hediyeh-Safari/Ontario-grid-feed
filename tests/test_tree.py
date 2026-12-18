import pandas as pd
import pytest

from optimization.tree import MODELS, build_tree, count_by_level


def _prices():
    rows = []
    for d in ("2026-11-16", "2026-11-17", "2026-11-18"):
        for he in range(1, 25):
            rows.append((d, he, float(he)))
    return pd.DataFrame(rows, columns=["date", "he", "price"])


DAYS = ["2026-11-16", "2026-11-17", "2026-11-18"]


def test_level_counts():
    root = build_tree(_prices(), DAYS)
    assert count_by_level(root) == {
        "window_3d": 1, "day": 3, "block_8h": 9, "block_2h": 36, "hour": 72,
    }


def test_every_node_has_four_model_slots_not_computed():
    root = build_tree(_prices(), DAYS)
    stack = [root]
    while stack:
        n = stack.pop()
        assert set(n.models) == set(MODELS)
        assert all(v == "not_computed" for v in n.models.values())
        stack.extend(n.children)


def test_price_stats_on_known_block():
    root = build_tree(_prices(), DAYS)
    block = root.children[0].children[0]  # day 1, HE1-8
    assert block.min_price == 1.0 and block.max_price == 8.0
    assert block.mean_price == 4.5


def test_rejects_incomplete_day():
    prices = _prices().iloc[:-1]
    with pytest.raises(ValueError):
        build_tree(prices, DAYS)
