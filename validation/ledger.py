"""15m execution for the watch cases, derived from research5.ledger.
Keep the archived ledger untouched. All monetary fields are in USDT.
"""

import math
import numpy as np
from numba import njit
from stage3 import engine as e
from research5.ledger import D, MARGIN, FUND, COST, OBS, R0, ORIG, DEFER, close

# Rejection counts per asset. Test minimum quantity first, then notional.
REJECT = ("market", "cap", "cash", "minQty", "maxQty", "minimum", "rounding", "stop")
PERCENT, FIXED, RISK, VOL = range(4)
REAL, NO_MINIMUM, FRACTIONAL, CONTINUOUS = range(4)


@njit(cache=True)
def finish(w, p, book, empty, pnls, trades, sp, i, j, how, price, spot, fee, slip, exact):
    n = int(book[e.COUNT])
    if exact:
        # Diagnostic contracts with continuous prices. Slippage still costs ticks.
        d, q = p[D], w[e.COIN]
        if how != 6:
            price -= d * slip * sp[0]
        gross = max(-p[MARGIN], d * q * (price - w[e.ENTRY]))
        charge = min(p[MARGIN] + gross, price * q * (sp[5] if how == 6 else fee))
        book[e.CASH] += p[MARGIN] + gross - charge
        book[e.FEE] += charge
        book[e.COUNT] += 1
        tr = trades[n]
        tr[0], tr[1], tr[2], tr[3] = j, d, w[e.OPENED], i
        tr[4], tr[5] = w[e.ENTRY], price
        tr[6], tr[7] = w[e.REALIZED] + gross - charge, p[COST] + charge
        tr[8], tr[9], tr[10], tr[11], tr[12] = p[FUND], how, p[OBS], p[R0], 0.0
        w[e.LIVE], w[e.COIN], p[D] = 0.0, 0.0, 0.0
    else:
        close(w, p, book, empty, pnls, trades, sp, i, j, how, price, spot, fee, slip)
    if not w[e.LIVE]:
        trades[n, 13] = p[ORIG]


