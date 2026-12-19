from datetime import date
from typing import Literal
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from stage3 import engine as e
from stage3.data import CORE, ALL, FRAMES, OUT
from stage3.research import read, epoch
from stage3.signals import PERIODS, EXITS, Features, arrays
from .market import window, limit, Unavailable
from . import futures, research
from .risk_spot import risk_spot


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    family: str = "Momentum"
    n: int = 48
    exit: str = "native"
    tf: str = "4H"
    auto: bool = True
    coins: list[str] = Field(default=list(CORE), min_length=1, max_length=6)
    start: date = date(2026, 1, 1)
    end: date = date(2026, 11, 30)
    cutoff: int = Field(default=0, ge=0, le=4102444800)
    startOffset: int = Field(default=0, ge=0, lt=86400)
    capital: float = Field(default=100.0, gt=0, le=1e8)
    size: float = Field(default=25.0, gt=0, le=1e8)
    fixed: bool = False
    risk: bool = False
    volatility: bool = False
    market: Literal["spot", "future"] = "spot"
    leverage: Literal[1, 2, 3, 5, 10, 20] = 1
    direction: Literal["Long", "Short", "Both"] = "Long"
    fee: float = Field(default=0.1, ge=0, le=5)
    slip: int = Field(default=3, ge=0, le=100)
    maintenance: float = Field(default=0.5, ge=0.1, le=4)

    @model_validator(mode="after")
    def valid(self):
        if self.tf not in FRAMES or self.start > self.end or self.start < date(2021, 1, 1):
            raise ValueError("dates")
        if len(set(self.coins)) != len(self.coins) or not set(self.coins) <= set(ALL):
            raise ValueError("symbols")
        if sum((self.fixed, self.risk, self.volatility)) > 1 or (self.risk and self.size > 6):
            raise ValueError("size")
        if self.volatility and self.family != "V09":
            raise ValueError("volatility")
        order = research.m.COINS if self.risk or self.family in research.m.CASES else ALL
        self.coins = sorted(self.coins, key=order.index)
        if self.family == "Lite":
            if self.exit != "control" or self.n != 0:
                raise ValueError("Lite")
        elif self.family in research.m.CASES:
            if self.n != research.m.params(self.family)["n"] or self.exit != "native":
                raise ValueError("research")
        elif self.n not in PERIODS.get(self.family, ()) or self.exit not in EXITS:
            raise ValueError("strategy")
        if (not self.fixed and self.size > 100) or (
            self.market == "spot" and (self.leverage != 1 or self.direction != "Long")
        ):
            raise ValueError("market")
        return self

    def bounds(self):
        dt = FRAMES[self.tf]
        stop = limit(self.market) // dt * dt
        start = epoch(str(self.start)) + self.startOffset
        if self.startOffset % dt:
            raise Unavailable("Выберите быстрый период заново для указанного интервала.")
        if epoch(str(self.end)) >= (stop + 86399) // 86400 * 86400:
            raise Unavailable("Конец периода выходит за пределы данных.")
        end = min(epoch(str(self.end)) + 86400, stop)
        if self.cutoff:
            if self.cutoff % dt or self.cutoff > end or self.cutoff <= epoch(str(self.end)):
                raise Unavailable("Проверьте границы периода.")
            end = self.cutoff
        return start, end


def catalog():
    presets = ["Momentum-48-native-4H", "Breakout-168-ema100-1H"]
    rows = {r["id"]: r for r in read(OUT / "families.csv")}
    main = {
        r["id"]: r
        for r in read(OUT / "main_summary.csv")
        if r["symbol"] == "POOL"
        and r["mode"] == "fixed25"
        and r["cost"] == "1"
        and r["stop_first"] == "0"
        and r["period"] == "2026"
    }
    result = []
    for key in presets + list(rows) + ["Lite-0-control-1H"]:
        family, n, exit, tf = key.split("-")
        info = rows.get(key)
        if info:
            history = f"2024–2025 · {info['closed']} сделок, средний результат {float(info['E']):+.3f} USDT. Пройдено {info['passed']} из 8 проверок."
        else:
            rec = main[key]
            history = f"Янв–ноя 2026 · общий счёт {float(rec['final']):.2f} USDT из 100, сделок {rec['trades']}."
        result.append(
            dict(
                family=family,
                n=int(n),
                exit=exit,
                tf=tf,
                history=history,
                options=PERIODS.get(family, [0]),
            )
        )
    result.extend(research.catalog_entry(key) for key in research.m.CASES)
    return result


