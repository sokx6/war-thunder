"""Exercise active cover seeking, harmless shells, and repair interruptions."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV2
from seedcup.game.engine import Game, Shell
from seedcup.game.maps import GameMap, Spawn
from seedcup.game.runner import match_info

STILL = {"forward": 0., "turn": 0., "fire": False}


def arena(wall_x, bottom, own, enemy):
    grid = bytes(int(x in (0, 31) or y in (0, 23) or (x == wall_x and 4 <= y <= bottom))
                 for y in range(24) for x in range(32))
    return GameMap(1, grid, sum(grid)/len(grid), 40, (own, enemy))


def rest():
    game_map = arena(16, 20, Spawn(10.5, 12.5, 0), Spawn(22.5, 12.5, 180))
    game = Game(game_map)
    game.tanks[0].hp = 70
    bot = NativeBotV2()
    bot.on_match_start(match_info(game_map, 0, "repair-check"))
    for _ in range(60):
        action = bot.decide(game.observe(0))
        assert action == STILL, action
        game.step([action, STILL])
    assert game.tanks[0].hp > 70, game.stats(0)
    return game, bot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.binary).resolve())
    report = {}
    game, bot = rest()
    try:
        before = game.tanks[0].hp
        game.shells = [Shell(1, 1, 22.5, 5.5, 0., -1.)]
        action = bot.decide(game.observe(0))
        assert action == STILL, action
        game.step([action, STILL])
        assert game.tanks[0].hp > before
        report["healed_across_70"] = game.tanks[0].hp
        report["harmless_shell_did_not_interrupt"] = True
    finally:
        bot.on_match_end({})
    game, bot = rest()
    try:
        game.shells = [Shell(1, 1, 11.4, 12.9, -1., 0.)]
        action = bot.decide(game.observe(0))
        assert action != STILL, action
        report["dangerous_shell_action"] = action
    finally:
        bot.on_match_end({})
    game, bot = rest()
    try:
        game.tanks[1].x = 13.5
        action = bot.decide(game.observe(0))
        assert action != STILL, action
        report["near_enemy_action"] = action
    finally:
        bot.on_match_end({})
    game_map = arena(14, 14, Spawn(11.5, 16.5, 270), Spawn(22.5, 12.5, 180))
    game = Game(game_map, tick=40)
    game.tanks[0].hp = 70
    bot = NativeBotV2()
    bot.on_match_start(match_info(game_map, 0, "cover-seeking"))
    try:
        moved = False
        for _ in range(180):
            action = bot.decide(game.observe(0))
            game.step([action, STILL])
            moved |= abs(game.tanks[0].x-11.5)+abs(game.tanks[0].y-16.5) > .5
        assert moved and game.stats(0)["healed"] > 0, game.stats(0)
        report["sought_cover_and_healed"] = game.stats(0)["healed"]
    finally:
        bot.on_match_end({})
    print(json.dumps(report))


if __name__ == "__main__":
    main()
