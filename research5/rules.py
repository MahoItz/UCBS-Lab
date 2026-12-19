"""UTC-aligned features and pre-defined entry/exit conditions."""

import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numba import njit

from lab.futures import instrument
from lab.market import ROOT, base, raw
from stage3.data import aggregate
from stage3.engine import filters
from stage3.signals import Features, cross, highest, lag, ratio, sma, smooth

CORE = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")
OTHER = ("BNBUSDT", "ADAUSDT")
FRAMES = {"15m": 1, "30m": 2, "1H": 4, "2H": 8, "4H": 16, "8H": 32, "12H": 48, "1D": 96}
REGIMES = [
    "боковик",
    "слабый рост",
    "сильный рост",
    "слабое снижение",
    "сильное снижение",
    "низкая волатильность",
    "экстремальная волатильность",
]
RULES = {
    "M48": "Пересечение 4% за 48 баров, выход при смене знака",
    "M24": "Импульс за 24 бара",
    "M36": "Импульс за 36 баров",
    "M60": "Импульс за 60 баров",
    "M72": "Импульс за 72 бара",
    "P3": "Порог 3%",
    "P5": "Порог 5%",
    "Asym": "3% вверх, 5% вниз",
    "AsymR": "5% вверх, 3% вниз",
    "ATR2": "Порог 2 ATR",
    "ATR3": "Порог 3 ATR",
    "Norm": "Порог в одну волатильность 48 баров",
    "Accel": "Импульс за последние 6 баров усилился",
    "Slow": "Импульс замедляется, знак сохранён",
    "Vol": "Объём выше 1,5 средних за 20 баров",
    "Confirm": "Два закрытия за порогом",
    "HTF": "Фильтр по закрытому старшему периоду",
    "Dip": "Откат к EMA12 после движения на 4%",
    "Fresh": "Удаление от EMA20 до 2 ATR",
    "Fade": "Выход при ослаблении до 2%",
    "Trend": "Пересечение EMA12 и EMA48 по старшему тренду",
    "Pull": "Возврат за EMA20 по направлению старшего тренда и EMA100",
    "Sweep": "Прокол экстремума 24 баров с возвратом и разворотной свечой",
    "Expand": "Расширение полос после сжатия и выход за две сигмы",
    "Channel": "Пробой 24 или 72 баров в зависимости от ранга ATR",
    "Range": "Возврат из-за двух сигм в боковике до средней",
    "Switch": "Импульс в тренде, возврат к средней в боковике",
    "Regime": "Только импульс в согласованном тренде",
    "Relative": "Импульс сильнее среднего изменения корзины в сторону сделки",
    "Rank": "Импульс только у крайних монет рейтинга",
    "BTC": "Направление BTC совпадает с импульсом",
    "Funding": "Последняя ставка благоприятна позиции",
    "Vote": "Два из трёх голосов импульса, канала и пересечения средних",
    "Split": "Long на откате старшего тренда, Short на пробое канала",
    "Break168": "Пробой 168 баров с выходом по EMA100",
    "Wide168": "Пробой 168, стоп 3 ATR и выход по каналу 84",
}


@dataclass(frozen=True, order=True)
class Case:
    market: str
    tf: str
    rule: str
    side: str
    mode: str = "base"
    size: float = 25
    lev: int = 1

    @property
    def key(self):
        return f"{self.market}-{self.tf}-{self.rule}-{self.side}-{self.mode}-{self.size:g}x{self.lev}"


def grid():
    for tf in FRAMES:
        names = (
            list(RULES)[:-2]
            if tf == "4H"
            else ["M48", "Trend", "Channel", "Expand", "Norm"]
        )
        if tf == "1H":
            names += ["Break168", "Wide168", "Sweep", "Pull", "Vote"]
        for rule in names:
            for market, side in [("S", "L"), ("F", "B"), ("F", "L"), ("F", "S")]:
                if market == "S" and rule == "Funding":
                    continue
                if rule == "Split" and side != "B":
                    continue
                yield Case(market, tf, rule, side)


@lru_cache(None)
def source(market, s):
    if market == "S":
        return base(s, "15m"), None, None
    return raw(s)


