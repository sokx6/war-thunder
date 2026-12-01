"""Compare v7 and candidate actions on identical observations below the lead gate."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.engine import Game
from seedcup.game.maps import generate_map
from seedcup.game.runner import match_info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("baseline")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.baseline).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    checked = 0
    for seed in (20262201, 20262202, 20262203):
        arena = generate_map(seed)
        game = Game(arena)
        bots = (NativeBotV1(), NativeBotV2())
        for bot in bots:
            bot.on_match_start(match_info(arena, 0, "policy-check"))
        try:
            for tick in range(180):
                # Exercise equality and a one-hit lead on a trace containing
                # native movement and shells from a scripted opponent.
                obs = game.observe(0)
                obs["self"]["hp"] = 90
                obs["enemy"]["hp"] = 80 if tick % 60 < 30 else 90
                first, second = (bot.decide(obs) for bot in bots)
                assert first == second, (seed, tick, first, second)
                game.step([first, {"forward": .3, "turn": .5, "fire": True}])
                checked += 1
                if game.over:
                    break
        finally:
            for bot in bots:
                bot.on_match_end({})
    print(json.dumps({"identical_actions_below_lead20": checked}))


if __name__ == "__main__":
    main()
