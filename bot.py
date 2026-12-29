#!/usr/bin/env python3
"""Slow TSMOM paper-trading bot for predicted.gg crypto perps.

Strategy v5 (predicted-crypto-week-02, "preserve score" objective chosen
2026-12-29 after the v4 lesson). Method learned and adapted, not
improvised: Moskowitz-Ooi-Pedersen time-series momentum with a
volatility target, sized for the MPPM gamma=10 score.

Why v4 was replaced: its 24h momentum formation sits in the dead zone
between short-horizon reversal (1-4h) and momentum (1-4 weeks). On
180 days of Hyperliquid 1h data the 24h sign persisted only 46-47% of
the time and v4's rolling 7-day median return was -0.19% (31% win
rate), below a random-sign control. Chasing yesterday's move has no
counterparty paying for it.

v5 design (parameters from tsmom_backtest.py, train/test split plus
rolling 7-day windows; the L21 deadband-0.5% variant was the best
diagnostic: train +2.91%, test +6.94%, 7d median +0.15%, 59% win):
- Direction per coin = sign of trailing 21-day log return. L21 flips
  about one coin per week, so the book is stable inside a 7-day round
  (L14 flips faster; L30 is near-static and currently conflicts with
  the 14-day signal in a bear-market bounce). No discretionary
  override when horizons disagree: overriding would be improvisation.
- Weights w_i = k * s_i / sigma_i, sigma_i = trailing-30d annualized
  vol; k solves estimated portfolio vol (average pairwise correlation
  of trailing-30d daily returns) to a 10% annualized target. At
  gamma=10 the optimal vol target is Sharpe/gamma, roughly 5-10%;
  v4's 28% gross paid about 0.27%/week of variance penalty.
- Per-coin cap 10% of equity, gross cap 20%.
- Deadband 0.5% of equity: the deadband must scale with position size.
  TSMOM targets are ~3% of equity per coin, so v4's 2.2% deadband
  blocked most entries and halved realized exposure.
- Funding guardrail only, not alpha: a coin whose direction would pay
  extreme funding (|rate| >= 0.005%/h on the paying side) is zeroed.
  Backtest showed the filter's effect is about zero; it is a brake,
  not a signal.
- Execution: position-aware delta rebalancing hourly, partial
  adjustment (60% of delta; full close when the target is zero),
  single-order cap 15% of equity. GETs retry on connection drops;
  order POSTs never retry, so a dropped response cannot double-submit.
  Market-data failures fail closed: no orders, logged reason.
Paper only. API key from env PREDICTED_API_KEY, never committed.
"""
import json, math, os, statistics, subprocess, sys, time, urllib.request

API = "https://api.predicted.gg"
KEY = os.environ.get("PREDICTED_API_KEY", "")
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE"]
SYMBOLS = [f"{c}-PERP.HYPERLIQUID" for c in COINS]
FORMATION_DAYS = 21        # TSMOM lookback; sign of trailing return
VOL_TARGET = 0.10          # annualized portfolio vol target (gamma=10)
GROSS = 0.20               # total gross exposure cap, fraction of equity
COIN_CAP = 0.10            # per-coin cap, fraction of equity
DEADBAND = 0.005           # skip rebalances smaller than 0.5% of equity
PARTIAL = 0.6              # fraction of delta traded for adds/trims
MAX_ORDER = 0.15           # single order cap, fraction of equity
FUNDING_GUARD = 5e-5       # zero a coin paying >= 0.005%/h funding
HISTORY_DAYS = 32          # candles fetched: 30d vol/corr + buffer


