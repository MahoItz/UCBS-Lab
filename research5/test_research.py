"""Regression, timing and accounting checks for the research snapshot."""

import json
import re
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import rules
from .ledger import MODES, simulate
from .rules import CORE, Case, grid
from .run import EDGES, OUT, control, play, ranked
from .validate import shortlist


def read(name):
    return json.loads((OUT / (name + ".json")).read_bytes())


def toy(bars, side=1, mode="base", lev=1, delay=0, size=25.0):
    n, k = bars.shape[:2]
    specs = np.tile([0.01, 0.001, 0.001, 5.0, 10000.0, 0.01], (k, 1))
    sig = np.zeros((n, k, 10))
    sig[0, :, 0] = side
    sig[:, :, 3] = 2.0
    sig[:, :, 8] = 100.0
    return simulate(
        bars,
        specs,
        sig,
        np.arange(n),
        0,
        n,
        0,
        False,
        MODES.index(mode),
        float(size),
        lev,
        1,
        delay,
        False,
    )


class Execution(unittest.TestCase):
    def setUp(self):
        self.x = np.tile(
            [0.0, 100.0, 101.0, 99.0, 100.0, 5.0, 100.0, 101.0, 99.0, 100.0, 0.0],
            (6, 1, 1),
        )
        self.x[:, 0, 0] = np.arange(6) * 900

    def test_next_open_and_stop_on_first_bar(self):
        self.x[1, 0, 3] = 90
        v, tr, *_ = toy(self.x)
        self.assertEqual(len(tr), 1)
        self.assertEqual(v[0], 100)
        self.assertEqual(tuple(tr[0, 2:6]), (1, 1, 100.03, 96.0))
        self.assertEqual(tr[0, 9], 1)
        self.assertAlmostEqual(v[-1] - 100, tr[0, 6])
        self.assertEqual(toy(self.x, delay=1)[1][0, 2], 2)

    def test_funding_only_on_existing(self):
        self.x[1, 0, 10] = 0.01
        self.x[2, 0, 10] = 0.002
        self.assertAlmostEqual(toy(self.x)[1][0, 8], -0.002 * 100 * 0.249)
        self.assertAlmostEqual(toy(self.x, -1)[1][0, 8], 0.002 * 100 * 0.25)

    def test_isolation_and_priority(self):
        self.x[1, 0, 3] = 60
        self.x[1, 0, 8] = 60
        v, tr, *_ = toy(self.x, lev=5)
        self.assertEqual(tr[0, 9], 6)
        self.assertGreater(v[-1], 74.9)
        self.assertLess(v[-1], 75.1)
        self.x[1, 0, 2] = 110
        self.assertEqual(toy(self.x, mode="tp")[1][0, 9], 1)

    def test_budget_and_minimum(self):
        x = np.tile(self.x, (1, 4, 1))
        v, tr, b, sk, *_ = toy(x, size=60)
        self.assertEqual(len(tr), 1)
        self.assertEqual(sk[2], 3)
        self.assertEqual(toy(x, size=2)[3][1], 4)
        self.assertLessEqual(toy(x, mode="risk", size=2)[4], 0.06 + 1e-10)
        self.assertEqual(len(toy(x, mode="single")[1]), 1)

    def test_control(self):
        control()

    def test_prefix(self):
        # Cut through the middle of a day. Appending bars must not change earlier signals.
        def short(m, tf, s):
            x, _, f = rules.source(m, s)
            stop = EDGES[4] + 12 * 3600
            return rules.Indicators(x[x[:, 0] < stop], 16, f[f[:, 0] < stop])

        chosen = [
            c for c in grid() if c.tf == "4H" and c.market == "F" and c.side == "B"
        ]
        cache = {s: short("F", "4H", s) for s in CORE}
        for c in chosen:
            _, full = rules.signals(c, CORE)
            with patch.object(rules, "features", side_effect=lambda m, tf, s: cache[s]):
                _, cut = rules.signals(c, CORE)
            np.testing.assert_allclose(
                full[: len(cut)], cut, rtol=0, atol=1e-12, equal_nan=True, err_msg=c.key
            )


class Outputs(unittest.TestCase):
    def test_training_ties_do_not_depend_on_exit_order(self):
        from . import learning

        case = Case("F", "4H", "Fade", "B", "ml")
        base = play(Case("F", "4H", "Fade", "B", "horizon"))[2]
        saved = next(r for r in read("journal") if r["key"] == case.key)
        with patch.object(learning, "play", return_value=(None, None, base[::-1])):
            history = learning.filter_entries(case, CORE, rules.signals(case, CORE))
        self.assertEqual(history, saved["training"])

    def test_journal(self):
        rows = read("journal")
        self.assertEqual(len(rows), 468)
        self.assertEqual(len(set(r["key"] for r in rows)), len(rows))
        self.assertEqual(shortlist(rows), read("finalists"))
        self.assertEqual(
            sha256(Path("PLAN_STRATEGY_RESEARCH.md").read_bytes()).hexdigest(),
            read("protocol")["plan"],
        )
        for r in rows:
            self.assertEqual(len(r["folds"]), 10)
            f = r["full"]
            self.assertAlmostEqual(
                100 * np.prod(1 + np.array(f["months"]) / 100), f["final"], places=7
            )
            self.assertEqual(len(f["months"]), 59)
            self.assertGreaterEqual(f["mincash"], 0)
            if r["case"]["mode"] in ("vol", "risk", "cap", "corr"):
                self.assertLessEqual(f["risk"], 6 + 1e-7)
            for x in r.get("training", []):
                self.assertLess(x["last"], x["limit"])
                self.assertEqual(x["start"] - x["limit"], 25 * 14400)
        for i in range(4, 10):
            candidates = [r for r in rows if r["group"] == "signal"]
            self.assertEqual(
                ranked(candidates, i)[0]["key"], read(f"before_{i}")["key"]
            )

    def test_report_and_export(self):
        content = Path("REPORT_STRATEGY_RESEARCH.md").read_text(encoding="utf8")
        for path in re.findall(r"\]\(([^)]+)\)", content):
            if not path.startswith("https://"):
                self.assertTrue(Path(path).is_file(), path)
        config = read("watch")
        for name, digest in config["source"].items():
            self.assertEqual(
                sha256((Path("research5") / name).read_bytes()).hexdigest(), digest
            )
        for v in config["variants"]:
            c = Case(**v["case"])
            t, eq, tr, *_ = play(c)
            self.assertAlmostEqual(eq[-1], v["final"], places=7)
            self.assertAlmostEqual(
                (1 - eq / np.maximum.accumulate(np.r_[100, eq])[1:]).max() * 100,
                v["ddPct"],
                places=7,
            )
            self.assertIn(v["id"], content)
            if c.market == "F":
                np.testing.assert_allclose(
                    tr[:, 6].sum(), eq[-1] - 100, rtol=0, atol=1e-8
                )
            self.assertEqual(t[0], EDGES[0])
            self.assertEqual(t[-1] + 900, EDGES[-1])


if __name__ == "__main__":
    unittest.main()
