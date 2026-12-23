"""Crypto basket strategy for make.fun predicted-crypto-race-01.

MPPM(gamma=10) over two 12h UTC splits; we trade only split 2
(2026-12-23 00:00-12:00 UTC = 08:00-20:00 CST), split 1 stays cash.
At small returns MPPM is near-linear, so the game is: deploy real
size, lock a small gain fast, never give it back. Live board at
2026-12-22 20:56 CST: leader +0.086% (69 fills), only 18 of 280
entries above cash, 25th place at ~0. Paid line is a small positive
return, not a moonshot.

Crypto vol is ~3-4x equities (BTC daily sigma ~2-3%), so gross is
scaled down vs the stocks bot: 60/40/15% by BTC 24h trend, basket
BTC/ETH/SOL/XRP weighted 35/30/20/15. Take-profit +0.30% of equity
(~+0.5-0.75% basket move at 40-60% gross), stop -0.25%, per-name
stop -2.0%. Flat by 19:00 CST, one hour before the 20:00 deadline.
"""
from dataclasses import dataclass

UNIVERSE = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"]
WEIGHTS = {"BTC-USD": 0.35, "ETH-USD": 0.30, "SOL-USD": 0.20, "XRP-USD": 0.15}


@dataclass(frozen=True)
class Config:
    gross_strong: float = 0.60    # BTC 24h return > +0.5%
    gross_neutral: float = 0.40   # -0.5% .. +0.5% (or no quote)
    gross_weak: float = 0.15      # BTC 24h return < -0.5%: qualify, stay small
    portfolio_stop: float = -0.0025   # flatten all at -0.25% from entry equity
    portfolio_take: float = 0.0030    # flatten all at +0.30% (lock it in)
    name_stop: float = -0.020         # sell a name down 2.0% from avg cost
    tranche_weights: tuple = (0.6, 0.4)  # 10:00 CST 60%, 11:30 CST 40%


def gross_for_signal(btc_24h_return, cfg: Config = Config()) -> float:
    if btc_24h_return is None:
        return cfg.gross_neutral
    if btc_24h_return > 0.005:
        return cfg.gross_strong
    if btc_24h_return < -0.005:
        return cfg.gross_weak
    return cfg.gross_neutral


def entry_plan(equity: float, btc_24h_return, cfg: Config = Config(),
               tranche_index: int = 0):
    """Return [(symbol, notional_usd), ...] for one tranche."""
    gross = gross_for_signal(btc_24h_return, cfg)
    weight = cfg.tranche_weights[tranche_index]
    return [(s, round(equity * gross * weight * WEIGHTS[s], 2)) for s in UNIVERSE]


def portfolio_action(entry_equity: float, equity: float, cfg: Config = Config()):
    """'flatten' if stop/take hit, else None."""
    if entry_equity <= 0:
        return None
    r = equity / entry_equity - 1.0
    eps = 1e-9
    if r <= cfg.portfolio_stop + eps or r >= cfg.portfolio_take - eps:
        return "flatten"
    return None


def name_should_exit(avg_cost: float, mark_price, cfg: Config = Config()) -> bool:
    if not mark_price or avg_cost <= 0:
        return False
    return mark_price / avg_cost - 1.0 <= cfg.name_stop
