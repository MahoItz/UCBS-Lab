"""15 minute execution for sparse close signals. Stage 3 spot ledger, isolated contracts."""

import math

import numpy as np
from numba import njit

from stage3 import engine as e

# Extra state per asset, including the side, isolated collateral and attribution.
D, MARGIN, FUND, COST, PART, R0, OBS, COOL, ORIG, DEFER = range(10)
MODES = "base fix tight loose structure tp rr trail be half fade regime time cool single cap corr vol risk horizon ml hold".split()
# time indices in trades refer to 15m rows. OBS is a signal bar index.
FIELDS = (
    "symbol side begin end entry exit pnl fee funding reason obs dist partial".split()
)
REASONS = "none stop target signal end partial liquidation retry".split()


@njit(cache=True)
def close(w, p, book, empty, pnls, trades, sp, i, j, how, price, spot, fee, slip):
    tick, lot = sp[:2]
    q = w[e.COIN]
    count = int(book[e.COUNT])
    d = p[D]
    before = book[e.FEE]
    if spot:
        e.sell(
            empty, pnls, book, w, i, j, how if how != 7 else 10, price, fee, slip, sp
        )
        if w[e.PENDING] == 10:
            p[DEFER] = 1
            return
        price = round(
            math.floor(price / tick + 1e-7) * tick - (0 if how == 2 else tick * slip), 8
        )
        p[COST] += book[e.FEE] - before
        if w[e.LIVE]:
            p[PART] += q - w[e.COIN]
            return
    else:
        if how not in (2, 6):
            price = round(-d * (math.ceil(-d * price / tick - 1e-7) + slip) * tick, 10)
        if how == 2 and w[e.PARTIAL]:
            w[e.TARGET] = 0.0
            piece = e.floor_qty(q / 2, lot)
            if piece < sp[2] or min(piece * price, (q - piece) * w[e.STOP]) < sp[3]:
                book[e.UNSPLIT] += 1
                return
            q = piece
            how = 5
        margin = p[MARGIN] * q / w[e.COIN]
        gross = max(-margin, d * q * (price - w[e.ENTRY]))
        charge = min(max(0.0, margin + gross), price * q * (sp[5] if how == 6 else fee))
        w[e.REALIZED] += gross - charge
        book[e.CASH] += max(0.0, margin + gross - charge)
        p[COST] += charge
        book[e.FEE] += charge
        p[MARGIN] -= margin
        w[e.COIN] = round(w[e.COIN] - q, 12)
        if how == 5:
            p[PART] += q
            book[e.PARTS] += 1
            return
        book[e.COUNT] += 1
        w[e.LIVE] = 0
    tr = trades[count]
    tr[0], tr[1], tr[2], tr[3] = j, d, w[e.OPENED], i
    tr[4], tr[5], tr[6], tr[7] = w[e.ENTRY], price, w[e.REALIZED], p[COST]
    tr[8], tr[9], tr[10], tr[11], tr[12] = p[FUND], how, p[OBS], p[R0], p[PART]
    p[D] = 0
    p[DEFER] = 0
    if w[e.REALIZED] < 0:
        p[COOL] = 1


@njit(cache=True)
def correlated(tape, i, j, k, d):
    # 48 closed, non-overlapping hourly returns sampled at the order boundary.
    sx = sy = sxx = syy = sxy = 0.0
    if i < 197:
        return True
    for b in range(i - 1, i - 193, -4):
        x = tape[b, j, 4] / tape[b - 4, j, 4] - 1
        y = tape[b, k, 4] / tape[b - 4, k, 4] - 1
        sx += x
        sy += y
        sxx += x * x
        syy += y * y
        sxy += x * y
    den = math.sqrt(max(0.0, (48 * sxx - sx * sx) * (48 * syy - sy * sy)))
    return d * (48 * sxy - sx * sy) > 0.7 * den


