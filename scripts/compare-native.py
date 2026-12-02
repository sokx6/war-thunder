"""Compare native bots on paired maps and save scores and combat statistics."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play
from seedcup.game.bots import clear_shot, wall_grid


class TrackedCandidate(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.previous_hp = None
        self.previous_enemy_hp = None
        self.previous_reload = None
        self.previous_visible = False
        self.ready_wait = self.visible_wait = 0
        self.decision_seconds = 0.0
        self.max_decision_seconds = 0.0
        self.observed = {"first_lead10_frame": None, "lead_equalized_frame": None,
                         "max_lead": 0, "large_hp_drops_after_lead": 0,
                         "close_hp_drops_after_lead": 0, "ready_without_fire_frames": 0,
                         "first_hit_by": None, "confirmed_shots": 0,
                         "first_behind_frame": None, "recovered_after_behind": False,
                         "ready_wait_frames_before_shots": 0,
                         "visible_ready_wait_frames_before_shots": 0,
                         "reachable_visible_ready_no_fire_frames": 0}

    def on_match_start(self, info):
        self.terrain = wall_grid(info)
        super().on_match_start(info)

    def decide(self, obs):
        start = time.perf_counter()
        action = super().decide(obs)
        action = self.policy_action(obs, action)
        elapsed = time.perf_counter()-start
        self.decision_seconds += elapsed
        self.max_decision_seconds = max(self.max_decision_seconds, elapsed)
        me, enemy = obs["self"], obs["enemy"]
        lead = me["hp"]-enemy["hp"]
        distance = math.hypot(me["x"]-enemy["x"], me["y"]-enemy["y"])
        data = self.observed
        if lead < 0 and data["first_behind_frame"] is None:
            data["first_behind_frame"] = obs["frame"]
        if data["first_behind_frame"] is not None and lead >= 0:
            data["recovered_after_behind"] = True
        visible = distance <= 10 and clear_shot(self.terrain, me["x"], me["y"], enemy["x"], enemy["y"])
        if me["reload"] > .1:
            if self.previous_reload is not None and self.previous_reload <= .1 and me["reload"] >= 1.4:
                data["confirmed_shots"] += 1
                data["ready_wait_frames_before_shots"] += max(0, self.ready_wait-1)
                data["visible_ready_wait_frames_before_shots"] += max(0, self.visible_wait-int(self.previous_visible))
            self.ready_wait = self.visible_wait = 0
        else:
            self.ready_wait += 1
            self.visible_wait += int(visible)
            if visible and distance > .42 and not action["fire"]:
                aim = math.degrees(math.atan2(enemy["y"]-me["y"], enemy["x"]-me["x"]))
                error = abs((aim-me["heading"]+180) % 360-180)
                # This is a geometric opportunity proxy, not a guaranteed hit
                # or proof that dodging caused the shot to be withheld.
                data["reachable_visible_ready_no_fire_frames"] += int(error <= 18+math.degrees(math.asin(.42/distance)))
        self.previous_reload = me["reload"]
        self.previous_visible = visible
        if self.previous_hp is not None and data["first_hit_by"] is None:
            hurt=self.previous_hp-me["hp"]>5
            hit=self.previous_enemy_hp-enemy["hp"]>5
            if hurt or hit:
                data["first_hit_by"]="simultaneous" if hurt and hit else "opponent" if hurt else "candidate"
        data["max_lead"] = max(data["max_lead"], lead)
        if lead >= 10 and data["first_lead10_frame"] is None:
            data["first_lead10_frame"] = obs["frame"]
            data["distance_at_first_lead"] = distance
        if data["first_lead10_frame"] is not None:
            if lead <= 0 and data["lead_equalized_frame"] is None:
                data["lead_equalized_frame"] = obs["frame"]
            if self.previous_hp is not None and self.previous_hp-me["hp"] > 5:
                data["large_hp_drops_after_lead"] += 1
                data["close_hp_drops_after_lead"] += int(distance < 3)
        if me["reload"] <= .1 and not action["fire"]:
            data["ready_without_fire_frames"] += 1
        self.previous_hp = me["hp"]
        self.previous_enemy_hp = enemy["hp"]
        return action

    def policy_action(self, obs, action):
        return action


class TrackedOpponent(TrackedCandidate):
    binary_env = "SEEDCUP_NATIVE_BIN_V1"

    def __init__(self, style="native"):
        super().__init__()
        self.style = style
        self.last_enemy = None

    def policy_action(self, obs, action):
        me, en = obs["self"], obs["enemy"]
        previous = self.last_enemy
        self.last_enemy = (en["x"], en["y"])
        if self.style == "native":
            return action
        distance = math.hypot(me["x"]-en["x"], me["y"]-en["y"])
        sees = clear_shot(self.terrain, me["x"], me["y"], en["x"], en["y"])
        if self.style == "cover-healer":
            if not sees and me["hp"] < 99.8 and distance > 2.5 and me["in_zone"]:
                return {"forward": 0., "turn": 0., "fire": False}
            return action
        if sees:
            vx, vy = (en["x"]-previous[0], en["y"]-previous[1]) if previous else (0., 0.)
            flight = max(1., min(8., (distance-.5)/1.2))
            x, y = en["x"]+.65*flight*vx, en["y"]+.65*flight*vy
            bearing = math.degrees(math.atan2(y-me["y"], x-me["x"]))
            diff = (bearing-me["heading"]+180) % 360-180
            turn = max(-1., min(1., diff/18))
            error = abs(diff-18*turn)
            tolerance = math.degrees(math.asin(min(1., .38/max(distance, .4))))
            return {"forward": 0., "turn": turn,
                    "fire": me["reload"] <= .1 and error < tolerance and
                            clear_shot(self.terrain, me["x"], me["y"], x, y)}
        if me["hp"] < 99.8 and distance > 6 and me["in_zone"]:
            return {"forward": 0., "turn": 0., "fire": False}
        return action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("opponent")
    parser.add_argument("--seed", type=int, default=20261601)
    parser.add_argument("--maps", type=int, default=20)
    parser.add_argument("--output", required=True)
    parser.add_argument("--opponent-style", choices=("native", "stationary", "cover-healer"), default="native")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    rows = []
    for seed in range(args.seed, args.seed + args.maps):
        for side in (0, 1):
            tracked = TrackedCandidate()
            opponent = TrackedOpponent(args.opponent_style)
            bots = (tracked, opponent) if side == 0 else (opponent, tracked)
            game = play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            result = game.result
            rows.append({"seed": seed, "side": side,
                         "winner": -1 if result.winner < 0 else int(result.winner != side),
                         "scores": [result.scores[side]["total"], result.scores[1-side]["total"]],
                         "stats": [game.stats(side), game.stats(1-side)],
                         "observed": tracked.observed,
                         "opponent_observed": opponent.observed,
                         "seconds": result.ticks/10,
                         "candidate_decision_seconds": tracked.decision_seconds,
                         "candidate_max_frame_ms": tracked.max_decision_seconds*1000,
                         "violations": [game.violations[side], game.violations[1-side]]})
    summary = {"games": len(rows), "wins": sum(r["winner"] == 0 for r in rows),
               "opponent_style": args.opponent_style,
               "draws": sum(r["winner"] == -1 for r in rows),
               "losses": sum(r["winner"] == 1 for r in rows),
               "mean_scores": [sum(r["scores"][i] for r in rows)/len(rows) for i in (0, 1)],
               "mean_stats": [{k: sum(r["stats"][i][k] for r in rows)/len(rows)
                               for k in rows[0]["stats"][i]} for i in (0, 1)],
               "violations": [sum(r["violations"][i] for r in rows) for i in (0, 1)]}
    led = [r for r in rows if r["observed"]["first_lead10_frame"] is not None]
    summary["led10_games"] = len(led)
    summary["lost_after_leading10"] = sum(r["winner"] == 1 for r in led)
    summary["close_hp_drops_after_lead"] = sum(r["observed"]["close_hp_drops_after_lead"] for r in rows)
    summary["max_candidate_decision_seconds_per_game"] = max(r["candidate_decision_seconds"] for r in rows)
    summary["max_candidate_frame_ms"] = max(r["candidate_max_frame_ms"] for r in rows)
    summary["first_hits"] = {side: sum(r["observed"]["first_hit_by"] == side for r in rows)
                            for side in ("candidate", "opponent", "simultaneous", None)}
    shots = sum(r["observed"]["confirmed_shots"] for r in rows)
    summary["mean_ready_wait_seconds_before_shot"] = sum(r["observed"]["ready_wait_frames_before_shots"] for r in rows)/max(1,shots)/10
    summary["mean_visible_ready_wait_seconds_before_shot"] = sum(r["observed"]["visible_ready_wait_frames_before_shots"] for r in rows)/max(1,shots)/10
    summary["reachable_visible_ready_no_fire_frames"] = sum(r["observed"]["reachable_visible_ready_no_fire_frames"] for r in rows)
    opponent_shots = sum(r["opponent_observed"]["confirmed_shots"] for r in rows)
    summary["opponent_mean_visible_ready_wait_seconds_before_shot"] = sum(r["opponent_observed"]["visible_ready_wait_frames_before_shots"] for r in rows)/max(1,opponent_shots)/10
    summary["opponent_reachable_visible_ready_no_fire_frames"] = sum(r["opponent_observed"]["reachable_visible_ready_no_fire_frames"] for r in rows)
    behind = [r for r in rows if r["observed"]["first_behind_frame"] is not None]
    summary["games_behind"] = len(behind)
    summary["wins_after_behind"] = sum(r["winner"] == 0 for r in behind)
    summary["recovered_after_behind"] = sum(r["observed"]["recovered_after_behind"] for r in behind)
    Path(args.output).write_text(json.dumps({"summary": summary, "games": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
