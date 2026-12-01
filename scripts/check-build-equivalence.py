"""Feed original and repackaged bots identical full-game observations."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/local-eval/sdk"))
from native_bot import NativeBotV1, NativeBotV2
from seedcup.game.maps import generate_map
from seedcup.game.runner import play


class CheckedBot(NativeBotV2):
    observations = 0
    old_time = 0.0
    new_time = 0.0
    max_new_frame = 0.0

    def __init__(self):
        super().__init__()
        self.reference = NativeBotV1()

    def on_match_start(self, info):
        self.reference.on_match_start(info)
        super().on_match_start(info)

    def decide(self, obs):
        start = time.perf_counter()
        expected = self.reference.decide(obs)
        CheckedBot.old_time += time.perf_counter()-start
        start = time.perf_counter()
        action = super().decide(obs)
        duration = time.perf_counter()-start
        CheckedBot.new_time += duration
        CheckedBot.max_new_frame = max(CheckedBot.max_new_frame, duration)
        assert action == expected, (obs["frame"], expected, action)
        CheckedBot.observations += 1
        return action

    def on_match_end(self, result):
        try:
            super().on_match_end(result)
        finally:
            self.reference.on_match_end(result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("reference")
    parser.add_argument("--maps", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20262201)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    os.environ["SEEDCUP_NATIVE_BIN_V1"] = str(Path(args.reference).resolve())
    os.environ["SEEDCUP_NATIVE_BIN_V2"] = str(Path(args.candidate).resolve())
    stats = []
    for seed in range(args.seed, args.seed+args.maps):
        for side in (0, 1):
            bots = (CheckedBot(), NativeBotV1()) if side == 0 else (NativeBotV1(), CheckedBot())
            game = play(generate_map(seed), bots, ("red", "blue"), game_no=side)
            assert sum(game.violations) == 0, game.violations
            stats.append(game.stats(side))
    report = {"games": len(stats), "identical_actions": CheckedBot.observations,
              "reference_decision_seconds": CheckedBot.old_time,
              "fixed_decision_seconds": CheckedBot.new_time,
              "max_fixed_frame_ms": CheckedBot.max_new_frame*1000}
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