def call(method, path, body=None):
    # Retry GETs only: a dropped POST response may still have been
    # accepted, and resubmitting would double the order.
    attempts = 4 if method == "GET" else 1
    last = None
    for i in range(attempts):
        req = urllib.request.Request(API + path, method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "User-Agent": "predicted-perps-week-01-starter"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as exc:
            last = exc
            if i + 1 < attempts:
                time.sleep(2 * (i + 1))
    raise last


def hl_post(body):
    out = subprocess.run(["curl", "-s", "-X", "POST",
        "https://api.hyperliquid.xyz/info", "-H", "Content-Type: application/json",
        "-d", json.dumps(body)], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def fetch_market():
    """Return (closes, funding) aligned hourly closes per coin.

    Raises on any malformed/short response so the caller fails closed
    with no orders instead of trading on partial data.
    """
    now = int(time.time() * 1000)
    raw = {}
    for coin in COINS:
        rows = None
        for _ in range(3):
            try:
                rows = hl_post({"type": "candleSnapshot", "req": {
                    "coin": coin, "interval": "1h",
                    "startTime": now - HISTORY_DAYS * 86400 * 1000,
                    "endTime": now}})
                break
            except Exception:
                time.sleep(2)
        if not isinstance(rows, list) or len(rows) < 31 * 24:
            raise RuntimeError(f"candle data short/malformed for {coin}")
        raw[coin] = {int(x["t"]): float(x["c"]) for x in rows}
    ts = sorted(set.intersection(*[set(raw[c]) for c in COINS]))
    if len(ts) < 31 * 24:
        raise RuntimeError("aligned candle history too short")
    closes = {c: [raw[c][t] for t in ts] for c in COINS}
    if any(p <= 0 for c in COINS for p in closes[c][-720:]):
        raise RuntimeError("non-positive close in history")
    funding = {}
    try:
        meta, ctxs = hl_post({"type": "metaAndAssetCtxs"})
        for asset, ctx in zip(meta["universe"], ctxs):
            if asset["name"] in COINS:
                funding[asset["name"]] = float(ctx["funding"])
    except Exception:
        funding = {}  # guardrail is optional; absence must not block
    return closes, funding


def _corr(xs, ys):
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) *
                    sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def target_fracs(closes, funding):
    """Signed target exposure fractions, replicating the backtest.

    sigma: trailing 720h log-return vol, annualized. rho: average
    pairwise correlation of trailing-30d daily returns. k solves the
    estimated portfolio vol to VOL_TARGET; caps applied after.
    """
    signs, sigmas = {}, {}
    for coin in COINS:
        px = closes[coin]
        lookback = FORMATION_DAYS * 24
        r = math.log(px[-1] / px[-1 - lookback])
        s = 1.0 if r > 0 else (-1.0 if r < 0 else 0.0)
        fr = funding.get(coin)
        if fr is not None and ((s > 0 and fr >= FUNDING_GUARD) or
                               (s < 0 and fr <= -FUNDING_GUARD)):
            s = 0.0
        signs[coin] = s
        lr = [math.log(px[i] / px[i - 1]) for i in range(len(px) - 719, len(px))]
        mean = statistics.mean(lr)
        var = max(statistics.mean([x * x for x in lr]) - mean * mean, 0.0)
        sigmas[coin] = math.sqrt(var) * math.sqrt(24 * 365)
    daily = {c: [math.log(closes[c][-1 - 24 * j] / closes[c][-1 - 24 * (j + 1)])
                 for j in range(29, -1, -1)] for c in COINS}
    pairs = [_corr(daily[a], daily[b])
             for x, a in enumerate(COINS) for b in COINS[x + 1:]]
    rho = statistics.mean(pairs) if pairs else 0.7
    ss = sum(v * v for v in signs.values())
    tot = sum(signs.values())
    denom = math.sqrt(max(ss + rho * (tot * tot - ss), 1e-9))
    k = VOL_TARGET / denom
    fracs = {c: (k * signs[c] / sigmas[c] if sigmas[c] > 0 else 0.0)
             for c in COINS}
    fracs = {c: max(-COIN_CAP, min(COIN_CAP, v)) for c, v in fracs.items()}
    gross = sum(abs(v) for v in fracs.values())
    if gross > GROSS:
        fracs = {c: v * GROSS / gross for c, v in fracs.items()}
    return fracs, signs, sigmas, rho


def main():
    dry = "--live" not in sys.argv
    try:
        closes, funding = fetch_market()
    except Exception as exc:
        print(f"market data failed closed, no orders: {exc}")
        return
    acct = call("GET", "/v1/account") if KEY else {"equity": "100000"}
    equity = float(acct.get("equity", 100000))
    positions = {}
    if KEY:
        for item in call("GET", "/v1/positions").get("items", []):
            positions[str(item["symbol"])] = float(item.get("qty") or 0.0)
    print(f"equity={equity:.2f} dry={dry} positions={positions}")
    fracs, signs, sigmas, rho = target_fracs(closes, funding)
    print(f"rho={rho:.2f} signs={signs} "
          f"sigma=" + " ".join(f"{c}:{sigmas[c]:.0%}" for c in COINS))
    seq = int(time.time())
    for coin, sym in zip(COINS, SYMBOLS):
        mid = closes[coin][-1]
        current_value = positions.get(sym, 0.0) * mid
        target_value = equity * fracs[coin]
        delta = target_value - current_value
        trade = delta if target_value == 0.0 else delta * PARTIAL
        trade = max(-equity * MAX_ORDER, min(equity * MAX_ORDER, trade))
        print(f"{coin} mid={mid} sign={signs[coin]:+.0f} "
              f"funding={funding.get(coin, float('nan')):+.2e} "
              f"target={target_value:.2f} current={current_value:.2f} "
              f"delta={delta:.2f} trade={trade:.2f}")
        if dry or abs(trade) < equity * DEADBAND:
            continue
        seq += 1
        commit8 = os.environ.get("MF_COMMIT8", "00000000")[:8]
        order = {"client_order_id": f"mf1.{commit8}.{seq}",
                 "symbol": sym, "asset_class": "crypto",
                 "side": "buy" if trade > 0 else "sell",
                 "notional": f"{abs(trade):.2f}", "type": "market",
                 "time_in_force": "gtc"}
        try:
            print(call("POST", "/v1/orders", order))
        except Exception as exc:
            print(f"{coin} order refused: {exc}")


if __name__ == "__main__":
    main()
