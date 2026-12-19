"""Bounded, checkpointed walk-forward study."""

import json
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from stage3 import engine as e
from stage3.data import stamp
from stage3.research import epoch

from .ledger import MODES, simulate
from .replay import OUT
from .rules import CORE, OTHER, Case, grid, signals, tape

EDGES = [
    epoch(f"{year}-{month:02}-01") for year in range(2022, 2027) for month in (1, 7)
] + [epoch("2026-12-01")]
CACHE = Path("data/research5")
CACHE.mkdir(exist_ok=True)


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            obj,
            ensure_ascii=False,
            allow_nan=False,
            indent=1,
            default=lambda v: v.item(),
        ),
        encoding="utf8",
    )
    tmp.replace(path)


def play(c, coins=CORE, start=EDGES[0], end=EDGES[-1], cost=1, delay=0, prepared=None):
    fs, sig = prepared if prepared is not None else signals(c, coins)
    market, spec = tape(c.market, coins)
    lo, hi = np.searchsorted(market[:, 0, 0], [start, end])
    first = np.searchsorted(fs[0].t, start)
    assert (lo == 0 or fs[0].end[first - 1] + 1 == lo) and fs[0].end[
        np.searchsorted(fs[0].t, end) - 1
    ] + 1 == hi
    v, tr, b, sk, risk, live = simulate(
        market,
        spec,
        sig,
        fs[0].end,
        lo,
        hi,
        first,
        c.market == "S",
        MODES.index(c.mode),
        float(c.size),
        c.lev,
        cost,
        delay,
        c.rule == "Wide168",
    )
    assert b[e.MINCASH] >= 0 and np.isfinite(v).all() and v.min() >= -1e-8
    if c.market == "F":
        assert not live and abs(v[-1] - 100 - tr[:, 6].sum()) < 1e-6
    return market[lo:hi, 0, 0], v, tr, b, sk, risk, live


