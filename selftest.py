"""Offline self-tests for Steady Perps Desk. Run: python3 selftest.py"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bot import order_outcome  # noqa: E402
from strategy import GROSS_CAP, PER_SYMBOL_CAP, SYMBOLS, mppm_gamma10, signal_weight, target_weights  # noqa: E402

FAILURES = []


def check(name: str, cond: bool) -> None:
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILURES.append(name)


def series(start: float, drift: float, n: int = 120, wiggle: float = 0.001) -> list[float]:
    return [start * (1 + drift) ** i * (1 + wiggle * math.sin(i / 3)) for i in range(n)]


up, down, flat = series(100, 0.002), series(100, -0.002), series(100, 0.0, wiggle=0.0005)
check("uptrend goes long within cap", 0 < signal_weight(up) <= PER_SYMBOL_CAP)
check("downtrend goes short within cap", -PER_SYMBOL_CAP <= signal_weight(down) < 0)
check("chop stays flat", signal_weight(flat) == 0.0)
check("short history stays flat", signal_weight(up[:40]) == 0.0)

w = target_weights({s: up for s in SYMBOLS}, day_return=0.0)
check("gross cap respected", sum(abs(x) for x in w.values()) <= GROSS_CAP + 1e-9)
check("daily stop flattens", all(x == 0 for x in target_weights({s: up for s in SYMBOLS}, -0.004).values()))
check("daily target flattens", all(x == 0 for x in target_weights({s: up for s in SYMBOLS}, 0.006).values()))
check("inside breakers trades", any(x != 0 for x in target_weights({s: up for s in SYMBOLS}, 0.001).values()))

check("mppm flat is par", abs(mppm_gamma10([0.0] * 8)) < 1e-9)
check("mppm steady gains positive", mppm_gamma10([0.004] * 8) > 0)
check("mppm ruin is floor", mppm_gamma10([-1.0] + [0.01] * 7) == -100.0)
check("mppm punishes variance", mppm_gamma10([0.02, -0.015] * 4) < mppm_gamma10([0.0025] * 8))

check("202 accepted is accepted", order_outcome(202, {"order": {"status": "accepted"}}) == "accepted")
check("explicit rejected", order_outcome(200, {"order": {"status": "rejected"}}) == "rejected")
check("4xx rejected", order_outcome(422, {"error": "bad"}) == "rejected")
check("5xx unknown, not rejected", order_outcome(503, {}) == "unknown")

print("ALL PASSED" if not FAILURES else f"{len(FAILURES)} FAILURES")
raise SystemExit(1 if FAILURES else 0)
