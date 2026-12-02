"""Aggregate compare-native.py reports across seeds and print exchange diagnostics.

Reads one or more report files produced by compare-native.py, sums the win/draw/
loss counts and scores, and summarises where the lead was actually acquired.
This exists because single 40-game reports kept steering decisions on noise.
"""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", nargs="+")
    parser.add_argument("--label", default="candidate")
    args = parser.parse_args()

    wins = draws = losses = 0
    scores = [0.0, 0.0]
    hp = [0.0, 0.0]
    shots = [0, 0]
    hits = [0, 0]
    damage = [0.0, 0.0]
    lost_after_lead = 0
    with_lead = 0
    first = {"candidate": 0, "opponent": 0, "simultaneous": 0, "null": 0}
    lead_distances = []
    second_lead_distances = []

    for path in args.reports:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        games = report.get("games", [])
        for game in games:
            if game["winner"] == 0:
                wins += 1
            elif game["winner"] == 1:
                losses += 1
            else:
                draws += 1
            for i in range(2):
                scores[i] += game["scores"][i]
                hp[i] += game["stats"][i]["hp"]
                shots[i] += game["stats"][i]["shots"]
                hits[i] += game["stats"][i]["hits"]
                damage[i] += game["stats"][i]["damage"]
            observed = game.get("observed") or {}
            if observed.get("first_lead10_frame") is not None:
                with_lead += 1
                distance = observed.get("distance_at_first_lead")
                if distance is not None:
                    lead_distances.append(distance)
                if observed.get("lead_equalized_frame") is not None:
                    lost_after_lead += 1
            key = observed.get("first_hit_by")
            if key in first:
                first[key] += 1

    total = wins + draws + losses
    print(json.dumps({
        "label": args.label,
        "games": total,
        "wins": wins, "draws": draws, "losses": losses,
        "win_rate": round(wins / total, 4) if total else None,
        "mean_scores": [round(s / total, 3) for s in scores] if total else None,
        "mean_hp": [round(h / total, 3) for h in hp] if total else None,
        "mean_shots": [round(s / total, 3) for s in shots] if total else None,
        "mean_hits": [round(h / total, 3) for h in hits] if total else None,
        "mean_damage": [round(d / total, 3) for d in damage] if total else None,
        "games_with_lead10": with_lead,
        "lead_then_equalized": lost_after_lead,
        "first_hit_by": first,
        "lead_distance_mean": round(sum(lead_distances) / len(lead_distances), 3) if lead_distances else None,
        "lead_distance_median": sorted(lead_distances)[len(lead_distances) // 2] if lead_distances else None,
        "lead_distance_lt3": sum(1 for d in lead_distances if d < 3.0),
        "lead_distance_ge6": sum(1 for d in lead_distances if d >= 6.0),
        "lead_distance_n": len(lead_distances),
    }, indent=1))


if __name__ == "__main__":
    main()