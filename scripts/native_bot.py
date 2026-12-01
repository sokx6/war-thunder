"""Adapt the native JSON-line submission process to the SeedCup Python SDK."""

from __future__ import annotations

import json
import os
import subprocess

from seedcup import Bot


class NativeBot(Bot):
    binary_env = "SEEDCUP_NATIVE_BIN"

    def __init__(self) -> None:
        self.process: subprocess.Popen[str] | None = None

    def on_match_start(self, info: dict) -> None:
        binary = os.environ.get(self.binary_env)
        if not binary:
            raise RuntimeError(f"Set {self.binary_env} to the compiled native bot path.")
        self.process = subprocess.Popen(
            [binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._write({"type": "match_start", **info})

    def decide(self, obs: dict) -> dict:
        response = self._send({"type": "obs", **obs})
        return {
            "forward": response["forward"],
            "turn": response["turn"],
            "fire": response["fire"],
        }

    def on_match_end(self, result: dict) -> None:
        if self.process is None:
            return
        try:
            if self.process.stdin:
                self.process.stdin.write('{"type":"match_end"}\n')
                self.process.stdin.flush()
        finally:
            if self.process.stdin:
                self.process.stdin.close()
            code = self.process.wait(timeout=5)
            if code:
                raise RuntimeError(f"Native bot exited with status {code}.")
            if self.process.stdout:
                self.process.stdout.close()
            self.process = None

    def _send(self, message: dict) -> dict:
        self._write(message)
        if self.process is None or self.process.stdin is None or self.process.stdout is None:
            raise RuntimeError("Native bot process is not running.")
        line = self.process.stdout.readline()
        if not line:
            code = self.process.poll()
            raise RuntimeError(f"Native bot closed stdout unexpectedly (exit={code}).")
        response = json.loads(line)
        if message["type"] == "obs" and response.get("frame") != message.get("frame"):
            raise RuntimeError("Native bot returned an action for the wrong frame.")
        return response

    def _write(self, message: dict) -> None:
        if self.process is None or self.process.stdin is None:
            raise RuntimeError("Native bot process is not running.")
        self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.process.stdin.flush()


class NativeBotV1(NativeBot):
    binary_env = "SEEDCUP_NATIVE_BIN_V1"


class NativeBotV2(NativeBot):
    binary_env = "SEEDCUP_NATIVE_BIN_V2"
