# predicted-crypto-bot

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/guhanxiao/predicted-crypto-bot/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard)
[![reward](https://make.fun/badge/predicted-crypto-week-02/guhanxiao/predicted-crypto-bot/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

Momentum paper-trading bot for predicted.gg crypto markets (make.fun
predicted-crypto-week-02). Five perpetuals (BTC/ETH/SOL/XRP/DOGE),
24h momentum signal with a 1.1% entry threshold and strength-weighted
targets (full size at a 3.0% move, max 9% of equity per symbol, 28%
total gross cap), an anti-flip guard (a 1.4% opposite move is required
to reverse a position; weak opposite signals only flatten), and
position-aware delta rebalancing hourly with partial adjustment and a
wide 2.2%-of-equity deadband so only genuine signal changes trade.

Parameters come from a 180-day offline backtest with a train/test
split: widening the deadband was the single strongest change (turnover
halved, shallower drawdown), while regime gates, mean-reversion
switching and equity drawdown stops were rejected out-of-sample.
Paper only, no real money. The API key is read from the environment
and never committed.

Run: `PREDICTED_API_KEY=<key> MF_COMMIT8=<commit8> python3 bot.py --live`
(dry-run without `--live`).
