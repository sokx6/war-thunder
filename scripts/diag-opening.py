"""Dump opening frames of a native bot so opening heuristics can be checked.

Diagnostic helper only. It prints the quantities the opening branches depend on
(distance, visible line, reload, chosen action) so we can tell whether a given
opening tweak is actually reachable, instead of guessing from win counts.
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


class DiagBot(NativeBotV2):
    def __init__(self, frames):
        super().__init__()
        self.limit = frames
        self.rows = []
        self.first_shot = None
        self.prev_reload = None
        self.prev_enemy_hp = None
        self.first_shot_gap = None
        self.first_shot_hit = None
        self.first_shot_frame = None

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self.rows = []
        self.first_shot = None
        self.prev_reload = None
        self.prev_enemy_hp = None
        self.first_shot_gap = None
        self.first_shot_hit = None
        self.first_shot_frame = None
        super().on_match_start(info)

    def decide(self, obs):
        me, enemy = obs["self"], obs["enemy"]
        distance = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])
        # A newly started reload means the previous frame's action was fired.
        if self.first_shot_frame is None and self.prev_reload is not None and self.prev_reload <= .1 and me["reload"] >= 1.4:
            self.first_shot_frame = obs["frame"]
            self.first_shot_gap = distance
        if (self.first_shot_frame is not None and self.first_shot_hit is None
                and self.prev_enemy_hp is not None and self.prev_enemy_hp - enemy["hp"] > 5):
            self.first_shot_hit = True
        # Give the shell ample time to arrive before declaring the shot a miss.
        if (self.first_shot_frame is not None and self.first_shot_hit is None
                and obs["frame"] > self.first_shot_frame + 25):
            self.first_shot_hit = False
        action = super().decide(obs)
        visible = distance <= 10 and clear_shot(self.terrain, me["x"], me["y"], enemy["x"], enemy["y"])
        if self.first_shot is None and self.prev_reload is not None and self.prev_reload <= .1 and me["reload"] >= 1.4:
            self.first_shot = obs["frame"]
        if obs["frame"] < self.limit:
            self.rows.append({
                "frame": obs["frame"],
                "gap": round(distance, 2),
                "visible": bool(visible),
                "reload": round(me["reload"], 2),
                "forward": round(float(action.get("forward", 0)), 2),
                "turn": round(float(action.get("turn", 0)), 2),
                "fire": bool(action.get("fire", False)),
            })
        self.prev_reload = me["reload"]
        self.prev_enemy_hp = enemy["hp"]
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--maps", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20263801)
    parser.add_argument("--frames", type=int, default=40)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.candidate).resolve())

    report = []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = DiagBot(args.frames)
            foe = NativeBotV1()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            first_visible = next((r["frame"] for r in me.rows if r["visible"]), None)
            report.append({
                "seed": seed,
                "side": side,
                "first_shot_frame": me.first_shot,
                "first_shot_gap": me.first_shot_gap,
                "first_shot_hit": me.first_shot_hit,
                "first_visible_frame": first_visible,
                "first_fire_frame": next((r["frame"] for r in me.rows if r["fire"]), None),
                "rows": me.rows,
            })
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    for entry in report:
        print(json.dumps({k: v for k, v in entry.items() if k != "rows"}))


if __name__ == "__main__":
    main()