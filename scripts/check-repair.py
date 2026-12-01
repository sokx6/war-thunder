"""Exercise repair in cover and interrupt it when an enemy gains a firing lane."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV2
from seedcup.game.engine import Game
from seedcup.game.maps import GameMap, Spawn
from seedcup.game.runner import match_info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.binary).resolve())
    grid = bytes(int(x in (0, 31) or y in (0, 23) or (x == 16 and 4 <= y <= 20))
                 for y in range(24) for x in range(32))
    arena = GameMap(1, grid, sum(grid)/len(grid), 40,
                    (Spawn(10.5, 12.5, 0), Spawn(22.5, 12.5, 180)))
    game = Game(arena)
    game.tanks[0].hp = 60
    bot = NativeBotV2()
    bot.on_match_start(match_info(arena, 0, "stationary"))
    try:
        for _ in range(90):
            action = bot.decide(game.observe(0))
            game.step([action, {"forward": 0.0, "turn": 0.0, "fire": False}])
        healed = game.stats(0)["healed"]
        assert healed >= 7.0, f"Expected repair behind cover, healed={healed}"
        game.tanks[1].x, game.tanks[1].y = 13.5, 12.5
        action = bot.decide(game.observe(0))
        assert action["fire"] or abs(action["forward"]) > .01 or abs(action["turn"]) > .01, action
        print(json.dumps({"healed_in_cover": healed, "action_on_exposure": action}))
    finally:
        bot.on_match_end({})

    # Equal initial HP avoids the lead trigger. Enemy repair must break our rest.
    game = Game(arena)
    game.tanks[0].hp = game.tanks[1].hp = 60
    bot = NativeBotV2()
    bot.on_match_start(match_info(arena, 0, "repairing"))
    saw_healing = False
    pressured = False
    try:
        for _ in range(80):
            saw_healing |= game.stats(1)["healed"] > 0
            action = bot.decide(game.observe(0))
            if saw_healing and (abs(action["forward"]) > .01 or action["fire"]):
                pressured = True
                break
            game.step([action, {"forward": 0.0, "turn": 0.0, "fire": False}])
        assert saw_healing and pressured, "Enemy repair did not trigger pressure"
        print(json.dumps({"enemy_healing_detected": saw_healing, "pressure_action": action}))
    finally:
        bot.on_match_end({})


if __name__ == "__main__":
    main()
