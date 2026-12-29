"""Entry point for the predicted-crypto-week-02 paper-trading bot.

Two modes, chosen by environment so the same file works in both places:

* Sandbox (make.fun program/v1): no network, no secrets. We only prove the
  entry is well formed by copying PREDICTED.json to the output directory and
  sanity-checking the strategy parameters in bot.py import cleanly.
* Live (our own infrastructure): when PREDICTED_API_KEY is set and --live is
  passed, delegate to bot.main(), which reads Hyperliquid hourly candles,
  applies slow TSMOM and places small paper orders on predicted.gg.

Strategy recap (see bot.py): five perpetuals (BTC/ETH/SOL/XRP/DOGE),
direction from the sign of the trailing 21-day return, inverse-vol
weights scaled to a 10% annualized vol target (sized for the MPPM
gamma=10 score), per-coin cap 10% of equity, gross cap 20%, funding
extremes zeroed as a guardrail only, and position-aware delta
rebalancing hourly with partial adjustment and a 0.5%-of-equity
deadband that scales with the smaller position size. Paper money
only; the API key comes from the environment, never committed.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


def sandbox_copy() -> int:
    """Copy PREDICTED.json from the repo root to the sandbox output dir."""
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    try:
        payload = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"PREDICTED.json unreadable in {bot_dir}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or not payload:
        print("PREDICTED.json is empty or not an object", file=sys.stderr)
        return 1
    shutil.copyfile(src, dst)
    print(f"copied PREDICTED.json ({len(payload)} keys) to {dst}")
    return 0


def check_strategy_params() -> None:
    """Fail fast in the sandbox if bot.py parameters drift out of bounds."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bot

    assert 0 < bot.GROSS <= 0.25, "gross cap too large for gamma=10 sizing"
    assert 0 < bot.COIN_CAP <= 0.25, "per-coin cap too large"
    assert 7 <= bot.FORMATION_DAYS <= 30, "formation outside the slow band"
    assert 0 < bot.VOL_TARGET <= 0.20, "vol target too large for gamma=10"
    assert len(bot.SYMBOLS) == len(bot.COINS) >= 3, "universe mismatch"
    # DEADBAND must stay positive (else hourly checks churn on noise) yet
    # well below a typical ~3% per-coin target (else entries get blocked,
    # the v4 failure mode at low position size).
    assert 0 < bot.DEADBAND < bot.COIN_CAP, "deadband out of range"
    assert bot.FUNDING_GUARD > 0, "funding guardrail must be positive"


def main() -> int:
    check_strategy_params()
    if "--live" in sys.argv and os.environ.get("PREDICTED_API_KEY"):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import bot

        bot.main()
        return 0
    return sandbox_copy()


if __name__ == "__main__":
    raise SystemExit(main())
