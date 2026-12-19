"""Stage 3 signal clock with a shared 6% risk limit for legacy Lab strategies.
Keep stage3.engine.run frozen, reuse its buy/sell, dust and order filters.
"""

import math
import numpy as np
from numba import njit
from stage3.engine import (
    CASH,
    MINCASH,
    COIN,
    LIVE,
    STOP,
    TARGET,
    PENDING,
    OPENED,
    DUAL,
    COUNT,
    LOGN,
    sell,
    buy,
)


@njit(cache=True, nogil=True)
def risk_spot(
    bars,
    sig,
    specs,
    kind,
    capital,
    fraction,
    risk,
    factor,
    pessimistic,
    ends,
    detailed,
    fixed_amount=0.0,
    commission=-1.0,
    slip_ticks=-1.0,
):
    """bars and sig share [time, asset, fields]. No future indexing."""
    if not detailed or not risk or kind == 9:
        raise ValueError("Нужны журнал и защитный стоп")
    n, k = bars.shape[:2]
    book = np.zeros((k, 10))
    a = np.zeros(14)
    a[CASH] = a[MINCASH] = capital
    planned = np.zeros(k)
    peak = capital
    exposed = dd = pct = 0.0
    months = np.empty(len(ends))
    pnls = np.empty(n * k)
    log = np.empty((n * k * 3 if detailed else 0, 17))
    sold = np.zeros(k, np.bool_)
    blocked = np.zeros(k, np.bool_)
    rate, slip = factor * 0.001, factor * 3
    if commission >= 0:
        rate = commission
    if slip_ticks >= 0:
        slip = slip_ticks
    month = 0
    for i in range(n):
        sold[:] = False
        blocked[:] = False
        # Market exits and gaps known at the open precede new buys.
        for j in range(k):
            w = book[j]
            if not w[LIVE]:
                continue
            o = bars[i, j, 1]
            how = 0
            if w[PENDING] > 0:
                how = int(w[PENDING])
            elif o <= w[STOP]:
                how = 1
            elif w[TARGET] and o >= w[TARGET]:
                how = 2
            if how:
                sell(log, pnls, a, w, i, j, how, o, rate, slip, specs[j])
                sold[j] = not w[LIVE]
                blocked[j] = w[PENDING] == 10
        at_open = a[CASH]
        for j in range(k):
            at_open += book[j, COIN] * bars[i, j, 1]
        remaining = 0.06 * at_open
        for j in range(k):
            if book[j, LIVE]:
                remaining -= planned[j]
        for j in range(k):
            w = book[j]
            if w[PENDING] == -1 or (i == 0 and kind == 9):
                atr = sig[i - 1, j, 2] if i > 0 else 0.0
                size = min(fraction, max(remaining, 0.0) / at_open) if at_open > 0 else 0.0
                buy(
                    log,
                    a,
                    w,
                    i,
                    j,
                    bars[i, j, 1],
                    atr,
                    at_open,
                    size,
                    risk,
                    kind,
                    rate,
                    slip,
                    specs[j],
                )
                if w[LIVE]:
                    planned[j] = log[int(a[LOGN]) - 1, 15]
                    remaining -= planned[j]
        busy = False
        for j in range(k):
            w = book[j]
            if not w[LIVE]:
                continue
            busy = True
            if blocked[j] or kind == 9:
                continue
            o, h, low = bars[i, j, 1], bars[i, j, 2], bars[i, j, 3]
            hit_stop = low <= w[STOP]
            hit_goal = w[TARGET] > 0 and h >= w[TARGET]
            if hit_stop and hit_goal:
                a[DUAL] += 1
            if hit_stop and (not hit_goal or pessimistic or o - low <= h - o + 1e-10):
                sell(log, pnls, a, w, i, j, 1, min(o, w[STOP]), rate, slip, specs[j])
            elif hit_goal:
                sell(log, pnls, a, w, i, j, 2, w[TARGET], rate, slip, specs[j])
                if w[LIVE] and hit_stop and w[PENDING] != 10:
                    sell(log, pnls, a, w, i, j, 1, w[STOP], rate, slip, specs[j])
            if not w[LIVE]:
                sold[j] = True
        exposed += busy
        coins = 0.0
        for j in range(k):
            w = book[j]
            c = bars[i, j, 4]
            if w[LIVE] and w[PENDING] != 10:
                if i == n - 1:
                    sell(log, pnls, a, w, i, j, 4, c, rate, slip, specs[j])
                elif kind == 3:
                    tick = specs[j, 0]
                    trail = round(math.floor((c - 3 * sig[i, j, 2]) / tick + 1e-7) * tick, 8)
                    w[STOP] = max(w[STOP], trail)
                elif (
                    ((kind == 2 or kind == 7 or kind == 8) and sig[i, j, 1])
                    or ((kind == 4 or kind == 5) and sig[i, j, 3])
                    or (kind == 6 and i - w[OPENED] + 1 >= 24)
                ):
                    w[PENDING] = 3
            elif not w[LIVE] and not sold[j] and i < n - 1 and kind != 9 and sig[i, j, 0]:
                w[PENDING] = -1
            coins += w[COIN] * c
        value = a[CASH] + coins
        peak = max(value, peak)
        dd = max(dd, peak - value)
        pct = max(pct, 100 * (peak - value) / peak)
        if i == ends[month]:
            months[month] = value
            month += 1
    return (
        a,
        months,
        pnls[: int(a[COUNT])].copy(),
        log[: int(a[LOGN])].copy(),
        dd,
        pct,
        100 * exposed / n,
        book[:, LIVE].sum(),
    )
