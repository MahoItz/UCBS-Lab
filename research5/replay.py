"""Reproduce the local UCBS run without changing either SQLite database."""

import json
import sqlite3
import zlib
from pathlib import Path

from lab.market import limit
from lab.simulation import Settings, run
from stage3.data import stamp

OUT = Path("research5/out")
OUT.mkdir(exist_ok=True)


def main():
    with sqlite3.connect("file:data/lab/history.sqlite3?mode=ro", uri=True) as db:
        p, d = db.execute("select params,detail from runs where id=24").fetchone()
    ref = json.loads(zlib.decompress(d))
    r = Settings.model_validate_json(p)
    res = run(r)
    print(
        [stamp(t) for t in r.bounds()], stamp(limit("future")), res["stats"], flush=True
    )
    for k in ("stats", "params", "balance", "drawdown", "months", "trades", "times"):
        assert ref[k] == res[k], k
    summary = {
        "params": res["params"],
        "trades": res["trades"],
        "months": res["months"],
        "stats": res["stats"],
    }
    for lev in (1, 2, 3, 5):
        summary[str(lev)] = (
            run(r.model_copy(update={"leverage": lev}))["stats"]
            if lev != 5
            else res["stats"]
        )
    for key, update in [
        ("all", dict(start="2021-01-01", startOffset=0)),
        ("noFee", dict(fee=0)),
        ("noSlip", dict(slip=0)),
        ("double", dict(fee=0.1, slip=6)),
    ]:
        a = run(Settings(**{**json.loads(p), **update}))
        summary[key] = a["stats"]
        if key == "all":
            summary["allMonths"] = a["months"]
            summary["allTrades"] = a["trades"]
            print(key, a["stats"], flush=True)
    (OUT / "replay.json").write_text(json.dumps(summary, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
