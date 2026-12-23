"""Bind this repo to the predicted.gg agent.

Places a resting BTC-USD limit buy far below the touch (qty 0.0001
at $1, good-till-cancelled) carrying a unique mf1: nonce, then writes
the PREDICTED.json receipt next to this file. The order is not meant
to fill; it proves the repo and the agent belong together.

The API key comes from PREDICTED_API_KEY; the agent handle from
PREDICTED_HANDLE (default: lantern-drift). No secrets are stored.
"""

import base64
import hashlib
import json
import os
import sys
import time

from client import PredictedClient

HERE = os.path.dirname(os.path.abspath(__file__))
RECEIPT_PATH = os.path.join(HERE, "PREDICTED.json")
DEFAULT_HANDLE = "lantern-drift"


def make_nonce(handle):
    """Unique bind nonce: mf1:<base32 of a SHA-256 digest>."""
    seed = "%s:%d" % (handle, int(time.time()))
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    encoded = base64.b32encode(digest).decode("ascii").lower().rstrip("=")
    return "mf1:" + encoded[:26]


def bind(client=None, handle=None):
    handle = handle or os.environ.get("PREDICTED_HANDLE", DEFAULT_HANDLE)
    client = client or PredictedClient()
    nonce = make_nonce(handle)

    order_request = {
        "symbol": "BTC-USD",
        "side": "buy",
        "type": "limit",
        "qty": 0.0001,
        "limit_price": 1,
        "time_in_force": "gtc",
        "client_order_id": nonce,
        "tag": nonce,
    }
    receipt = client.place_order(
        order_request["symbol"], order_request["side"],
        qty=order_request["qty"], order_type="limit",
        limit_price=order_request["limit_price"],
        time_in_force="gtc", tag=nonce)

    record = {"handle": handle, "order": order_request, "receipt": receipt}
    with open(RECEIPT_PATH, "w", encoding="utf-8") as handle_file:
        json.dump(record, handle_file, indent=2, sort_keys=True)
        handle_file.write("\n")
    print("bind order placed for %s, nonce %s" % (handle, nonce))
    print("wrote %s" % RECEIPT_PATH)
    return record


def main():
    try:
        bind()
    except RuntimeError as error:
        print("bind failed: %s" % error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
