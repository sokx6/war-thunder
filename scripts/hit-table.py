"""Print the per-distance hit table from a diag-hits JSON file side by side."""
import json
import sys
from pathlib import Path

BANDS = ["0-2", "2-3", "3-4", "4-5", "5-40"]


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for side in ("candidate", "opponent"):
        block = data.get(side)
        if not isinstance(block, dict):
            continue
        rows = block.get("by_range") or []
        out[side] = {r["range"]: r for r in rows if "range" in r}
    return out


def main():
    a = load(sys.argv[1])
    b = load(sys.argv[2])
    for side in ("candidate", "opponent"):
        if side not in a or side not in b:
            continue
        print(f"--- {side}: shots / hits / rate ---")
        print(f"{'band':>7} {'A_shots':>8} {'A_rate':>7} {'B_shots':>8} {'B_rate':>7}")
        for band in BANDS:
            ra, rb = a[side].get(band), b[side].get(band)
            if not ra or not rb:
                continue
            print(f"{band:>7} {ra['shots']:>8} {str(ra['hit_rate']):>7} "
                  f"{rb['shots']:>8} {str(rb['hit_rate']):>7}")


if __name__ == "__main__":
    main()