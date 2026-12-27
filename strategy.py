"""Steady Perps Desk strategy: consistency-first crypto perpetuals.

Scoring is MPPM(gamma=10) over UTC daily splits, so the objective is small
steady daily gains with a hard left-tail cut, not maximum return. Rules:
- Instruments: BTC/ETH/SOL perpetuals only, long or short.
- Signal: EMA(12) vs EMA(48) on hourly closes, confirmed by 24h momentum
  agreeing in sign; a deadband keeps the desk flat in chop.
- Sizing: volatility-targeted, per-symbol cap 20% of equity, gross cap 45%,
  so effective leverage stays under 0.5x and liquidation is unreachable.
- Daily circuit breakers (UTC day): at -0.4% or +0.6% the desk flattens
  and stays flat for the rest of the day.
"""
from __future__ import annotations

import math
import statistics

SYMBOLS = ["BTC-PERP.HYPERLIQUID", "ETH-PERP.HYPERLIQUID", "SOL-PERP.HYPERLIQUID"]
FAST, SLOW, MOMENTUM_H = 12, 48, 24
DEADBAND = 0.003
PER_SYMBOL_CAP = 0.20
GROSS_CAP = 0.45
VOL_TARGET_HOURLY = 0.012
DAILY_STOP = -0.004
DAILY_TARGET = 0.006
MIN_TRADE_FRAC = 0.05
WEIGHT_STEP = 0.05


def ema_series(closes: list[float], n: int) -> list[float]:
    if not closes:
        return []
    k = 2.0 / (n + 1)
    out, v = [], closes[0]
    for x in closes:
        v = x * k + v * (1 - k)
        out.append(v)
    return out


def hourly_vol(closes: list[float], window: int = 24) -> float:
    if len(closes) < window + 1:
        return 0.01
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - window, len(closes))]
    return statistics.pstdev(rets) if len(rets) > 1 else 0.01


def signal_weight(closes: list[float]) -> float:
    """Target weight (fraction of equity, signed) for one symbol."""
    if len(closes) < SLOW + MOMENTUM_H:
        return 0.0
    fast = ema_series(closes, FAST)[-1]
    slow = ema_series(closes, SLOW)[-1]
    diff = (fast - slow) / slow
    momentum = closes[-1] / closes[-1 - MOMENTUM_H] - 1.0
    if abs(diff) <= DEADBAND or (diff > 0) != (momentum > 0):
        return 0.0
    vol_scale = min(1.0, VOL_TARGET_HOURLY / max(hourly_vol(closes), 1e-6))
    strength = min(1.0, abs(diff) / 0.01)
    raw = min(PER_SYMBOL_CAP, (GROSS_CAP / len(SYMBOLS)) * vol_scale * (0.5 + 0.5 * strength))
    # Quantize so hourly vol noise does not churn the book and bleed fees.
    weight = max(WEIGHT_STEP, round(raw / WEIGHT_STEP) * WEIGHT_STEP)
    return math.copysign(min(weight, PER_SYMBOL_CAP), diff)


def target_weights(closes_by_symbol: dict[str, list[float]], day_return: float) -> dict[str, float]:
    """All target weights; daily breakers force flat."""
    if day_return <= DAILY_STOP or day_return >= DAILY_TARGET:
        return {s: 0.0 for s in SYMBOLS}
    weights = {s: signal_weight(closes_by_symbol.get(s, [])) for s in SYMBOLS}
    gross = sum(abs(w) for w in weights.values())
    if gross > GROSS_CAP:
        weights = {s: w * GROSS_CAP / gross for s, w in weights.items()}
    return weights


def mppm_gamma10(daily_returns: list[float]) -> float:
    """Annualized MPPM(gamma=10), 365 periods/year, cash par = 0."""
    if not daily_returns:
        return 0.0
    if any(1 + r <= 0 for r in daily_returns):
        return -100.0
    g = sum((1 + r) ** -9 for r in daily_returns) / len(daily_returns)
    return max(-100.0, (365 / -9) * math.log(g))
