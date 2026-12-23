"""Basket strategy for predicted-crypto-race-01.

Four-name crypto basket, gross exposure scaled by the BTC 24h trend,
entered in two tranches, with hard portfolio and single-name exits.
Pure functions only: no I/O, no network, easy to unit test.
"""

UNIVERSE = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"]

WEIGHTS = {
    "BTC-USD": 0.35,
    "ETH-USD": 0.30,
    "SOL-USD": 0.20,
    "XRP-USD": 0.15,
}

# Entry is split so the second tranche can be resized or skipped if
# the trend rolls over after the first fill.
TRANCHE_FRACTIONS = [0.60, 0.40]

# Gross exposure tiers, keyed off BTC's trailing 24h return.
STRONG_TREND = 0.01    # >= +1% over 24h
WEAK_TREND = -0.01     # <= -1% over 24h
GROSS_STRONG = 0.60
GROSS_NEUTRAL = 0.40
GROSS_WEAK = 0.15

# Hard exits, as fractions of starting equity / entry price.
TAKE_PROFIT = 0.0030   # +0.30% portfolio: lock it in and stop
STOP_LOSS = -0.0025    # -0.25% portfolio: cut and stop
SINGLE_NAME_STOP = -0.02  # -2.0% on one name: sell that name only


def gross_for_signal(btc_24h_return):
    """Gross exposure fraction for a BTC 24h return (None = no quote)."""
    if btc_24h_return is None:
        return GROSS_NEUTRAL
    if btc_24h_return >= STRONG_TREND:
        return GROSS_STRONG
    if btc_24h_return <= WEAK_TREND:
        return GROSS_WEAK
    return GROSS_NEUTRAL


def entry_plan(equity, btc_24h_return, tranche_index=0):
    """Return [(symbol, notional), ...] for one entry tranche.

    Notional per name = equity * gross * tranche fraction * weight.
    Symbols come back in UNIVERSE order.
    """
    if tranche_index < 0 or tranche_index >= len(TRANCHE_FRACTIONS):
        raise ValueError("tranche_index out of range: %r" % (tranche_index,))
    budget = equity * gross_for_signal(btc_24h_return) * TRANCHE_FRACTIONS[tranche_index]
    return [(symbol, budget * WEIGHTS[symbol]) for symbol in UNIVERSE]


def portfolio_action(start_equity, current_equity):
    """Return 'flatten' when a hard portfolio exit triggers, else None."""
    if not start_equity:
        return None
    change = (current_equity - start_equity) / start_equity
    if change >= TAKE_PROFIT or change <= STOP_LOSS:
        return "flatten"
    return None


def single_name_action(entry_price, mark_price):
    """Return 'sell' when one position breaches its stop, else None."""
    if not entry_price or mark_price is None:
        return None
    if (mark_price - entry_price) / entry_price <= SINGLE_NAME_STOP:
        return "sell"
    return None
