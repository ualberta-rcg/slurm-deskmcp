#!/usr/bin/env python3
"""Step / walltime / retry budgets from config/guardrails.yml.

Minimal reader for the specific `budgets:` and `job:` blocks; no PyYAML.
Walltime is a string ("02:00:00") because it is the Slurm blast-radius cap.

    python3 -I agent/budget.py --self-test
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
CONFIG = PROJECT / "config" / "guardrails.yml"


def _value(text, key, default):
    for line in text.splitlines():
        s = line.split(" #")[0].strip()
        if s.startswith(key + ":"):
            return s.split(":", 1)[1].strip().strip('"').strip("'")
    return default


def from_config():
    text = CONFIG.read_text() if CONFIG.is_file() else ""
    return {"max_agent_steps": int(_value(text, "max_agent_steps", "50")),
            "max_walltime": _value(text, "max_walltime", "02:00:00"),
            "bounded_retry_deadline_seconds": int(
                _value(text, "bounded_retry_deadline_seconds", "180")),
            "max_cost_units_per_run": float(
                _value(text, "max_cost_units_per_run", "200"))}


def walltime_seconds(value):
    parts = [int(p) for p in value.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


@dataclass
class Budget:
    max_steps: int = 50
    max_seconds: int = 7200
    retry_deadline_seconds: int = 180
    max_cost_units: float = 200.0
    started: float = 0.0
    steps: int = 0

    @classmethod
    def from_guardrails(cls):
        cfg = from_config()
        return cls(max_steps=cfg["max_agent_steps"],
                   max_seconds=walltime_seconds(cfg["max_walltime"]),
                   retry_deadline_seconds=cfg["bounded_retry_deadline_seconds"],
                   max_cost_units=cfg["max_cost_units_per_run"],
                   started=time.monotonic())

    def cost_exceeded(self, spent):
        return float(spent) >= self.max_cost_units

    def tick(self):
        """Consume one step; return True if that step is still within budget."""
        self.steps += 1
        return (self.steps <= self.max_steps and
                time.monotonic() - self.started < self.max_seconds)

    def exceeded(self):
        return (self.steps >= self.max_steps or
                time.monotonic() - self.started >= self.max_seconds)

    def remaining_seconds(self):
        return max(0, self.max_seconds - (time.monotonic() - self.started))


def self_test():
    cfg = from_config()
    assert cfg["max_agent_steps"] == 50 and cfg["max_walltime"] == "02:00:00"
    assert cfg["bounded_retry_deadline_seconds"] == 180
    assert cfg["max_cost_units_per_run"] == 200.0
    assert walltime_seconds("02:00:00") == 7200
    b = Budget(max_steps=2, max_seconds=3600, started=time.monotonic())
    assert b.tick() and b.tick()
    assert b.exceeded()
    assert b.cost_exceeded(200.0) and not b.cost_exceeded(1.5)
    print("BUDGET_SELF_TEST=PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    print(from_config())
    return 0


if __name__ == "__main__":
    sys.exit(main())
