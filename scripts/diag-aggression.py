"""Measure how our movement changes with the HP lead.

The user's report is that v16 does not press an advantage. Before touching any
weight, this quantifies what actually differs between holding a lead and being
even: distance, whether we close or open, and how often we fire.

Everything here is our own behaviour, so it is not subject to the same-lineage
cancellation that hides small gains in win rate.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play
from seedcup.game.bots import wall_grid


class BehaviourBot(NativeBotV2):
    def __init__(self):
        super().__init__()
        self._reset()

    def _reset(self):
        self.rows = []
        self.prev = None

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self._reset()
        super().on_match_start(info)

    def decide(self, obs):
        me, enemy = obs["self"], obs["enemy"]
        gap = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])
        action = super().decide(obs)

        # Radial component of our commanded motion: positive closes the gap.
        # Heading convention: 0 points +x, angles increase with -y.
        heading = math.radians(me["heading"])
        forward = (math.cos(heading), -math.sin(heading))
        to_enemy = ((enemy["x"] - me["x"]) / gap, (enemy["y"] - me["y"]) / gap)
        drive = float(action.get("forward", 0.0))
        closing = drive * (forward[0] * to_enemy[0] + forward[1] * to_enemy[1])

        # Measured translation, which also captures turning into a wall.
        measured = None
        if self.prev is not None:
            step = math.hypot(me["x"] - self.prev[0], me["y"] - self.prev[1])
            measured = step

        self.rows.append({
            "frame": obs["frame"],
            "gap": round(gap, 3),
            "lead": round(me["hp"] - enemy["hp"], 1),
            "drive": round(drive, 3),
            "closing": round(closing, 3),
            "measured": round(measured, 4) if measured is not None else None,
            "fire": bool(action.get("fire", False)),
            "reload": round(me["reload"], 2),
        })
        self.prev = (me["x"], me["y"])
        return action


BUCKETS = [
    ("behind", lambda l: l < 0),
    ("even_to_plus9", lambda l: 0 <= l < 10),
    ("plus10_to_19", lambda l: 10 <= l < 20),
    ("plus20_to_39", lambda l: 20 <= l < 40),
    ("plus40_up", lambda l: l >= 40),
]


def summarise(rows):
    # Restrict to combat range so the numbers are about the dogfight, not travel.
    combat = [r for r in rows if r["gap"] <= 6.0]
    out = []
    for name, pred in BUCKETS:
        cell = [r for r in combat if pred(r["lead"])]
        if not cell:
            out.append({"bucket": name, "frames": 0})
            continue
        fires = sum(1 for r in cell if r["fire"])
        ready = [r for r in cell if r["reload"] <= 0.1]
        ready_fires = sum(1 for r in ready if r["fire"])
        out.append({
            "bucket": name,
            "frames": len(cell),
            "share": round(len(cell) / len(combat), 4),
            "mean_gap": round(sum(r["gap"] for r in cell) / len(cell), 3),
            "mean_drive": round(sum(r["drive"] for r in cell) / len(cell), 3),
            "mean_closing": round(sum(r["closing"] for r in cell) / len(cell), 3),
            "closing_share": round(sum(1 for r in cell if r["closing"] > 0.1) / len(cell), 3),
            "opening_share": round(sum(1 for r in cell if r["closing"] < -0.1) / len(cell), 3),
            "fire_share": round(fires / len(cell), 4),
            "ready_fire_share": round(ready_fires / len(ready), 4) if ready else None,
        })
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bot")
    parser.add_argument("opponent")
    parser.add_argument("--maps", type=int, default=16)
    parser.add_argument("--seed", type=int, default=20270001)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.bot).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())

    rows = []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = BehaviourBot()
            foe = NativeBotV1()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            rows.extend(me.rows)

    report = summarise(rows)
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    header = f"{'bucket':<16}{'frames':>7}{'share':>8}{'gap':>7}{'drive':>7}{'close%':>8}{'open%':>7}{'fire%':>8}{'rdy_fire%':>10}"
    print(header)
    for r in report:
        if not r["frames"]:
            print(f"{r['bucket']:<16}{0:>7}")
            continue
        print(f"{r['bucket']:<16}{r['frames']:>7}{r['share']:>8.3f}{r['mean_gap']:>7.2f}"
              f"{r['mean_drive']:>7.2f}{r['closing_share']:>8.3f}{r['opening_share']:>7.3f}"
              f"{r['fire_share']:>8.3f}{(r['ready_fire_share'] or 0):>10.3f}")


if __name__ == "__main__":
    main()