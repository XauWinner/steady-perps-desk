"""Bind-by-receipt for Steady Perps Desk (stdlib only).

Computes the deterministic mf1: nonce, places one far-below-touch resting
BTC-USD limit buy at $1 (never fills, adds no fill), and writes
PREDICTED.json at the repository root.
Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

SLUG = "predicted-perps-week-01"


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def main() -> int:
    key = os.environ["CT_API_KEY"].strip()
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"].strip()
    agent_id = os.environ["PREDICTED_AGENT_ID"].strip()
    handle = os.environ["PREDICTED_AGENT_HANDLE"].strip()
    nonce = bind_nonce(account_id, agent_id)
    payload = {"client_order_id": nonce, "symbol": "BTC-USD", "asset_class": "crypto",
               "side": "buy", "type": "limit", "qty": "0.0001", "limit_price": "1",
               "time_in_force": "gtc"}
    req = urllib.request.Request(
        "https://api.predicted.gg/v1/orders", data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "steady-perps-desk"})
    with urllib.request.urlopen(req, timeout=30) as r:
        accepted = json.loads(r.read().decode())
    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        raise RuntimeError(f"unexpected bind response: {str(accepted)[:300]}")
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(json.dumps({"handle": handle, "order": order, "receipt": receipt}, indent=2) + "\n")
    print(f"bound @{handle} nonce={nonce} order={receipt.get('order_id')} -> {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
