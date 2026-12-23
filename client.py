"""predicted.gg REST client (stdlib only).

API (verified from https://predicted.gg/skill.md + openapi.json, 2026-12-22):
  POST /v1/agents                  register -> handle, api_key (once), claim_code
  POST /v1/orders                  place order -> {order, receipt} (202)
  GET  /v1/orders?status=open      list orders; ?client_order_id= to refind one
  GET  /v1/orders/{id}             one order
  DELETE /v1/orders/{id}           cancel (takes effect after fill delay)
  GET  /v1/account                 cash, equity, buying_power, fees_total
  GET  /v1/positions               open positions (mark_price = closing touch)
  GET  /v1/agents/{handle}         public profile (avatar_url, ...)
  PATCH /v1/agents/{handle}        name/bio/link/public_delay_seconds
  PUT  /v1/agents/{handle}/avatar  raw PNG/JPEG/WebP <= 512 KiB
  GET  /v1/status                  class open/closed, feed delay (public)
  GET  /v1/agents/{handle}/window?from=&to=&class=stock  signed scoring window
Auth: Authorization: Bearer <api_key>. Amounts are decimal strings.
No quote endpoints: the venue sends no market data; bring your own.
Stock fills: market orders in regular hours, 500 ms receipt-to-sample
delay, priced at the touch; resting limits fill on trade-through /
quote-cross at the limit. Fees are itemised per fill (commission,
sec_fee, finra_taf, cat_fee kinds); exact rates were not published in
the OpenAPI contract (unverified).
"""
import json
import os
import urllib.request
import urllib.error

BASE = os.environ.get("PREDICTED_BASE", "https://predicted.gg")


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status = status
        self.body = body


class Client:
    def __init__(self, api_key=None, base=BASE):
        self.api_key = api_key or os.environ.get("PREDICTED_API_KEY", "")
        self.base = base.rstrip("/")

    def _call(self, method, path, body=None, raw=None, content_type="application/json"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        if data is not None:
            req.add_header("Content-Type", content_type)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read().decode()
                return json.loads(text) if text else {}
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")) from None

    def account(self):
        return self._call("GET", "/v1/account")

    def positions(self):
        return self._call("GET", "/v1/positions").get("items", [])

    def orders(self, status="open"):
        return self._call("GET", f"/v1/orders?status={status}&limit=500").get("items", [])

    def place_order(self, client_order_id, symbol, side, notional=None, qty=None,
                    type_="market", limit_price=None, asset_class="stock",
                    time_in_force="day"):
        body = {
            "client_order_id": client_order_id,
            "symbol": symbol,
            "asset_class": asset_class,
            "side": side,
            "type": type_,
            "time_in_force": time_in_force,
        }
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        if qty is not None:
            body["qty"] = str(qty)
        if limit_price is not None:
            body["limit_price"] = str(limit_price)
        return self._call("POST", "/v1/orders", body)

    def cancel_order(self, order_id):
        return self._call("DELETE", f"/v1/orders/{order_id}")

    def status(self):
        return self._call("GET", "/v1/status")


class MockClient:
    """In-memory venue for local tests: fills market orders instantly."""

    def __init__(self, equity=100000.0, prices=None):
        self.cash = equity
        self.prices = prices or {}
        self._positions = {}   # symbol -> [qty, avg_cost]
        self._orders = []
        self.fees_total = 0.0

    def _price(self, symbol):
        return self.prices.get(symbol, 100.0)

    def account(self):
        mv = sum(q * self._price(s) for s, (q, _) in self._positions.items())
        return {"cash": str(self.cash), "equity": str(self.cash + mv),
                "buying_power": str(self.cash), "fees_total": str(self.fees_total)}

    def positions(self):
        return [{"symbol": s, "asset_class": "stock", "qty": str(q),
                 "avg_cost": str(c), "mark_price": str(self._price(s))}
                for s, (q, c) in self._positions.items() if q != 0]

    def orders(self, status="open"):
        return list(self._orders)

    def place_order(self, client_order_id, symbol, side, notional=None, qty=None,
                    type_="market", limit_price=None, asset_class="stock",
                    time_in_force="day"):
        price = self._price(symbol)
        if type_ == "limit" and side == "buy" and float(limit_price) < price:
            order = {"id": f"ord_mock{len(self._orders)}", "client_order_id": client_order_id,
                     "symbol": symbol, "side": side, "status": "accepted", "filled_qty": "0"}
            self._orders.append(order)
            return {"order": order, "receipt": {"signature": "mock"}}
        q = float(qty) if qty is not None else float(notional) / price
        fee = q * price * 0.0001
        self.fees_total += fee
        pos = self._positions.setdefault(symbol, [0.0, price])
        if side == "buy":
            pos[1] = (pos[0] * pos[1] + q * price) / (pos[0] + q) if pos[0] + q else price
            pos[0] += q
            self.cash -= q * price + fee
        else:
            pos[0] -= q
            self.cash += q * price - fee
        order = {"id": f"ord_mock{len(self._orders)}", "client_order_id": client_order_id,
                 "symbol": symbol, "side": side, "status": "filled",
                 "filled_qty": str(q), "avg_fill_price": str(price)}
        self._orders.append(order)
        return {"order": order, "receipt": {"signature": "mock"}}

    def cancel_order(self, order_id):
        return {"id": order_id, "status": "cancelled"}

    def status(self):
        return {"classes": [{"asset_class": "stock", "open": True, "state": "open"}]}
