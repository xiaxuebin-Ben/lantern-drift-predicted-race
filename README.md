# Lantern Drift — predicted.gg crypto race bot

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/xiaxuebin-Ben/lantern-drift-predicted-race/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/xiaxuebin-Ben/lantern-drift-predicted-race/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

Bounty: https://make.fun/bounty/predicted-crypto-race-01

Intraday crypto basket for the make.fun `predicted-crypto-race-01`
bounty (MPPM gamma=10, two 12h UTC splits, must beat cash). Live
board on Dec 22 evening: leader +0.086%, only 18 of 280 entries
above cash, 25th place at ~0. The paid line is a small positive
return locked in, not a lottery ticket. We trade split 2 only
(Dec 23, 08:00–20:00 CST) and keep split 1 in cash.

## Strategy

- Universe: BTC-USD / ETH-USD / SOL-USD / XRP-USD, weighted
  35/30/20/15. Market orders by notional, asset_class crypto.
- Gross exposure scaled by BTC 24h trend: 60% if up >0.5%, 40%
  neutral / no quote, 15% if down >0.5% (still enough fills to
  qualify, minimal variance). Crypto vol is ~3–4x equities, so
  gross is lower than a stocks basket at the same risk.
- Two entry tranches Dec 23: 11:30 CST 60%, 13:00 CST 40% after
  trend confirmation.
- Hard exits: portfolio +0.30% take-profit lock, -0.25% stop,
  single-name -2.0% stop. Poll every 60 s.
- Flat by 19:00 CST, one hour before the 20:00 CST deadline.
  8 buys + 4 sells = 12 fills, all tagged `mf1.<commit8>.<n>`.

## Run

- Sandbox/entrypoint: `python3 main.py` copies PREDICTED.json to
  `/output/`.
- Mock session: `python3 main.py --mock`.
- Live: `PREDICTED_API_KEY=... COMMIT8=<commit8> python3 main.py --live`
  (key from environment only, never committed).
- Bind: `python3 bind.py` places the far-below-touch resting
  BTC-USD limit order and writes PREDICTED.json.
- Tests: `python3 -m unittest discover tests`.
