"""Entrypoint.

Sandbox mode (default, no args): copy PREDICTED.json to /output/.
Live mode (--live): run the trading loop against predicted.gg.
Mock mode (--mock): run one full simulated session locally.

Live env:
  PREDICTED_API_KEY  agent key (never committed)
  COMMIT8            first 8 hex of the submitted commit (order tag);
                     falls back to `git rev-parse HEAD`
Race window 2026-12-22T12:00Z to 2026-12-23T12:00Z (20:00 CST both
days). We trade split 2 only: entries 11:30 CST (60%) + 13:00 CST
(40%) on Dec 23, poll every 60 s, flatten by 19:00 CST, one hour
before the deadline. Schedule in Asia/Shanghai time below.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from client import Client, MockClient
from strategy import UNIVERSE, Config, entry_plan, name_should_exit, portfolio_action

CST = ZoneInfo("Asia/Shanghai")
SESSION_DATE = (2026, 12, 23)  # split-2 trading day
TAG_RE = re.compile(r"^mf1\.[0-9a-f]{8}\.\d+$")


def copy_predicted():
    src = "/bot/PREDICTED.json" if os.path.exists("/bot/PREDICTED.json") else \
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(src, "/output/PREDICTED.json")


def commit8():
    env = os.environ.get("COMMIT8", "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{8}", env):
        return env
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True,
            cwd=os.path.dirname(os.path.abspath(__file__))).strip()
        return out[:8]
    except Exception:
        return "00000000"


class Bot:
    def __init__(self, client, tag_prefix=None, cfg=Config(), log=print):
        self.client = client
        self.cfg = cfg
        self.log = log
        self.tag_prefix = tag_prefix or f"mf1.{commit8()}"
        self.counter = 0
        self.entry_equity = None
        self.tranches_done = 0

    def _tag(self):
        self.counter += 1
        tag = f"{self.tag_prefix}.{self.counter}"
        assert TAG_RE.match(tag), tag
        return tag

    def equity(self):
        return float(self.client.account()["equity"])

    def enter_tranche(self, btc_24h_return=None):
        equity = self.equity()
        if self.entry_equity is None:
            self.entry_equity = equity
        placed = []
        plan = entry_plan(equity, btc_24h_return, self.cfg,
                          tranche_index=self.tranches_done)
        self.tranches_done += 1
        for symbol, notional in plan:
            resp = self.client.place_order(self._tag(), symbol, "buy", notional=notional,
                                          asset_class="crypto")
            placed.append(resp["order"])
            self.log(f"buy {symbol} ${notional:.2f} -> {resp['order'].get('status')}")
        return placed

    def check_exits(self):
        """Per-name stops + portfolio stop/take. Returns True if flattened."""
        equity = self.equity()
        if self.entry_equity and portfolio_action(self.entry_equity, equity, self.cfg):
            self.log(f"portfolio exit: equity {equity:.2f} vs entry {self.entry_equity:.2f}")
            self.flatten()
            return True
        for pos in self.client.positions():
            mark = float(pos["mark_price"]) if pos.get("mark_price") else None
            if float(pos["qty"]) > 0 and name_should_exit(float(pos["avg_cost"]), mark, self.cfg):
                self.log(f"name stop: {pos['symbol']} avg {pos['avg_cost']} mark {mark}")
                self.client.place_order(self._tag(), pos["symbol"], "sell", qty=pos["qty"],
                                           asset_class="crypto")
        return False

    def flatten(self):
        sold = []
        for pos in self.client.positions():
            qty = float(pos["qty"])
            if qty > 0:
                resp = self.client.place_order(self._tag(), pos["symbol"], "sell", qty=pos["qty"],
                                           asset_class="crypto")
                sold.append(resp["order"])
                self.log(f"sell {pos['symbol']} qty {pos['qty']} -> {resp['order'].get('status')}")
        return sold


def btc_24h_return():
    """Best-effort BTC 24h return from CoinGecko public API. None on failure."""
    try:
        import urllib.request
        url = ("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin"
               "&vs_currencies=usd&include_24hr_change=true")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
        return float(data["bitcoin"]["usd_24h_change"]) / 100.0
    except Exception:
        return None


def run_live():
    if not os.environ.get("PREDICTED_API_KEY"):
        sys.exit("PREDICTED_API_KEY not set")
    bot = Bot(Client())
    print("tag prefix", bot.tag_prefix, "equity", bot.equity(), flush=True)
    y, m, d = SESSION_DATE
    # All schedule times CST on Dec 23 (split 2: 08:00-20:00 CST).
    plan = [(datetime(y, m, d, 11, 30, tzinfo=CST), "enter"),
            (datetime(y, m, d, 13, 0, tzinfo=CST), "enter"),
            (datetime(y, m, d, 19, 0, tzinfo=CST), "flatten")]
    done = set()
    while True:
        now = datetime.now(CST)
        for i, (when, action) in enumerate(plan):
            if now >= when and i not in done:
                done.add(i)
                if action == "enter":
                    sig = btc_24h_return()
                    print(f"{now:%H:%M} CST enter tranche, BTC 24h return {sig}",
                          flush=True)
                    bot.enter_tranche(sig)
                else:
                    print(f"{now:%H:%M} ET flatten", flush=True)
                    bot.flatten()
                    print("final equity", bot.equity(), flush=True)
                    return
        if bot.entry_equity is not None and bot.check_exits():
            print("flattened by risk rule, final equity", bot.equity(), flush=True)
            return
        time.sleep(60)


def run_mock():
    prices = {s: 100.0 for s in UNIVERSE}
    client = MockClient(prices=prices)
    bot = Bot(client, tag_prefix="mf1.abcdef01")
    bot.enter_tranche(btc_24h_return=0.01)
    bot.enter_tranche(btc_24h_return=0.01)
    print("positions", len(client.positions()), "equity", bot.equity())
    bot.flatten()
    print("after flatten positions", len(client.positions()), "equity", bot.equity())
    print("orders", len(client.orders()))


if __name__ == "__main__":
    if "--live" in sys.argv:
        run_live()
    elif "--mock" in sys.argv:
        run_mock()
    else:
        copy_predicted()
