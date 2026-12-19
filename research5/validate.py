"""Fixed tables, transfer, stress, exposure and inference."""

import csv
import json
from dataclasses import replace

import numpy as np

from stage3.data import stamp

from .ledger import REASONS
from .rules import CORE, FRAMES, OTHER, REGIMES, Case, features, signals, tape
from .run import EDGES, OUT, freeze, play, summary, write

LIMITS = {"Осторожная": (1, 10), "Сбалансированная": (3, 20), "Агрессивная": (5, 35)}


def shortlist(rows):
    groups = {}
    main = [r for r in rows if r["case"]["lev"] <= 5]
    for name, (lev, dd) in LIMITS.items():
        subset = [
            r
            for r in main
            if r["case"]["lev"] <= lev
            and r["full"]["dd"] <= dd
            and not r["full"]["liq"]
            and r["full"]["n"] >= 20
        ]
        groups[name] = [
            r["key"]
            for r in sorted(subset, key=lambda r: (-r["score"], -r["full"]["final"]))[
                :5
            ]
        ]
    groups["Максимум"] = [max(main, key=lambda r: r["full"]["final"])["key"]]
    return groups


def bootstrap(months, n):
    log = np.log1p(np.array(months) / 100.0)
    rng = np.random.default_rng(20261218)
    draws = 100000
    blocks = rng.integers(len(log), size=(draws, (len(log) + 2) // 3))
    paths = log[
        ((blocks[:, :, None] + np.arange(3)) % len(log)).reshape(draws, -1)[
            :, : len(log)
        ]
    ]
    p = (1 + np.sum((paths - log.mean()).mean(1) >= log.mean())) / (draws + 1)
    curve = np.exp(np.cumsum(paths, axis=1))
    peak = np.maximum(1, np.maximum.accumulate(curve, axis=1))
    return dict(
        p=p,
        adjusted=min(1.0, p * n),
        dd95=np.quantile(100 * (1 - curve / peak).max(1), 0.95),
        loss=np.mean(curve[:, -1] < 1) * 100,
        interval=np.quantile(curve[:, -1] * 100, [0.025, 0.975]).tolist(),
    )


def describe(c, tr, coins=CORE, until=EDGES[-1]):
    tape_data = tape(c.market, coins)[0]
    fs = [features(c.market, c.tf, s) for s in coins]
    rows = []
    for a in tr:
        j, d, entry, end = map(int, a[:4])
        ob = int(a[10])
        u = fs[j]
        px = a[4]
        reason = REASONS[int(a[9])]
        data = tape_data[:, j]
        endtime = data[end, 0]
        # Exclude exit candle to avoid assigning excursions after the fill.
        before = data[entry:end]
        best, worst = (
            (before[:, 2], before[:, 3]) if d == 1 else (before[:, 3], before[:, 2])
        )
        mfe = max(0.0, d * (a[5] - px), np.max(d * (best - px), initial=0))
        mae = max(0.0, d * (px - a[5]), np.max(d * (px - worst), initial=0))
        future_end = endtime + 900 + 6 * FRAMES[c.tf] * 900
        last = np.searchsorted(data[:, 0], future_end)
        after = data[end + 1 : last, 2 if d == 1 else 3]
        future = (
            np.max(d * (after - px), initial=-np.inf) if future_end <= until else None
        )
        rows.append(
            dict(
                symbol=coins[j],
                side="Long" if d == 1 else "Short",
                start=stamp(data[entry, 0]),
                end=stamp(endtime),
                entry=px,
                exit=a[5],
                net=a[6],
                fee=a[7],
                funding=a[8],
                reason=reason,
                regime=REGIMES[u.reg[ob]],
                mae=mae / px * 100,
                mfe=mfe / px * 100,
                risk=a[11],
                partial=a[12],
                reversed=None if future is None else bool(future >= a[11]),
                cut=None if future is None else bool(future - d * (a[5] - px) >= a[11]),
                gaveBack=bool(mfe >= a[11] and a[6] < 0),
                late=bool(mfe < 0.5 * a[11] and a[6] < 0),
            )
        )
    return rows


def excursions(rows):
    stops = [r for r in rows if r["reason"] == "stop" and r["reversed"] is not None]
    early = [
        r for r in rows if r["reason"] in ("signal", "target") and r["cut"] is not None
    ]
    return dict(
        mae=np.median([r["mae"] for r in rows]),
        mfe=np.median([r["mfe"] for r in rows]),
        stop=[sum(x["reversed"] for x in stops), len(stops)],
        cut=[sum(x["cut"] for x in early), len(early)],
        gaveBack=sum(x["gaveBack"] for x in rows),
        late=sum(x["late"] for x in rows),
        n=len(rows),
    )


def csvout(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def experiment(c, coins=CORE, **kw):
    prepared = signals(c, coins)
    if c.mode == "ml":
        from .learning import filter_entries

        filter_entries(c, coins, prepared)
    return play(c, coins, prepared=prepared, **kw)


def validate(r, total):
    c = Case(**r["case"])
    raw = experiment(c)
    assert abs(raw[1][-1] - r["full"]["final"]) < 1e-8
    trades = describe(c, raw[2])
    csvout(OUT / (c.key + ".csv"), trades)
    parts = {s: sum(x["net"] for x in trades if x["symbol"] == s) for s in CORE}
    best = max(parts, key=parts.get)
    reduced = tuple(s for s in CORE if s != best)
    oos = summary(experiment(c, start=EDGES[4]))
    stats = bootstrap(oos["months"], total)
    costs = summary(experiment(c, cost=2))
    delay = summary(experiment(c, delay=1))
    transfer = summary(experiment(c, OTHER))
    six = summary(experiment(c, CORE + OTHER))
    omit = summary(experiment(c, reduced))
    positive = sum(z["final"] > 100 for z in r["folds"][4:])
    matched = replace(
        c, rule="M48", tf="4H", mode=c.mode if c.mode in ("vol", "risk") else "base"
    )
    passed = (
        positive >= 4
        and stats["adjusted"] < 0.05
        and r["full"]["minus3"] > 100
        and all(
            a["final"] > 100 and not a["liq"]
            for a in (oos, costs, delay, transfer, omit, r["full"])
        )
    )
    return dict(
        parts=parts,
        best=best,
        omit=omit,
        oos=oos,
        stats=stats,
        costs=costs,
        delay=delay,
        transfer=transfer,
        six=six,
        positive=positive,
        diagnostics=excursions(trades),
        passed=passed,
        matched=summary(experiment(matched)),
        control=matched.key,
    )


def replay_details():
    meta = json.loads((OUT / "replay.json").read_bytes())
    coins = ("SOLUSDT", "XRPUSDT")
    c = Case("F", "4H", "M48", "B", lev=5)
    until = meta["params"]["cutoff"]
    both = []
    for key, start in [("trades", 1789732800), ("allTrades", 1609459200)]:
        res = play(c, coins, start, until)
        chron = tape("F", coins)[0][:, 0, 0]
        saved = {(t["symbol"], t["start"], t["end"]): t["pnl"] for t in meta[key]}
        assert len(saved) == len(res[2])
        for a in res[2]:
            assert (
                abs(saved[coins[int(a[0])], chron[int(a[2])], chron[int(a[3])]] - a[6])
                < 1e-8
            )
        rows = describe(c, res[2], coins, until)
        csvout(OUT / (key + "24.csv"), rows)
        both.append(
            dict(
                dd=summary(res)["dd"],
                dual=summary(res)["dual"],
                diagnostics=excursions(rows),
            )
        )
    return both


def main():
    rows = json.loads((OUT / "journal.json").read_bytes())
    group = shortlist(rows)
    freeze(OUT / "finalists.json", group)
    chosen = list(dict.fromkeys(x for names in group.values() for x in names))
    lookup = {r["key"]: r for r in rows}
    data = {}
    for key in chosen:
        r = lookup[key]
        data[key] = validate(r, len(rows))
        write(OUT / "validation.json", data)
        print(key, round(data[key]["stats"]["adjusted"], 4), flush=True)
    controls = {}
    for m, side in (("S", "L"), ("F", "B"), ("F", "L"), ("F", "S")):
        for tf, name in (("4H", "M48"), ("1H", "Break168"), ("1H", "Wide168")):
            c = Case(m, tf, name, side)
            controls[c.key] = lookup[c.key]["full"]
    for size in (25, 100):
        c = Case("S", "4H", "M48", "L", "hold", size)
        controls["Hold" + str(size)] = summary(experiment(c))
    write(OUT / "controls.json", controls)
    write(OUT / "replay_details.json", replay_details())
    diags = {}
    for cfg in json.loads((OUT / "selection.json").read_bytes())["core"]:
        c = Case(**cfg)
        diags[c.key] = excursions(describe(c, experiment(c)[2]))
    write(OUT / "mae.json", diags)
    csvout(
        OUT / "summary.csv",
        [
            dict(
                key=r["key"],
                **r["case"],
                group=r["group"],
                score=r["score"],
                **{k: v for k, v in r["full"].items() if not isinstance(v, list)},
                **{f"window{i}": v["final"] for i, v in enumerate(r["folds"])},
            )
            for r in rows
        ],
    )


if __name__ == "__main__":
    main()
