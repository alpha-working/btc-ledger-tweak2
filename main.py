# BTC Ledger bot: washout entries with a peak-gain trailing exit.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line arrives on stdin and
# exactly one JSON decision line leaves on stdout, flushed before the next line
# is read. Prices are integer strings of pBTC per whole unit and volume is
# always "0". A decision is {"action":"hold"}, {"action":"buy","pct":N} or
# {"action":"sell","pct":N} for a whole-number N from 20 to 100. An order
# decided on one candle fills at the open of that asset's next candle after a
# 0.3% fee, and it is rejected when that asset has no candle at the next step.
# The score is the final BTC times one minus the worst drawdown, and an entry
# with no filled trade of its own takes no prize.
#
# Strategy in brief: hold BTC by default and trade one asset at a time at full
# size. Enter on a washout (the close sits at its recent low and at least 2.5%
# under its 32-candle high, preferring the calmest such asset) or on a strong
# momentum ignition (32-candle log return above 0.03, strongest asset only).
# While holding, leave on a 3% stop under the entry fill, on momentum
# exhaustion (the 32-candle return falls back under zero after being
# positive), or on a trailing exit whose width ratchets with the position's
# peak gain: the trail starts 5% under the peak close and tightens by 0.4
# points per point of peak gain, down to a 1.2% floor, so a large winner is
# locked in early and its capital can recycle into the next washout instead of
# riding a deep give-back that would tax the score through the drawdown
# multiplier. An equity guard exits and pauses entries for 48 steps if total
# holdings fall more than 5% under their peak, resuming at half size, and a
# second guard trip stops new entries. Entries pause 6 steps after an exit,
# none start in the last 8 steps, and the exhaustion exit is disabled over
# the final 16 steps of the 288-step window (the end sale pays the same fee
# as a sell, so a late noise exit only risks missing the close; the stop,
# trail and guard still protect those steps). If nothing has filled by step
# 240 the bot buys 20% of the strongest asset and sells it a step later, so
# the one-filled-trade bar is always cleared at bounded cost.
#
# Bookkeeping: the ledger is mirrored exactly with integers (BTC balance,
# position quantities, and the pending order's spend or quantity fixed at
# decision time from total holdings), so the equity peak and guard see the
# same numbers the scorer does. A pending order fills only when the same
# asset's next line closes exactly one step (15 minutes) later; a later line
# means rejection and nothing changed. Prices stay integers and only log
# returns and volatility use float, computed identically on every run, so two
# runs decide identically.

import json
import math
import sys

STEP_MS = 15 * 60_000
ASSETS = ("ETH", "SOL", "RAY")
START_PBTC = 1_000_000_000_000
LOOKBACK = 32
DIP_DEPTH = 0.025
DIP_LOW_TOL = 1.003
IGNITION = 0.03
EXHAUST_ARM = 0.005
TRAIL_BASE = 0.05
TRAIL_SLOPE = 0.4
TRAIL_FLOOR = 0.012
STOP = 0.03
COOLDOWN = 6
GUARD_DD = 0.05
GUARD_PAUSE = 48
WINDOW_STEPS = 288
LATE_HOLD_STEPS = 16
NO_ENTRY_FROM = 280
FALLBACK_STEP = 240
HOLD = {"action": "hold"}


def trailing_width(peak_gain):
    """Trail width under the peak close: starts at TRAIL_BASE, tightens by
    TRAIL_SLOPE per point of peak gain, and never narrows past TRAIL_FLOOR."""
    return max(TRAIL_FLOOR, TRAIL_BASE - TRAIL_SLOPE * peak_gain)

closes = {}
latest_close = {}
btc = START_PBTC
pos = {}
pending = None  # (asset, side, amount, decided_t, is_fallback)
held = None
peak_close = 0
entry_px = 0
was_positive = False
cool_until = -1
step_index = -1
last_t = None
traded = False
fallback_stage = 0
eq_peak = START_PBTC
guard_trips = 0
guard_until = -1
guard_pct = 100


def holdings():
    total = btc
    for asset, qty in pos.items():
        if qty and asset in latest_close:
            total += qty * latest_close[asset] // 10**12
    return total


def log_return(asset):
    h = closes.get(asset, [])
    if len(h) <= LOOKBACK:
        return None
    return math.log(h[-1] / h[-1 - LOOKBACK])


def volatility(asset):
    h = closes.get(asset, [])
    if len(h) <= LOOKBACK:
        return None
    rs = [math.log(h[i] / h[i - 1]) for i in range(len(h) - LOOKBACK, len(h))]
    return math.sqrt(sum(r * r for r in rs) / len(rs))


def washout_key(asset):
    h = closes.get(asset, [])
    if len(h) <= LOOKBACK:
        return None
    if h[-1] > min(h[-4:]) * DIP_LOW_TOL:
        return None
    high = max(h[-LOOKBACK - 1:-1])
    if 1 - h[-1] / high < DIP_DEPTH:
        return None
    v = volatility(asset)
    return -v if v else None


