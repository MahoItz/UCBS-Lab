"""A rolling logistic model, 24-bar time limit and a 25-bar embargo."""

from dataclasses import replace

import numpy as np

from .rules import CORE, features, signals, tape
from .run import EDGES, play


def design(u, btc, d):
    return np.nan_to_num(
        np.column_stack(
            (
                d * u.r,
                u.rv,
                np.log1p(u.vol),
                d * (u.c / u.ema - 1),
                u.adx / 100,
                d * btc.r,
                d * u.funding * 10000,
                d * u.er,
            )
        ),
        nan=0.0,
    )


def fit(x, y):
    mean = x.mean(0)
    scale = x.std(0)
    scale[scale < 1e-8] = 1.0
    z = np.column_stack((np.ones(len(x)), (x - mean) / scale))
    beta = np.zeros(z.shape[1])
    penalty = np.diag([0.0] + [5.0] * x.shape[1])
    for _ in range(20):
        prob = 1 / (1 + np.exp(-np.clip(z @ beta, -25, 25)))
        h = z.T @ ((prob * (1 - prob))[:, None] * z) + penalty
        delta = np.linalg.solve(h, z.T @ (y - prob) - penalty @ beta)
        beta += delta
        if abs(delta).max() < 1e-7:
            break
    return mean, scale, beta


def filter_entries(case, coins, prepared):
    # Every test, including transfer, uses only CORE training labels.
    c = replace(case, mode="horizon")
    fs, sig = prepared
    core = signals(c, CORE)
    tr = play(c, prepared=core)[2]
    calendar = tape(c.market, CORE)[0][:, 0, 0]
    btc = features(c.market, c.tf, CORE[0])
    rows = []
    last = -1
    # Resolve simultaneous entries by wallet order, independently of exit dates.
    for a in tr[np.lexsort((tr[:, 0], tr[:, 2]))]:
        j, d, entry, end = map(int, a[:4])
        ob = int(a[10])
        if entry <= last or a[9] == 4:
            continue
        rows.append((ob, calendar[end], j, d, a[6]))
        last = end
    hist = []
    train = {(j, d): design(u, btc, d) for j, u in enumerate(core[0]) for d in (-1, 1)}
    for start, stop in zip(EDGES[4:], EDGES[5:]):
        border = np.searchsorted(btc.t, start) - 25
        valid = [z for z in rows if z[1] < btc.t[border]]
        pnl = np.array([z[-1] for z in valid])
        log = dict(start=start, limit=btc.t[border], count=len(valid), removed=0)
        hist.append(log)
        if len(pnl) < 30 or min((pnl > 0).sum(), (pnl <= 0).sum()) < 5:
            continue
        x = np.array([train[j, d][ob] for ob, _, j, d, _ in valid])
        mean, scale, beta = fit(x, (pnl > 0).astype(float))
        gain = pnl[pnl > 0].mean()
        loss = -pnl[pnl <= 0].mean()
        threshold = loss / (gain + loss)
        log.update(
            mean=mean.tolist(),
            scale=scale.tolist(),
            beta=beta.tolist(),
            threshold=threshold,
            last=max(z[1] for z in valid),
        )
        for j, u in enumerate(fs):
            for d in (-1, 1):
                idx = np.flatnonzero(
                    (u.t >= start) & (u.t < stop) & (sig[:, j, 0] == d)
                )
                z = (design(u, btc, d)[idx] - mean) / scale
                prob = 1 / (1 + np.exp(-np.clip(beta[0] + z @ beta[1:], -25, 25)))
                remove = idx[prob < threshold]
                sig[remove, j, 0] = 0
                log["removed"] += len(remove)
    return hist
