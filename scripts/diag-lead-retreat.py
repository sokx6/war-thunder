"""Dump per-frame state for frames where we hold a big lead, to find which
branch produces a negative throttle.

count-action-diff showed the planAction `preferred` branch is never reached, so
the retreat must come from elsewhere. This prints the observable state at those
frames so the responsible layer can be identified instead of guessed.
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
from seedcup.game.bots import clear_shot, wall_grid


class DumpBot(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.prev = None
        self.rows = []

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self.rows = []
        self.prev = None
        super().on_match_start(info)

    def decide(self, obs):
        me, enemy = obs["self"], obs["enemy"]
        gap = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])
        action = super().decide(obs)
        lead = me["hp"] - enemy["hp"]
        if lead >= 20 and gap <= 5.0:
            heading = math.radians(me["heading"])
            fwd = (math.cos(heading), -math.sin(heading))
            to_e = ((enemy["x"] - me["x"]) / gap, (enemy["y"] - me["y"]) / gap)
            self.rows.append({
                "frame": obs["frame"],
                "lead": round(lead, 1),
                "gap": round(gap, 2),
                "drive": round(float(action.get("forward", 0)), 3),
                "turn": round(float(action.get("turn", 0)), 3),
                "fire": bool(action.get("fire", False)),
                "reload": round(me["reload"], 2),
                "closing": round(float(action.get("forward", 0)) * (fwd[0] * to_e[0] + fwd[1] * to_e[1]), 3),
                "visible": bool(clear_shot(self.terrain, me["x"], me["y"], enemy["x"], enemy["y"])),
                "enemy_head_to_us": round(abs((math.degrees(math.atan2(me["y"] - enemy["y"], me["x"] - enemy["x"]))
                                               - enemy["heading"] + 180) % 360 - 180), 1),
            })
        self.prev = (me["x"], me["y"])
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bot")
    parser.add_argument("opponent")
    parser.add_argument("--maps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20270001)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.bot).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())

    rows = []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = DumpBot()
            foe = NativeBotV1()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            rows.extend(me.rows)

    Path(args.output).write_text(json.dumps(rows, indent=1), encoding="utf-8")

    backwards = [r for r in rows if r["closing"] < -0.1]
    print(f"total lead>=20 & gap<=5 frames: {len(rows)}")
    print(f"  of which closing<0 (backing off): {len(backwards)}  "
          f"({100.0*len(backwards)/max(1,len(rows)):.1f}%)")
    if backwards:
        print("  backwards: visible=%.0f%%, mean gap %.2f, mean reload %.2f, fire %.0f%%" % (
            100.0 * sum(1 for r in backwards if r["visible"]) / len(backwards),
            sum(r["gap"] for r in backwards) / len(backwards),
            sum(r["reload"] for r in backwards) / len(backwards),
            100.0 * sum(1 for r in backwards if r["fire"]) / len(backwards)))
        print("  backwards drive histogram:", end=" ")
        hist = {}
        for r in backwards:
            key = round(r["drive"], 1)
            hist[key] = hist.get(key, 0) + 1
        print(json.dumps({str(k): v for k, v in sorted(hist.items())}))
        print("  backwards reload histogram:", end=" ")
        hist = {}
        for r in backwards:
            key = round(r["reload"], 1)
            hist[key] = hist.get(key, 0) + 1
        print(json.dumps({str(k): v for k, v in sorted(hist.items())}))


if __name__ == "__main__":
    main()