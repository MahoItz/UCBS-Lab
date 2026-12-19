"""Audit without replacing data. Remote ZIPs stay in memory."""

import csv
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from lab.archives import ROOT, URL, check_bars, client, normalize_funding
from lab.market import TYPES, base, limit, raw, tail
from stage3.data import ALL, DIR, MONTHS, month_bounds, read, sha

from .replay import OUT


def remote(s, k, y, m):
    path = ROOT / s / f"{y}-{m:02}-{k}.npz"
    digest = sha(path.read_bytes())
    with np.load(path) as a:
        checksum = str(a["source"])
        series, api = a["bars"], a.get("api", [])
    fund = k == "fundingRate"
    name = f"{s}-{'fundingRate' if fund else '15m'}-{y}-{m:02}"
    url = f"{URL}{k}/{s}/" + ("" if fund else "15m/") + name + ".zip"
    for retry in range(3):
        try:
            body = client.get(url, timeout=12).raise_for_status().content
            break
        except Exception:
            if retry == 2:
                return [digest, checksum, len(api), "network"]
            time.sleep(1 + retry)
    if sha(body) != checksum:
        return [digest, checksum, len(api), "revision"]
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        assert z.namelist() == [name + ".csv"] and z.infolist()[0].file_size < 5000000
        block = z.read(name + ".csv")
    x = np.loadtxt(
        io.BytesIO(block),
        delimiter=",",
        skiprows=int(not block[:1].isdigit()),
        usecols=(0, 2) if fund else range(series.shape[1]),
    )
    if fund:
        x = normalize_funding(*x.T, *month_bounds(y, m))
    else:
        x[:, 0] /= 1000
    assert np.array_equal(x, series[~np.isin(series[:, 0], api)]), path
    return [digest, checksum, len(api), "ok"]


def local():
    rows = list(csv.DictReader((DIR / "audit.csv").open()))
    for s in ALL:
        x, m, f = raw(s)
        for a in [x, m]:
            check_bars(a, 1609459200, limit("future"), a is m)
        assert (
            np.isfinite(f).all()
            and (f[:, 0] % 900 == 0).all()
            and f[0, 0] - 1609459200 <= 28800
        )
        assert np.array_equal(base(s, "15m")[:, 0], base(ALL[0], "15m")[:, 0])
        extra = tail("spot")[s + "spot"]
        check_bars(extra, 1796083200, limit("spot"))
        parts = []
        for y, mo in MONTHS:
            a, r = read(s, y, mo)
            assert all(
                str(v)
                == next(
                    z for z in rows if z["symbol"] == s and z["month"] == r["month"]
                )[k]
                for k, v in r.items()
            )
            parts.append(a[a[:, 5] > 0])
        assert np.array_equal(np.vstack(parts), base(s, "15m"))
        print(s, len(x), len(f), flush=True)


if __name__ == "__main__":
    local()
    path = OUT / "checksums.json"
    prev = json.loads(path.read_bytes()) if path.exists() else {}
    jobs = [(s, k, y, m) for s in ALL for y, m in MONTHS for k in TYPES]

    def check(job):
        key = "|".join(map(str, job))
        row = prev.get(key)
        s, k, y, m = job
        if (
            not row
            or row[-1] != "ok"
            or sha((ROOT / s / f"{y}-{m:02}-{k}.npz").read_bytes()) != row[0]
        ):
            row = remote(*job)
        return key, row

    with ThreadPoolExecutor(8) as pool:
        for i, (key, row) in enumerate(pool.map(check, jobs), 1):
            prev[key] = row
            if i % 50 == 0 or i == len(jobs):
                part = path.with_suffix(".tmp")
                part.write_text(json.dumps(prev, indent=1))
                part.replace(path)
                print(i, sum(a[-1] == "ok" for a in prev.values()), flush=True)
