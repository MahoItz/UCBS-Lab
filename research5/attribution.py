"""Counterfactuals for run 24, scoped to this process."""

import json
from unittest.mock import patch

import numpy as np

from lab import futures
from lab.simulation import Settings, run

from .run import OUT, write


def main():
    saved = json.loads((OUT / "replay.json").read_bytes())
    r = Settings(**saved["params"])
    data = {}
    original = futures.open_position

    def unprotected(*args):
        p = original(*args)
        if p:
            p["stop"] = 0.0 if p["d"] == 1 else np.inf
        return p

    raw = futures.raw

    def nofund(s):
        x, m, f = raw(s)
        return x, m, f[:0]

    with patch.object(futures, "open_position", unprotected):
        data["noStop"] = run(r)["stats"]
    with patch.object(futures, "raw", nofund):
        data["noFunding"] = run(r)["stats"]
    for side in ("Long", "Short"):
        data[side] = run(r.model_copy(update={"direction": side}))["stats"]
    for lev in (1, 2, 3):
        q = Settings(
            **{
                **saved["params"],
                "start": "2021-01-01",
                "startOffset": 0,
                "leverage": lev,
            }
        )
        data[str(lev)] = run(q)["stats"]
    write(OUT / "counterfactual.json", data)


if __name__ == "__main__":
    main()
