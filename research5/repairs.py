"""Independently verify API rows omitted from source archives."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from lab.archives import ROOT, api_rows
from stage3.data import stamp

from .rules import CORE, OTHER
from .run import OUT, write


def verify(path):
    with np.load(path) as a:
        if "api" not in a or not a["api"].size:
            return []
        t = a["api"]
        bars = a["bars"]
    result = []
    kind = path.stem.split("-")[-1]
    for g in np.split(t, np.flatnonzero(np.diff(t) != 900) + 1):
        left, right = int(g[0]), int(g[-1]) + 900
        fresh = api_rows(path.parent.name, kind, left, right)
        assert np.array_equal(fresh, bars[np.isin(bars[:, 0], g)]), path
        result.append([path.parent.name, kind, stamp(left), stamp(right), len(g)])
    return result


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        result = sum(
            pool.map(
                verify,
                [
                    p
                    for s in CORE + OTHER
                    for p in sorted((ROOT / s).glob("*.npz"))
                    if p.name[:7] <= "2026-11"
                ],
            ),
            [],
        )
    print(len(result), sum(r[-1] for r in result))
    write(OUT / "repairs.json", result)
