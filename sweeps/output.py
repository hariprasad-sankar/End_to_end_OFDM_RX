"""Where the sweeps write: tables to results/data, figures to results/plots."""

import csv
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"


def save(out, name, rows, draw):
    """Write rows to out/data/name.csv, and call draw(path) for out/plots/name.png."""
    table, figure = out / "data" / f"{name}.csv", out / "plots" / f"{name}.png"
    for path in (table, figure):
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(table, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {table}")
    try:
        draw(figure)
        print(f"Wrote {figure}")
    except ImportError:
        print("matplotlib is not installed, so no figure was drawn")
