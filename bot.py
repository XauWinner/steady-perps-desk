"""Steady Perps Desk live runner (own infrastructure, stdlib only).

Polls hourly Hyperliquid candles, computes target weights from strategy.py,
and rebalances on predicted.gg with market orders tagged mf1.<commit8>.<n>.
Every order response is classified (accepted/rejected/unknown); accepted is
never assumed filled - fills and positions are re-read after each tranche.
State (day-start equity, order counter) persists in a JSON file beside the
runner so restarts never reuse a client_order_id or reset the daily breaker.

Env: CT_API_KEY, RACE_COMMIT8 required. Optional: POLL_SEC (default 300),
STATE_PATH, ONCE=1, FLATTEN=1 (close everything and exit).
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from strategy import SYMBOLS, MIN_TRADE_FRAC, target_weights  # noqa: E402

API = "https://api.predicted.gg"
COINBASE = "https://api.exchange.coinbase.com"
UA = "steady-perps-desk"
COINS = {s: s.split("-")[0] for s in SYMBOLS}


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, key: str | None = None, payload: dict | None = None, timeout: int = 30):
    headers = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": UA}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"raw": body[:400]}


def order_outcome(status: int, body: dict) -> str:
    """accepted = live or filled; rejected = explicit refusal; else unknown."""
    order = body.get("order") if isinstance(body.get("order"), dict) else {}
    st = str(order.get("status") or body.get("status") or "").lower()
    if st in ("rejected", "refused", "denied"):
        return "rejected"
    if 200 <= status < 300 and (order or body.get("receipt")):
        return "accepted"
    if 400 <= status < 500:
        return "rejected"
    return "unknown"


class Desk:
    def __init__(self) -> None:
        self.key = os.environ["CT_API_KEY"].strip()
        self.commit8 = os.environ["RACE_COMMIT8"].strip().lower()
        assert len(self.commit8) == 8 and all(c in "0123456789abcdef" for c in self.commit8)
        self.state_path = Path(os.environ.get("STATE_PATH", Path(__file__).with_name("bot-state.json")))
        self.state = self._load_state()

    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text())
        return {"seq": int(time.time()), "day": None, "day_start_equity": None, "halted_day": None}

    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.state, indent=2) + "\n")

    def account(self) -> dict:
        _, body = http_json(f"{API}/v1/account", self.key)
        return body

    def positions(self) -> dict[str, float]:
        _, body = http_json(f"{API}/v1/positions", self.key)
        return {str(i["symbol"]): float(i.get("qty") or 0) for i in body.get("items", [])}

    def candles(self, coin: str) -> list[float]:
        # Coinbase hourly spot candles as the perp price proxy (predicted.gg
        # serves no quotes). Rows: [time, low, high, open, close, volume],
        # newest first; drop the still-forming first row.
        _, body = http_json(f"{COINBASE}/products/{coin}-USD/candles?granularity=3600")
        if not isinstance(body, list):
            return []
        rows = sorted(body[1:], key=lambda r: r[0])
        return [float(r[4]) for r in rows]

    def mids(self) -> dict[str, float]:
        out = {}
        for symbol, coin in COINS.items():
            _, body = http_json(f"{COINBASE}/products/{coin}-USD/ticker")
            if isinstance(body, dict) and body.get("price"):
                out[symbol] = float(body["price"])
        return out

    def place(self, symbol: str, side: str, notional: float) -> str:
        self.state["seq"] += 1
        cid = f"mf1.{self.commit8}.{self.state['seq']}"
        payload = {"client_order_id": cid, "symbol": symbol, "asset_class": "crypto",
                   "side": side, "type": "market", "notional": f"{notional:.2f}", "time_in_force": "gtc"}
        status, body = http_json(f"{API}/v1/orders", self.key, payload)
        outcome = order_outcome(status, body)
        order = body.get("order") if isinstance(body.get("order"), dict) else {}
        log(f"order {cid} {side} ${notional:.2f} {symbol} http={status} outcome={outcome} "
            f"status={order.get('status')} filled_qty={order.get('filled_qty')}")
        self.save()
        return outcome

    def flatten(self, reason: str) -> None:
        prices = self.mids()
        for symbol, qty in self.positions().items():
            if symbol not in COINS or qty == 0 or symbol not in prices:
                continue
            notional = abs(qty) * prices[symbol]
            if notional < 10:
                continue
            self.place(symbol, "sell" if qty > 0 else "buy", notional)
        time.sleep(5)
        log(f"flatten({reason}) positions now: {self.positions()}")

    def cycle(self) -> None:
        acct = self.account()
        equity = float(acct.get("equity") or 0)
        if equity <= 0:
            log("equity unavailable, cycle skipped")
            return
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.state["day"] != today:
            self.state.update(day=today, day_start_equity=equity)
            self.save()
        day_return = equity / float(self.state["day_start_equity"]) - 1.0
        closes = {s: self.candles(COINS[s]) for s in SYMBOLS}
        prices = self.mids()
        weights = target_weights(closes, day_return)
        positions = self.positions()
        log(f"equity={equity:.2f} day_return={day_return:+.4%} weights={ {s: round(w,3) for s,w in weights.items()} } positions={positions}")
        for symbol in SYMBOLS:
            if symbol not in prices:
                continue
            current = positions.get(symbol, 0.0) * prices[symbol] / equity
            delta = weights[symbol] - current
            if abs(delta) < MIN_TRADE_FRAC:
                continue
            # one order may open/add at most 25% of equity; desk chunks at 20%
            notional = min(abs(delta), 0.20) * equity
            if notional < 10:
                continue
            self.place(symbol, "buy" if delta > 0 else "sell", notional)
        time.sleep(5)
        log(f"positions after tranche: {self.positions()} equity={float(self.account().get('equity') or 0):.2f}")


def main() -> int:
    desk = Desk()
    if os.environ.get("FLATTEN") == "1":
        desk.flatten("manual")
        return 0
    poll = max(60, int(os.environ.get("POLL_SEC", "300")))
    while True:
        try:
            desk.cycle()
        except Exception as exc:
            log(f"cycle error (retry next poll): {exc}")
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
