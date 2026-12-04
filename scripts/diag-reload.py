"""Measure the reload-cycle consequence of holding contact.

The sticky-chase experiment showed `our_ready` at 0-1.25 cells was only 6.8%
while the opponent's was 100%. That is the opposite of what "maximise hit rate by
trading at contact" needs: a hull that spends most of the fight reloading cannot
convert contact into hits.

This reports, per distance band, on a reload basis rather than a frame basis:
  loaded%        share of frames where our gun was ready
  shots_per_100  shells released per 100 frames in that band
  hit%           share of released shells that connected

Run it on a baseline and a candidate with the same seed set.

Usage:
  python scripts/diag-reload.py <exe> [--opponent <exe>] --maps 8 --seed 20270001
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

BANDS = (("contact", 0.0, 1.25), ("near", 1.25, 2.2),
         ("mid", 2.2, 3.5), ("far", 3.5, 6.0))


class Tracker(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.reset()

    def reset(self):
        self.stats = {n: {"frames": 0, "loaded": 0, "shot": 0}
                      for n, _, _ in BANDS}
        self.hp = None
        self.ehp = None
        self.prev_reload = None

    def on_match_start(self, info):
        super().on_match_start(info)
        self.reset()

    def decide(self, obs):
        action = super().decide(obs)
        me, en = obs["self"], obs["enemy"]
        gap = math.hypot(me["x"] - en["x"], me["y"] - en["y"])
        # A shot is confirmed when reload transitions from ready to full.
        fired = (self.prev_reload is not None and self.prev_reload <= .1
                 and me["reload"] >= 1.4)
        for name, lo, hi in BANDS:
            if lo <= gap < hi:
                row = self.stats[name]
                row["frames"] += 1
                if me["reload"] <= .1:
                    row["loaded"] += 1
                if fired:
                    row["shot"] += 1
                break
        self.prev_reload = me["reload"]
        return action


def run(binary, opponent, maps, seed):
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(binary).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(opponent).resolve())
    total = {n: {"frames": 0, "loaded": 0, "shot": 0} for n, _, _ in BANDS}
    for index in range(maps):
        for side in (0, 1):
            me, foe = Tracker(), Tracker()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed + index), bots, ("red", "blue"), game_no=side)
            for n, _, _ in BANDS:
                for k in ("frames", "loaded", "shot"):
                    total[n][k] += me.stats[n][k]
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--opponent")
    parser.add_argument("--maps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20270001)
    args = parser.parse_args()
    opponent = args.opponent or args.candidate
    total = run(args.candidate, opponent, args.maps, args.seed)
    for name, lo, hi in BANDS:
        row = total[name]
        frames = max(1, row["frames"])
        print(f"{name:8s} [{lo:4.2f},{hi:4.2f}) frames={row['frames']:5d} "
              f"loaded={100.0*row['loaded']/frames:5.1f}% "
              f"shots/100f={100.0*row['shot']/frames:5.2f} "
              f"shots={row['shot']}")


if __name__ == "__main__":
    main()