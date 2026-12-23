"""Entrypoint for the predicted-crypto-race-01 basket bot.

Modes:
  python3 main.py          copy PREDICTED.json to /output/ (sandbox check)
  python3 main.py --mock   run a full mock session: 12 orders, ends flat
  python3 main.py --live   trade the race window (key from environment)

Every order is tagged mf1.<commit8>.<n> so fills can be attributed to
the submitted commit. The commit prefix comes from the COMMIT8
environment variable in live mode.
"""

import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from client import MockClient, PredictedClient, USER_AGENT
from strategy import (
    TRANCHE_FRACTIONS,
    UNIVERSE,
    entry_plan,
    gross_for_signal,
    portfolio_action,
    single_name_action,
)

HERE = os.path.dirname(os.path.abspath(__file__))
CST = timezone(timedelta(hours=8))

# Race-day schedule (Dec 23, 2026, China Standard Time).
FLAT_AT = datetime(2026, 12, 23, 19, 0, tzinfo=CST)
GATE_CHECK_AT = datetime(2026, 12, 23, 19, 30, tzinfo=CST)
SECOND_TRANCHE_DELAY = timedelta(minutes=90)
RISK_POLL_SECONDS = 60


def copy_receipt_to_output():
    """Copy PREDICTED.json next to the sandbox output, if present."""
    source = os.path.join(HERE, "PREDICTED.json")
    if not os.path.exists(source):
        print("PREDICTED.json not found; run bind.py first")
        return False
    try:
        os.makedirs("/output", exist_ok=True)
        shutil.copyfile(source, "/output/PREDICTED.json")
        print("copied PREDICTED.json to /output/")
        return True
    except OSError as error:
        print("could not copy PREDICTED.json to /output/: %s" % error)
        return False


def _position_qty(position):
    for key in ("qty", "quantity", "shares"):
        if position.get(key) is not None:
            return float(position[key])
    return 0.0


def _position_symbol(position):
    return position.get("symbol") or position.get("ticker")


class Bot:
    """Drives one race session against a live or mock client."""

    def __init__(self, client, tag_prefix="mf1.local000"):
        self.client = client
        self.tag_prefix = tag_prefix
        self._tag_counter = 0
        self._tranche_index = 0
        self.done = False
        account = client.account() or {}
        self.start_equity = float(account.get("equity") or 100000.0)

    def _next_tag(self):
        self._tag_counter += 1
        return "%s.%d" % (self.tag_prefix, self._tag_counter)

    def equity(self):
        account = self.client.account() or {}
        return float(account.get("equity") or self.start_equity)

    def enter_tranche(self, btc_24h_return=None):
        """Buy the next tranche of the basket at market, by notional."""
        if self.done or self._tranche_index >= len(TRANCHE_FRACTIONS):
            return []
        plan = entry_plan(self.start_equity, btc_24h_return,
                          tranche_index=self._tranche_index)
        placed = []
        for symbol, notional in plan:
            order = self.client.place_order(
                symbol, "buy", notional=notional,
                order_type="market", tag=self._next_tag())
            placed.append(order)
            print("buy %-8s notional %.2f tag %s"
                  % (symbol, notional, placed[-1].get("tag")))
        self._tranche_index += 1
        return placed

    def flatten(self):
        """Sell every open position in full; no re-entry afterwards."""
        placed = []
        for position in self.client.positions():
            qty = _position_qty(position)
            symbol = _position_symbol(position)
            if not symbol or qty == 0:
                continue
            side = "sell" if qty > 0 else "buy"
            order = self.client.place_order(
                symbol, side, qty=abs(qty),
                order_type="market", tag=self._next_tag())
            placed.append(order)
            print("%s %-8s qty %s tag %s"
                  % (side, symbol, abs(qty), order.get("tag")))
        self.done = True
        return placed

    def check_risk(self):
        """Apply hard exits. Returns True if the book was flattened."""
        if self.done:
            return True
        if portfolio_action(self.start_equity, self.equity()) == "flatten":
            print("portfolio exit triggered at equity %.2f" % self.equity())
            self.flatten()
            return True
        for position in self.client.positions():
            entry = position.get("avg_entry_price") or position.get("entry_price")
            mark = position.get("mark_price") or position.get("current_price")
            if entry and mark and single_name_action(float(entry), float(mark)):
                symbol = _position_symbol(position)
                qty = _position_qty(position)
                print("single-name stop: %s entry %s mark %s" % (symbol, entry, mark))
                self.client.place_order(
                    symbol, "sell", qty=abs(qty),
                    order_type="market", tag=self._next_tag())
        return False


