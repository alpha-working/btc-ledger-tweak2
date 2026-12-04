# BTC Ledger bot

[![make.fun competition](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/alpha-working/btc-ledger-tweak2/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/alpha-working/btc-ledger-tweak2/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)


A standard-library Python bot for the make.fun BTC Ledger bounty
(`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`). It reads one
JSON candle line per step on stdin and answers each with one JSON decision
line on stdout, trading ETH, SOL and RAY against BTC.

See [STRATEGY.md](STRATEGY.md) for how the bot decides: washout and
momentum-ignition entries, a peak-gain trailing exit that locks in large
winners and recycles capital into the next dip, a momentum-exhaustion exit, a
stop, and an equity drawdown guard.

Run it the way the grader does:

```sh
python3 -P -s main.py < candles.ndjson
```
