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


class TrackedCandidate(NativeBotV2):
    def __init__(self):
        super().__init__()
        self.previous_hp = None
        self.previous_enemy_hp = None
        self.decision_seconds = 0.0
        self.max_decision_seconds = 0.0
        self.observed = {"first_lead10_frame": None, "lead_equalized_frame": None,
                         "max_lead": 0, "large_hp_drops_after_lead": 0,
                         "close_hp_drops_after_lead": 0, "ready_without_fire_frames": 0,
                         "first_hit_by": None}

    def decide(self, obs):
        start = time.perf_counter()
        action = super().decide(obs)
        elapsed = time.perf_counter()-start
        self.decision_seconds += elapsed
        self.max_decision_seconds = max(self.max_decision_seconds, elapsed)
        me, enemy = obs["self"], obs["enemy"]
        lead = me["hp"]-enemy["hp"]
        distance = math.hypot(me["x"]-enemy["x"], me["y"]-enemy["y"])
        data = self.observed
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("opponent")
    parser.add_argument("--seed", type=int, default=20261601)
    parser.add_argument("--maps", type=int, default=20)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.opponent).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    rows = []
    for seed in range(args.seed, args.seed + args.maps):
        for side in (0, 1):
            tracked = TrackedCandidate()
            bots = (tracked, NativeBotV1()) if side == 0 else (NativeBotV1(), tracked)
            game = play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            result = game.result
            rows.append({"seed": seed, "side": side,
                         "winner": -1 if result.winner < 0 else int(result.winner != side),
                         "scores": [result.scores[side]["total"], result.scores[1-side]["total"]],
                         "stats": [game.stats(side), game.stats(1-side)],
                         "observed": tracked.observed,
                         "seconds": result.ticks/10,
                         "candidate_decision_seconds": tracked.decision_seconds,
                         "candidate_max_frame_ms": tracked.max_decision_seconds*1000,
                         "violations": [game.violations[side], game.violations[1-side]]})
    summary = {"games": len(rows), "wins": sum(r["winner"] == 0 for r in rows),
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
    Path(args.output).write_text(json.dumps({"summary": summary, "games": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
