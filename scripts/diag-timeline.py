"""Extract per-game HP-exchange timelines to see what happens after a lead.

The aggregated reports only say a lead was lost, not whether it was lost one
frame later or forty. A single hit is 10 HP and reload is 15 frames, so the
duration of the lead tells us whether the equalising hit was a genuine counter
attack or just the two hulls trading shells at point blank range.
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


class TimelineBot(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.timeline = []

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self.timeline = []
        super().on_match_start(info)

    def decide(self, obs):
        action = super().decide(obs)
        me, enemy = obs["self"], obs["enemy"]
        self.timeline.append({
            "frame": obs["frame"],
            "self_hp": me["hp"],
            "enemy_hp": enemy["hp"],
            "gap": round(math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"]), 2),
            "reload": round(me["reload"], 2),
        })
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--maps", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20263801)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.candidate).resolve())

    report = []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = TimelineBot()
            foe = NativeBotV1()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)

            rows = me.timeline
            # Find the first frame where we hold a lead, then measure how long
            # it survives and at what range the equalising hit happened.
            first_lead = next((r for r in rows if r["self_hp"] > r["enemy_hp"]), None)
            equalized = None
            if first_lead is not None:
                equalized = next((r for r in rows
                                  if r["frame"] > first_lead["frame"]
                                  and r["self_hp"] <= r["enemy_hp"]), None)
            report.append({
                "seed": seed,
                "side": side,
                "first_lead": first_lead,
                "equalized": equalized,
                "lead_frames": (equalized["frame"] - first_lead["frame"]) if equalized and first_lead else None,
                "trades": [r for r in rows
                           if any(abs(r["self_hp"] - t) < 1e-6 for t in (10, 20, 30, 40, 50, 60, 70, 80, 90))],
            })
            print(json.dumps({k: v for k, v in report[-1].items() if k != "trades"}))
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()