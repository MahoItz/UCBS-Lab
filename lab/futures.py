"""Experimental linear USDT-M. Signal clock and 15-minute risk clock are separate."""

import json
import math
import numpy as np
from stage3.data import FRAMES
from stage3.signals import Features, lag, cross, sma, highest
from .market import ROOT, raw, Unavailable


def short_signals(feeds, family, n):
    out = []
    for feed in feeds:
        # Reflect the price axis and swap extrema for directional comparisons
        # (MA, RSI, channels, volume, levels). Ratios need their own denominator.
        mirror = feed.copy()
        mirror[:, 1:5] = -feed[:, [1, 3, 2, 4]]
        feat = Features(mirror)
        c = feed[:, 4]
        if family == "Momentum":
            roc = c / lag(c, n) - 1
            enter, leave = cross(-roc, 0.04), roc >= 0
        elif family == "Squeeze":
            mid = sma(c, n)
            width = 4 * np.sqrt(np.maximum(0, sma(c * c, n) - mid * mid)) / mid
            compressed = width <= -highest(-width, 5 * n)
            enter = (lag(compressed) == 1) & (width > lag(width)) & (c < lag(feed[:, 3]))
            leave = c > mid
        else:
            enter, leave = feat.signal(family, n)
        enter[:100] = False
        out.append(np.column_stack((enter & (feat.atr > 0), leave, feat.atr, feat.c < feat.ema)))
    return np.stack(out, axis=1)


def instrument(item):
    f = {a["filterType"]: a for a in item["filters"]}
    lot, market = f["LOT_SIZE"], f["MARKET_LOT_SIZE"]
    return dict(
        tick=float(f["PRICE_FILTER"]["tickSize"]),
        lot=max(float(lot["stepSize"]), float(market["stepSize"])),
        minimum=float(f["MIN_NOTIONAL"]["notional"]),
        minq=max(float(lot["minQty"]), float(market["minQty"])),
        maxq=min(float(lot["maxQty"]), float(market["maxQty"])),
        penalty=float(item["liquidationFee"]),
    )


def quote(price, side, tick, slip):
    return round(side * (math.ceil(side * price / tick - 1e-7) + slip) * tick, 10)


def units(x, lot):
    return round(math.floor(x / lot + 1e-10) * lot, 12)


def threshold(p, mmr):
    return (p["entry"] - p["d"] * p["margin"] / p["qty"]) / (1 - p["d"] * mmr)


def open_position(r, s, sp, side, t, o, atr, equity, cash, planned=0.0):
    tick = sp["tick"]
    entry = quote(o, side, tick, r.slip)
    budget = r.size if r.fixed else equity * r.size / 100
    if entry <= 0:
        return None
    # Reserve the fee on the full notional when using the entire wallet.
    if not r.risk and not r.fixed and r.size == 100 and abs(equity - cash) < 1e-8:
        budget = cash / (1 + r.leverage * r.fee / 100)
    dist = max(1, math.floor(atr * (3 if r.exit == "wide" else 2) / tick + 0.5)) * tick
    stop = round(entry - side * dist, 10)
    unit = dist + r.slip * tick + r.fee / 100 * (entry + stop - side * r.slip * tick)
    if r.risk:
        budget = min(budget, max(0.0, 0.06 * equity - planned))
        if stop <= 0 or unit <= 0 or budget <= 0:
            return None
        qty = units(min(budget / unit, cash / (entry * (1 / r.leverage + r.fee / 100))), sp["lot"])
    else:
        qty = units(budget * r.leverage / entry, sp["lot"])
    volume = entry * qty
    own, fee = volume / r.leverage, volume * r.fee / 100
    if (
        not sp["minq"] <= qty <= sp["maxq"]
        or min(entry, o) * qty < sp["minimum"] - 1e-9
        or own + fee > cash + 1e-10
    ):
        return None
    goal = {
        "fixed": max(1, math.floor(entry * 0.04 / tick + 0.5)) * tick,
        "adaptive": 2 * dist,
        "control": 2 * dist,
        "half": dist,
    }.get(r.exit, 0)
    target = round(entry + side * goal, 10) if goal else 0
    if stop <= 0 or target < 0:
        return None
    return dict(
        symbol=s,
        side="Long" if side > 0 else "Short",
        d=side,
        start=t,
        entry=entry,
        qty=qty,
        own=own,
        planned=qty * unit,
        volume=volume,
        margin=own,
        fee=fee,
        funding=0.0,
        stop=stop,
        target=target,
        remaining=target,
        realized=-fee,
        partial=None,
        opened=t,
    )


def settle(p, price, qty, rate):
    # Released margin plus realised P&L can never debit another position.
    share = qty / p["qty"]
    margin = p["margin"] * share
    gross = max(-margin, p["d"] * qty * (price - p["entry"]))
    fee = min(max(0.0, margin + gross), price * qty * rate)
    p["fee"] += fee
    p["realized"] += gross - fee
    p["qty"] = round(p["qty"] - qty, 12)
    p["margin"] -= margin
    return max(0.0, margin + gross - fee)


