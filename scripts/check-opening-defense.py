"""Exercise defense before any enemy shell or received damage is observed."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.engine import Game
from seedcup.game.maps import GameMap, Spawn
from seedcup.game.runner import match_info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("baseline")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.baseline).resolve())
    changes = checked = 0
    grid = bytes(int(x in (0, 31) or y in (0, 23)) for y in range(24) for x in range(32))
    for gap in (2.5, 3.5, 4.5, 5.5):
        for heading in (0., 45., 90., 135., 180.):
            for reload in (0., .6, 1.2):
                arena = GameMap(1, grid, sum(grid)/len(grid), 30,
                                (Spawn(10.5, 12.5, heading), Spawn(10.5+gap, 12.5, 180)))
                game = Game(arena)
                game.tanks[0].reload = round(reload*10)
                bots = NativeBotV1(), NativeBotV2()
                for bot in bots:
                    bot.on_match_start(match_info(arena, 0, "opening-check"))
                try:
                    for _ in range(6):
                        obs = game.observe(0)
                        assert obs["self"]["hp"] == 100 and not obs["shells"]
                        a, b = (bot.decide(obs) for bot in bots)
                        changes += int(a != b)
                        checked += 1
                        # Keep the enemy loaded; never show either bot an enemy
                        # shot or damage. Disable only the emitted test action.
                        game.step([{**a, "fire": False}, {"forward": 0., "turn": 0., "fire": False}])
                finally:
                    for bot in bots:
                        bot.on_match_end({})
    assert changes > 0, "Opening defense did not intervene in any no-shot trace"
    print(json.dumps({"no_enemy_shot_frames": checked, "changed_actions": changes}))


if __name__ == "__main__":
    main()
