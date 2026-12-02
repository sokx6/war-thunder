"""Count how often two builds actually disagree, per decision layer.

check-build-equivalence.py stops at the first difference, which tells us a change
is reachable but not how much of the time it survives. This reports the fraction
of frames where the two builds emit different actions, which distinguishes
"the change is dead" from "the change is overwritten by a later layer".
"""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play


class Paired(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.reference = NativeBotV1()
        self.frames = 0
        self.diffs = 0
        self.first = None
        self.zones = {"far": [0, 0], "mid": [0, 0], "close": [0, 0]}
        self.counter = None

    def on_match_start(self, info):
        self.reference.on_match_start(info)
        super().on_match_start(info)
        self.frames = 0
        self.diffs = 0
        self.first = None
        self.counter = None

    def decide(self, obs):
        mine = super().decide(obs)
        theirs = self.reference.decide(obs)
        self.frames += 1
        same = (abs(mine["forward"] - theirs["forward"]) < 1e-9
                and abs(mine["turn"] - theirs["turn"]) < 1e-9
                and bool(mine["fire"]) == bool(theirs["fire"]))
        if not same:
            self.diffs += 1
            if self.first is None:
                self.first = obs["frame"]
            me, en = obs["self"], obs["enemy"]
            gap = ((me["x"] - en["x"]) ** 2 + (me["y"] - en["y"]) ** 2) ** .5
            band = "close" if gap < 3.0 else ("mid" if gap < 5.0 else "far")
            self.zones[band][0] += 1
        me, en = obs["self"], obs["enemy"]
        gap = ((me["x"] - en["x"]) ** 2 + (me["y"] - en["y"]) ** 2) ** .5
        band = "close" if gap < 3.0 else ("mid" if gap < 5.0 else "far")
        self.zones[band][1] += 1
        return mine


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("reference")
    parser.add_argument("--maps", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20263801)
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.reference).resolve())

    total = diffs = 0
    zones = {"far": [0, 0], "mid": [0, 0], "close": [0, 0]}
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = Paired()
            foe = Paired()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            total += me.frames
            diffs += me.diffs
            for k in zones:
                zones[k][0] += me.zones[k][0]
                zones[k][1] += me.zones[k][1]

    print(f"frames={total} differing={diffs} ({100.0*diffs/max(1,total):.2f}%)")
    for k in ("close", "mid", "far"):
        d, t = zones[k]
        print(f"  {k}: {d}/{t} differing ({100.0*d/max(1,t):.2f}%)")


if __name__ == "__main__":
    main()