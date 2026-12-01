"""Compare native bots on paired maps and save scores and combat statistics."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play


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
            bots = (NativeBotV2(), NativeBotV1()) if side == 0 else (NativeBotV1(), NativeBotV2())
            game = play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            result = game.result
            rows.append({"seed": seed, "side": side,
                         "winner": -1 if result.winner < 0 else int(result.winner != side),
                         "scores": [result.scores[side]["total"], result.scores[1-side]["total"]],
                         "stats": [game.stats(side), game.stats(1-side)],
                         "violations": [game.violations[side], game.violations[1-side]]})
    summary = {"games": len(rows), "wins": sum(r["winner"] == 0 for r in rows),
               "draws": sum(r["winner"] == -1 for r in rows),
               "losses": sum(r["winner"] == 1 for r in rows),
               "mean_scores": [sum(r["scores"][i] for r in rows)/len(rows) for i in (0, 1)],
               "mean_stats": [{k: sum(r["stats"][i][k] for r in rows)/len(rows)
                               for k in rows[0]["stats"][i]} for i in (0, 1)],
               "violations": [sum(r["violations"][i] for r in rows) for i in (0, 1)]}
    Path(args.output).write_text(json.dumps({"summary": summary, "games": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
