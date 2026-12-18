"""UTC candles and incremental, all-or-nothing updates for each market."""

import io
import json
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
import numpy as np
from stage3.data import CACHE, DIR, FRAMES, MONTHS, ALL, aggregate
from stage3.research import read
from download import sha, write_atomic, month_bounds
from .archives import ROOT, get, specs, api_rows

BASE_END = month_bounds(*MONTHS[-1])[1]
TYPES = ("klines", "markPriceKlines", "fundingRate")
HASHES = {(x["symbol"], x["frame"]): x["sha256"] for x in read(DIR / "frames.csv")}
lock = RLock()


class Unavailable(Exception):
    pass


@lru_cache(maxsize=2)
def tail(market):
    path = ROOT / (market + ".npz")
    if not path.exists():
        return {}
    with np.load(path) as a:
        return dict(a)


def limit(market):
    with lock:
        return int(tail(market).get("end", BASE_END))


def refresh(market):
    end = (
        int(json.loads(get("https://data-api.binance.vision/api/v3/time"))["serverTime"])
        // 900000
        * 900
    )
    start = limit(market)
    if start >= end:
        return start
    future = market == "future"
    if future:
        specs()
    data = tail(market).copy()

    def extend(job):
        s, k = job
        key = s + k
        rows = api_rows(s, k, start, end)
        merged = np.vstack((data[key], rows)) if key in data else rows
        if k == "fundingRate":
            events = np.r_[contracts(s)[2][-1, 0], merged[:, 0], end]
            if np.any(np.diff(events) > 28800) or np.any(np.diff(events) <= 0):
                raise Unavailable(f"Неполная история Funding для {s}. Обновление отложено.")
        return key, merged

    with ThreadPoolExecutor(4) as pool:
        data.update(
            pool.map(extend, [(s, k) for s in ALL for k in (TYPES if future else ["spot"])])
        )
    buf = io.BytesIO()
    np.savez_compressed(buf, end=end, **{k: v for k, v in data.items() if k != "end"})
    with lock:
        write_atomic(ROOT / (market + ".npz"), buf.getvalue())
        tail.cache_clear()
        prices.cache_clear()
    return end


@lru_cache(maxsize=30)
def base(s, tf):
    path = CACHE / f"{s}_{tf}.npy"
    if sha(path.read_bytes()) != HASHES[s, tf]:
        raise Unavailable(f"Не совпала контрольная сумма свечей {s}.")
    return np.load(path, mmap_mode="r")


@lru_cache(maxsize=6)
def contracts(s):
    groups = []
    for k in TYPES:
        blocks = []
        for y, m in MONTHS:
            p = ROOT / s / f"{y}-{m:02}-{k}.npz"
            if not p.exists():
                raise Unavailable(f"Для {s} нет проверенных данных USDT-M за {m:02}.{y}.")
            with np.load(p) as data:
                blocks.append(data["bars"])
        series = np.vstack(blocks)
        if k != "fundingRate" and not np.array_equal(
            series[:, 0], np.arange(1609459200, BASE_END, 900)
        ):
            raise Unavailable(f"Неполная история контракта {s}.")
        groups.append(series)
    return groups


def raw(s):
    extra = tail("future")
    x, m, f = tuple(
        np.vstack((a, extra[s + k])) if s + k in extra else a for k, a in zip(TYPES, contracts(s))
    )
    if (
        np.any(np.diff(x[:, 0]) != 900)
        or not np.array_equal(x[:, 0], m[:, 0])
        or np.any(np.diff(f[:, 0]) <= 0)
        or np.any(np.diff(f[:, 0]) > 28800)
        or x[-1, 0] + 900 - f[-1, 0] > 28800
    ):
        raise Unavailable(f"Неполные данные контракта, Mark Price или Funding для {s}.")
    return x, m, f


@lru_cache(maxsize=18)
def prices(market, s, tf):
    dt = FRAMES[tf]
    end = limit(market) // dt * dt
    if market == "spot":
        arr = base(s, tf)
        if end == BASE_END:
            return arr
        x = tail(market)[s + "spot"]
        x = x[(x[:, 0] < end) & (x[:, 5] > 0)]
        return np.vstack((arr, aggregate(x, dt))) if len(x) else arr
    x = raw(s)[0]
    return aggregate(x[x[:, 0] < end], dt)


def window(market, coins, tf, start, end):
    with lock:
        feeds = [prices(market, s, tf) for s in coins]
    t = feeds[0][:, 0]
    if start < t[0] or end > t[-1] + FRAMES[tf] or start >= end:
        raise Unavailable("Выберите период в пределах доступных закрытых свечей.")
    i, j = np.searchsorted(t, [start, end])
    if i == j:
        raise Unavailable("Нет закрытых свечей за выбранный период.")
    if any(not np.array_equal(a[:j, 0], t[:j]) for a in feeds):
        raise Unavailable("Время торгов выбранных монет не совпадает. Запустите их по отдельности.")
    return [a[:j] for a in feeds], np.stack([a[i:j] for a in feeds], axis=1)


if __name__ == "__main__":
    for m in ["spot", "future"]:
        print(m, refresh(m), flush=True)