def simulate(r, feeds, bars, longs, tf):
    specs = json.loads((ROOT / "exchange.json").read_bytes())
    rules = [instrument(specs[s]) for s in r.coins]
    n, k = bars.shape[:2]
    shorts = short_signals(feeds, r.family, r.n)[-n:] if r.direction != "Long" else None
    sig = {1: longs, -1: shorts}
    step = FRAMES[tf] // 900
    start = int(bars[0, 0, 0])
    end = start + n * step * 900
    assets = []
    for s in r.coins:
        x, m, f = raw(s)
        a, b = np.searchsorted(x[:, 0], [start, end])
        if b - a != n * step or not np.array_equal(x[a:b, 0], m[a:b, 0]):
            raise Unavailable("История Mark Price неполная. Измените период.")
        rates = {int(t): float(v) for t, v in f if start <= t < end}
        assets.append((x[a:b], m[a:b], rates))
    cash = r.capital
    live, trades = {}, []
    curve = np.empty(n)
    mmr = r.maintenance / 100
    skipped = 0
    pending = {}
    deferred = set()
    sold = set()

    def close(j, reason, price):
        nonlocal cash
        p = live.pop(j)
        sp = rules[j]
        if reason not in ("goal", "liquidation"):
            price = quote(price, -p["d"], sp["tick"], r.slip)
        rate = sp["penalty"] if reason == "liquidation" else r.fee / 100
        cash += settle(p, price, p["qty"], rate)
        p.update(
            reason=reason, price=price, end=t, pnl=p["realized"], pct=100 * p["realized"] / p["own"]
        )
        trades.append(p)
        sold.add(j)

    def goal(j, price):
        nonlocal cash
        p, sp = live[j], rules[j]
        if r.exit != "half":
            close(j, "goal", price)
            return
        q = units(p["qty"] / 2, sp["lot"])
        if q >= sp["minq"] and min(q * price, (p["qty"] - q) * p["stop"]) >= sp["minimum"]:
            cash += settle(p, price, q, r.fee / 100)
            p["partial"] = dict(time=t, price=price, qty=q)
        p["remaining"] = 0

    for idx in range(n * step):
        i, offset = divmod(idx, step)
        t = start + idx * 900
        if not offset:
            sold.clear()
        # Existing positions pay funding before executions at the boundary.
        for j, p in list(live.items()):
            x, m, rates = assets[j]
            mark, o = m[idx, 1], x[idx, 1]
            if t in rates:
                funding = max(-p["margin"], -p["d"] * rates[t] * p["qty"] * mark)
                p["margin"] += funding
                p["funding"] += funding
                p["realized"] += funding
            if p["d"] * (mark - threshold(p, mmr)) <= 0:
                close(j, "liquidation", mark)
                deferred.discard(j)
            elif x[idx, 5] <= 0:
                if pending.get(j) == 0:
                    deferred.add(j)
            elif pending.get(j) == 0 or j in deferred:
                deferred.discard(j)
                close(j, "signal", o)
            elif p["d"] * (o - p["stop"]) <= 0:
                close(j, "stop", o)
            elif p["remaining"] and p["d"] * (o - p["remaining"]) >= 0:
                goal(j, o)
        if pending:
            eq = cash + sum(
                p["margin"] + p["d"] * p["qty"] * (assets[j][1][idx, 1] - p["entry"])
                for j, p in live.items()
            )
            for j, d in pending.items():
                if not d:
                    continue
                x = assets[j][0]
                p = open_position(
                    r,
                    r.coins[j],
                    rules[j],
                    d,
                    t,
                    x[idx, 1],
                    sig[d][i - 1, j, 2],
                    eq,
                    cash,
                    sum(position["planned"] for position in live.values()) if r.risk else 0.0,
                )
                if p is None or x[idx, 5] <= 0:
                    skipped += 1
                else:
                    cash = max(0.0, cash - p["own"] - p["fee"])
                    live[j] = p
            pending.clear()
        for j, p in list(live.items()):
            x, m, _ = assets[j]
            d = p["d"]
            o, h, low = x[idx, 1:4]
            liq = threshold(p, mmr)
            # If order between mark and contract extrema is unknown, take liquidation first.
            if m[idx, 3] <= liq if d > 0 else m[idx, 2] >= liq:
                close(j, "liquidation", min(liq, m[idx, 1]) if d > 0 else max(liq, m[idx, 1]))
                deferred.discard(j)
                continue
            if x[idx, 5] <= 0:
                continue
            stop = low <= p["stop"] if d > 0 else h >= p["stop"]
            hit = p["remaining"] and (h >= p["remaining"] if d > 0 else low <= p["remaining"])
            if hit and (not stop or ((h - o < o - low) if d > 0 else (o - low <= h - o))):
                goal(j, p["remaining"])
            if stop and j in live:
                close(j, "stop", p["stop"])
        if offset + 1 < step:
            continue
        if i == n - 1:
            for j in list(live):
                if not assets[j][0][idx, 5]:
                    raise Unavailable(
                        "На последней свече контракта не было торгов. Выберите другую дату окончания."
                    )
                close(j, "end", bars[i, j, 4])
        curve[i] = cash + sum(
            p["margin"] + p["d"] * p["qty"] * (assets[j][1][idx, 4] - p["entry"])
            for j, p in live.items()
        )
        if i == n - 1:
            break
        for j in range(k):
            if j in live:
                p = live[j]
                d = p["d"]
                _, leave, atr, ema = sig[d][i, j]
                if r.exit == "trail":
                    tick = rules[j]["tick"]
                    trail = math.floor((d * bars[i, j, 4] - 3 * atr) / tick + 1e-7) * tick
                    p["stop"] = d * max(d * p["stop"], trail)
                elif (
                    (r.exit in ("wide", "native", "control") and leave)
                    or (r.exit in ("half", "ema100") and ema)
                    or (r.exit == "time24" and t + 900 - p["opened"] >= 24 * step * 900)
                ):
                    pending[j] = 0
            elif j not in sold:
                up = r.direction != "Short" and longs[i, j, 0]
                down = r.direction != "Long" and shorts[i, j, 0]
                if bool(up) != bool(down):
                    pending[j] = 1 if up else -1
    return curve, trades, skipped, sum(p["fee"] for p in trades), 0, 0.0
