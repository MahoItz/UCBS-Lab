"""Paired V04 and Momentum 48 trials. Run from project root."""

import csv
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import numpy as np
from stage3 import engine as e
from stage3.data import stamp
from stage3.signals import lag, cross
from stage3.research import epoch
from .model import (
    CORE,
    COINS,
    OTHER,
    START,
    END,
    inputs,
    prepare,
    execute,
    transactions,
    signals,
    W,
)
from .ledger import REJECT
from .check import audit

OUT = Path("validation/out")
OUT.mkdir(exist_ok=True)
AXES = [
    [36, 42, 48, 54, 60],
    [3, 3.5, 4, 4.5, 5],
    [0, 1, 1.5, 2, 2.5, 3],
    [1.5, 2, 2.5, 3],
    [0.25, 0.5, 0.75, 1],
]
CAPITAL = [50, 100, 150, 200, 250, 500, 1000, 2500, 5000, 10000]
HORIZONS = [1, 3, 6, 12, 24]
EDGES = [epoch(f"{i // 12}-{i % 12 + 1:02}-01") for i in range(2021 * 12, 2026 * 12 + 12)]


def save(name, rows):
    with (OUT / name).open("w", encoding="utf8", newline="") as out:
        writer = None
        for i, row in enumerate(rows):
            if not writer:
                writer = csv.DictWriter(out, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            if i % 25 == 0:
                out.flush()


def test(
    ctx,
    z,
    start=START,
    end=END,
    capital=100,
    period=48,
    entry=4,
    exit=2,
    atr=2,
    risk=0.5,
    fee=0.0005,
    slip=3,
    delay=0,
    diagnostic=0,
    detail=False,
):
    coins, tape, spec, fs = ctx
    eq, tr, b, sk, peak, state, _ = execute(
        tape,
        spec,
        fs,
        z,
        start,
        end,
        capital,
        risk,
        fee=fee,
        slip=slip,
        atr=atr,
        delay=delay,
        diagnostic=diagnostic,
    )
    pnl = tr[:, 6]
    assert not state[:, e.LIVE].any() and b[e.MINCASH] >= 0 and np.isfinite(eq).all()
    assert abs(eq[-1] - capital - pnl.sum()) < 1e-6 and peak <= 0.0600001
    high = np.maximum.accumulate(np.r_[capital, eq])[1:]
    dd = 100 * (1 - eq / high)
    label = "M48" if exit == 0 else "V04"
    counts = Counter(int(x) for x in tr[:, 0])
    if detail:
        rows = list(transactions(tape, coins, tr, 1))
        for row in rows:
            row["start"], row["end"] = stamp(row["start"]), stamp(row["end"])
        save(label + "_trades.csv", rows)
        save(
            label + "_skips.csv", [dict(coin=s, **dict(zip(REJECT, x))) for s, x in zip(coins, sk)]
        )
        np.savez_compressed(Path("data/validation") / (label + ".npz"), equity=eq, dd=dd)
    losses = -pnl[pnl < 0].sum()
    return dict(
        model=label,
        start=stamp(start)[:10],
        end=stamp(end)[:10],
        capital=capital,
        period=period,
        entry=entry,
        exit=exit,
        atr=atr,
        risk=risk,
        fee=fee,
        slip=slip,
        delay=delay,
        diagnostic=diagnostic,
        coins=" ".join(s[:-4] for s in coins),
        final=eq[-1],
        ret=100 * (eq[-1] / capital - 1),
        dd=dd.max(),
        n=len(tr),
        skips=sk.sum(),
        long=pnl[tr[:, 1] == 1].sum(),
        short=pnl[tr[:, 1] == -1].sum(),
        charges=b[e.FEE],
        funding=tr[:, 8].sum(),
        liquidations=(tr[:, 9] == 6).sum(),
        collisions=b[e.DUAL],
        riskMax=peak * 100,
        win=100 * (pnl > 0).sum() / max(1, len(tr)),
        pf=pnl[pnl > 0].sum() / losses if losses else "",
        **{s[:-4]: counts[coins.index(s)] if s in coins else 0 for s in COINS},
    )


def standard(ctx):
    for rule, threshold in [("Fade", 2), ("M48", 0)]:
        z = signals(ctx[-1], rule, "B")

        def trial(**kw):
            return test(ctx, z, exit=threshold, **kw)

        for amount in CAPITAL:
            yield dict(group="capital", **trial(capital=amount, detail=amount == 100))
        for diagnostic in (1, 2, 3):
            yield dict(group="filters", **trial(diagnostic=diagnostic))
        for fee, slip, delay in [
            (0.0005, 6, 0),
            (0.0005, 9, 0),
            (0.001, 3, 0),
            (0.001, 6, 0),
            (0.0005, 3, 1),
            (0.0005, 3, 2),
            (0.001, 6, 1),
        ]:
            yield dict(group="stress", **trial(fee=fee, slip=slip, delay=delay))
        for h in HORIZONS:
            for i in range(len(EDGES) - h):
                yield dict(group=f"{h}m", **trial(start=EDGES[i], end=EDGES[i + h]))


def baskets(full, fs):
    for coins in (
        [(s,) for s in CORE]
        + [tuple(s for s in CORE if s != drop) for drop in CORE]
        + [CORE, OTHER, COINS]
    ):
        idx = [COINS.index(s) for s in coins]
        ctx = (coins, full[0][:, idx, :].copy(), full[1][idx], [fs[i] for i in idx])
        for rule, threshold in [("Fade", 2), ("M48", 0)]:
            yield test(ctx, signals(ctx[-1], rule, "B"), exit=threshold)


def grid(ctx):
    fs = ctx[-1]

    def batch(values):
        period, entry, exit = values
        z = np.zeros((len(fs[0].t), len(fs), 4))
        for j, f in enumerate(fs):
            roc = f.c / lag(f.c, period) - 1
            z[:, j, 0] = cross(roc, entry / 100).astype(int) - cross(-roc, entry / 100)
            z[:100, j, 0] = 0
            z[:, j, 1] = roc <= exit / 100
            z[:, j, 2] = -roc <= exit / 100
            z[:, j, 3] = f.atr
        return [
            test(ctx, z, period=period, entry=entry, exit=exit, atr=atr, risk=risk)
            for atr, risk in product(*AXES[3:])
        ]

    with ThreadPoolExecutor(5) as pool:
        for rows in pool.map(batch, product(*AXES[:3])):
            yield from rows


if __name__ == "__main__":
    audit()
    full = inputs(COINS, False, END)
    fs = prepare(full[0], "4H")
    ctx = (CORE, full[0][:, :4].copy(), full[1][:4], fs[:4])
    (OUT / "protocol.json").write_text(
        json.dumps(
            dict(
                coins=COINS,
                axes=AXES,
                capital=CAPITAL,
                horizons=HORIZONS,
                watch=W["source"],
                filters=full[1].tolist(),
            ),
            indent=2,
        )
    )
    save("runs.csv", standard(ctx))
    save("baskets.csv", baskets(full, fs))
    print("grid", flush=True)
    save("grid.csv", grid(ctx))
    print("done", flush=True)
