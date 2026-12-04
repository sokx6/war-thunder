"""Measure what actually happens at point-blank range.

The contact-press idea rests on one claim: inside reach = MUZZLE + 6*SHELL_STEP +
HIT_RADIUS (~2.12 cells) a shot covers every position the opponent can occupy, so
the exchange becomes deterministic and favours whoever needs fewer hits.

This script does not measure win rate (40 games of noise, see VERSIONS.md). It
measures the exchange itself:

  contact_frames   frames where both hulls are inside 1.25 cells
  our_ready%       share of those frames where our gun was loaded
  we_fired%        share where we actually released
  their_ready%     share where THEIR gun was loaded
  we_pressed%      share where our throttle was positive
  we_backed%       share where our throttle was negative

then the identical breakdown for the 1.25-2.2 cell band, which is where
contactPress is supposed to hand over to finishContactShot.

Usage:
  python scripts/diag-contact.py <exe> --maps 8 --seed 20270001
"""
import argparse
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play

if "LOCAL_EVAL_BIN" in os.environ:
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = os.environ["LOCAL_EVAL_BIN"]

BANDS = (("contact", 0.0, 1.25), ("near", 1.25, 2.2), ("mid", 2.2, 3.5))


class Tracker(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.reset()

    def reset(self):
        self.stats = {name: {"frames": 0, "our_ready": 0, "we_fired": 0,
                             "their_ready": 0, "we_pressed": 0, "we_backed": 0}
                      for name, _, _ in BANDS}
        self.lead = 0
        self.enemy_shot_frame = -999
        # Episode tracking: a "contact episode" is an unbroken run of frames with
        # gap < 1.25. Its mean length is the metric for "pursuit" versus
        # "touch and run away": a hull that dives in and backs off produces many
        # short episodes, a hull that pins the opponent produces few long ones.
        self.in_contact = False
        self.run = 0
        self.episodes = []
        self.pressed_in_contact = 0
        self.backed_in_contact = 0

    def on_match_start(self, info):
        super().on_match_start(info)
        self.reset()

    def decide(self, obs):
        action = super().decide(obs)
        me, en = obs["self"], obs["enemy"]
        gap = math.hypot(me["x"] - en["x"], me["y"] - en["y"])
        self.lead = me["hp"] - en["hp"]
        # The opponent's reload is private. Reconstruct it from the last frame it
        # could have fired: a fresh shell appears one muzzle+substep ahead of the
        # hull. Anything within 14 frames means their gun is not ready yet.
        for shell in obs.get("incoming", []):
            dx = shell["x"] - en["x"]
            dy = shell["y"] - en["y"]
            dist = math.hypot(dx, dy)
            if dx * shell["dx"] + dy * shell["dy"] > 0 and 0.55 < dist < 0.80:
                self.enemy_shot_frame = obs["frame"]
                break
        their_ready = obs["frame"] - self.enemy_shot_frame >= 14
        # Contact episodes: length of unbroken runs with gap < 1.25 cells.
        now_contact = gap < 1.25
        if now_contact:
            self.run += 1
            if action["forward"] > 0.05:
                self.pressed_in_contact += 1
            if action["forward"] < -0.05:
                self.backed_in_contact += 1
        else:
            if self.in_contact and self.run:
                self.episodes.append(self.run)
            self.run = 0
        self.in_contact = now_contact
        for name, low, high in BANDS:
            if not (low <= gap < high):
                continue
            row = self.stats[name]
            row["frames"] += 1
            if me["reload"] <= 0.1:
                row["our_ready"] += 1
            if action["fire"]:
                row["we_fired"] += 1
            if their_ready:
                row["their_ready"] += 1
            if action["forward"] > 0.05:
                row["we_pressed"] += 1
            if action["forward"] < -0.05:
                row["we_backed"] += 1
            break
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--maps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20270001)
    parser.add_argument("--output")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())

    total = {name: {k: 0 for k in ("frames", "our_ready", "we_fired",
                                   "their_ready", "we_pressed", "we_backed")}
             for name, _, _ in BANDS}
    episodes = []
    pressed = backed = 0
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me, foe = Tracker(), Tracker()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            for name, _, _ in BANDS:
                for k, v in me.stats[name].items():
                    total[name][k] += v
            episodes += me.episodes
            if me.run:
                episodes.append(me.run)
            pressed += me.pressed_in_contact
            backed += me.backed_in_contact

    lines = []
    for name, low, high in BANDS:
        row = total[name]
        frames = max(1, row["frames"])
        lines.append(
            f"{name:8s} [{low:4.2f},{high:4.2f}) frames={row['frames']:5d} "
            f"our_ready={100.0*row['our_ready']/frames:5.1f}% "
            f"we_fired={100.0*row['we_fired']/frames:5.1f}% "
            f"their_ready={100.0*row['their_ready']/frames:5.1f}% "
            f"we_pressed={100.0*row['we_pressed']/frames:5.1f}% "
            f"we_backed={100.0*row['we_backed']/frames:5.1f}%")
    # Contact-episode summary: this is the "pursuit" metric. Mean episode length
    # separates "pins the opponent" (few, long) from "dives in and retreats"
    # (many, short), which the per-frame ratios above cannot distinguish.
    long_runs = [e for e in episodes if e >= 10]
    lines.append("")
    lines.append(f"contact episodes={len(episodes)} "
                 f"mean_len={sum(episodes)/max(1,len(episodes)):.1f} "
                 f"max_len={max(episodes) if episodes else 0} "
                 f">=10 frames={len(long_runs)} "
                 f"frames_in_long={sum(long_runs)}")
    total_contact = pressed + backed
    lines.append(f"inside contact: pressed={pressed} backed={backed} "
                 f"({100.0*pressed/max(1,total_contact):.1f}% pressed)")
    text = "\n".join(lines)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()