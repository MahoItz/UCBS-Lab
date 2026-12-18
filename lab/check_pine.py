"""Offline PineTS probes. Run after npm run build, from the project root."""

import csv
import json
import subprocess
from pathlib import Path
from datetime import datetime
import numpy as np
from .pine_store import series, Period
from .simulation import Settings, run
from stage3.signals import Features, arrays
from stage3.research import epoch

HERE = Path(__file__).parent
ROOT = HERE.parent


def execute(data, code, **options):
    payload = dict(data, code=code, **options)
    result = subprocess.run(
        ["node", str(HERE / "pine/probe.mjs")],
        input=json.dumps(payload).encode(),
        stdout=subprocess.PIPE,
        check=True,
        timeout=32,
    )
    return json.loads(result.stdout)


def points(result, name):
    return {
        int(t): v for p in result["plots"] if p["name"] == name for t, v, _ in p["data"]
    }


def compare(family):
    momentum = family == "Momentum"
    tf, n, rule = ("4H", 48, "native") if momentum else ("1H", 168, "ema100")
    settings = Settings(coins=["BTCUSDT"], tf=tf, family=family, n=n, exit=rule)
    py = run(settings)
    data = series(Period(coin="BTCUSDT", tf=tf, start="2025-09-01", end="2026-11-30"))
    code = (HERE / f"pine/{family}.pine").read_text(encoding="utf8")
    # Diagnostic plots only. Compare the unmodified strategy first.
    plain = execute(data, code)
    out = execute(
        data,
        code
        + '\nplot(signal ? 1 : 0,"raw")\nplot(leave ? 1 : 0,"leave")\nplot(ticks,"ticks")',
    )
    if "error" in plain or "error" in out:
        raise ValueError(plain.get("error") or out["error"])
    assert plain["trades"] == out["trades"] and plain["stats"] == out["stats"]
    a = np.array(data["bars"])
    sig = arrays([Features(a)], family, n)[:, 0]
    for key, j in [("raw", 0), ("leave", 1 if momentum else 3)]:
        ts = {
            int(t)
            for t, v in points(out, key).items()
            if v and t >= epoch("2026-01-01")
        }
        expected = set(a[(sig[:, j] > 0) & (a[:, 0] >= epoch("2026-01-01")), 0])
        print(family, key, len(ts), len(expected), "mismatch", len(ts ^ expected))
        assert ts == expected
    compare_trades(py["trades"], py["stats"]["final"], out, data)


def compare_trades(trades, final, out, data):
    real = out["trades"]
    print(
        "trades, final UCBS/Pine", len(trades), len(real), final, out["stats"]["equity"]
    )
    pairs = [(p, t) for p in trades for t in real if p["start"] == t["start"]]
    print(
        "same entry times",
        len(pairs),
        {
            k: sum(abs(p[k] - t[k]) < 1e-7 for p, t in pairs)
            for k in ["entry", "end", "price"]
        },
    )
    ticks = points(out, "ticks")
    print(
        "SL matches",
        sum(
            abs(
                p["stop"]
                - (t["entry"] - ticks[t["start"] - data["step"]] * data["tick"])
            )
            < 1e-7
            for p, t in pairs
        ),
    )
    if points(out, "targets"):
        target = points(out, "targets")
        print(
            "TP matches",
            sum(
                abs(
                    p["target"]
                    - (t["entry"] + target[t["start"] - data["step"]] * data["tick"])
                )
                < 1e-7
                for p, t in pairs
            ),
        )
    assert len(pairs) == len(real) == len(trades)
    for p, t in pairs:
        assert all(abs(p[k] - t[k]) < 1e-7 for k in ("entry", "end", "price"))
        assert (
            abs(
                p["stop"]
                - (t["entry"] - ticks[t["start"] - data["step"]] * data["tick"])
            )
            < 1e-7
        )
        if p["target"]:
            assert (
                abs(
                    p["target"]
                    - (t["entry"] + target[t["start"] - data["step"]] * data["tick"])
                )
                < 1e-7
            )
    print(
        "first", real[0]["entry"], real[0]["price"], "fees", sum(t["fee"] for t in real)
    )


def stamp(s):
    return int(datetime.fromisoformat(s).timestamp())


def lite():
    data = series(Period(coin="BTCUSDT", tf="1H", start="2026-09-01", end="2026-10-31"))
    src = (ROOT / "UCBS.pine").read_text(encoding="utf-8-sig")
    base = execute(data, src)
    out = execute(
        data,
        src
        + '\nplot(stopTicks,"ticks")\nplot(goalTicks,"targets")\nplot(buy ? 1 : 0,"buy")',
    )
    assert base["trades"] == out["trades"] and base["stats"] == out["stats"]
    with (ROOT / "results/october_trades.csv").open(encoding="utf-8-sig") as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if r["scenario"] == "pine" and r["asset"] == "BTCUSDT"
        ]
    trades = [
        dict(
            start=stamp(r["entry_utc"]),
            end=stamp(r["exit_bar_utc"]),
            entry=float(r["entry_price"]),
            price=float(r["exit_price"]),
            stop=float(r["stop"]),
            target=float(r["target"]),
        )
        for r in rows
    ]
    assert {t for t, v in points(out, "buy").items() if v} == {
        stamp(r["signal_bar_utc"]) for r in rows
    }
    print("Lite signals", len(rows))
    compare_trades(trades, 100 + sum(float(r["net_usdt"]) for r in rows), out, data)
    assert (
        len(base["trades"]) == 12
        and abs(base["stats"]["equity"] - 99.8563766866) < 1e-8
    )


if __name__ == "__main__":
    lite()
    for family in ["Momentum", "Breakout"]:
        compare(family)