@lru_cache(12)
def tape(market, coins):
    specs = json.loads((ROOT / "exchange.json").read_bytes())
    columns = []
    limits = []
    for s in coins:
        x, m, f = source(market, s)
        rates = np.zeros(len(x))
        if market == "F":
            rates[np.searchsorted(x[:, 0], f[:, 0])] = f[:, 1]
            sp = instrument(specs[s])
            limits.append(
                [sp[k] for k in ("tick", "lot", "minq", "minimum", "maxq", "penalty")]
            )
        else:
            m = x
        columns.append(np.column_stack((x, m[:, 1:5], rates)))
    assert all(np.array_equal(a[:, 0], columns[0][:, 0]) for a in columns)
    return np.stack(columns, axis=1), filters(coins) if market == "S" else np.array(
        limits
    )


@njit(cache=True)
def percentile(x):
    out = np.full(len(x), 0.5)
    for i in range(115, len(x)):
        count = 0
        for j in range(i - 100, i):
            count += x[j] <= x[i]
        out[i] = count / 100
    return out


def stdev(x, n):
    return np.sqrt(np.maximum(0, sma(x * x, n) - sma(x, n) ** 2))


class Indicators(Features):
    def __init__(self, x, step, f):
        a = aggregate(x, step * 900)
        super().__init__(a)
        self.t = a[:, 0]
        self.end = np.searchsorted(x[:, 0], self.t + step * 900) - 1
        c, h, low = self.c, self.h, self.l
        self.r = c / lag(c, 48) - 1
        self.six = c / lag(c, 6) - 1
        self.r1 = self.diff / (c - self.diff)
        self.rv = stdev(self.r1, 48)
        self.vol = ratio(self.v, sma(self.v, 20))
        self.fast, self.mid, self.slowma = [smooth(c, n) for n in (12, 20, 48)]
        self.avg = sma(c, 20)
        self.sd = stdev(c, 20)
        self.width = 4 * self.sd / self.avg
        self.rankatr = percentile(self.atr / c)
        self.er = ratio(c - lag(c, 24), sma(abs(self.diff), 24) * 24)
        up, down = h - lag(h), lag(low) - low
        plus = smooth(np.where((up > down) & (up > 0), up, 0.0), 14, True)
        minus = smooth(np.where((down > up) & (down > 0), down, 0.0), 14, True)
        dx = ratio(abs(plus - minus), plus + minus)
        self.adx = 100 * smooth(np.nan_to_num(dx), 14, True)
        self.trend = np.sign(self.slowma - lag(self.slowma, 6))
        structure = (highest(h, 12) > lag(highest(h, 12), 12)) & (
            -highest(-low, 12) > -lag(highest(-low, 12), 12)
        )
        falling = (highest(h, 12) < lag(highest(h, 12), 12)) & (
            -highest(-low, 12) < -lag(highest(-low, 12), 12)
        )
        strong = (
            (self.adx >= 25)
            & (abs(self.er) > 0.3)
            & np.where(self.trend > 0, structure, falling)
        )
        self.reg = np.select(
            [
                (self.rankatr >= 0.95)
                & ((percentile(self.rv) >= 0.9) | (self.vol > 2)),
                (self.rankatr <= 0.1) & (percentile(self.width) <= 0.25),
                (self.adx < 18) | (abs(self.er) < 0.12) | (self.er * self.trend <= 0),
                (self.trend > 0) & strong,
                self.trend > 0,
                strong,
            ],
            [6, 5, 0, 2, 1, 4],
            default=3,
        )
        self.funding = np.zeros(len(c))
        if f is not None:
            idx = np.searchsorted(f[:, 0], self.t + step * 900) - 1
            self.funding[idx >= 0] = f[idx[idx >= 0], 1]
        higher = 86400 if step < 96 else 86400 * 7
        b = aggregate(x, higher)
        index = np.searchsorted(b[:, 0] + higher, self.t + step * 900, side="right") - 1
        self.ht = np.where(
            index >= 0, np.sign(b[:, 4] - smooth(b[:, 4], 20))[np.maximum(index, 0)], 0
        )
        self.resist = lag(highest(h, 12))
        self.support = -lag(highest(-low, 12))

    def pair(self, name, d, bench, avg, best):
        c, h, low = (
            d * self.c,
            (self.h if d == 1 else -self.l),
            (self.l if d == 1 else -self.h),
        )
        r = d * self.r
        enter, leave = cross(r, 0.04), r <= 0
        if name.startswith("M"):
            z = d * (self.c / lag(self.c, int(name[1:])) - 1)
            return cross(z, 0.04), z <= 0
        if name.startswith("P") and name != "Pull":
            return cross(r, int(name[1:]) / 100), leave
        if name.startswith("Asym"):
            return cross(r, 0.03 if (name == "Asym") == (d > 0) else 0.05), leave
        if name.startswith("ATR"):
            return cross(c - lag(c, 48), int(name[-1]) * self.atr), leave
        if name == "Norm":
            return cross(r, self.rv * np.sqrt(48)), leave
        if name == "Accel":
            return enter & (d * self.six > np.maximum(0, d * lag(self.six, 6))), leave
        if name == "Slow":
            return enter & (d * self.six > 0) & (
                d * self.six < d * lag(self.six, 6)
            ), leave
        if name == "Vol":
            return enter & (self.vol > 1.5), leave
        if name == "Confirm":
            return (lag(enter) == 1) & (r > 0.04), leave
        if name == "HTF":
            return enter & (d * self.ht > 0), leave
        if name == "Dip":
            return (r > 0.04) & cross(c, d * self.fast), leave
        if name == "Fresh":
            return enter & (abs(c - d * self.mid) < 2 * self.atr), leave
        if name == "Fade":
            return enter, r <= 0.02
        if name == "Relative":
            return enter & (r > d * avg), leave
        if name == "Rank":
            return enter & (r == best), leave
        if name == "BTC":
            return enter & (d * bench > 0), leave
        if name == "Funding":
            return enter & (d * self.funding <= 0), leave
        if name in ("Break168", "Wide168"):
            return c > lag(
                highest(h, 168)
            ), c < d * self.ema if name == "Break168" else c < -lag(highest(-low, 84))
        trend = cross(d * self.fast, d * self.slowma) & (d * self.ht > 0)
        if name == "Trend":
            return trend, d * self.fast < d * self.slowma
        if name == "Pull" or (name == "Split" and d == 1):
            return cross(c, d * self.mid) & (d * self.ht > 0) & (
                c > d * self.ema
            ), c < d * self.slowma
        if name == "Sweep":
            floor = -lag(highest(-low, 24))
            return (low < floor) & (c > floor) & (c > d * self.o), c >= d * self.avg
        if name == "Expand":
            return (lag(percentile(self.width)) < 0.25) & (
                self.width > lag(self.width)
            ) & (c > d * self.avg + 2 * self.sd), c < d * self.avg
        channel = c > lag(np.where(self.rankatr > 0.5, highest(h, 72), highest(h, 24)))
        if name in ("Channel", "Split"):
            return channel, c < d * self.mid
        if name == "Vote":
            return (enter.astype(int) + channel + trend) >= 2, leave
        follow = enter & np.isin(self.reg, [1, 2] if d == 1 else [3, 4])
        fade = cross(c, d * self.avg - 2 * self.sd) & (self.reg == 0)
        if name == "Range":
            return fade, c >= d * self.avg
        if name == "Regime":
            return follow, leave
        if name == "Switch":
            return follow | fade, np.where(self.reg == 0, c >= d * self.avg, leave)
        raise ValueError(name)


@lru_cache(18)
def features(market, tf, s):
    x, _, f = source(market, s)
    return Indicators(x, FRAMES[tf], f)


def signals(case, coins):
    fs = [features(case.market, case.tf, s) for s in coins]
    btc = features(case.market, case.tf, CORE[0])
    r = np.array([v.r for v in fs])
    sig = np.zeros((len(fs[0].t), len(fs), 10))
    for j, u in enumerate(fs):
        a, b = u.pair(case.rule, 1, btc.r, r.mean(0), r.max(0))
        c, d = u.pair(case.rule, -1, btc.r, r.mean(0), -r.min(0))
        a = a & (case.side != "S")
        c = c & (case.side != "L")
        z = sig[:, j]
        z[:, 0] = a.astype(int) - c
        z[:100, 0] = 0
        z[:, 1] = b
        z[:, 2] = d
        z[:, 3] = u.atr
        z[:, 4] = u.support
        z[:, 5] = u.resist
        z[:, 6] = u.reg
        z[:, 7] = u.r
        z[:, 8] = u.c
        z[:, 9] = u.rv
    return fs, sig
