"""Public USD-M data only. Keep verified arrays once, without ZIP copies."""

import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import httpx
from download import HERE, month_bounds, sha, write_atomic
from stage3.data import ALL, MONTHS

ROOT = HERE / "data" / "lab"
ROOT.mkdir(exist_ok=True)
HOST = "https://fapi.binance.com/fapi/v1/"
URL = "https://data.binance.vision/data/futures/um/monthly/"
client = httpx.Client(timeout=25)


def get(url):
    for attempt in range(3):
        try:
            return client.get(url).raise_for_status().content
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def specs():
    items = json.loads(get(HOST + "exchangeInfo"))["symbols"]
    data = {
        x["symbol"]: x
        for x in items
        if x["symbol"] in ALL
        and x["contractType"] == "PERPETUAL"
        and x["marginAsset"] == "USDT"
        and x["status"] == "TRADING"
    }
    if len(data) != len(ALL):
        raise ValueError("Неполные спецификации контрактов")
    write_atomic(ROOT / "exchange.json", json.dumps(data).encode())


def check_bars(a, start, end, mark=False):
    if (
        not np.isfinite(a).all()
        or not np.array_equal(a[:, 0], np.arange(start, end, 900))
        or np.any(a[:, 3] <= 0)
        or np.any(a[:, 2] < np.maximum(a[:, 1], a[:, 4]))
        or np.any(a[:, 3] > np.minimum(a[:, 1], a[:, 4]))
        or (not mark and np.any(a[:, 5] < 0))
    ):
        raise ValueError("Нарушена сетка UTC или цены свечей")


def normalize_funding(t, rates, start, end):
    secs = np.rint(t / 900000) * 900
    if (
        np.any(abs(t - secs * 1000) > 60000)
        or not np.isfinite(rates).all()
        or np.any(np.diff(secs) <= 0)
        or secs[0] < start
        or secs[-1] >= end
        or max(np.diff(np.r_[start, secs, end])) > 8 * 3600
    ):
        raise ValueError("Разрыв в истории финансирования")
    return np.column_stack((secs, rates))


def api_rows(s, kind, start, end):
    spot = kind == "spot"
    funding = kind == "fundingRate"
    url = "https://data-api.binance.vision/api/v3/klines" if spot else HOST + kind
    url += "?symbol=" + s + ("&interval=15m" if not funding else "") + "&limit=1000"
    rows = []
    cursor = start * 1000
    while cursor < end * 1000:
        page = json.loads(get(f"{url}&startTime={cursor}&endTime={end * 1000 - 1}"))
        if not isinstance(page, list) or not page:
            break
        if funding:
            rows.extend((r["fundingTime"], float(r["fundingRate"])) for r in page)
            nxt = rows[-1][0] + 1
        else:
            rows.extend([r[: 5 if kind == "markPriceKlines" else 6] for r in page])
            nxt = rows[-1][0] + 900000
        if nxt <= cursor:
            raise ValueError("Нарушена пагинация")
        cursor = nxt
        if len(page) < 1000:
            break
    if funding:
        if not rows and end - start <= 28800:
            return np.empty((0, 2))
        return normalize_funding(*np.array(rows).T, start, end)
    if kind == "markPriceKlines" and not rows and end - start == 900:
        minute = np.array(
            json.loads(
                get(
                    f"{HOST}markPriceKlines?symbol={s}&interval=1m&startTime={start * 1000}&limit=15"
                )
            ),
            float,
        )
        if not np.array_equal(minute[:, 0], np.arange(start, end, 60) * 1000):
            raise ValueError("Неполная минутная история Mark Price")
        rows = [[start * 1000, minute[0, 1], minute[:, 2].max(), minute[:, 3].min(), minute[-1, 4]]]
    a = np.array(rows, float)
    a[:, 0] /= 1000
    check_bars(a, start, end, kind == "markPriceKlines")
    return a


def archive(s, y, m, kind):
    funding = kind == "fundingRate"
    mark = kind == "markPriceKlines"
    path = ROOT / s / f"{y}-{m:02}-{kind}.npz"
    if path.exists():
        return
    name = f"{s}-{'fundingRate' if funding else '15m'}-{y}-{m:02}"
    url = f"{URL}{kind}/{s}/" + ("" if funding else "15m/") + name + ".zip"
    checksum = get(url + ".CHECKSUM").split()[0].decode().lower()
    raw = get(url)
    if sha(raw) != checksum:
        raise ValueError("SHA256")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.namelist() != [name + ".csv"] or z.infolist()[0].file_size > 5000000:
            raise ValueError("ZIP")
        body = z.read(name + ".csv")
    start, end = month_bounds(y, m)
    a = np.loadtxt(
        io.BytesIO(body),
        delimiter=",",
        skiprows=int(not body[:1].isdigit()),
        usecols=(0, 2) if funding else range(5 if mark else 6),
    )
    repaired = []
    if funding:
        a = normalize_funding(a[:, 0], a[:, 1], start, end)
    else:
        a[:, 0] /= 1000
        missing = np.setdiff1d(np.arange(start, end, 900), a[:, 0])
        if len(missing):
            for gap in np.split(missing, np.flatnonzero(np.diff(missing) != 900) + 1):
                repaired.extend(gap)
                a = np.vstack((a, api_rows(s, kind, int(gap[0]), int(gap[-1]) + 900)))
            a = a[np.argsort(a[:, 0])]
        check_bars(a, start, end, mark)
    buf = io.BytesIO()
    np.savez_compressed(buf, bars=a, source=checksum, api=repaired)
    write_atomic(path, buf.getvalue())


def sync(months):
    for s in ALL:
        (ROOT / s).mkdir(exist_ok=True)
    specs()
    with ThreadPoolExecutor(8) as pool:
        jobs = {
            pool.submit(archive, s, y, m, k): (s, y, m, k)
            for y, m in reversed(months)
            for s in ALL
            for k in ("klines", "markPriceKlines", "fundingRate")
        }
        for i, j in enumerate(as_completed(jobs)):
            if j.exception():
                print(jobs[j], str(j.exception())[:180], flush=True)
            if i % 90 == 0:
                print(i, "/", len(jobs), flush=True)


if __name__ == "__main__":
    sync(MONTHS)
