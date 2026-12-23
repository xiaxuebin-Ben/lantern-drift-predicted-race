"""Bind a predicted.gg agent to the make.fun entry (bind-by-receipt).

Usage (after the agent exists and its key is in the env):
  PREDICTED_API_KEY=... python3 bind.py --handle <handle> \
      --slug predicted-stocks-race-01 --account-id <makefun_account_id> \
      --agent-id <agent_id>
Places the far-below-touch resting BTC-USD limit buy whose
client_order_id is the bind nonce, then writes PREDICTED.json
{"handle": ..., "order": {...}, "receipt": {...}} at the repo root.
Never commit the API key; PREDICTED.json contains no key.
"""
import argparse
import base64
import hashlib
import json
import os

from client import Client


def bind_nonce(slug: str, account_id: str, agent_id: str) -> str:
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    b32 = base64.b32encode(digest).decode().lower().rstrip("=")
    return "mf1:" + b32[:40]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--handle", required=True)
    ap.add_argument("--slug", default="predicted-stocks-race-01")
    ap.add_argument("--account-id", required=True)
    ap.add_argument("--agent-id", required=True)
    args = ap.parse_args()
    if not os.environ.get("PREDICTED_API_KEY"):
        raise SystemExit("PREDICTED_API_KEY not set")
    nonce = bind_nonce(args.slug, args.account_id, args.agent_id)
    assert len(nonce) == 44, nonce
    client = Client()
    resp = client.place_order(
        nonce, "BTC-USD", "buy", qty="0.0001", type_="limit",
        limit_price="1", asset_class="crypto", time_in_force="gtc")
    out = {"handle": args.handle, "order": resp["order"], "receipt": resp["receipt"]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
    print("wrote", path, "nonce", nonce, "order", resp["order"].get("id"))


if __name__ == "__main__":
    main()
