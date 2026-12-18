"""Offline checks. Synthetic prices are confined to unit tests."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import httpx
from pydantic import ValidationError
from . import server, futures
from .market import ALL, raw, base, FRAMES
from .simulation import Settings, run, catalog
from .archives import check_bars, normalize_funding


class SpotTests(unittest.TestCase):
    def test_control(self):
        r = run(Settings())
        s = r["stats"]
        self.assertAlmostEqual(s["final"], 107.05215194630003)
        self.assertAlmostEqual(s["dd"], 12.065483905644408)
        self.assertEqual((s["count"], s["wins"]), (67, 26))
        self.assertAlmostEqual(s["win"], 38.80597014925373)
        self.assertAlmostEqual(s["fee"], 3.269109569199999)
        self.assertAlmostEqual(sum(x[1] for x in r["months"]), s["net"])
        self.assertEqual(len(r["times"]), 334 * 6)
        self.assertEqual(len(r["times"]), len(r["hold"]))

    def test_fixed(self):
        r = run(Settings(fixed=True, size=10, capital=50))
        self.assertTrue(len(r["trades"]))
        self.assertTrue(all(9 < t["own"] <= 10 + 1e-8 for t in r["trades"]))
        self.assertLess(run(Settings(fixed=True, size=250))["stats"]["count"], 1)

    def test_exact_week(self):
        r = run(
            Settings(start="2026-11-23", end="2026-11-30", startOffset=43200, cutoff=1796040000)
        )
        self.assertEqual(len(r["times"]), 42)

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "archive/AGENTS_STAGE_3.md").exists(),
        "Для сверки необходим локальный архив этапа 3",
    )
    def test_historical_sources(self):
        # Reverse just the three optional parameter hooks in memory. Keep the
        # complete frozen source state verifiable without a second engine.
        from stage3.research import MANIFEST, DIR, HERE, snapshot, load, digest, sha

        hashes = snapshot()
        a = (DIR / "engine.py").read_text(encoding="utf-8")
        a = a.replace(
            "detailed,\n        fixed_amount=0.,commission=-1.,slip_ticks=-1.):", "detailed):"
        )
        a = a.replace(
            "    if commission>=0:\n        rate=commission\n    if slip_ticks>=0:\n        slip=slip_ticks\n",
            "",
        )
        a = a.replace(
            "                size = fixed_amount/at_open if fixed_amount>0 and at_open>0 else fraction\n",
            "",
        )
        hashes["stage3/engine.py"] = sha(
            a.replace("atr,at_open,size,risk", "atr,at_open,fraction,risk").encode()
        )
        hashes["AGENTS.md"] = digest(HERE / "archive/AGENTS_STAGE_3.md")
        self.assertEqual(hashes, load(MANIFEST)["inputs"])

    def test_restrictions(self):
        for args in [
            dict(leverage=2),
            dict(direction="Short"),
            dict(size=101),
            dict(coins=["../"]),
            dict(n=13),
            dict(coins=["ETHUSDT"] * 2),
            dict(capital=float("inf")),
        ]:
            with self.assertRaises(ValidationError):
                Settings(**args)

    def test_all_presets(self):
        for preset in catalog():
            r = run(Settings(**{k: preset[k] for k in ("family", "n", "tf", "exit")}))
            self.assertGreater(r["stats"]["final"], 0)
            self.assertGreaterEqual(r["stats"]["dd"], 0)
            json.dumps(r, allow_nan=False)


class MarginTests(unittest.TestCase):
    def fixture(
        self,
        d=1,
        mark=100,
        low=99,
        high=101,
        last=101,
        lev=5,
        fee=0.1,
        rate=0.001,
        size=20,
        k=1,
        zero=False,
    ):
        # 20 margin x 5 / 100 = one contract. Orders on second bar only.
        x = np.array(
            [
                [0, 100, 101, 99, 100, 1],
                [900, 100, high, low, 100, 0 if zero else 1],
                [1800, 100, 101, 99, last, 1],
            ],
            float,
        )
        m = x[:, :5].copy()
        m[1, 3 if d == 1 else 2] = mark
        f = np.array([[900, 0.5], [1800, rate]])
        signals = np.zeros((3, k, 4))
        signals[0, :, 0] = 1
        signals[:, :, 2] = 3
        r = Settings(
            market="future",
            tf="15m",
            direction="Long" if d == 1 else "Short",
            leverage=lev,
            slip=0,
            size=size,
            fee=fee,
            coins=["SOLUSDT", "BNBUSDT"][:k],
        )
        with (
            patch.object(futures, "raw", return_value=(x, m, f)),
            patch.object(futures, "short_signals", return_value=signals),
        ):
            result = futures.simulate(r, [x] * k, np.stack([x] * k, axis=1), signals, r.tf)
        self.assertAlmostEqual(result[0][-1], 100 + sum(t["pnl"] for t in result[1]))
        return result

    def test_long_full_fees_and_funding(self):
        curve, trades, *_ = self.fixture()
        (t,) = trades
        self.assertEqual(t["start"], 900)
        self.assertAlmostEqual(t["own"], 20)
        self.assertAlmostEqual(t["volume"], 100)
        self.assertAlmostEqual(curve[1], 99.9)
        self.assertAlmostEqual(t["funding"], -0.1)
        self.assertAlmostEqual(t["fee"], 0.201)
        self.assertAlmostEqual(t["pnl"], 0.699)

    def test_short(self):
        (t,) = self.fixture(-1, last=99)[1]
        self.assertAlmostEqual(t["funding"], 0.1)
        self.assertAlmostEqual(t["fee"], 0.199)
        self.assertAlmostEqual(t["pnl"], 0.901)

    def test_liquidation(self):
        for d, px in [(1, 93), (-1, 107)]:
            curve, trades, *_ = self.fixture(d, mark=px, low=93, high=107, lev=20)
            (t,) = trades
            self.assertEqual(t["reason"], "liquidation")
            self.assertAlmostEqual(t["price"], (100 - d * 5) / (1 - d * 0.005))
            self.assertGreaterEqual(curve[-1], 79.599999)
            self.assertLess(curve[-1], 81)
            self.assertGreater(t["fee"], 0.4)
            self.assertEqual(t["funding"], 0)

    def test_contract_stop_not_liquidation(self):
        (t,) = self.fixture(mark=99, low=89, lev=20)[1]
        self.assertEqual(t["reason"], "stop")
        self.assertAlmostEqual(t["price"], 94)

    def test_no_reuse(self):
        result = self.fixture(size=60, k=2)
        self.assertEqual(len(result[1]), 1)
        self.assertEqual(result[2], 1)
        self.assertEqual(self.fixture(size=100)[2], 0)
        self.assertEqual(self.fixture(size=0.1)[2], 1)
        self.assertEqual(self.fixture(zero=True)[2], 1)

    def test_short_rule(self):
        prices = np.r_[np.full(110, 100.0), 95.0, 100.0]
        feed = np.column_stack(
            (np.arange(len(prices)), prices, prices + 1, prices - 1, prices, prices)
        )
        sig = futures.short_signals([feed], "Momentum", 48)
        self.assertEqual(np.flatnonzero(sig[:, 0, 0]).tolist(), [110])
        self.assertEqual(sig[-1, 0, 1], 1)

    def test_real_both(self):
        result = run(Settings(market="future", leverage=20, direction="Both", fee=0.05))
        self.assertEqual({t["side"] for t in result["trades"]}, {"Short", "Long"})
        self.assertGreater(result["stats"]["liq"], 0)
        self.assertAlmostEqual(sum(t["pnl"] for t in result["trades"]), result["stats"]["net"])
        self.assertGreaterEqual(min(result["balance"]), 0)
        json.dumps(result, allow_nan=False)


class DataTests(unittest.IsolatedAsyncioTestCase):
    def test_data(self):
        for s in ALL:
            for tf in FRAMES:
                a = base(s, tf)
                self.assertTrue(np.array_equal(a[:, 0], base(ALL[0], tf)[:, 0]))
            x, m, f = raw(s)
            for arr, mark in [(x, False), (m, True)]:
                check_bars(arr, int(x[0, 0]), int(x[-1, 0]) + 900, mark)
            self.assertTrue(np.isfinite(f).all())
            self.assertLessEqual(np.diff(f[:, 0]).max(), 28800)

    def test_missing_data(self):
        with self.assertRaises(ValueError):
            normalize_funding(np.array([0, 57600000]), np.zeros(2), 0, 60000)
        with self.assertRaises(ValueError):
            check_bars(np.ones((2, 6)), 0, 1800)

    async def test_local_api(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(server, "DB", Path(d) / "test.sqlite"),
        ):
            c = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app), base_url=server.URL
            )
            self.addAsyncCleanup(c.aclose)
            self.assertEqual((await c.post("/api/stop")).status_code, 403)
            c.headers["x-ucbs"] = "lab"
            self.assertEqual(
                (await c.post("/api/stop", headers={"origin": "https://example.org"})).status_code,
                403,
            )
            self.assertEqual(
                (await c.get("/api/history", headers={"host": "other.test"})).status_code, 403
            )
            self.assertEqual(
                (await c.post("/api/run", json={"direction": "Short"})).status_code, 400
            )
            i = server.save(await asyncio.to_thread(run, Settings()))
            path = f"/api/history/{i}"
            self.assertEqual((await c.get(path)).json()["stats"]["count"], 67)
            self.assertEqual((await c.get(path + "/candles/ADAUSDT")).status_code, 400)
            await c.post(path + "/star")
            self.assertTrue((await c.get("/api/history")).json()[0]["fav"])
            await c.delete(path)
            self.assertEqual((await c.get("/api/history")).json(), [])