def fetch_btc_24h_return():
    """BTC 24h return as a fraction from CoinGecko, or None on failure."""
    url = ("https://api.coingecko.com/api/v3/simple/price"
           "?ids=bitcoin&vs_currencies=usd&include_24hr_change=true")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return float(payload["bitcoin"]["usd_24h_change"]) / 100.0
    except Exception as error:  # quote is optional; neutral tier applies
        print("BTC quote unavailable (%s); using neutral exposure" % error)
        return None


def run_mock():
    client = MockClient(prices={symbol: 100.0 for symbol in UNIVERSE})
    bot = Bot(client, tag_prefix="mf1.abcdef01")
    bot.enter_tranche(btc_24h_return=0.01)
    bot.enter_tranche(btc_24h_return=0.01)
    bot.flatten()
    print("mock session: %d orders, %d open positions, equity %.2f"
          % (len(client.orders()), len(client.positions()),
             client.account()["equity"]))
    return 0 if len(client.orders()) == 12 and not client.positions() else 1


def run_live():
    commit8 = os.environ.get("COMMIT8", "").strip()
    if len(commit8) != 8:
        print("COMMIT8 env var (8 chars) is required for order tags")
        return 2
    client = PredictedClient()
    bot = Bot(client, tag_prefix="mf1." + commit8)
    print("start equity %.2f" % bot.start_equity)

    signal = fetch_btc_24h_return()
    print("BTC 24h return %s -> gross %.0f%%"
          % (signal, gross_for_signal(signal) * 100))
    bot.enter_tranche(btc_24h_return=signal)
    second_at = datetime.now(CST) + SECOND_TRANCHE_DELAY

    while not bot.done:
        now = datetime.now(CST)
        if now >= FLAT_AT:
            print("19:00 CST: flattening unconditionally")
            bot.flatten()
            break
        if bot.check_risk():
            break
        if now >= second_at and bot._tranche_index < len(TRANCHE_FRACTIONS):
            signal = fetch_btc_24h_return()
            print("second tranche, BTC 24h return %s -> gross %.0f%%"
                  % (signal, gross_for_signal(signal) * 100))
            bot.enter_tranche(btc_24h_return=signal)
        time.sleep(RISK_POLL_SECONDS)

    print("flat; equity %.2f" % bot.equity())
    wait = (GATE_CHECK_AT - datetime.now(CST)).total_seconds()
    if wait > 0:
        print("waiting %.0f s for the 19:30 gate check" % wait)
        time.sleep(wait)
    positions = client.positions()
    orders = client.orders()
    tagged = [o for o in orders
              if str(o.get("client_order_id") or o.get("tag") or "")
              .startswith("mf1." + commit8)]
    print("gate check: open positions %d, orders %d, tagged %d"
          % (len(positions), len(orders), len(tagged)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true",
                        help="run the in-memory mock session")
    parser.add_argument("--live", action="store_true",
                        help="trade live against predicted.gg")
    args = parser.parse_args(argv)

    copy_receipt_to_output()
    if args.mock:
        return run_mock()
    if args.live:
        return run_live()
    return 0


if __name__ == "__main__":
    sys.exit(main())
