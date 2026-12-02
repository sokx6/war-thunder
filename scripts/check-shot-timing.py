"""The distant-shell experiment must preserve v10 actions for imminent shells."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.engine import Game, Shell
from seedcup.game.maps import GameMap, Spawn
from seedcup.game.runner import match_info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("baseline")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.baseline).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    grid = bytes(int(x in (0, 31) or y in (0, 23)) for y in range(24) for x in range(32))
    checked = 0
    for heading in (0., 45., 90., 180.):
        for distance in (.8, 1.6, 2.4):
            arena = GameMap(1, grid, sum(grid)/len(grid), 30,
                            (Spawn(10.5, 12.5, heading), Spawn(16.5, 12.5, 180)))
            game = Game(arena)
            game.shells = [Shell(1, 1, 10.5+distance, 12.5, -1., 0.)]
            bots = NativeBotV1(), NativeBotV2()
            for bot in bots:
                bot.on_match_start(match_info(arena, 0, "urgent-shell"))
            try:
                for _ in range(3):
                    obs = game.observe(0)
                    a, b = (bot.decide(obs) for bot in bots)
                    assert a == b, (heading, distance, obs["frame"], a, b)
                    checked += 1
                    game.step([a, {"forward": 0., "turn": 0., "fire": False}])
            finally:
                for bot in bots:
                    bot.on_match_end({})
    print(json.dumps({"urgent_shell_action_checks": checked}))


if __name__ == "__main__":
    main()