def control():
    from lab.simulation import Settings, run

    for m in "FS":
        coins = ("SOLUSDT", "XRPUSDT") if m == "F" else CORE[:3]
        c = Case(m, "4H", "M48", "B" if m == "F" else "L", lev=5 if m == "F" else 1)
        p = json.loads((OUT / "replay.json").read_bytes())["params"] if m == "F" else {}
        r = Settings(**p)
        ref = run(r)
        t, v, tr, *_ = play(c, coins, *r.bounds())
        print(c.key, v[-1], len(tr), ref["stats"]["final"], flush=True)
        assert np.allclose(
            v[np.r_[np.diff(t // 14400) > 0, True]], ref["balance"], rtol=0, atol=1e-7
        )
        assert np.allclose(
            np.sort(tr[:, 6]),
            sorted(x["pnl"] for x in ref["trades"]),
            rtol=0,
            atol=1e-7,
        )
        if m == "F":
            assert np.array_equal(
                t[
                    tr[:, 2].astype(int)
                    - np.searchsorted(tape(m, coins)[0][:, 0, 0], t[0])
                ],
                [x["start"] for x in ref["trades"]],
            )
            _, v, tr, *_ = play(c, coins, epoch("2021-01-01"), r.bounds()[1])
            print("full", v[-1], len(tr))
            assert abs(v[-1] - 82.16634325739807) < 1e-6


def summary(result):
    t, v, tr, b, sk, risk, live = result
    peak = np.maximum.accumulate(np.r_[100, v])[1:]
    dd = 100 * (1 - v / peak)
    trough = dd.argmax()
    p = np.argmax(np.r_[100, v[: trough + 1]])
    recovered = np.flatnonzero(v[trough:] >= peak[trough])
    recovery = (
        t[trough + recovered[0] if len(recovered) else -1] - t[max(0, p - 1)]
    ) / 86400
    pnl = tr[:, 6]
    losses = -pnl[pnl < 0].sum()
    streak = maxloss = 0
    for z in pnl:
        streak = streak + 1 if z < 0 else 0
        maxloss = max(maxloss, streak)
    ends = e.boundaries(t)
    mo = v[ends]
    prev = np.r_[100, mo[:-1]]
    ret = 100 * (mo / prev - 1)
    return dict(
        final=v[-1],
        dd=dd.max(),
        recoveryDays=recovery,
        recovered=bool(len(recovered)),
        n=len(tr),
        win=100 * np.mean(pnl > 0) if len(tr) else 0,
        pf=pnl[pnl > 0].sum() / losses if losses else None,
        streak=maxloss,
        fee=b[e.FEE],
        funding=tr[:, 8].sum(),
        liq=int((tr[:, 9] == 6).sum()),
        dual=int(b[e.DUAL]),
        skipped=int(sk.sum()),
        skipReasons=sk.tolist(),
        blocked=int(b[e.BLOCKED]),
        partial=int(b[e.PARTS]),
        unsplit=int(b[e.UNSPLIT]),
        live=int(live),
        mincash=b[e.MINCASH],
        inventory=v[-1] - b[e.CASH],
        risk=100 * risk,
        minus3=v[-1] - np.sort(pnl[pnl > 0])[-3:].sum(),
        months=ret.tolist(),
        balances=mo.tolist(),
    )


def score(w):
    r = [a["final"] - 100 for a in w]
    return np.median(r) + 0.25 * np.mean(r) - 0.25 * max(a["dd"] for a in w)


def ranked(rows, n):
    choices = [
        r
        for r in rows
        if sum(a["n"] for a in r["folds"][:4]) >= 20
        and not any(a["liq"] for a in r["folds"][:n])
    ]
    return sorted(choices, key=lambda r: (-score(r["folds"][:n]), r["key"]))


def management(leaders):
    for c in leaders:
        for mode in MODES[1:18]:
            yield replace(c, mode=mode)
        for size in (10, 15, 20, 25, 33, 50):
            for lev in (1,) if c.market == "S" else (1, 2, 3, 5):
                if size != 25 or lev != 1:
                    yield replace(c, size=size, lev=lev)
        for size in (0.25, 0.5, 1, 1.5, 2):
            yield replace(c, mode="risk", size=size)
        if c.market == "F":
            for lev in (10, 20):
                yield replace(c, lev=lev)


def batch(cases, group, first, last, full=False):
    from concurrent.futures import ThreadPoolExecutor

    def trial(c):
        path = CHECK / (c.key + ".json")
        row = (
            json.loads(path.read_bytes())
            if path.exists()
            else dict(key=c.key, case=asdict(c), group=group, folds=[])
        )
        if len(row["folds"]) >= last and (not full or "full" in row):
            return row
        prepared = signals(c, CORE)
        if c.mode == "ml":
            from .learning import filter_entries

            row["training"] = filter_entries(c, CORE, prepared)
        assert len(row["folds"]) >= first
        for i in range(len(row["folds"]), last):
            row["folds"].append(
                summary(play(c, start=EDGES[i], end=EDGES[i + 1], prepared=prepared))
            )
        if full:
            row["full"] = summary(play(c, prepared=prepared))
            row["score"] = score(row["folds"][4:])
        write(path, row)
        return row

    with ThreadPoolExecutor(5) as pool:
        return list(pool.map(trial, cases))


def freeze(path, obj):
    if path.exists():
        assert json.loads(path.read_bytes()) == obj, path
    else:
        write(path, obj)


def study():
    from hashlib import sha256

    checks = json.loads((OUT / "checksums.json").read_bytes())
    assert len(checks) == 1278 and all(x[-1] == "ok" for x in checks.values())
    cases = list(grid())
    assert len(cases) <= 320 and len(set(cases)) == len(cases)
    manifest = {
        "plan": sha256(Path("PLAN_STRATEGY_RESEARCH.md").read_bytes()).hexdigest(),
        "windows": [stamp(t) for t in EDGES],
        "core": list(CORE),
        "transfer": list(OTHER),
        "rules": [c.key for c in cases],
    }
    freeze(OUT / "protocol.json", manifest)
    files = [
        Path("research5") / f"{s}.py" for s in ("run", "rules", "ledger", "learning")
    ]
    files.extend(
        [
            OUT / "checksums.json",
            Path("data/lab/exchange.json"),
            Path("stage3/engine.py"),
            Path("stage3/signals.py"),
        ]
    )
    files.extend(Path("stage3/specs") / f"{s}.json" for s in CORE + OTHER)
    hashes = {str(p): sha256(p.read_bytes()).hexdigest() for p in files}
    for m in "SF":
        prices = tape(m, CORE)[0]
        hashes[m] = sha256(
            prices[: np.searchsorted(prices[:, 0, 0], EDGES[-1])]
        ).hexdigest()
    freeze(CHECK / "sources.json", hashes)
    print("classical", len(cases), flush=True)
    rows = batch(cases, "signal", 0, 4)
    leaders = []
    for r in ranked(rows, 4):
        c = Case(**r["case"])
        count = sum(x.market == c.market for x in leaders)
        if count < (3 if c.market == "F" else 1) and not any(
            x.market == c.market and x.rule == c.rule for x in leaders
        ):
            leaders.append(c)
    assert len(leaders) == 4
    mgmt = list(management(leaders))
    assert len(mgmt) <= 240
    freeze(
        OUT / "selection.json",
        {"core": [asdict(c) for c in leaders], "management": [c.key for c in mgmt]},
    )
    print([x.key for x in leaders], flush=True)
    walk = []
    for i in range(4, 10):
        top = ranked(rows, i)[0]
        freeze(
            OUT / f"before_{i}.json",
            dict(
                start=stamp(EDGES[i]),
                key=top["key"],
                score=float(score(top["folds"][:i])),
            ),
        )
        rows = batch(cases, "signal", i, i + 1, i == 9)
        winner = next(r for r in rows if r["key"] == top["key"])
        walk.append(
            dict(key=top["key"], start=stamp(EDGES[i]), test=winner["folds"][i])
        )
        print(i, top["key"], walk[-1]["test"]["final"], flush=True)
    write(OUT / "walk.json", walk)
    rows += batch(mgmt, "management", 0, 10, True)
    write(OUT / "classic.json", rows)
    print("classic complete", len(rows), flush=True)
    ml = [replace(c, mode=mode) for c in leaders for mode in ("horizon", "ml")]
    rows += batch(ml, "learning", 0, 10, True)
    write(OUT / "journal.json", rows)
    print("total", len(rows), flush=True)


CHECK = CACHE / "progress"
CHECK.mkdir(exist_ok=True)
if __name__ == "__main__":
    study()
