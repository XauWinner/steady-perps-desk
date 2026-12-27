# steady-perps-desk

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/XauWinner/steady-perps-desk/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/XauWinner/steady-perps-desk/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Steady Perps Desk: a consistency-first crypto perpetuals bot for the predicted.gg perps week, ranked by MPPM(gamma=10) over UTC daily splits. It trades BTC, ETH and SOL perpetuals long or short on an EMA(12/48) hourly trend signal confirmed by 24h momentum, sizes volatility-targeted with a 20% per-symbol cap and 45% gross cap so effective leverage stays under 0.5x, and flattens for the rest of the UTC day at -0.4% or +0.6%. Every race order is tagged, every order response is classified, and fills and positions are re-read after each tranche. Gamma 10 punishes variance, so the desk is built to never have a bad day rather than to win a lottery.

## Run it

```sh
python3 selftest.py   # offline strategy and order-outcome guards
# live (own machine, keys via environment only, never committed):
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit8> python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=quick-sparrow-57-4571&utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
