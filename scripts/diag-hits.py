"""Measure hit rate as a function of firing distance and enemy reload state.

The decisive opening question for this project is where hits actually come from.
Every game both sides fire roughly 33 shells and land about 9, so ~73% of shots
miss. If misses cluster at long range, the fix is firing discipline or closing
first; if they cluster at close range, the fix is aim. This script separates the
two by attributing each of our shots to the distance it was fired from.

A shot is detected from the reload transition (<=0.1 -> >=1.4), which the SDK
exposes directly. The outcome is attributed by watching for an enemy HP drop
within the shell's flight time plus a short slack window.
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

SHELL_SPEED = 1.2
MUZZLE = 0.5


class OurRecorder(NativeBotV2):
    """Wraps the candidate binary (SEEDCUP_NATIVE_BIN_V2)."""

    def __init__(self):
        super().__init__()
        self._reset()
        self.shots = []

    def _reset(self):
        self.shots = []
        self.prev_reload = None
        self.prev_enemy_hp = None
        self.prev_self_hp = None
        self.prev_enemy_gap = None
        self.open_shots = []
        self.enemy_shot_frame = None

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self._reset()
        super().on_match_start(info)

    def _record(self, obs):
        me, enemy = obs["self"], obs["enemy"]
        gap = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])
        frame = obs["frame"]

        # Our own shot: reload restarted, so the previous frame's action fired.
        if self.prev_reload is not None and self.prev_reload <= .1 and me["reload"] >= 1.4:
            flight = (gap - MUZZLE) / SHELL_SPEED
            # Asymmetry inputs: can the opponent answer this shot at all?
            bearing_to_us = math.degrees(math.atan2(me["y"] - enemy["y"], me["x"] - enemy["x"]))
            barrel_error = abs((bearing_to_us - enemy["heading"] + 180) % 360 - 180)
            will_hit_soon = max(0, int(math.ceil((gap - MUZZLE) / SHELL_SPEED)) - 1)
            will_hit_soon = max(0, int(math.ceil((gap - MUZZLE) / SHELL_SPEED)) - 1)
            # The protocol does not expose the opponent's reload, so infer it
            # from the last time we observed it firing a new shell.
            last_seen = getattr(self, "enemy_shot_frame", None)
            enemy_reload_est = None
            if last_seen is not None:
                enemy_reload_est = max(0.0, 1.5 - (frame - last_seen) / 10.0)
            self.open_shots.append({
                "frame": frame,
                "gap": round(gap, 3),
                "flight": round(flight, 2),
                "expire": frame + int(math.ceil(flight)) + 4,
                "enemy_reload_at_impact": (round(max(0.0, enemy_reload_est - will_hit_soon / 10.0), 2)
                                           if enemy_reload_est is not None else None),
                "barrel_error": round(barrel_error, 1),
                "hit": None,
            })
            self.shots.append(self.open_shots[-1])

        # Attribute any enemy HP drop to the oldest outstanding shot.
        if (self.prev_enemy_hp is not None and self.prev_enemy_hp - enemy["hp"] > 5
                and self.open_shots):
            for shot in self.open_shots:
                if shot["hit"] is None:
                    shot["hit"] = True
                    shot["hit_at"] = frame
                    shot["hit_delta_gap"] = round(gap, 3)
                    break

        # Expire shots whose shell must already have flown past.
        still_open = []
        for shot in self.open_shots:
            if shot["hit"] is None and frame > shot["expire"]:
                shot["hit"] = False
            if shot["hit"] is None:
                still_open.append(shot)
        self.open_shots = still_open

        # Track when the opponent last fired a fresh shell (its reload is private).
        for shell in obs["shells"]:
            if shell.get("mine"):
                continue
            dx, dy = shell["dx"], shell["dy"]
            from_foe = math.hypot(shell["x"] - enemy["x"], shell["y"] - enemy["y"])
            if abs(from_foe - (MUZZLE + 0.2 * 6)) < 0.06:
                self.enemy_shot_frame = frame

        self.prev_reload = me["reload"]
        self.prev_enemy_hp = enemy["hp"]
        self.prev_self_hp = me["hp"]
        self.prev_enemy_gap = gap

    def decide(self, obs):
        action = super().decide(obs)
        self._record(obs)
        return action


class OpponentRecorder(NativeBotV1):
    """Wraps the opponent binary (SEEDCUP_NATIVE_BIN_V1)."""

    def __init__(self):
        super().__init__()
        self.shots = []
        self.prev_reload = None
        self.prev_enemy_hp = None
        self.prev_self_hp = None
        self.prev_enemy_gap = None
        self.open_shots = []

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        self.shots = []
        self.prev_reload = None
        self.prev_enemy_hp = None
        self.prev_self_hp = None
        self.prev_enemy_gap = None
        self.open_shots = []
        self.enemy_shot_frame = None
        super().on_match_start(info)

    def decide(self, obs):
        action = super().decide(obs)
        OurRecorder._record(self, obs)
        return action


def summarise(shots):
    buckets = [(0, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 8), (8, 12), (12, 40)]
    table = []
    for low, high in buckets:
        cell = [s for s in shots if low <= s["gap"] < high and s["hit"] is not None]
        hits = sum(1 for s in cell if s["hit"])
        table.append({
            "range": f"{low}-{high}",
            "shots": len(cell),
            "hits": hits,
            "hit_rate": round(hits / len(cell), 3) if cell else None,
        })
    resolved = [s for s in shots if s["hit"] is not None]
    hits = sum(1 for s in resolved if s["hit"])

    def split(predicate, name):
        cell = [s for s in resolved if predicate(s)]
        if not cell:
            return {"bucket": name, "shots": 0, "hit_rate": None}
        got = sum(1 for s in cell if s["hit"])
        return {"bucket": name, "shots": len(cell), "hits": got,
                "hit_rate": round(got / len(cell), 3)}

    usable = [s for s in resolved if s["enemy_reload_at_impact"] is not None]
    # Cross-tab to remove the distance confound: is the reload split real, or an
    # artefact of firing while reloading correlating with firing from closer?
    cross = []
    for low, high in [(0, 2), (2, 3), (3, 4), (4, 40)]:
        row = {"range": f"{low}-{high}"}
        for label, predicate in (("reloading", lambda s: s["enemy_reload_at_impact"] > 0.4),
                                 ("loaded", lambda s: s["enemy_reload_at_impact"] <= 0.4)):
            cell = [s for s in usable
                    if low <= s["gap"] < high and predicate(s)]
            got = sum(1 for s in cell if s["hit"])
            row[label] = {"shots": len(cell),
                          "hit_rate": round(got / len(cell), 3) if cell else None}
        cross.append(row)

    return {
        "total_shots": len(resolved),
        "total_hits": hits,
        "hit_rate": round(hits / len(resolved), 3) if resolved else None,
        "by_range": table,
        "mean_gap": round(sum(s["gap"] for s in resolved) / len(resolved), 3) if resolved else None,
        "hit_mean_gap": round(sum(s["gap"] for s in resolved if s["hit"]) / hits, 3) if hits else None,
        "miss_mean_gap": round(sum(s["gap"] for s in resolved if not s["hit"]) /
                               max(1, len(resolved) - hits), 3) if resolved else None,
        "reload_inferrable": len(usable),
        "by_enemy_loaded_at_impact": [
            split(lambda s: s.get("enemy_reload_at_impact", 1) is not None
                  and s["enemy_reload_at_impact"] > 0.4, "enemy_still_reloading"),
            split(lambda s: s.get("enemy_reload_at_impact", 1) is not None
                  and s["enemy_reload_at_impact"] <= 0.4, "enemy_loaded"),
        ],
        "by_barrel_error": [
            split(lambda s: s["barrel_error"] < 45, "barrel_within_45deg"),
            split(lambda s: s["barrel_error"] >= 45, "barrel_beyond_45deg"),
        ],
        "range_x_reload": cross,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("opponent")
    parser.add_argument("--maps", type=int, default=6)
    parser.add_argument("--seed", type=int, default=20263801)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())

    all_ours, all_theirs = [], []
    for index in range(args.maps):
        seed = args.seed + index
        for side in (0, 1):
            me = OurRecorder()
            foe = OpponentRecorder()
            bots = [me, foe] if side == 0 else [foe, me]
            play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            all_ours.extend(me.shots)
            all_theirs.extend(foe.shots)

    report = {"candidate": summarise(all_ours), "opponent": summarise(all_theirs)}
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk not in ("by_range", "range_x_reload")}
                      for k, v in report.items()}, indent=1))
    for side in ("candidate", "opponent"):
        print(f"by_range ({side}):")
        for row in report[side]["by_range"]:
            print("  ", json.dumps(row))


if __name__ == "__main__":
    main()