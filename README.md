# predicted-crypto-bot

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/guhanxiao/predicted-crypto-bot/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard)
[![reward](https://make.fun/badge/predicted-crypto-week-02/guhanxiao/predicted-crypto-bot/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

Slow TSMOM paper-trading bot for predicted.gg crypto markets
(make.fun predicted-crypto-week-02). Five perpetuals
(BTC/ETH/SOL/XRP/DOGE); direction from the sign of the trailing
21-day return (Moskowitz-Ooi-Pedersen time-series momentum),
inverse-volatility weights scaled to a 10% annualized vol target
(sized for the MPPM gamma=10 score), per-coin cap 10% of equity,
gross cap 20%, extreme funding zeroed as a guardrail only, and
position-aware delta rebalancing hourly with partial adjustment and
a 0.5%-of-equity deadband.

This replaced a 24h-momentum version after live trading and a
180-day offline backtest agreed: the 24h formation sits between
short-horizon reversal and weekly momentum, its sign persisted only
46-47% of the time, and its rolling 7-day median was negative. The
slow TSMOM variant was the one method that stayed positive across
train/test splits and rolling 7-day windows. Paper only, no real
money. The API key is read from the environment and never committed.

Run: `PREDICTED_API_KEY=<key> MF_COMMIT8=<commit8> python3 bot.py --live`
(dry-run without `--live`).