@njit(cache=True, nogil=True)
def simulate(
    tape, spec, sig, ends, lo, hi, first, spot, mode, size, lev, cost, delay, wide
):
    k = tape.shape[1]
    fee = (0.001 if spot else 0.0005) * cost
    slip = 3 * cost
    state = np.zeros((k, 10))
    meta = np.zeros((k, 10))
    book = np.zeros(14)
    book[e.CASH] = book[e.MINCASH] = 100.0
    # At most one entry per symbol per signal bar.
    n = (np.searchsorted(ends, hi) - first + 2) * k
    trades = np.empty((n, 13))
    pnls = np.empty(n)
    empty = np.empty((0, 17))
    eq = np.empty(hi - lo)
    sold = np.zeros(k, np.bool_)
    a = first
    liq = np.zeros(k)
    planned = np.zeros(k)
    skips = np.zeros(5)
    limitrisk = mode in (15, 16, 17, 18)
    maxrisk = 0.0
    for i in range(lo, hi):
        opened = i == lo or ends[a - 1] == i - 1
        if opened:
            sold[:] = False
        # Funding, gap risk and scheduled exits before any entry.
        for j in range(k):
            w, p = state[j], meta[j]
            if not w[e.LIVE]:
                continue
            d = p[D]
            x = tape[i, j]
            o = x[1]
            how = 0
            if not spot:
                payment = max(-p[MARGIN], -d * x[10] * w[e.COIN] * x[6])
                p[MARGIN] += payment
                p[FUND] += payment
                w[e.REALIZED] += payment
                liq[j] = (w[e.ENTRY] - d * p[MARGIN] / w[e.COIN]) / (1 - d * 0.005)
                if d * (x[6] - liq[j]) <= 0:
                    how, o = 6, x[6]
            if how == 0:
                if x[5] <= 0:
                    continue
                if p[DEFER]:
                    how = 7
                elif w[e.PENDING] == 3:
                    how = 3
                elif d * (o - w[e.STOP]) <= 0:
                    how = 1
                elif w[e.TARGET] and d * (o - w[e.TARGET]) >= 0:
                    how = 2
            if how:
                close(
                    w,
                    p,
                    book,
                    empty,
                    pnls,
                    trades,
                    spec[j],
                    i,
                    j,
                    how,
                    o,
                    spot,
                    fee,
                    slip,
                )
                sold[j] = not w[e.LIVE]
        if opened:
            equity = book[e.CASH]
            active = 0
            risk = 0.0
            for j in range(k):
                w, p = state[j], meta[j]
                if spot:
                    equity += w[e.COIN] * tape[i, j, 1]
                elif w[e.LIVE]:
                    equity += p[MARGIN] + p[D] * w[e.COIN] * (
                        tape[i, j, 6] - w[e.ENTRY]
                    )
                if w[e.LIVE]:
                    active += 1
                    risk += planned[j]
            for j in range(k):
                w, p, sp = state[j], meta[j], spec[j]
                if w[e.LIVE] or (w[e.PENDING] >= 0 and not (mode == 21 and i == lo)):
                    continue
                d = 1.0 if mode == 21 else -1.0 if w[e.PENDING] == -2 else 1.0
                w[e.PENDING] = 0
                t = a - 1 - delay
                z = sig[t, j]
                o = tape[i, j, 1]
                tick, lot = sp[:2]
                px = round(d * (math.ceil(d * o / tick - 1e-7) + slip) * tick, 10)
                if tape[i, j, 5] <= 0 or equity <= 0 or px <= 0:
                    skips[0] += 1
                    continue
                veto = mode == 14 and active > 0
                if mode == 16:
                    for m in range(k):
                        if state[m, e.LIVE] and correlated(
                            tape, i, j, m, d * meta[m, D]
                        ):
                            veto = True
                if veto:
                    skips[3] += 1
                    continue
                dist = z[3] * (3.0 if wide else 2.0)
                if mode == 1:
                    dist = px * 0.04
                if mode == 2:
                    dist = z[3] * 1.5
                if mode == 3:
                    dist = z[3] * 2.5
                if mode == 4:
                    dist = max(z[3] * 0.5, d * (px - (z[4] if d == 1 else z[5])))
                dist = max(1.0, math.floor(dist / tick + 0.5)) * tick
                stop = round(px - d * dist, 10)
                unit = dist + slip * tick + fee * (px + stop - d * slip * tick)
                frac = size / 100
                if mode == 17:
                    frac = min(0.5, 0.25 * 0.02 * px / z[3])
                if mode == 21:
                    frac = size / 100 / k
                if limitrisk:
                    available = max(0.0, 0.06 * equity - risk)
                    frac = min(
                        frac,
                        available / equity
                        if mode == 18
                        else available * px / (unit * equity * lev),
                    )
                p[:] = 0
                p[OBS], p[R0] = t, dist
                if spot:
                    kind = (
                        9
                        if mode == 21
                        else 0
                        if mode == 5
                        else 1
                        if mode == 6
                        else 5
                        if mode == 9
                        else 7
                    )
                    before = book[e.FEE]
                    cashskip = book[e.LOWCASH]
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
                        mode == 18,
                        kind,
                        fee,
                        slip,
                        sp,
                    )
                    if not w[e.LIVE]:
                        skips[2 if book[e.LOWCASH] > cashskip else 1] += 1
                        continue
                    p[COST] = book[e.FEE] - before
                    p[D] = 1.0
                    qty = p[COST] / (px * fee)
                else:
                    budget = equity * frac
                    qty = e.floor_qty(
                        min(budget / unit, book[e.CASH] / (px * (1 / lev + fee)))
                        if mode == 18
                        else budget * lev / px,
                        lot,
                    )
                    own = qty * px / lev
                    charge = qty * px * fee
                    goal = (
                        max(1.0, math.floor(px * 0.04 / tick + 0.5)) * tick
                        if mode == 5
                        else 2 * dist
                        if mode == 6
                        else dist
                        if mode == 9
                        else 0.0
                    )
                    target = round(px + d * goal, 10) if goal else 0.0
                    if (
                        qty < sp[2]
                        or qty > sp[4]
                        or qty * min(px, o) < sp[3] - 1e-9
                        or stop <= 0
                        or target < 0
                    ):
                        skips[1] += 1
                        continue
                    if own + charge > book[e.CASH] + 1e-10:
                        skips[2] += 1
                        continue
                    book[e.CASH] = max(0.0, book[e.CASH] - own - charge)
                    book[e.FEE] += charge
                    p[D], p[MARGIN], p[COST] = d, own, charge
                    w[e.LIVE], w[e.COIN], w[e.ENTRY], w[e.OPENED] = 1.0, qty, px, i
                    w[e.STOP], w[e.TARGET], w[e.PARTIAL], w[e.REALIZED] = (
                        stop,
                        target,
                        mode == 9,
                        -charge,
                    )
                    liq[j] = (px - d * own / qty) / (1 - d * 0.005)
                active += 1
                planned[j] = qty * unit if mode != 21 else 0.0
                risk += planned[j]
                if limitrisk and risk > 0.06 * equity + 1e-7:
                    raise ValueError("risk")
                maxrisk = max(maxrisk, risk / equity)
                book[e.MINCASH] = min(book[e.MINCASH], book[e.CASH])
        value = 0.0
        for j in range(k):
            w, p = state[j], meta[j]
            x = tape[i, j]
            if w[e.LIVE]:
                d = p[D]
                stop = d * ((x[3] if d > 0 else x[2]) - w[e.STOP]) <= 0
                hit = (
                    w[e.TARGET] != 0
                    and d * ((x[2] if d > 0 else x[3]) - w[e.TARGET]) >= 0
                )
                liquid = not spot and d * ((x[8] if d > 0 else x[7]) - liq[j]) <= 0
                if (stop and hit) or (liquid and (stop or hit)):
                    book[e.DUAL] += 1
                how = 0
                if liquid:
                    how = 6
                elif x[5] > 0 and not p[DEFER] and mode != 21:
                    how = 1 if stop else 2 if hit else 0
                if how:
                    price = liq[j] if liquid else w[e.STOP] if stop else w[e.TARGET]
                    close(
                        w,
                        p,
                        book,
                        empty,
                        pnls,
                        trades,
                        spec[j],
                        i,
                        j,
                        how,
                        price,
                        spot,
                        fee,
                        slip,
                    )
                    sold[j] = not w[e.LIVE]
                if i == hi - 1 and w[e.LIVE] and x[5] > 0 and not p[DEFER]:
                    close(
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
                    )
            if spot:
                value += w[e.COIN] * x[4]
            elif w[e.LIVE]:
                value += p[MARGIN] + p[D] * w[e.COIN] * (x[9] - w[e.ENTRY])
        eq[i - lo] = book[e.CASH] + value
        if i != ends[a]:
            continue
        for j in range(k):
            w, p = state[j], meta[j]
            t = a - delay
            if t < first or mode == 21:
                continue
            z = sig[t, j]
            if w[e.LIVE] and not p[DEFER]:
                d = p[D]
                tick = spec[j, 0]
                leave = z[1 if d == 1 else 2] > 0
                if mode == 7:
                    level = math.floor((d * z[8] - 3 * z[3]) / tick + 1e-7) * tick
                    w[e.STOP] = round(d * max(d * w[e.STOP], level), 10)
                if mode == 8 and d * (z[8] - w[e.ENTRY]) >= p[R0]:
                    w[e.STOP] = w[e.ENTRY]
                if mode == 10:
                    leave = leave or d * z[7] <= 0.02
                if mode == 11:
                    leave = leave or z[6] != sig[int(p[OBS]), j, 6]
                if mode in (12, 19, 20):
                    leave = leave or a - int(p[OBS]) - delay >= 24
                if leave:
                    w[e.PENDING] = 3
            elif not sold[j] and z[0] and not w[e.LIVE]:
                if mode == 13 and p[COOL] > 0:
                    skips[4] += 1
                else:
                    w[e.PENDING] = -1 if z[0] == 1 else -2
            if mode == 13 and p[COOL] > 0:
                if sold[j]:
                    p[COOL] = 7
                p[COOL] -= 1
        a += 1
    return (
        eq,
        trades[: int(book[e.COUNT])].copy(),
        book,
        skips,
        maxrisk,
        state[:, e.LIVE].sum(),
    )