@njit(cache=True, nogil=True)
def simulate(
    tape,
    spec,
    sig,
    ends,
    lo,
    hi,
    first,
    spot,
    mode,
    size,
    lev,
    capital,
    fee,
    slip,
    mmr,
    atr_stop,
    delay,
    diagnostic,
    settle,
):
    k = tape.shape[1]
    state = np.zeros((k, 10))
    meta = np.zeros((k, 10))
    book = np.zeros(14)
    book[e.CASH] = book[e.MINCASH] = capital
    n = (np.searchsorted(ends, hi) - first + 2) * k
    trades = np.empty((n, 14))
    pnls = np.empty(n)
    empty = np.empty((0, 17))
    eq = np.empty(hi - lo)
    sold = np.zeros(k, np.bool_)
    a = first
    liq = np.zeros(k)
    planned = np.zeros(k)
    skips = np.zeros((k, 8), np.int64)
    maxrisk = 0.0
    exact = diagnostic == CONTINUOUS
    for i in range(lo, hi):
        opened = i == lo or ends[a - 1] == i - 1
        if opened:
            sold[:] = False
        for j in range(k):
            w, p = state[j], meta[j]
            if not w[e.LIVE]:
                continue
            x, d = tape[i, j], p[D]
            o, how = x[1], 0
            if not spot:
                payment = max(-p[MARGIN], -d * x[10] * w[e.COIN] * x[6])
                p[MARGIN] += payment
                p[FUND] += payment
                w[e.REALIZED] += payment
                liq[j] = (w[e.ENTRY] - d * p[MARGIN] / w[e.COIN]) / (1 - d * mmr)
                if d * (x[6] - liq[j]) <= 0:
                    how, o = 6, x[6]
            if not how and x[5] > 0:
                if p[DEFER]:
                    how = 7
                elif w[e.PENDING] == 3:
                    how = 3
                elif d * (o - w[e.STOP]) <= 0:
                    how = 1
            if how:
                finish(
                    w, p, book, empty, pnls, trades, spec[j], i, j, how, o, spot, fee, slip, exact
                )
                sold[j] = not w[e.LIVE]
        if opened:
            equity, risk = book[e.CASH], 0.0
            for j in range(k):
                w, p = state[j], meta[j]
                if spot:
                    equity += w[e.COIN] * tape[i, j, 1]
                elif w[e.LIVE]:
                    equity += p[MARGIN] + p[D] * w[e.COIN] * (tape[i, j, 6] - w[e.ENTRY])
                if w[e.LIVE]:
                    risk += planned[j]
            for j in range(k):
                w, p, sp = state[j], meta[j], spec[j]
                if w[e.LIVE] or w[e.PENDING] >= 0:
                    continue
                d = -1.0 if w[e.PENDING] == -2 else 1.0
                w[e.PENDING] = 0
                t = a - 1 - delay
                z = sig[t, j]
                o = tape[i, j, 1]
                tick, lot = sp[:2]
                px = (
                    o + d * slip * tick
                    if exact
                    else round(d * (math.ceil(d * o / tick - 1e-7) + slip) * tick, 10)
                )
                if tape[i, j, 5] <= 0 or equity <= 0 or px <= 0 or not z[3] > 0:
                    skips[j, 0] += 1
                    continue
                dist = z[3] * atr_stop
                if not exact:
                    dist = max(1.0, math.floor(dist / tick + 0.5)) * tick
                stop = px - d * dist if exact else round(px - d * dist, 10)
                unit = dist + slip * tick + fee * (px + stop - d * slip * tick)
                if stop <= 0 or unit <= 0:
                    skips[j, 7] += 1
                    continue
                frac = size / equity if mode == FIXED else size / 100
                if mode == VOL:
                    frac = min(0.5, 0.005 * px / z[3])
                if mode in (RISK, VOL):
                    available = max(0.0, 0.06 * equity - risk)
                    if not available:
                        skips[j, 1] += 1
                        continue
                    frac = min(
                        frac,
                        available / equity
                        if mode == RISK
                        else available * px / (unit * equity * lev),
                    )
                p[:] = 0
                p[OBS], p[R0] = t, dist
                if spot:
                    before, lowcash, basis = book[e.FEE], book[e.LOWCASH], w[e.BASIS]
                    e.buy(
                        empty,
                        book,
                        w,
                        i,
                        j,
                        o,
                        dist / 2,
                        equity,
                        frac,
                        mode == RISK,
                        7,
                        fee,
                        slip,
                        sp,
                    )
                    if not w[e.LIVE]:
                        skips[j, 2 if book[e.LOWCASH] > lowcash else 5] += 1
                        continue
                    p[COST], p[D] = book[e.FEE] - before, 1.0
                    qty = p[COST] / (px * fee) if fee else (w[e.BASIS] - basis) / px
                else:
                    budget = equity * frac
                    cashq = book[e.CASH] / (px * (1 / lev + fee))
                    raw = min(budget / unit, cashq) if mode == RISK else budget * lev / px
                    qty = raw if diagnostic >= FRACTIONAL else e.floor_qty(raw, lot)
                    own, charge = qty * px / lev, qty * px * fee
                    reason = -1
                    if qty <= 0 or (diagnostic < FRACTIONAL and qty < sp[2]):
                        reason = 2 if cashq < sp[2] and budget / unit >= sp[2] else 3
                    elif qty > sp[4]:
                        reason = 4
                    elif diagnostic == REAL and qty * min(px, o) < sp[3] - 1e-9:
                        reason = 6 if raw * min(px, o) >= sp[3] - 1e-9 else 5
                        if (
                            mode == RISK
                            and budget / unit * min(px, o) >= sp[3] - 1e-9
                            and raw * min(px, o) < sp[3] - 1e-9
                        ):
                            reason = 2
                    elif own + charge > book[e.CASH] + 1e-10:
                        reason = 2
                    if reason >= 0:
                        skips[j, reason] += 1
                        continue
                    book[e.CASH] = max(0.0, book[e.CASH] - own - charge)
                    book[e.FEE] += charge
                    p[D], p[MARGIN], p[COST] = d, own, charge
                    w[e.LIVE], w[e.COIN], w[e.ENTRY], w[e.OPENED] = 1.0, qty, px, i
                    w[e.STOP], w[e.REALIZED] = stop, -charge
                    liq[j] = (px - d * own / qty) / (1 - d * mmr)
                p[ORIG] = qty
                planned[j] = qty * unit
                risk += planned[j]
                if mode in (RISK, VOL) and risk > 0.06 * equity + 1e-7:
                    raise ValueError("Превышен суммарный риск")
                maxrisk = max(maxrisk, risk / equity)
                book[e.MINCASH] = min(book[e.MINCASH], book[e.CASH])
        value = 0.0
        for j in range(k):
            w, p, x = state[j], meta[j], tape[i, j]
            if w[e.LIVE]:
                d = p[D]
                stop_hit = d * ((x[3] if d > 0 else x[2]) - w[e.STOP]) <= 0
                liquid = not spot and d * ((x[8] if d > 0 else x[7]) - liq[j]) <= 0
                if liquid and stop_hit:
                    book[e.DUAL] += 1
                if liquid or (stop_hit and x[5] > 0 and not p[DEFER]):
                    finish(
                        w,
                        p,
                        book,
                        empty,
                        pnls,
                        trades,
                        spec[j],
                        i,
                        j,
                        6 if liquid else 1,
                        liq[j] if liquid else w[e.STOP],
                        spot,
                        fee,
                        slip,
                        exact,
                    )
                    sold[j] = not w[e.LIVE]
                if settle and i == hi - 1 and w[e.LIVE] and x[5] > 0 and not p[DEFER]:
                    finish(
                        w,
                        p,
                        book,
                        empty,
                        pnls,
                        trades,
                        spec[j],
                        i,
                        j,
                        4,
                        x[4],
                        spot,
                        fee,
                        slip,
                        exact,
                    )
            if spot:
                value += w[e.COIN] * x[4]
            elif w[e.LIVE]:
                value += p[MARGIN] + p[D] * w[e.COIN] * (x[9] - w[e.ENTRY])
        eq[i - lo] = book[e.CASH] + value
        if a >= len(ends) or i != ends[a]:
            continue
        t = a - delay
        if t >= first:
            for j in range(k):
                w, p, z = state[j], meta[j], sig[t, j]
                if w[e.LIVE] and not p[DEFER]:
                    if z[1 if p[D] == 1 else 2]:
                        w[e.PENDING] = 3
                elif not sold[j] and z[0] and not w[e.LIVE]:
                    w[e.PENDING] = -1 if z[0] == 1 else -2
        a += 1
    return eq, trades[: int(book[e.COUNT])].copy(), book, skips, maxrisk, state, meta
