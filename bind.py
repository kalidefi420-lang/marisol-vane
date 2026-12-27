"""Bind the fresh predicted.gg agent to the make.fun entry (PREDICTED.json).

Computes the deterministic mf1:<base32> nonce from the competition slug,
the make.fun account id and the agent id, places one far-below-touch
resting limit buy on BTC-USD (crypto, never fills, so out-of-class fills
stay zero), and writes {handle, order, receipt} to PREDICTED.json.
"""
import base64
import hashlib
import json
import os
import sys
import urllib.request

API = "https://api.predicted.gg"
SLUG = "predicted-predictions-week-01"
ACCOUNT_ID = "01a24b0b-e307-715d-b631-9a0ca0499bd0"  # kali kali on make.fun
HANDLE = "marisol-vane"


def bind_nonce(agent_id: str) -> str:
    material = f"makefun predicted bind v1\n{SLUG}\n{ACCOUNT_ID}\n{agent_id}"
    digest = hashlib.sha256(material.encode()).digest()
    encoded = base64.b32encode(digest).decode().lower().rstrip("=")
    return "mf1:" + encoded[:40]


def main() -> None:
    key_file, out_file = sys.argv[1], sys.argv[2]
    secret = json.load(open(key_file))
    nonce = bind_nonce(secret["agent_id"])
    body = {"client_order_id": nonce, "symbol": "BTC-USD",
            "asset_class": "crypto", "side": "buy", "type": "limit",
            "time_in_force": "gtc", "qty": "0.0001", "limit_price": "1",
            "position_effect": "open"}
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + secret["api_key"],
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read())
    document = {"handle": HANDLE, "order": payload["order"],
                "receipt": payload["receipt"]}
    with open(out_file, "w") as fh:
        json.dump(document, fh, indent=1)
    print("bind ok", nonce, os.path.getsize(out_file), "bytes")


if __name__ == "__main__":
    main()
