"""No network or writes to real accounts."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
from pydantic import ValidationError

from validation import model as m
from . import observation, market
from .simulation import Settings, run, catalog


class ResearchTests(unittest.TestCase):
    def test_presets(self):
        found = {x["family"]: x["original"] for x in catalog() if "original" in x}
        self.assertEqual(set(found), set(m.CASES))
        for v in m.W["variants"]:
            with self.subTest(key=v["id"]):
                result = run(Settings(**found[v["id"]]))
                s = result["stats"]
                self.assertAlmostEqual(s["final"], v["final"])
                self.assertAlmostEqual(s["dd"], v["ddPct"])
                self.assertAlmostEqual(s["dd"], -min(result["drawdown"]))
                if v["id"] == "V04":
                    self.assertEqual((s["count"], s["skipped"], s["streak"]), (859, 843, 26))
                    self.assertEqual((round(s["pf"], 2), round(s["win"], 2)), (1.6, 33.06))
                    self.assertGreater(result["trades"][0]["volume"], 5)
                    self.assertEqual(result["params"]["coins"], list(m.CORE))
        default = Settings(**found["M48"])
        old = default.model_copy(update={"family": "Momentum"})
        self.assertEqual(run(old)["stats"], run(default)["stats"])

    def test_modes(self):
        args = m.params("V04")
        for ch in (dict(fixed=True), dict(size=6.1), dict(volatility=True), dict(n=24)):
            with self.assertRaises(ValidationError):
                Settings(**(args | ch))
        fixed = run(Settings(**(args | dict(risk=False, fixed=True, size=25, start="2026-01-01"))))
        self.assertTrue(fixed["trades"])
        self.assertTrue(all(t["own"] <= 25.000001 for t in fixed["trades"]))
        for market_name in ("spot", "future"):
            r = run(
                Settings(
                    family="Momentum", n=48, exit="wide", risk=True, size=0.5, market=market_name
                )
            )
            self.assertTrue(r["trades"])
            self.assertGreater(r["trades"][0]["volume"], 0.5)

    def test_resume_on_historical_prefix(self):
        # Move only the test clock to a known historical period with many trades.
        begin = m.START
        final = begin + 90 * 86400
        data, spec = m.inputs(m.CORE, False, final)
        with (
            TemporaryDirectory() as d,
            patch.object(m, "BEGIN", begin),
            patch.object(m, "UNTIL", final),
            patch.object(observation, "STATE", Path(d) / "accounts.json"),
            patch.object(market, "limit") as limit,
            patch.object(m, "inputs") as feed,
        ):

            def at(end):
                limit.return_value = end
                feed.return_value = data[: np.searchsorted(data[:, 0, 0], end)], spec
                return observation.advance()

            self.assertEqual(len(at(begin)["accounts"]), 5)
            first = at(begin + 14 * 86400 + 900)
            self.assertTrue(any(a["positions"] for a in first["accounts"]))
            later = at(begin + 61 * 86400 + 2700)
            self.assertTrue(any(a["trades"] for a in later["accounts"]))
            self.assertTrue(
                all(t["reason"] != "end" for a in later["accounts"] for t in a["trades"])
            )
            self.assertEqual(later, observation.advance())
            all_at_once = observation.replay(*feed.return_value, limit.return_value)
            self.assertEqual(all_at_once["accounts"], later["accounts"])
            with self.assertRaises(market.Unavailable):
                at(begin + 60 * 86400)
            self.assertEqual(json.loads(observation.STATE.read_bytes()), later)
            latest = at(final)
            self.assertEqual(latest["accounts"], observation.replay(data, spec, final)["accounts"])
            self.assertTrue(all(not a["positions"] for a in latest["accounts"]))

    def test_immutable(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "watch.json"
            path.write_bytes(b"{}")
            with patch.object(m, "WATCH", path), self.assertRaises(market.Unavailable):
                observation.advance()
