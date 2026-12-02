"""Measure whether our lateral motion correlates with being hit.

The "orbit presses worse than charging" result raised a concrete question: does
sideways movement in a dogfight actually make us easier to hit? This script
measures it directly instead of inferring it from win rates.

For every shell the opponent fires, we record our own motion state at that
instant and whether the shell connected. Because the opponent aims with a lead
estimate, a target moving laterally should be *harder* to hit in principle; the
observation that orbiting lost could also be explained by the extra exposure
from closing the distance at the same time. Separating the two requires looking
at lateral speed at a fixed distance band.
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

MUZZLE = 0.5
SHELL_SPEED = 1.2


class Tracker(NativeBotV2):
    """Records incoming shells together with our own motion at launch time."""

    def __init__(self):
        super().__init__()
        self._reset()

    def _reset(self):
        self.shots = []
        self.open_shells_all = []
        self.open_shells = []
        self.prev_me = None
        self.prev_self_hp = None
        self.prev_shell_count = None

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self._reset()
        super().on_match_start(info)

    def decide(self, obs):
        action = super().decide(obs)
        me, enemy = obs["self"], obs["enemy"]
        frame = obs["frame"]
        gap = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])

        # Our velocity, and how much of it is sideways relative to the enemy line.
        velocity = (0.0, 0.0)
        if self.prev_me is not None:
            velocity = (me["x"] - self.prev_me[0], me["y"] - self.prev_me[1])
        line_x, line_y = enemy["x"] - me["x"], enemy["y"] - me["y"]
        if gap > 1e-6:
            ax, ay = line_x / gap, line_y / gap
        else:
            ax, ay = 1.0, 0.0
        lateral = abs(velocity[0] * -ay + velocity[1] * ax)
        radial = velocity[0] * ax + velocity[1] * ay

        hostile = [s for s in obs["shells"] if not s.get("mine")]
        # A shell appears in the same snapshot that the opponent fires it, so a
        # rise in the hostile count marks a launch. The muzzle point is offset by
        # RADIUS + MUZZLE_EXTENSION and the heading has spread applied, so
        # geometric matching is unreliable; counting is robust.
        if self.prev_shell_count is not None and len(hostile) > self.prev_shell_count:
            for _ in range(len(hostile) - self.prev_shell_count):
                flight = max(1, int(math.ceil((gap - MUZZLE) / SHELL_SPEED)))
                self.open_shells.append({
                    "frame": frame,
                    "gap": round(gap, 3),
                    "lateral": round(lateral, 3),
                    "radial": round(radial, 3),
                    "speed": round(math.hypot(*velocity), 3),
                    "heading_error": round(abs((math.degrees(math.atan2(me["y"] - enemy["y"],
                                                                        me["x"] - enemy["x"]))
                                                - enemy["heading"] + 180) % 360 - 180), 1),
                    "expire": frame + flight + 5,
                    "hit": None,
                })
                self.open_shells_all.append(self.open_shells[-1])
        self.prev_shell_count = len(hostile)

        if (self.prev_self_hp is not None and self.prev_self_hp - me["hp"] > 5
                and self.open_shells):
            for shot in self.open_shells:
                if shot["hit"] is None:
                    shot["hit"] = True
                    break

        remaining = []
        for shot in self.open_shells:
            if shot["hit"] is None and frame > shot["expire"]:
                shot["hit"] = False
            if shot["hit"] is None:
                remaining.append(shot)
        self.open_shells = remaining

        self.prev_me = (me["x"], me["y"])
        self.prev_self_hp = me["hp"]
        return action


def bucketise(shots):
    resolved = [s for s in shots if s["hit"] is not None]
    # Lateral speed in cells/frame; 0.25 is a full-speed move.
    bands = [(0.0, 0.05), (0.05, 0.12), (0.12, 0.19), (0.19, 0.30)]
    out = []
    for low, high in bands:
        cell = [s for s in resolved if low <= s["lateral"] < high]
        hits = sum(1 for s in cell if s["hit"])
        out.append({"lateral": f"{low}-{high}", "shells": len(cell),
                    "hits": hits,
                    "hit_rate": round(hits / len(cell), 3) if cell else None})
    # Cross with distance so we are not just measuring "closer = easier to hit".
    cross = []
    for gap_low, gap_high in [(0.0, 2.0), (2.0, 3.0), (3.0, 4.5), (4.5, 40.0)]:
        row = {"gap": f"{gap_low}-{gap_high}"}
        for label, lo, hi in (("still", 0.0, 0.05), ("moving", 0.05, 1.0)):
            cell = [s for s in resolved
                    if gap_low <= s["gap"] < gap_high and lo <= s["lateral"] < hi]
            hits = sum(1 for s in cell if s["hit"])
            row[label] = {"shells": len(cell),
                          "hit_rate": round(hits / len(cell), 3) if cell else None}
        cross.append(row)
    total_hits = sum(1 for s in resolved if s["hit"])
    return {
        "shells": len(resolved), "hits": total_hits,
        "hit_rate": round(total_hits / len(resolved), 3) if resolved else None,
        "by_lateral_speed": out,
        "gap_x_lateral": cross,
        "mean_lateral_when_hit": (round(sum(s["lateral"] for s in resolved if s["hit"]) / total_hits, 3)
                                  if total_hits else None),
        "mean_lateral_when_missed": (round(sum(s["lateral"] for s in resolved if not s["hit"]) /
                                           max(1, len(resolved) - total_hits), 3) if resolved else None),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bot")
    parser.add_argument("opponent")
    parser.add_argument("--maps", type=int, default=12)
    parser.add_argument("--seed", type=int, default=20263801)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.bot).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())

    incoming = []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = Tracker()

            class Foe(NativeBotV1):
                pass

            foe = Foe()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            incoming.extend(me.open_shells_all)

    report = bucketise(incoming)
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items()
                      if k not in ("by_lateral_speed", "gap_x_lateral")}, indent=1))
    print("by_lateral_speed:")
    for row in report["by_lateral_speed"]:
        print("  ", json.dumps(row))
    print("gap_x_lateral:")
    for row in report["gap_x_lateral"]:
        print("  ", json.dumps(row))


if __name__ == "__main__":
    main()