"""Lab adapters for the frozen research cases. Experiments never write to watch."""

import numpy as np
from stage3 import engine as e
from validation import model as m
from validation.ledger import RISK, VOL, FIXED, PERCENT


def catalog_entry(key):
    from .simulation import Settings

    p = Settings(**m.params(key))
    original = p.model_dump(mode="json")
    v = next((x for x in m.W["variants"] if x["id"] == key), None)
    history = (
        f"2022 – ноябрь 2026 · {v['final']:.2f} USDT из 100. Просадка {v['ddPct']:.2f}%."
        if v
        else "Контроль V04 с теми же условиями и выходом при 0%."
    )
    return dict(
        family=key, n=p.n, tf=p.tf, exit=p.exit, history=history, options=[p.n], original=original
    )


def uses_watch(r):
    return r.family in m.CASES or (
        r.family == "Momentum" and r.n == 48 and r.exit == "native" and r.risk
    )


def run(r, start, end, times):
    m.frozen()
    case = m.CASES.get(r.family, m.CASES["M48"])
    spot = r.market == "spot"
    tape, spec = m.inputs(r.coins, spot, end)
    fs = m.prepare(tape, r.tf)
    z = m.signals(
        fs,
        case["rule"],
        {"Long": "L", "Short": "S", "Both": "B"}[r.direction],
        case["mode"] == "fade",
    )
    mode = RISK if r.risk else VOL if r.volatility else FIXED if r.fixed else PERCENT
    eq, tr, book, sk, _, state, _ = m.execute(
        tape,
        spec,
        fs,
        z,
        start,
        end,
        r.capital,
        r.size,
        mode,
        spot,
        r.leverage,
        r.fee / 100,
        r.slip,
        r.maintenance / 100,
        tf=r.tf,
    )
    trades = list(m.transactions(tape, r.coins, tr, r.leverage))
    # Preserve signal bars on the chart and the worst 15m drawdown in each.
    ts = tape[-len(eq) :, 0, 0]
    starts = np.searchsorted(ts, times)
    peak = np.maximum.accumulate(np.r_[r.capital, eq])[1:]
    dd = np.maximum.reduceat(100 * (1 - eq / peak), starts)
    curve = eq[np.r_[starts[1:] - 1, len(eq) - 1]]
    return (
        curve,
        trades,
        int(sk.sum()),
        book[e.FEE],
        int(state[:, e.LIVE].sum()),
        eq[-1] - book[e.CASH],
    ), dd
