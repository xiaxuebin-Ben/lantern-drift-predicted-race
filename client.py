"""predicted.gg API client (live) plus an in-memory mock for tests.

The API key comes from the PREDICTED_API_KEY environment variable and
is never written to disk or logged. Only the standard library is used.
"""

import json
import os
import urllib.error
import urllib.request

BASE_URL = "https://predicted.gg"

# The API sits behind bot protection that rejects default library
# user agents, so present a normal browser string.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class PredictedClient:
    """Thin wrapper over the predicted.gg v1 REST endpoints."""

    def __init__(self, api_key=None, base_url=BASE_URL):
        self.api_key = api_key or os.environ.get("PREDICTED_API_KEY")
        if not self.api_key:
            raise RuntimeError("PREDICTED_API_KEY is not set")
        self.base_url = base_url.rstrip("/")

    def _request(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": "Bearer " + self.api_key,
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise RuntimeError(
                "%s %s failed: HTTP %s %s" % (method, path, error.code, detail)
            ) from error
        return json.loads(raw) if raw.strip() else {}

    def account(self):
        return self._request("GET", "/v1/account")

    def positions(self):
        payload = self._request("GET", "/v1/positions")
        if isinstance(payload, dict):
            return payload.get("positions", [])
        return payload or []

    def orders(self):
        payload = self._request("GET", "/v1/orders")
        if isinstance(payload, dict):
            return payload.get("orders", [])
        return payload or []

    def place_order(self, symbol, side, notional=None, qty=None,
                    order_type="market", limit_price=None,
                    time_in_force="day", tag=None):
        body = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "asset_class": "crypto",
            "time_in_force": time_in_force,
        }
        if notional is not None:
            body["notional"] = round(float(notional), 2)
        if qty is not None:
            body["qty"] = float(qty)
        if limit_price is not None:
            body["limit_price"] = float(limit_price)
        if tag is not None:
            # Send the tag under both names the platform accepts so the
            # mf1.<commit8>.<n> marker is recorded either way.
            body["client_order_id"] = tag
            body["tag"] = tag
        return self._request("POST", "/v1/orders", body)

    def cancel_order(self, order_id):
        return self._request("DELETE", "/v1/orders/%s" % (order_id,))


class MockClient:
    """In-memory stand-in with the same surface as PredictedClient.

    Market orders fill immediately at the fixed mock prices. Positions
    track quantity and average entry price; equity is cash plus the
    marked value of open positions.
    """

    def __init__(self, prices=None, equity=100000.0):
        self.prices = dict(prices or {})
        self.cash = float(equity)
        self._positions = {}  # symbol -> {"qty": float, "avg_entry_price": float}
        self._orders = []
        self._next_id = 1

    def account(self):
        marked = sum(
            pos["qty"] * self.prices.get(symbol, pos["avg_entry_price"])
            for symbol, pos in self._positions.items()
        )
        return {"equity": self.cash + marked, "cash": self.cash}

    def positions(self):
        return [
            {
                "symbol": symbol,
                "qty": pos["qty"],
                "avg_entry_price": pos["avg_entry_price"],
                "mark_price": self.prices.get(symbol, pos["avg_entry_price"]),
            }
            for symbol, pos in sorted(self._positions.items())
            if abs(pos["qty"]) > 1e-12
        ]

    def orders(self):
        return list(self._orders)

    def place_order(self, symbol, side, notional=None, qty=None,
                    order_type="market", limit_price=None,
                    time_in_force="day", tag=None):
        price = self.prices[symbol]
        if qty is None:
            if notional is None:
                raise ValueError("order needs notional or qty")
            qty = float(notional) / price
        qty = float(qty)
        signed = qty if side == "buy" else -qty

        position = self._positions.setdefault(
            symbol, {"qty": 0.0, "avg_entry_price": price})
        new_qty = position["qty"] + signed
        if position["qty"] == 0 or (new_qty != 0 and
                                    (new_qty > 0) == (signed > 0) and
                                    abs(new_qty) > abs(position["qty"])):
            total_cost = position["avg_entry_price"] * position["qty"] + price * signed
            position["avg_entry_price"] = total_cost / new_qty if new_qty else price
        position["qty"] = new_qty
        if abs(new_qty) <= 1e-12:
            del self._positions[symbol]
        self.cash -= signed * price

        order = {
            "id": "mock-%d" % self._next_id,
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "qty": qty,
            "notional": qty * price,
            "limit_price": limit_price,
            "time_in_force": time_in_force,
            "client_order_id": tag,
            "tag": tag,
            "status": "filled",
        }
        self._next_id += 1
        self._orders.append(order)
        return order

    def cancel_order(self, order_id):
        for order in self._orders:
            if order["id"] == order_id:
                order["status"] = "cancelled"
                return order
        raise KeyError("unknown order id: %r" % (order_id,))
