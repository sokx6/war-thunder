"""Check pursuit pause permits recovery, and early defense acts before HP loss."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.engine import Game
from seedcup.game.maps import GameMap, Spawn
from seedcup.game.runner import match_info


def repair(binary):
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(binary).resolve())
    grid = bytes(int(x in (0, 31) or y in (0, 23) or (x == 16 and 4 <= y <= 20))
                 for y in range(24) for x in range(32))
    arena = GameMap(1, grid, sum(grid)/len(grid), 40,
                    (Spawn(10.5, 12.5, 0), Spawn(22.5, 12.5, 180)))
    game = Game(arena)
    game.tanks[1].hp = 80
    bot = NativeBotV2()
    bot.on_match_start(match_info(arena, 0, "scripted"))
    try:
        # The first observation latches attack mode at a +20 lead.
        action = bot.decide(game.observe(0))
        game.step([action, {"forward": 0., "turn": .1, "fire": False}])
        game.tanks[0].hp = 60
        for _ in range(90):
            action = bot.decide(game.observe(0))
            game.step([action, {"forward": 0., "turn": .1, "fire": False}])
        return game.stats(0)["healed"]
    finally:
        bot.on_match_end({})


def defense(candidate, baseline):
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(candidate).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(baseline).resolve())
    changes = 0
    checked = 0
    # Controlled observation traces: one observed enemy shot, no received damage.
    for gap in (2.5, 3.5, 4.5):
        for heading in (0., 45., 90., 135., 180.):
            grid = bytes(int(x in (0, 31) or y in (0, 23)) for y in range(24) for x in range(32))
            arena = GameMap(1, grid, sum(grid)/len(grid), 30,
                            (Spawn(10.5, 12.5, heading), Spawn(10.5+gap, 12.5, 180)))
            game = Game(arena)
            first, second = NativeBotV1(), NativeBotV2()
            for bot in (first, second):
                bot.on_match_start(match_info(arena, 0, "scripted"))
            try:
                for tick in range(23):
                    obs = copy.deepcopy(game.observe(0))
                    obs["frame"] = tick
                    obs["self"]["hp"] = obs["enemy"]["hp"] = 90
                    obs["self"]["reload"] = .8
                    if tick == 1:
                        obs["shells"] = [{"x": 10.5+gap-1.7, "y": 12.5,
                                          "dx": -1., "dy": 0., "mine": False}]
                    a, b = first.decide(obs), second.decide(obs)
                    changes += int(a != b)
                    checked += 1
            finally:
                for bot in (first, second):
                    bot.on_match_end({})
    assert changes > 0, "Early defense never changed a no-damage trace"
    return {"no_damage_trace_frames": checked, "changed_actions": changes}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pause")
    parser.add_argument("defense")
    parser.add_argument("baseline")
    args = parser.parse_args()
    baseline_heal, pause_heal = repair(args.baseline), repair(args.pause)
    assert pause_heal >= 5 and baseline_heal == 0, (baseline_heal, pause_heal)
    report = {"baseline_healed_after_losing_lead": baseline_heal,
              "pause_healed_after_losing_lead": pause_heal,
              "early_defense": defense(args.defense, args.baseline)}
    print(json.dumps(report))


if __name__ == "__main__":
    main()