def buy(asset, pct, t, is_fallback=False):
    global pending
    spend = holdings() * pct // 100
    if spend <= 0 or spend > btc:
        return HOLD
    pending = (asset, "buy", spend, t, is_fallback)
    return {"action": "buy", "pct": pct}


def sell_all(asset, t):
    global pending
    qty = pos.get(asset, 0)
    if qty <= 0:
        return HOLD
    amount = holdings() * 10**12 // latest_close[asset]
    if amount > qty:
        amount = qty
    if amount <= 0:
        return HOLD
    pending = (asset, "sell", amount, t, False)
    return {"action": "sell", "pct": 100}


def decide(line):
    global held, pending, peak_close, entry_px, was_positive, cool_until
    global step_index, last_t, traded, fallback_stage, btc
    global eq_peak, guard_trips, guard_until, guard_pct
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t = c.get("asset"), c.get("t")
    open_s, close_s = c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_s, str) and open_s.isascii() and open_s.isdigit() and 0 < len(open_s) <= 20):
        return HOLD
    if not (isinstance(close_s, str) and close_s.isascii() and close_s.isdigit() and 0 < len(close_s) <= 20):
        return HOLD
    open_px, px = int(open_s), int(close_s)
    if open_px <= 0 or px <= 0:
        return HOLD
    if t != last_t:
        step_index += 1
        last_t = t
    closes.setdefault(asset, []).append(px)
    latest_close[asset] = px

    # Settle the pending order: it filled at this candle's open only when this
    # line is the same asset exactly one step after the decision line.
    if pending is not None and pending[0] == asset:
        _, side, amount, decided_t, is_fallback = pending
        pending = None
        if t == decided_t + STEP_MS:
            if side == "buy":
                qty = (amount * 9970 // 10000) * 10**12 // open_px
                if qty > 0 and amount <= btc:
                    btc -= amount
                    pos[asset] = pos.get(asset, 0) + qty
                    traded = True
                    held = asset
                    peak_close = px
                    entry_px = open_px
                    was_positive = False
                elif is_fallback:
                    fallback_stage = 0
            else:
                qty = min(amount, pos.get(asset, 0))
                if qty > 0:
                    pos[asset] -= qty
                    btc += (qty * open_px // 10**12) * 9970 // 10000
                    traded = True
                    held = None
                    cool_until = step_index + COOLDOWN
        elif is_fallback and side == "buy":
            fallback_stage = 0

    equity = holdings()
    if equity > eq_peak:
        eq_peak = equity
    eq_dd = 1 - equity / eq_peak if eq_peak else 0.0

    if held == asset:
        if fallback_stage == 1:
            fallback_stage = 2
            return sell_all(asset, t)
        if px > peak_close:
            peak_close = px
        m = log_return(asset)
        if m is not None and m > EXHAUST_ARM:
            was_positive = True
        peak_gain = peak_close / entry_px - 1 if entry_px else 0.0
        trail = trailing_width(peak_gain)
        leave = False
        if px < peak_close * (1.0 - trail):
            leave = True
        if entry_px and px < entry_px * (1.0 - STOP):
            leave = True
        if was_positive and m is not None and m < 0 and step_index < WINDOW_STEPS - LATE_HOLD_STEPS:
            leave = True
        if eq_dd > GUARD_DD:
            leave = True
            guard_trips += 1
            guard_until = step_index + GUARD_PAUSE
            guard_pct = 50 if guard_trips == 1 else 0
        if leave:
            return sell_all(asset, t)
        return HOLD
    if held is not None or pending is not None:
        return HOLD

    # Fallback: guarantee one filled trade late in the window at bounded cost.
    if not traded and step_index >= FALLBACK_STEP:
        if fallback_stage == 0:
            best, best_m = None, None
            for other in ASSETS:
                mo = log_return(other)
                if mo is not None and (best_m is None or mo > best_m):
                    best, best_m = other, mo
            if best == asset or best is None:
                fallback_stage = 1
                result = buy(asset, 20, t, is_fallback=True)
                if result is HOLD:
                    fallback_stage = 0
                return result
        return HOLD

    if step_index < cool_until or step_index >= NO_ENTRY_FROM:
        return HOLD
    if step_index < guard_until or guard_pct == 0:
        return HOLD

    key = washout_key(asset)
    if key is not None:
        for other in ASSETS:
            if other == asset:
                continue
            ko = washout_key(other)
            if ko is not None and ko > key:
                return HOLD
        return buy(asset, guard_pct, t)

    m = log_return(asset)
    if m is not None and m > IGNITION:
        for other in ASSETS:
            if other == asset:
                continue
            mo = log_return(other)
            if mo is not None and mo > m:
                return HOLD
        return buy(asset, guard_pct, t)
    return HOLD


def main():
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
