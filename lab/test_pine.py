"""Pine storage and sandbox regressions. Requires node_modules for engine tests."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import pine_store as db
from .check_pine import HERE, execute, points
from .market import Unavailable


class StoreTests(unittest.TestCase):
    def test_conflicts_and_versions(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(db, "DB", Path(folder) / "qa.db"),
        ):
            one = db.save_script(db.Script(title="EMA", code="a\r\nb"))
            second = one.model_copy(
                update={"code": "b", "sets": {"test": {"in_0": 20}}}
            )
            db.save_script(second)
            self.assertEqual(second.version, 2)
            self.assertEqual(db.revision(one.id, 1)["code"], "a\r\nb")
            self.assertEqual(db.save_script(one).status_code, 409)
            self.assertEqual(db.remove(one.id, 1).status_code, 409)
            self.assertEqual(db.scripts()[0]["sets"], second.sets)
            self.assertTrue(db.remove(one.id, 2))
            self.assertEqual(db.scripts(), [])

    def test_limits(self):
        r = db.Period(coin="BTCUSDT", tf="15m", start="2026-01-01", end="2026-11-30")
        with self.assertRaises(Unavailable):
            db.series(r)
        self.assertEqual(
            db.candles(r.model_copy(update={"coin": "INVALID"})).status_code, 400
        )


@unittest.skipUnless(
    (HERE / "node_modules/.pine/guest.txt").exists(), "Сначала npm run build"
)
class PineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = db.series(
            db.Period(coin="BTCUSDT", tf="1H", start="2026-09-01", end="2026-09-04")
        )

    def test_plots_v5_inputs_and_events(self):
        src = """//@version=5
indicator("Test", overlay=true)
n=input.int(12,"EMA")
k=input.float(2.0,"Scale",step=0.1)
on=input.bool(true)
name=input.string("A",options=["A","B"])
tf=input.timeframe("60")
start=input.time(timestamp("01 Sep 2026 00:00 +0000"))
src=input.source(close)
ink=input.color(#ab9afa)
plot(ta.ema(src,n),"EMA",color=ink)
plot(ta.rsi(src,n),"RSI")
plot(on and time>=start and tf=="60" and name=="A" ? math.max(src,k) : 0,"inputs")
plotshape(bar_index==2,"Signal",style=shape.triangleup,location=location.belowbar)
bgcolor(bar_index==2?color.red:na)
alertcondition(bar_index==2,"Signal","GO")
if bar_index==2
    alert("GO")
    label.new(bar_index, high, "GO")
    line.new(bar_index-2,low,bar_index,high)
    t=table.new(position.top_right,1,1)
    table.cell(t,0,0,"GO")"""
        r = execute(self.data, src)
        self.assertNotIn("error", r)
        self.assertIsNone(r["stats"])
        self.assertEqual(len(r["trades"]), 0)
        self.assertEqual(
            [len(r[k]) for k in ["lines", "labels", "alerts", "tables"]], [1, 1, 2, 1]
        )
        self.assertEqual(r["tables"][0][0][0], "GO")
        self.assertEqual(
            list(points(r, "inputs").values()), [row[4] for row in self.data["bars"]]
        )
        self.assertTrue(list(points(r, "RSI").values())[-1])
        self.assertTrue(list(points(r, "EMA").values())[-1])

    def test_single_series_security(self):
        code = '//@version=6\nindicator("same")\nplot(request.security(syminfo.tickerid,timeframe.period,close),"same")'
        self.assertEqual(
            list(points(execute(self.data, code), "same").values()),
            [b[4] for b in self.data["bars"]],
        )
        self.assertIn(
            "error", execute(self.data, code.replace("timeframe.period", '"240"'))
        )

    def test_orders(self):
        prefix = """//@version=6
strategy("Probe",initial_capital=100, margin_long=100)
if bar_index==2
    strategy.entry("L",strategy.long,qty=0.001)
"""
        for suffix, prices in [
            ('    strategy.exit("SL","L",loss=1000)', [78439.99]),
            ('    strategy.exit("TP","L",profit=1000)', [78459.99]),
            (
                '    strategy.exit("Trail","L",trail_points=1000,trail_offset=1000)',
                [78864],
            ),
            (
                'if bar_index==6\n    strategy.close("L", qty_percent=50)\nif bar_index==9\n    strategy.close("L")',
                [78745.39, 77915],
            ),
            (
                '    strategy.exit("A","L",qty_percent=50,profit=1000)\n    strategy.exit("B","L",profit=2000)',
                [78459.99, 78469.99],
            ),
        ]:
            with self.subTest(order=suffix):
                trades = execute(self.data, prefix + suffix)["trades"]
                self.assertEqual([t["price"] for t in trades], prices)
                self.assertAlmostEqual(sum(t["qty"] for t in trades), 0.001)
        close = 'if bar_index==9\n    strategy.close("L")'
        self.assertIn(
            "error",
            execute(
                self.data, prefix.replace("strategy.long", "strategy.short") + close
            ),
        )
        r = execute(
            self.data,
            prefix.replace(",qty=0.001", "") + close,
            capital=250,
            size=30,
            fixed=False,
        )
        self.assertEqual(r["stats"]["capital"], 250)
        self.assertAlmostEqual(r["trades"][0]["qty"], 0.00095)

    def test_no_js_source_or_globals(self):
        for code in [
            "(context) => 4",
            '//@version=6\nindicator("bad")\nplot(globalThis)',
            '//@version=6\nindicator("bad")\nplot(doesNotExist)',
        ]:
            self.assertIn("error", execute(self.data, code))
