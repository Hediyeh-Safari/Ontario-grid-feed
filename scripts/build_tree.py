"""Write docs/data/tree.json: the nested optimization tree for the 3-day scenario."""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from optimization.tree import build_tree  # noqa: E402

DAYS = ["2026-11-16", "2026-11-17", "2026-11-18"]


def main() -> None:
    prices = pd.read_csv(ROOT / "data" / "market" / "zonal_prices.csv")
    tree = build_tree(prices, DAYS)

    def plain(n):
        d = asdict(n)
        d["children"] = [plain(c) for c in n.children]
        d["hours"] = [list(h) for h in n.hours]
        return d

    out = {
        "scenario": "3 consecutive weekdays, shifted to 16-18 November 2026 (see README)",
        "prices_source": "IESO Day-Ahead Hourly Ontario Zonal Price",
        "models_status": "not_computed",
        "tree": plain(tree),
    }
    path = ROOT / "docs" / "data" / "tree.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", path)


if __name__ == "__main__":
    main()
