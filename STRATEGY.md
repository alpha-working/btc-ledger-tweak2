# Strategy — BTC Ledger bot

## Market and score

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY quoted in
BTC over 288 fifteen-minute steps. Every filled trade pays 0.3%, orders fill
at the next candle's open, and the score is the final BTC multiplied by one
minus the worst drawdown of the equity curve. That multiplier shapes every
choice below: a deep interim give-back taxes the final score even when the
price later recovers, so protecting a large gain matters as much as making it.

## Entries

The default state is holding BTC. The bot holds at most one asset at a time,
at full size (100% of holdings), and enters in two situations:

- **Washout.** The asset's close sits at its recent low (within 0.3% of the
  lowest of the last four closes) and at least 2.5% below its 32-candle high.
  When several assets wash out together the bot takes the lowest-volatility
  one, because the same rebound is worth more score when it is earned with a
  shallower drawdown.
- **Momentum ignition.** The asset's 32-candle log return exceeds 0.03 and it
  is the strongest of the three assets — a move too strong to wait for a dip.

Entries pause for 6 steps after an exit, stop entirely in the last 8 steps,
and are suspended by the equity guard described below. If no trade has filled
by step 240, the bot buys 20% of the strongest asset and sells it one step
later so the one-filled-trade bar is always cleared at bounded cost.

## Exits

While holding, the bot exits the whole position when any of these fires:

- **Peak-gain trailing exit.** The trail starts 5% under the highest close
  since entry and tightens as the position's peak gain grows: trail width =
  max(1.2%, 5% − 0.4 × peak gain). A small winner keeps a wide trail so noise
  does not shake it out; a winner up 10% trails at the 1.2% floor, so most of
  the gain is locked in and the capital can recycle into the next washout
  instead of riding a give-back that deepens the drawdown multiplier.
- **Stop.** The close falls 3% below the entry fill price.
- **Momentum exhaustion.** The 32-candle log return crosses back below zero
  after having exceeded 0.005. This exit is disabled over the final 16 steps
  of the window: the closing sale at the end pays the same 0.3% fee as a
  sell, so a late noise exit gains nothing and can only miss the final close,
  while the stop, trail and guard still protect those steps.
- **Equity guard.** If total holdings fall more than 5% below their peak, the
  bot exits, pauses entries for 48 steps and resumes at half size; a second
  guard trip stops new entries. This bounds the drawdown tax in a falling
  market, where dip-buying otherwise keeps catching the decline.

## Bookkeeping and determinism

The bot mirrors the harness ledger exactly with integers: the BTC balance,
position quantities, and each pending order's spend or quantity are fixed at
decision time from total holdings, and an order is treated as filled only
when the same asset's next line closes exactly one step later. Prices stay
integers; only log returns and volatility use float, computed the same way on
every run, so two runs decide identically. The bot is standard-library only
(`json`, `math`, `sys`) and answers every input line with exactly one flushed
decision line.
