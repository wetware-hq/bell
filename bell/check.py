"""Development checks. A check prints one JSON line: {"metric": x, "cost": y}."""

from __future__ import annotations

import json
import subprocess
import time


def parse(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            out = json.loads(line)
            if not isinstance(out.get("metric"), (int, float)) and not isinstance(out.get("vars"), dict):
                raise ValueError("check output has no numeric metric or vars object")
            return out
    raise ValueError("check printed no JSON line")


class LocalChecker:
    """Runs a check as a local subprocess. For tests and trusted commands only."""

    def __init__(self, timeout: float = 60):
        self.timeout = timeout

    def run(self, argv: list[str], image: str | None = None) -> dict:
        t0 = time.monotonic()
        p = subprocess.run(argv, capture_output=True, text=True, timeout=self.timeout)
        if p.returncode:
            raise RuntimeError(f"check exited {p.returncode}: {p.stderr[-300:]}")
        return parse(p.stdout) | {"seconds": round(time.monotonic() - t0, 3)}
