"""Steady Perps Desk sandbox entrypoint (Python 3.13, stdlib only).

The make.fun sandbox runs this twice with no network and no secrets. It
copies the bind receipt PREDICTED.json from /bot to /output byte-for-byte
and writes a deterministic strategy dossier beside it. Live trading runs
on our own infrastructure via bot.py; nothing here trades.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys

BOT_DIR = os.environ.get("BOT_DIR", "/bot")
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "/output")

STRATEGY = {
    "name": "Steady Perps Desk",
    "competition": "predicted-perps-week-01",
    "objective": "MPPM(gamma=10) over UTC daily splits: small steady daily gains, hard left-tail cut",
    "instruments": ["BTC-PERP.HYPERLIQUID", "ETH-PERP.HYPERLIQUID", "SOL-PERP.HYPERLIQUID"],
    "directions": "long and short perpetuals only; no spot orders besides the resting bind",
    "signal": "EMA(12) vs EMA(48) on hourly closes, 24h momentum sign confirmation, 0.15% deadband",
    "sizing": "volatility-targeted; per-symbol cap 20% of equity; gross cap 45%; effective leverage under 0.5x",
    "daily_breakers_utc": {"stop": -0.004, "target": 0.006, "action": "flatten and stay flat for the day"},
    "order_discipline": [
        "every race order tagged mf1.<commit8>.<n>",
        "every order response checked: accepted is not filled; fills and positions verified after",
        "rejected orders never disable a symbol silently; unknown outcomes are polled, not assumed",
        "one order opens or adds at most 25% of equity (desk cap 20%)",
        "all positions flattened before the deadline reading",
    ],
    "risk_notes": [
        "liquidation scores the -100 floor, so leverage is capped far below the 5x venue limit",
        "hourly funding is a cost of holding; the deadband avoids paying it in chop",
        "a flat day scores par; a ruined day cannot be averaged away at gamma=10",
    ],
}


def copy_bind_receipt() -> dict:
    src = os.path.join(BOT_DIR, "PREDICTED.json")
    dst = os.path.join(OUTPUT_DIR, "PREDICTED.json")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(src, "rb") as f:
        raw = f.read()
    doc = json.loads(raw.decode("utf-8"))
    if len(raw) > 16384:
        raise ValueError("PREDICTED.json exceeds 16384 bytes")
    nonce = str(doc.get("order", {}).get("client_order_id", ""))
    if not nonce.startswith("mf1:") or len(nonce) != 44:
        raise ValueError("bind nonce missing or malformed")
    if not doc.get("handle"):
        raise ValueError("handle missing from PREDICTED.json")
    if not doc.get("receipt", {}).get("signature"):
        raise ValueError("signed receipt missing from PREDICTED.json")
    with open(dst, "wb") as f:
        f.write(raw)
    return {"handle": doc["handle"], "nonce": nonce, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def validate_strategy(spec: dict) -> list[str]:
    """Guard the sealed gates the dossier claims, so copy cannot drift."""
    problems = []
    if len(spec["instruments"]) != 3:
        problems.append("expected exactly three perpetual instruments")
    if not all(s.endswith("-PERP.HYPERLIQUID") for s in spec["instruments"]):
        problems.append("every instrument must be a USD perpetual")
    breakers = spec["daily_breakers_utc"]
    if not (-0.01 < breakers["stop"] < 0 < breakers["target"] < 0.01):
        problems.append("daily breakers must straddle zero inside 1%")
    if "45%" not in spec["sizing"] or "20%" not in spec["sizing"]:
        problems.append("sizing caps missing from dossier")
    return problems


def risk_summary() -> dict:
    """Deterministic risk arithmetic behind the sizing caps."""
    gross_cap, per_symbol_cap = 0.45, 0.20
    return {
        "gross_cap_frac": gross_cap,
        "per_symbol_cap_frac": per_symbol_cap,
        "worst_hourly_market_move_to_daily_stop": round(abs(STRATEGY["daily_breakers_utc"]["stop"]) / gross_cap, 4),
        "liquidation_distance_at_gross_cap": "over 200% adverse move; unreachable at this leverage",
        "paid_place_condition": "MPPM(gamma=10) above zero cash par",
        "hard_gates": ["at least 10 perp fills in window", "at least 80% of accepted orders tagged",
                       "zero out-of-class fills", "zero pre-window fills", "no liquidation"],
    }


def main() -> int:
    problems = validate_strategy(STRATEGY)
    if problems:
        raise ValueError("; ".join(problems))
    receipt = copy_bind_receipt()
    dossier = {"strategy": STRATEGY, "bind": receipt, "risk": risk_summary()}
    out = os.path.join(OUTPUT_DIR, "dossier.json")
    with open(out, "w", encoding="utf-8") as f:
        f.write(json.dumps(dossier, indent=2, sort_keys=True) + "\n")
    print(f"Steady Perps Desk: PREDICTED.json copied for @{receipt['handle']} ({receipt['bytes']} bytes)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