def spot(r, bars, sig, hold=False):
    n, k = bars.shape[:2]
    kind = 9 if hold else 8 if r.family == "Lite" else EXITS.index(r.exit)
    divisor = k if hold else 1
    runner = risk_spot if r.risk and not hold else e.run
    a, curve, _, log, _, _, _, opened = runner(
        bars,
        sig,
        e.filters(r.coins),
        kind,
        float(r.capital),
        (1.0 if hold and (r.risk or r.volatility) else r.size / 100) / divisor,
        r.risk and not hold,
        1,
        False,
        np.arange(n),
        not hold,
        r.size / divisor if r.fixed else 0.0,
        float(r.fee / 100),
        float(r.slip),
    )
    if hold:
        return curve, int(a[e.SKIPS])
    trades, live = [], {}
    for row in log:
        event = dict(zip(e.FIELDS, row))
        j = int(event["asset"])
        t = int(bars[int(event["i"]), j, 0])
        action = e.ACTIONS[int(event["action"])]
        if action == "buy":
            cost = event["price"] * event["qty"]
            live[j] = dict(
                symbol=r.coins[j],
                start=t,
                side="Long",
                entry=event["price"],
                stop=event["stop"],
                target=event["target"],
                own=cost,
                volume=cost,
                funding=0.0,
                fee=event["fee"],
                partial=None,
            )
        elif action in ("partial", "signal", "stop", "goal", "end", "retry"):
            p = live[j]
            p["fee"] += event["fee"]
            p["stop"] = event["stop"]
            if action == "partial":
                p["partial"] = dict(price=event["price"], qty=event["qty"], time=t)
            else:
                p.update(
                    price=event["price"],
                    end=t,
                    reason=action,
                    pnl=event["closed_pnl"],
                    pct=100 * event["closed_pnl"] / p["own"],
                )
                trades.append(live.pop(j))
    return curve, trades, int(a[e.SKIPS]), a[e.FEE], int(opened), curve[-1] - a[e.CASH]


def run(r):
    start, end = r.bounds()
    feeds, bars = window(r.market, r.coins, r.tf, start, end)
    times = bars[:, 0, 0].astype("int64")
    intrabar = None
    if research.uses_watch(r):
        result, intrabar = research.run(r, start, end, times)
        sig = np.zeros((len(times), len(r.coins), 4))  # buy and hold ignores signals
    else:
        sig = arrays([Features(a) for a in feeds], r.family, r.n)[-len(times) :]
        result = (
            spot(r, bars, sig)
            if r.market == "spot"
            else futures.simulate(r, feeds, bars, sig, r.tf)
        )
    if r.market == "spot":
        baseline = bars
    else:
        try:
            _, baseline = window("spot", r.coins, r.tf, start, end)
        except Unavailable:
            baseline = None
    curve, trades, skipped, fee, opened, dust = result
    hold = None
    if baseline is not None and np.array_equal(baseline[:, 0, 0], times):
        trial, missing = spot(r, baseline, sig, True)
        if not missing:
            hold = trial
    peak = np.maximum.accumulate(np.r_[r.capital, curve])[1:]
    dd = intrabar if intrabar is not None else 100 * (peak - curve) / peak
    ends = e.boundaries(times)
    bal = curve[ends]
    prev = np.r_[r.capital, bal[:-1]]
    monthly_pct = np.divide(100 * (bal - prev), prev, out=np.zeros_like(prev), where=prev > 0)
    months = np.column_stack((times[ends], bal - prev, monthly_pct))
    values = np.array([p["pnl"] for p in trades])
    wins, loss = values[values > 0], values[values < 0]
    streak = worst = 0
    for i, p in enumerate(trades):
        p["id"] = i + 1
        streak = streak + 1 if p["pnl"] < 0 else 0
        worst = max(streak, worst)
    count = len(trades)
    stats = dict(
        final=curve[-1],
        net=curve[-1] - r.capital,
        pct=100 * (curve[-1] / r.capital - 1),
        dd=dd.max(),
        count=count,
        pf=wins.sum() / -loss.sum() if len(loss) else None,
        dd15=intrabar is not None,
        wins=len(wins),
        loss=len(loss),
        win=100 * len(wins) / count if count else 0,
        avgWin=wins.mean() if len(wins) else 0,
        avgLoss=loss.mean() if len(loss) else 0,
        best=values.max() if count else 0,
        worst=values.min() if count else 0,
        fee=fee,
        funding=sum(p["funding"] for p in trades),
        liq=sum(p["reason"] == "liquidation" for p in trades),
        skipped=skipped,
        streak=worst,
        duration=sum(p["end"] - p["start"] for p in trades) / max(1, count),
        open=opened,
        dust=dust,
    )
    params = r.model_dump(mode="json")
    params["cutoff"] = end
    return dict(
        params=params,
        stats=stats,
        trades=trades,
        months=months.tolist(),
        times=times.tolist(),
        balance=curve.tolist(),
        drawdown=(-dd).tolist(),
        hold=hold.tolist() if hold is not None else None,
    )
