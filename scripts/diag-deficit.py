"""Histogram of the survivable-hit deficit, to check whether a deficit-gated
retreat layer can ever be reached.

A 2-hit deficit is the condition PVP_DISENGAGE and PVP_COVER_RETREAT both use.
If the hull rarely falls that far behind, the gate itself is the reason a layer
looks inert, not the logic behind it.

Usage:
  python scripts/diag-deficit.py <exe> --maps 8 --seed 20270001
"""
import argparse
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_bot import NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play


class Tracker(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.deficit_frames = {}
        self.gap_frames = {}
        self.lead_frames = {}

    def decide(self, obs):
        action = super().decide(obs)
        me, en = obs["self"], obs["enemy"]
        deficit = math.ceil(en["hp"] / 10) - math.ceil(me["hp"] / 10)
        self.deficit_frames[deficit] = self.deficit_frames.get(deficit, 0) + 1
        gap = math.hypot(me["x"] - en["x"], me["y"] - en["y"])
        band = int(gap)  # integer cell bucket
        self.gap_frames[band] = self.gap_frames.get(band, 0) + 1
        lead = me["hp"] - en["hp"]
        bucket = "behind" if lead < 0 else ("even" if lead < 10 else
                                            ("+10" if lead < 20 else "+20+"))
        self.lead_frames[bucket] = self.lead_frames.get(bucket, 0) + 1
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--maps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20270001)
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())

    deficit = {}
    lead = {}
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me, foe = Tracker(), Tracker()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            for k, v in me.deficit_frames.items():
                deficit[k] = deficit.get(k, 0) + v
            for k, v in me.lead_frames.items():
                lead[k] = lead.get(k, 0) + v

    total = max(1, sum(deficit.values()))
    print("deficit in survivable hits (ceil(enemy/10) - ceil(ours)):")
    for k in sorted(deficit):
        print(f"  {k:+d}: {deficit[k]:6d}  ({100.0*deficit[k]/total:5.2f}%)")
    print(f"total frames {total}")
    print("lead buckets:")
    for k in ("behind", "even", "+10", "+20+"):
        v = lead.get(k, 0)
        print(f"  {k:7s}: {v:6d}  ({100.0*v/total:5.2f}%)")


if __name__ == "__main__":
    main()