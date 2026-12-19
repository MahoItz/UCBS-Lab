"""Reconcile mark-to-market independently from closed contract trades."""

import csv
from collections import Counter
from itertools import groupby
from datetime import datetime
import json
import numpy as np
from .model import CORE, START, END, inputs
from .study import OUT, save


def index(s):
    return (int(datetime.fromisoformat(s).timestamp()) - START) // 900


def drawdown(x):
    return float(100 * (1 - x / np.maximum.accumulate(np.r_[100, x])[1:]).max())


def inspect(key, tape):
    with (OUT / (key + "_trades.csv")).open() as f:
        rows = list(csv.DictReader(f))
    eq = np.load("data/validation/" + key + ".npz")["equity"]
    closed = np.zeros(len(eq))
    floating = np.zeros(len(eq))
    adverse = np.zeros(len(eq))
    for r in rows:
        i, j = index(r["start"]), index(r["end"])
        x = tape[:, CORE.index(r["symbol"])]
        d = 1 if r["side"] == "Long" else -1
        q, px, pnl = map(float, (r["qty"], r["entry"], r["pnl"]))
        closed[j] += pnl
        # Funding precedes exits and new orders. No payment at entry.
        last = j + int(r["reason"] in ("stop", "end"))
        section = x[i:last]
        funding = np.r_[0.0, np.cumsum(-d * q * section[1:, 10] * section[1:, 6])][: last - i]
        marked = d * q * (section[:, 9] - px) + funding - 0.0005 * q * px
        floating[i:j] += marked[: j - i]
        move = d * q * (section[:, 8 if d > 0 else 7] - section[:, 9])
        adverse[i:j] += np.minimum(0, move[: j - i])
        if last > j:
            adverse[j] += min(0, marked[-1] + move[-1] - pnl)
        r["minutes"] = 15 * (j - i)
        r["gross"] = pnl + float(r["fee"]) - float(r["funding"])
        r["beforeNext4h"] = int(j - i < 16)
        r["lossPctPrevClose"] = -100 * pnl / (eq[i - 1] if i else 100)
        r["stopGap"] = int(r["reason"] == "stop" and d * (x[j, 1] - float(r["stop"])) < -1e-8)
    rebuilt = 100 + np.cumsum(closed) + floating
    np.testing.assert_allclose(rebuilt, eq, rtol=0, atol=1e-7)
    seq = max((list(g) for neg, g in groupby(rows, lambda r: float(r["pnl"]) < 0) if neg), key=len)
    save(key + "_streak.csv", seq)
    stops = [r for r in rows if r["reason"] == "stop"]
    adverse_dd = 100 * (1 - (eq + adverse) / np.maximum.accumulate(np.r_[100, eq])[:-1])
    return dict(
        dd15=drawdown(eq),
        dd4=drawdown(eq[15::16]),
        adverse=float(adverse_dd.max()),
        stops=len(stops),
        same=sum(x["beforeNext4h"] for x in stops),
        gap=sum(r["stopGap"] for r in stops),
        worst=max(r["lossPctPrevClose"] for r in rows),
        over=int(sum(r["lossPctPrevClose"] > 0.5 for r in rows)),
        seq=len(seq),
        begin=min(x["start"] for x in seq),
        end=seq[-1]["end"],
        counts={f: Counter(x[f] for x in seq) for f in ("side", "symbol", "reason")},
        totals={f: sum(float(x[f]) for x in seq) for f in ("pnl", "fee", "funding", "gross")},
        grossLoss=sum(x["gross"] < 0 for x in seq),
        sameTime=len(seq) - len(set(x["start"] for x in seq)),
        quick=sum(x["minutes"] <= 1440 for x in seq),
        minus3=float(eq[-1] - sum(sorted(float(r["pnl"]) for r in rows)[-3:])),
    )


if __name__ == "__main__":
    tape = inputs(CORE, False, END)[0][-(END - START) // 900 :]
    stats = {k: inspect(k, tape) for k in ("V04", "M48")}
    (OUT / "risk.json").write_text(json.dumps(stats, indent=2))
