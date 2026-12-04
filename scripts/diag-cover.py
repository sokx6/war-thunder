"""Count, per frame, whether the LOCAL EVAL bot is currently behind and whether
any reachable cell is hidden from the opponent.

This separates "the retreat logic is wrong" from "cover does not exist where the
fight happens", which is the same trap PVP_DISENGAGE fell into (the retreat
target was unreachable, so the layer measured inert).

Usage:
  python scripts/diag-cover.py <exe> --maps 8 --seed 20270001
"""
import argparse
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_bot import NativeBotV2
from seedcup.game.maps import generate_map, W, H
from seedcup.game.runner import play
from seedcup.game.bots import clear_shot, wall_grid


class Tracker(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.terrain = None
        self.behind_frames = 0
        self.behind_visible = 0
        self.behind_has_cover = 0
        self.behind_has_cover8 = 0
        self.hidden_frames = 0
        self.frames = 0

    def on_match_start(self, info):
        super().on_match_start(info)
        self.terrain = wall_grid(info)

    def _hidden(self, x, y, ex, ey):
        """True when (x,y) is outside the opponent's line of fire."""
        for dx, dy in ((0, 0), (.3, .3), (-.3, .3), (.3, -.3), (-.3, -.3)):
            if clear_shot(self.terrain, ex, ey, x + dx, y + dy):
                return False
        return True

    def decide(self, obs):
        action = super().decide(obs)
        me, en = obs["self"], obs["enemy"]
        self.frames += 1
        deficit = math.ceil(en["hp"] / 10) - math.ceil(me["hp"] / 10)
        visible = clear_shot(self.terrain, en["x"], en["y"], me["x"], me["y"])
        if not visible:
            self.hidden_frames += 1
        if deficit < 1 or not visible:
            return action
        self.behind_frames += 1
        # Look for any nearby cell the opponent cannot shoot into, at two radii.
        found = False
        found8 = False
        mx, my = int(me["x"]), int(me["y"])
        for dx in range(-8, 9):
            for dy in range(-8, 9):
                cx, cy = mx + dx, my + dy
                if not (0 <= cx < W and 0 <= cy < H):
                    continue
                # wall_grid encodes 1 = open, 2 = wall.
                if self.terrain[cy * W + cx] == 2:
                    continue
                dist = math.hypot(cx + .5 - me["x"], cy + .5 - me["y"])
                if dist < 1.2:
                    continue
                if self._hidden(cx + .5, cy + .5, en["x"], en["y"]):
                    found8 = True
                    if dist <= 4.5:
                        found = True
                        break
            if found:
                break
        if found:
            self.behind_has_cover += 1
        if found8:
            self.behind_has_cover8 += 1
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--maps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20270001)
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())

    frames = behind = behind_cover = behind_cover8 = hidden = 0
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me, foe = Tracker(), Tracker()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            frames += me.frames
            behind += me.behind_frames
            behind_cover += me.behind_has_cover
            behind_cover8 += me.behind_has_cover8
            hidden += me.hidden_frames

    print(f"frames={frames}")
    print(f"hidden_from_opponent={hidden} ({100.0*hidden/max(1,frames):.2f}%)")
    print(f"behind_and_visible={behind} ({100.0*behind/max(1,frames):.2f}%)")
    print(f"  ...hidden cell within 4.5 cells: {behind_cover} "
          f"({100.0*behind_cover/max(1,behind):.2f}%)")
    print(f"  ...hidden cell within 8.5 cells: {behind_cover8} "
          f"({100.0*behind_cover8/max(1,behind):.2f}%)")


if __name__ == "__main__":
    main()