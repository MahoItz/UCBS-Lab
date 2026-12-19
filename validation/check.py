"""Check the committed audit and compare every finalist with its frozen result."""

from hashlib import sha256
import json
from stage3 import engine as e
from lab.market import ROOT
from .ledger import RISK, PERCENT, VOL
from .model import (
    W,
    CORE,
    START,
    END,
    CASES,
    inputs,
    prepare,
    signals,
    execute,
    WATCH,
)
from research5.run import play, Case
import numpy as np


def audit():
    for name, digest in W["source"].items():
        assert sha256((WATCH.parents[1] / name).read_bytes()).hexdigest() == digest
    entries = json.loads((WATCH.parent / "checksums.json").read_bytes())
    assert len(entries) == 1278
    for key, (digest, source, _, status) in entries.items():
        s, k, y, m = key.split("|")
        path = ROOT / s / f"{y}-{int(m):02}-{k}.npz"
        assert status == "ok" and sha256(path.read_bytes()).hexdigest() == digest, key
        with np.load(path) as a:
            assert str(a["source"]) == source, key
    print("SHA", len(entries), flush=True)


def check():
    audit()
    for spot in (False, True):
        data, spec = inputs(CORE, spot, END)
        frames = {}
        for v in W["variants"]:
            c = CASES[v["id"]]
            if (c["market"] == "S") != spot:
                continue
            tf = c["tf"]
            if tf not in frames:
                frames[tf] = prepare(data, tf)
            fs = frames[tf]
            z = signals(fs, c["rule"], c["side"], c["mode"] == "fade")
            eq, tr, b, sk, *_ = execute(
                data,
                spec,
                fs,
                z,
                START,
                END,
                spot=spot,
                lev=c["lev"],
                fee=0.001 if spot else 0.0005,
                size=c["size"],
                tf=tf,
                mode={"risk": RISK, "vol": VOL}.get(c["mode"], PERCENT),
            )
            print(v["id"], eq[-1], len(tr), sk.sum(), flush=True)
            assert abs(eq[-1] - v["final"]) < 1e-7
            ref = play(Case(**c))
            np.testing.assert_allclose(eq, ref[1], rtol=0, atol=1e-8)
            np.testing.assert_allclose(tr[:, :13], ref[2], rtol=0, atol=1e-8)
            assert b[e.MINCASH] >= 0 and sk.sum() == ref[4].sum()


if __name__ == "__main__":
    check()
